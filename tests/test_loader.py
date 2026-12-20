import json

import pytest

from evalh.loader import TaskError, find_tasks, load_task, resolve

TASK_YAML = """
name: demo
description: test task
input_field: text
checks:
  - type: is_json
judge:
  weight: 0.5
  rubric: "5 = good, 1 = bad"
"""


def make_task(root, yaml_text=TASK_YAML, prompts=None, cases=None):
    folder = root / "demo"
    (folder / "prompts").mkdir(parents=True)
    (folder / "task.yaml").write_text(yaml_text, encoding="utf-8")
    default = {"v1": "Do it: {{text}}", "v2": "Better: {{text}}", "v10": "{{text}}"}
    for name, text in (default if prompts is None else prompts).items():
        (folder / "prompts" / f"{name}.md").write_text(text, encoding="utf-8")
    if cases is None:
        cases = [json.dumps({"id": "a", "input": "hello", "expected": {"x": 1}}), json.dumps({"input": "bye"})]
    (folder / "cases.jsonl").write_text("\n".join(cases) + "\n\n", encoding="utf-8")
    return folder


def test_loads_valid_task(tmp_path):
    task = load_task(make_task(tmp_path))
    assert task.name == "demo"
    assert list(task.prompts) == ["v1", "v2", "v10"]  # natural order, not v1, v10, v2
    assert [c.id for c in task.cases] == ["a", "case-02"]  # missing id falls back to line number
    assert task.config.checks[0].type == "is_json"
    assert task.render("v1", task.cases[0]) == "Do it: hello"


def test_check_params_are_kept(tmp_path):
    yaml_text = TASK_YAML.replace("- type: is_json", "- type: max_words\n    limit: 5")
    task = load_task(make_task(tmp_path, yaml_text=yaml_text))
    assert task.config.checks[0].params == {"limit": 5}


@pytest.mark.parametrize(
    "yaml_text, message",
    [
        ("name: [unclosed", "invalid YAML"),
        (TASK_YAML.replace("weight: 0.5", "weight: 2"), "judge.weight"),
        (TASK_YAML.replace("input_field: text\n", ""), "input_field"),
        (TASK_YAML + "surprise: 1\n", "surprise"),
    ],
)
def test_bad_task_yaml(tmp_path, yaml_text, message):
    with pytest.raises(TaskError, match=message):
        load_task(make_task(tmp_path, yaml_text=yaml_text))


def test_missing_placeholder(tmp_path):
    with pytest.raises(TaskError, match="v2.md: missing the {{text}} placeholder"):
        load_task(make_task(tmp_path, prompts={"v1": "{{text}}", "v2": "no placeholder"}))


def test_no_prompts(tmp_path):
    with pytest.raises(TaskError, match="no prompt files"):
        load_task(make_task(tmp_path, prompts={}))


@pytest.mark.parametrize(
    "cases, message",
    [
        (['{"input": "ok"}', "{not json"], "line 2: invalid JSON"),
        (['{"expected": {}}'], "line 1: input"),
        (['{"id": "x", "input": "a"}', '{"id": "x", "input": "b"}'], r"duplicate case ids \['x'\]"),
        ([], "no cases"),
    ],
)
def test_bad_cases(tmp_path, cases, message):
    with pytest.raises(TaskError, match=message):
        load_task(make_task(tmp_path, cases=cases))


def test_missing_cases_file(tmp_path):
    folder = make_task(tmp_path)
    (folder / "cases.jsonl").unlink()
    with pytest.raises(TaskError, match="cases.jsonl: missing"):
        load_task(folder)


def test_unknown_task_name():
    with pytest.raises(TaskError, match="No task folder found for 'nope'"):
        resolve("nope")


def test_find_tasks(tmp_path):
    make_task(tmp_path)
    (tmp_path / "not_a_task").mkdir()
    assert [p.name for p in find_tasks(tmp_path)] == ["demo"]
    assert find_tasks(tmp_path / "missing") == []
