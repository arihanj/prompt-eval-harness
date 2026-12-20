"""The shipped example tasks load, their answer keys fit their schemas, and no test case leaks into a prompt."""
from pathlib import Path

import pytest

from evalh.loader import find_tasks, load_task

ROOT = Path(__file__).resolve().parent.parent / "tasks"
TASKS = [load_task(p) for p in find_tasks(ROOT)]


def test_both_example_tasks_ship():
    counts = {t.name: (list(t.prompts), len(t.cases)) for t in TASKS}
    assert counts["ticket_triage"] == (["v1", "v2", "v3"], 30)
    assert counts["brand_deal_extraction"][0] == ["v1", "v2"]
    assert counts["brand_deal_extraction"][1] >= 20


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.name)
def test_expected_values_fit_the_schema(task):
    schema = next(c.params["schema"] for c in task.config.checks if c.type == "json_schema")
    for case in task.cases:
        for field, rule in schema["properties"].items():
            if field in case.expected and "enum" in rule:
                assert case.expected[field] in rule["enum"], (case.id, field)


@pytest.mark.parametrize("task", TASKS, ids=lambda t: t.name)
def test_no_case_leaks_into_a_prompt(task):
    for version, prompt in task.prompts.items():
        for case in task.cases:
            assert case.input[:60] not in prompt, f"{case.id} appears in {version}.md"
