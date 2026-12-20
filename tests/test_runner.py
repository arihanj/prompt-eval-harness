import json
from types import SimpleNamespace

import anthropic
import httpx2
import pytest

from evalh.cost import cost_usd
from evalh.loader import load_task
from evalh.runner import DEMO_MISS, Caller, RunAborted, RunResult, run_task, summarize
from tests.test_loader import make_task

TASK_YAML = """
name: demo
input_field: text
max_tokens: 50
checks:
  - type: is_json
  - type: field_equals
    field: label
    expected: label
"""
CASES = [json.dumps({"id": f"c{i}", "input": f"item {i}", "expected": {"label": "a"}}) for i in range(3)]
HAIKU = "claude-haiku-5-5"


class FakeClient:
    """Stands in for anthropic.Anthropic: v1 prompts get prose back, others get JSON."""

    def __init__(self):
        self.calls = []
        self.messages = self

    def create(self, **kwargs):
        self.calls.append(kwargs)
        prompt = kwargs["messages"][0]["content"]
        text = "It is an a." if prompt.startswith("Do it") else json.dumps({"label": "a"})
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)],
                               usage=SimpleNamespace(input_tokens=600, output_tokens=150), stop_reason="end_turn")


@pytest.fixture
def task(tmp_path):
    return load_task(make_task(tmp_path, yaml_text=TASK_YAML, prompts={"v1": "Do it: {{text}}", "v2": "JSON please: {{text}}"}, cases=CASES))


def test_live_run_scores_records_and_caches(task, tmp_path):
    fake = FakeClient()
    run = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU)
    assert run.api_calls == 6 and len(fake.calls) == 6
    assert fake.calls[0]["thinking"] == {"type": "disabled"} and "temperature" not in fake.calls[0]
    by_version = {v: [r for r in run.results if r.version == v] for v in run.versions}
    assert all(r.rule_score == 0 for r in by_version["v1"])  # prose fails both checks
    assert all(r.rule_score == 1 for r in by_version["v2"])
    first = run.results[0]
    assert (first.input_tokens, first.output_tokens, first.cached) == (600, 150, False)
    assert first.cost_usd == pytest.approx(cost_usd(HAIKU, 600, 150))
    assert first.latency_ms >= 0

    again = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU)
    assert again.api_calls == 0 and len(fake.calls) == 6  # cache hit makes no call
    assert all(r.cached for r in again.results)
    assert [r.output for r in again.results] == [r.output for r in run.results]


def test_changing_one_prompt_reruns_only_that_prompt(task, tmp_path):
    fake = FakeClient()
    run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU)
    task.prompts["v2"] = "JSON please, now: {{text}}"
    run = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU)
    assert run.api_calls == 3
    assert {r.version for r in run.results if not r.cached} == {"v2"}


def test_no_cache_calls_again(task, tmp_path):
    fake = FakeClient()
    run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU)
    run = run_task(task, Caller(demo=False, use_cache=False, client=fake, cache_dir=tmp_path / "c"), HAIKU)
    assert run.api_calls == 6


def test_demo_mode_never_calls_the_api(task, tmp_path):
    fake = FakeClient()
    empty = run_task(task, Caller(demo=True, client=fake, cache_dir=tmp_path / "demo"), HAIKU)
    assert fake.calls == [] and empty.api_calls == 0
    assert all(r.error == DEMO_MISS for r in empty.results)

    run_task(task, Caller(demo=False, client=FakeClient(), cache_dir=tmp_path / "demo"), HAIKU)  # record
    replay = run_task(task, Caller(demo=True, use_cache=False, client=fake, cache_dir=tmp_path / "demo"), HAIKU)
    assert fake.calls == [] and all(r.cached and not r.error for r in replay.results)


def test_versions_and_limit(task, tmp_path):
    run = run_task(task, Caller(demo=False, client=FakeClient(), cache_dir=tmp_path), HAIKU, versions=["v2"], limit=2)
    assert [(r.version, r.case_id) for r in run.results] == [("v2", "c0"), ("v2", "c1")]
    with pytest.raises(RunAborted, match="Unknown version"):
        run_task(task, Caller(demo=False, client=FakeClient(), cache_dir=tmp_path), HAIKU, versions=["v9"])


MESSAGE = {"id": "msg_1", "type": "message", "role": "assistant", "model": HAIKU, "stop_reason": "end_turn",
           "stop_sequence": None, "content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 10, "output_tokens": 2}}


def sdk_client(statuses, max_retries=3):
    """A real SDK client whose HTTP layer answers with the given status codes in order."""
    seen = []

    def handler(request):
        status = statuses[min(len(seen), len(statuses) - 1)]
        seen.append(status)
        if status == 200:
            return httpx2.Response(200, json=MESSAGE)
        return httpx2.Response(status, headers={"retry-after-ms": "1"}, json={"type": "error", "error": {"type": "x", "message": f"status {status}"}})

    client = anthropic.Anthropic(api_key="test", max_retries=max_retries,
                                 http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))
    return client, seen


def test_retries_rate_limits_and_server_errors(tmp_path):
    client, seen = sdk_client([429, 529, 200])
    call = Caller(demo=False, client=client, cache_dir=tmp_path).call(HAIKU, "hi", 10)
    assert seen == [429, 529, 200]
    assert (call.output, call.error, call.input_tokens) == ("ok", None, 10)


def test_error_after_retries_is_recorded_not_cached(tmp_path):
    client, seen = sdk_client([500], max_retries=1)
    caller = Caller(demo=False, client=client, cache_dir=tmp_path)
    call = caller.call(HAIKU, "hi", 10)
    assert len(seen) == 2 and "InternalServerError" in call.error
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("status", [401, 400, 404])
def test_fatal_errors_abort_the_run(tmp_path, status):
    client, _ = sdk_client([status])
    with pytest.raises(RunAborted):
        Caller(demo=False, client=client, cache_dir=tmp_path).call(HAIKU, "hi", 10)


def test_placeholder_key_aborts(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "your-key-here")
    with pytest.raises(RunAborted, match="real ANTHROPIC_API_KEY"):
        Caller(demo=False, cache_dir=tmp_path).call(HAIKU, "hi", 10)


def test_corrupt_cache_entry_is_a_miss(tmp_path):
    from evalh.cache import Cache
    cache = Cache(tmp_path)
    cache.put("k", {"output": "x"})
    assert cache.get("k") == {"output": "x"} and [p.name for p in tmp_path.iterdir()] == ["k.json"]
    (tmp_path / "k.json").write_text('{"output": "trunc', encoding="utf-8")
    assert cache.get("k") is None


def test_cost_math():
    assert cost_usd(HAIKU, 1_000_000, 1_000_000) == pytest.approx(0.60)
    assert cost_usd("claude-sonnet-5-5", 900, 80) == pytest.approx((900 * 2.00 + 80 * 10.00) / 1e6)
    assert cost_usd("unknown-model", 1000, 1000) == 0.0
    assert cost_usd("m", 2_000_000, 0, pricing={"m": {"input": 1.5, "output": 0}}) == pytest.approx(3.0)


def test_summary_and_save_load(task, tmp_path):
    run = run_task(task, Caller(demo=False, client=FakeClient(), cache_dir=tmp_path / "c"), HAIKU)
    rows = {r["version"]: r for r in summarize(run)}
    assert rows["v1"]["pass_rate"] == 0 and rows["v2"]["pass_rate"] == 1
    assert rows["v2"]["combined"] == 1 and rows["v2"]["tokens"] == 3 * 750
    loaded = RunResult.load(run.save(tmp_path / "out" / "run.json"))
    assert loaded.results == run.results and loaded.versions == ["v1", "v2"]
