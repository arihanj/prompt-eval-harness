"""The AI judge: scores one output at a time against the task rubric.

Bias controls: the judge prompt never names the prompt version (identical outputs from two
versions are literally the same judge call), each output is judged on its own, and
`judge_check` re-judges a random sample to measure how often the score moves.
"""
from __future__ import annotations

import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

from evalh.checks import parse_json
from evalh.loader import Case

PROMPT = (Path(__file__).parent / "judge_prompt.md").read_text(encoding="utf-8")
# Fields are generated in this order. Reason first, so the score follows from it; score first let the judge
# write a 4 and then argue for a 5.
SCHEMA = {
    "type": "object",
    "properties": {"reason": {"type": "string"}, "score": {"type": "integer"}},
    "required": ["reason", "score"],
    "additionalProperties": False,
}
# Sonnet 5.5 rejects temperature; structured output forces {reason, score}; low effort keeps it cheap.
PARAMS = {"output_config": {"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}}}
MAX_TOKENS = 2000


@dataclass
class Verdict:
    score: int | None
    reason: str
    cost_usd: float = 0.0
    cached: bool = False


def build_prompt(rubric: str, input: str, expected: dict, output: str) -> str:
    values = {"rubric": rubric, "input": input, "expected": json.dumps(expected, ensure_ascii=False, indent=1), "output": output}
    # One pass, so text inside one value can never fill another placeholder.
    return re.sub(r"\{\{(rubric|input|expected|output)\}\}", lambda m: values[m.group(1)], PROMPT)


def parse_verdict(text: str) -> tuple[int | None, str]:
    try:
        data = parse_json(text)
    except ValueError:
        return None, f"judge returned invalid JSON: {text[:80]!r}"
    score = data.get("score") if isinstance(data, dict) else None
    if isinstance(score, bool) or not isinstance(score, int) or not 1 <= score <= 5:
        return None, f"judge returned an invalid score: {score!r}"
    return score, str(data.get("reason", "")).strip()


def judge_one(caller, model: str, rubric: str, case: Case, output: str, tag: str = "") -> Verdict:
    call = caller.call(model, build_prompt(rubric, case.input, case.expected, output), MAX_TOKENS, tag=tag, **PARAMS)
    if call.error:
        return Verdict(None, f"judge error: {call.error}")
    score, reason = parse_verdict(call.output)
    return Verdict(score, reason, call.cost_usd, call.cached)


def combined_score(rule: float | None, judge: int | None, weight: float) -> float | None:
    """rule x (1 - weight) + (judge / 5) x weight; the judge alone when the task has no checks.

    None when the judge failed: the rule score alone is on a different scale, so it would skew the version's mean.
    """
    if judge is None:
        return None
    if rule is None:
        return judge / 5
    return rule * (1 - weight) + (judge / 5) * weight


def judge_check(caller, model: str, rubric: str, cases: list[Case], results: list, n: int = 10, seed: int = 0) -> dict:
    """Re-judge n random judged answers with a fresh call and report how often the score changes."""
    by_id = {c.id: c for c in cases}
    judged = [r for r in results if r.judge_score is not None]
    sample = random.Random(seed).sample(judged, min(n, len(judged)))  # fixed seed, so demo mode can replay it
    rows, cost, spent = [], 0.0, 0.0
    for r in sample:
        again = judge_one(caller, model, rubric, by_id[r.case_id], r.output, tag="judge-check")
        cost += again.cost_usd
        spent += 0 if again.cached else again.cost_usd
        rows.append({"version": r.version, "case_id": r.case_id, "first": r.judge_score, "second": again.score})
    changed = [row for row in rows if row["second"] is not None and row["second"] != row["first"]]
    return {
        "sampled": len(rows),
        "compared": sum(row["second"] is not None for row in rows),
        "changed": len(changed),
        "max_change": max((abs(row["second"] - row["first"]) for row in changed), default=0),
        "cost_usd": cost,
        "spent_usd": spent,
        "rows": rows,
    }
