import json
from types import SimpleNamespace

import pytest

from evalh.judge import PARAMS, PROMPT, SCHEMA, build_prompt, combined_score, judge_check, judge_one, parse_verdict
from evalh.loader import Case, load_task
from evalh.runner import Caller, summarize, run_task
from tests.test_loader import make_task
from tests.test_runner import CASES, HAIKU

SONNET = "claude-sonnet-5-5"
TASK_YAML = """
name: demo
input_field: text
checks:
  - type: is_json
judge:
  weight: 0.4
  rubric: Score 5 if the label is right.
"""


class FakeClient:
    """Subject answers JSON for every version; the judge answers whatever `verdict` returns."""

    def __init__(self, verdict=lambda n: json.dumps({"reason": "Mostly right.", "score": 4})):
        self.calls, self.judge_calls, self.verdict = [], [], verdict
        self.messages = self

    def create(self, **kwargs):
        if kwargs["model"] == SONNET:
            self.judge_calls.append(kwargs)
            text = self.verdict(len(self.judge_calls))
        else:
            self.calls.append(kwargs)
            text = json.dumps({"label": "a"})
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)],
                               usage=SimpleNamespace(input_tokens=900, output_tokens=80), stop_reason="end_turn")


@pytest.fixture
def task(tmp_path):
    return load_task(make_task(tmp_path, yaml_text=TASK_YAML, prompts={"v1": "A: {{text}}", "v2": "B: {{text}}"}, cases=CASES))


def test_build_prompt_fills_each_placeholder_once():
    prompt = build_prompt("RUBRIC", "the {{output}} input", {"label": "a"}, "says {{rubric}}")
    assert "RUBRIC" in prompt and '"label": "a"' in prompt
    assert "the {{output}} input" in prompt and "says {{rubric}}" in prompt  # injected placeholders stay literal
    assert "{{" not in prompt.replace("{{output}} input", "").replace("says {{rubric}}", "")


@pytest.mark.parametrize(
    "text, score, reason",
    [
        ('{"score": 5, "reason": "Correct and complete."}', 5, "Correct and complete."),
        ('```json\n{"score": 2, "reason": "Wrong urgency."}\n```', 2, "Wrong urgency."),
        ("I'd give it a 4.", None, "invalid JSON"),
        ('{"score": 7, "reason": "x"}', None, "invalid score: 7"),
        ('{"score": "4", "reason": "x"}', None, "invalid score: '4'"),
        ('{"score": true, "reason": "x"}', None, "invalid score: True"),
        ('{"reason": "no score"}', None, "invalid score: None"),
        ("[4]", None, "invalid score"),
    ],
)
def test_parse_verdict(text, score, reason):
    got_score, got_reason = parse_verdict(text)
    assert got_score == score and reason in got_reason


def test_judge_writes_its_reason_before_its_score():
    # Structured output generates required fields in schema order, so this order decides what the judge writes first.
    assert list(SCHEMA["properties"]) == SCHEMA["required"] == ["reason", "score"]
    assert PARAMS["output_config"]["format"]["schema"] is SCHEMA
    assert PROMPT.index("Return the reason first") < PROMPT.index("Then return the score")


def test_combined_score():
    assert combined_score(1.0, 3, 0.4) == pytest.approx(0.6 + 0.24)
    assert combined_score(0.5, None, 0.4) is None  # judge failed: no combined score, never the rule score alone
    assert combined_score(None, 4, 0.4) == pytest.approx(0.8)
    assert combined_score(None, None, 0.4) is None


def test_run_judges_every_answer_blind_to_version(task, tmp_path):
    fake = FakeClient()
    run = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU, SONNET, concurrency=1)
    assert all(r.judge_score == 4 and r.judge_reason == "Mostly right." for r in run.results)
    assert all(r.combined == pytest.approx(1 * 0.6 + 0.8 * 0.4) for r in run.results)
    # v1 and v2 produced identical outputs, so the judge saw identical prompts: one call per case, not per version.
    assert len(fake.judge_calls) == 3
    sent = fake.judge_calls[0]
    assert sent["output_config"] == PARAMS["output_config"] and "temperature" not in sent
    assert "v1" not in sent["messages"][0]["content"] and "v2" not in sent["messages"][0]["content"]
    assert run.results[0].judge_cost_usd == pytest.approx((900 * 2 + 80 * 10) / 1e6)
    assert summarize(run)[0]["judge"] == 4


def test_judge_invalid_json_leaves_the_answer_out_of_the_combined_score(task, tmp_path):
    # The judge fails on the first answer only and scores the other two 3/5.
    fake = FakeClient(verdict=lambda n: "Score: 5/5" if n == 1 else json.dumps({"score": 3, "reason": "x"}))
    run = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path), HAIKU, SONNET, concurrency=1)
    failed = run.results[0]
    assert failed.judge_score is None and "invalid JSON" in failed.judge_reason
    assert failed.combined is None and failed.rule_score == 1.0
    row = summarize(run)[0]
    assert row["combined"] == pytest.approx(0.6 + 0.6 * 0.4)  # the rule score of 1.0 does not pull the mean up
    assert (row["unjudged"], row["judge"], row["pass_rate"], row["errors"]) == (1, 3, 1.0, 0)


def test_judge_call_error_is_reported(tmp_path):
    verdict = judge_one(Caller(demo=True, cache_dir=tmp_path), SONNET, "r", Case(id="x", input="i"), "o")
    assert verdict.score is None and verdict.reason.startswith("judge error: no recorded response")


def test_weight_zero_skips_the_judge(tmp_path):
    task = load_task(make_task(tmp_path, yaml_text=TASK_YAML.replace("weight: 0.4", "weight: 0"), cases=CASES))
    fake = FakeClient()
    run = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path / "c"), HAIKU, SONNET)
    assert fake.judge_calls == [] and all(r.judge_score is None and r.combined == 1.0 for r in run.results)
    assert summarize(run)[0]["unjudged"] == 0  # not judged on purpose is not a judge failure


def test_judge_is_cached(task, tmp_path):
    fake = FakeClient()
    run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path), HAIKU, SONNET, concurrency=1)
    again = run_task(task, Caller(demo=False, client=fake, cache_dir=tmp_path), HAIKU, SONNET)
    assert len(fake.judge_calls) == 3 and again.api_calls == 0
    assert all(r.judge_cached for r in again.results)


def test_judge_check_reports_score_changes(task, tmp_path):
    fake = FakeClient(verdict=lambda n: json.dumps({"score": 4 if n <= 3 else 2, "reason": "x"}))
    caller = Caller(demo=False, client=fake, cache_dir=tmp_path)
    run = run_task(task, caller, HAIKU, SONNET, concurrency=1)  # sequential, so the call numbering is fixed
    check = judge_check(caller, SONNET, task.config.judge.rubric, task.cases, run.results, n=10)
    assert (check["sampled"], check["compared"], check["changed"], check["max_change"]) == (6, 6, 6, 2)
    assert check["spent_usd"] == pytest.approx(3 * (900 * 2 + 80 * 10) / 1e6)  # 3 fresh calls; repeats came from cache
    assert check["cost_usd"] == pytest.approx(6 * (900 * 2 + 80 * 10) / 1e6)
    # Fixed seed and cached re-judgements: a second check replays without new calls.
    calls = len(fake.judge_calls)
    replay = judge_check(caller, SONNET, task.config.judge.rubric, task.cases, run.results, n=10)
    assert replay["spent_usd"] == 0 and {**replay, "spent_usd": check["spent_usd"]} == check
    assert len(fake.judge_calls) == calls
