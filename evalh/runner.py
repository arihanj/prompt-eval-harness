"""Run every prompt version over every case: model call (cached), rule checks, then the judge."""
from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

from evalh.cache import CACHE_DIR, DEMO_DIR, Cache, cache_key
from evalh.checks import CheckResult, rule_score, run_checks
from evalh.cost import cost_usd
from evalh.judge import combined_score, judge_one
from evalh.loader import Case, Task

CONCURRENCY = 4
# Haiku 5.5 rejects temperature/top_p, so repeatability comes from the cache. No thinking keeps answers short and cheap.
SUBJECT_PARAMS = {"thinking": {"type": "disabled"}}
DEMO_MISS = "no recorded response in demo_cache/ (record one with scripts/record_demo.py)"


class RunAborted(Exception):
    """The run cannot continue: bad credentials, unknown model, rejected request."""


@dataclass
class Call:
    output: str = ""
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0
    cached: bool = False
    error: str | None = None


class Caller:
    """Makes model calls through the on-disk cache. In demo mode it only replays recorded responses."""

    def __init__(self, demo: bool, use_cache: bool = True, client=None, cache_dir: Path | None = None, max_retries: int = 5):
        self.demo = demo
        self.use_cache = use_cache or demo
        self.cache = Cache(cache_dir or (DEMO_DIR if demo else CACHE_DIR))
        self.max_retries = max_retries
        self._client = client
        self.api_calls = 0
        self._lock = threading.Lock()

    @property
    def client(self):
        with self._lock:
            if self._client is None:
                if os.getenv("ANTHROPIC_API_KEY", "").strip() == "your-key-here":
                    raise RunAborted("Live mode needs your real ANTHROPIC_API_KEY in .env (or set DEMO_MODE=true).")
                import anthropic

                # The SDK retries 429, 5xx and connection errors with exponential backoff.
                self._client = anthropic.Anthropic(max_retries=self.max_retries)
            return self._client

    def call(self, model: str, prompt: str, max_tokens: int, tag: str = "", **params) -> Call:
        """One single-turn call. `tag` separates otherwise identical calls in the cache (e.g. judge re-checks)."""
        settings = json.dumps({"max_tokens": max_tokens, "tag": tag, **params}, sort_keys=True)
        key = cache_key(model, prompt, settings)
        record = self.cache.get(key) if self.use_cache else None
        cached = record is not None
        if record is None:
            if self.demo:
                return Call(error=DEMO_MISS)
            record, error = self._request(model, prompt, max_tokens, **params)
            if error:
                return Call(error=error)
            self.cache.put(key, record)
        return Call(
            output=record["output"],
            input_tokens=record["input_tokens"],
            output_tokens=record["output_tokens"],
            latency_ms=record["latency_ms"],
            cost_usd=cost_usd(model, record["input_tokens"], record["output_tokens"]),
            cached=cached,
        )

    def _request(self, model: str, prompt: str, max_tokens: int, **params) -> tuple[dict | None, str | None]:
        import anthropic

        client = self.client
        with self._lock:
            self.api_calls += 1
        start = time.perf_counter()
        try:
            resp = client.messages.create(model=model, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}], **params)
        except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError, anthropic.BadRequestError) as e:
            raise RunAborted(f"{type(e).__name__} from the API: {e.message}") from None
        except anthropic.APIError as e:  # still failing after the SDK's retries
            return None, f"{type(e).__name__}: {getattr(e, 'message', e)}"
        except TypeError as e:  # the SDK found no credentials at all
            raise RunAborted(f"No API credentials: put ANTHROPIC_API_KEY in .env ({e})") from None
        record = {
            "model": model,
            "output": "".join(b.text for b in resp.content if b.type == "text"),
            "input_tokens": resp.usage.input_tokens,
            "output_tokens": resp.usage.output_tokens,
            "latency_ms": round((time.perf_counter() - start) * 1000),
            "stop_reason": resp.stop_reason,
        }
        return record, None


@dataclass
class CaseResult:
    version: str
    case_id: str
    output: str
    error: str | None
    checks: list[CheckResult]
    rule_score: float | None
    judge_score: int | None = None
    judge_reason: str | None = None
    combined: float | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    cost_usd: float = 0.0
    judge_cost_usd: float = 0.0
    cached: bool = False
    judge_cached: bool = False


@dataclass
class RunResult:
    task: str
    description: str
    subject_model: str
    judge_model: str | None
    demo: bool
    versions: list[str]
    cases: list[dict]  # id, input, expected, tags
    results: list[CaseResult]
    api_calls: int = 0
    seconds: float = 0.0
    judge_check: dict | None = None
    timestamp: str = field(default_factory=lambda: time.strftime("%Y-%m-%d %H:%M:%S"))

    def save(self, path: Path) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=1), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: Path) -> RunResult:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["results"] = [CaseResult(**{**r, "checks": [CheckResult(**c) for c in r["checks"]]}) for r in data["results"]]
        return cls(**data)


def _run_one(task: Task, caller: Caller, subject_model: str, judge_model: str | None, version: str, case: Case) -> CaseResult:
    call = caller.call(subject_model, task.render(version, case), task.config.max_tokens, **SUBJECT_PARAMS)
    result = CaseResult(
        version=version, case_id=case.id, output=call.output, error=call.error, checks=[], rule_score=None,
        input_tokens=call.input_tokens, output_tokens=call.output_tokens, latency_ms=call.latency_ms,
        cost_usd=call.cost_usd, cached=call.cached,
    )
    if call.error:
        return result
    result.checks = run_checks(call.output, case.expected, task.config.checks)
    result.rule_score = rule_score(result.checks)
    result.combined = result.rule_score
    if judge_model and task.config.judge and task.config.judge.weight > 0:
        verdict = judge_one(caller, judge_model, task.config.judge.rubric, case, call.output)
        result.judge_score, result.judge_reason = verdict.score, verdict.reason
        result.judge_cost_usd, result.judge_cached = verdict.cost_usd, verdict.cached
        result.combined = combined_score(result.rule_score, verdict.score, task.config.judge.weight)
    return result


def run_task(task: Task, caller: Caller, subject_model: str, judge_model: str | None = None,
             versions: list[str] | None = None, limit: int | None = None, concurrency: int = CONCURRENCY) -> RunResult:
    versions = versions or list(task.prompts)
    unknown = [v for v in versions if v not in task.prompts]
    if unknown:
        raise RunAborted(f"Unknown version(s) {unknown}; {task.name} has {list(task.prompts)}")
    cases = task.cases[:limit] if limit else task.cases
    jobs = [(v, c) for v in versions for c in cases]
    start = time.perf_counter()
    pool = ThreadPoolExecutor(concurrency)
    try:
        results = list(pool.map(lambda job: _run_one(task, caller, subject_model, judge_model, *job), jobs))
    finally:
        pool.shutdown(cancel_futures=True)
    return RunResult(
        task=task.name, description=task.config.description, subject_model=subject_model, judge_model=judge_model,
        demo=caller.demo, versions=versions, cases=[c.model_dump() for c in cases], results=results,
        api_calls=caller.api_calls, seconds=round(time.perf_counter() - start, 2),
    )


def _mean(values) -> float | None:
    values = [v for v in values if v is not None]
    return sum(values) / len(values) if values else None


def summarize(run: RunResult) -> list[dict]:
    """One row per version: pass rate, mean judge score, mean combined score, latency, tokens, cost."""
    rows = []
    for version in run.versions:
        rs = [r for r in run.results if r.version == version]
        ok = [r for r in rs if not r.error]
        rows.append({
            "version": version,
            "cases": len(rs),
            "errors": len(rs) - len(ok),
            "unjudged": sum(r.judge_reason is not None and r.judge_score is None for r in ok),  # judge asked, no usable score
            "pass_rate": _mean(all(c.passed for c in r.checks) for r in ok if r.checks),
            "judge": _mean(r.judge_score for r in ok),
            "combined": _mean(r.combined for r in ok),
            "latency_ms": _mean(r.latency_ms for r in ok),
            "tokens": sum(r.input_tokens + r.output_tokens for r in rs),
            "cost_usd": sum(r.cost_usd for r in rs),
        })
    return rows
