import json

import pytest

from evalh.checks import CHECKS, parse_json, rule_score, run_checks, validate_check
from evalh.loader import CheckConfig, TaskError, load_task
from tests.test_loader import TASK_YAML, make_task

GOOD = json.dumps({"category": "Billing", "urgency": "high", "summary": "Charged twice today.", "budget": 5000, "flag": True, "note": None})
FENCED = "```json\n" + GOOD + "\n```"
PROSE = "This looks like a billing issue and it is fairly urgent."
TRUNCATED = '{"category": "billing", "urgency": '


def run(type_, output, answer=None, **params):
    return CHECKS[type_](output, answer or {}, **params)


def test_parse_json_accepts_one_fence():
    assert parse_json(FENCED)["urgency"] == "high"
    with pytest.raises(ValueError):
        parse_json("Sure! " + FENCED)


@pytest.mark.parametrize("output, passed", [(GOOD, True), (FENCED, True), (PROSE, False), (TRUNCATED, False), ("", False)])
def test_is_json(output, passed):
    assert run("is_json", output)[0] is passed


SCHEMA = {
    "type": "object",
    "required": ["category", "urgency"],
    "properties": {
        "category": {"type": "string"},
        "urgency": {"type": "string", "enum": ["low", "medium", "high"]},
        "budget": {"type": ["number", "null"]},
        "tags": {"type": "array", "items": {"type": "string"}},
    },
}


@pytest.mark.parametrize(
    "data, reason",
    [
        ({"category": "x", "urgency": "low"}, None),
        ({"category": "x", "urgency": "low", "budget": None, "tags": ["a"]}, None),
        ({"category": "x"}, "$.urgency is required"),
        ({"category": "x", "urgency": "urgent"}, "is not one of"),
        ({"category": 3, "urgency": "low"}, "$.category should be string"),
        ({"category": "x", "urgency": "low", "budget": True}, "$.budget should be number or null"),
        ({"category": "x", "urgency": "low", "tags": ["a", 2]}, r"$.tags[1] should be string"),
        (["not", "an", "object"], "$ should be object"),
    ],
)
def test_json_schema(data, reason):
    passed, message = run("json_schema", json.dumps(data), schema=SCHEMA)
    assert passed is (reason is None)
    if reason:
        assert reason in message


def test_json_schema_additional_properties_and_bad_json():
    strict = {**SCHEMA, "additionalProperties": False}
    assert run("json_schema", json.dumps({"category": "x", "urgency": "low", "extra": 1}), schema=strict) == (False, "$.extra is not allowed")
    assert run("json_schema", PROSE, schema=SCHEMA) == (False, "output is not valid JSON")


@pytest.mark.parametrize(
    "params, answer, passed, reason",
    [
        ({"field": "urgency", "expected": "urgency"}, {"urgency": "high"}, True, "urgency = 'high'"),
        ({"field": "urgency", "expected": "urgency"}, {"urgency": "low"}, False, "urgency is 'high', expected 'low'"),
        ({"field": "category", "value": "billing"}, {}, False, "expected 'billing'"),
        ({"field": "category", "value": "billing", "ignore_case": True}, {}, True, ""),
        ({"field": "budget", "value": 5000.0}, {}, True, ""),
        ({"field": "flag", "value": 1}, {}, False, ""),
        ({"field": "note", "expected": "brand", "ignore_case": True}, {"brand": None}, True, ""),
        ({"field": "missing", "value": 1}, {}, False, "field 'missing' is missing"),
        ({"field": "urgency", "expected": "urgency"}, {}, False, "case has no expected 'urgency'"),
    ],
)
def test_field_equals(params, answer, passed, reason):
    ok, message = run("field_equals", GOOD, answer, **params)
    assert ok is passed
    assert reason in message


def test_field_checks_fail_cleanly_on_malformed_json():
    for type_, params in [("field_equals", {"field": "urgency", "value": "high"}), ("max_words", {"field": "summary", "limit": 5}),
                          ("contains", {"field": "summary", "text": "x"}), ("not_contains", {"field": "summary", "text": "x"}),
                          ("regex", {"field": "summary", "pattern": "x"})]:
        for output in (PROSE, TRUNCATED, FENCED.replace("}", "")):
            assert run(type_, output, **params) == (False, "output is not valid JSON"), (type_, output)


def test_contains_and_not_contains():
    assert run("contains", PROSE, text="billing")[0]
    assert not run("contains", PROSE, text="BILLING")[0]
    assert run("contains", PROSE, text="BILLING", ignore_case=True)[0]
    assert run("contains", GOOD, field="summary", text="twice")[0]
    assert run("contains", GOOD, field="budget", text="5000")[0]  # non-string fields compared as JSON text
    assert run("not_contains", PROSE, text="refund") == (True, "does not contain 'refund'")
    assert run("not_contains", PROSE, text="billing") == (False, "contains 'billing'")
    assert run("not_contains", GOOD, field="nope", text="x") == (False, "field 'nope' is missing")


def test_regex():
    assert run("regex", GOOD, field="urgency", pattern=r"^(low|medium|high)$")[0]
    assert not run("regex", PROSE, pattern=r"\d+")[0]


def test_max_words():
    assert run("max_words", GOOD, field="summary", limit=3) == (True, "3 words (limit 3)")
    assert run("max_words", GOOD, field="summary", limit=2) == (False, "3 words (limit 2)")
    assert run("max_words", PROSE, limit=5)[0] is False


def test_run_checks_and_rule_score():
    checks = [CheckConfig(type="is_json"), CheckConfig(type="field_equals", field="urgency", expected="urgency"),
              CheckConfig(type="max_words", field="summary", limit=1)]
    results = run_checks(GOOD, {"urgency": "high"}, checks)
    assert [(r.name, r.passed) for r in results] == [("is_json", True), ("field_equals:urgency", True), ("max_words:summary", False)]
    assert rule_score(results) == pytest.approx(2 / 3)
    assert rule_score([]) is None


@pytest.mark.parametrize(
    "type_, params, problem",
    [
        ("is_json", {}, None),
        ("nope", {}, "unknown check type"),
        ("max_words", {}, "bad parameters"),
        ("max_words", {"limit": 5, "colour": "red"}, "bad parameters"),
        ("field_equals", {"field": "a"}, "exactly one of"),
        ("field_equals", {"field": "a", "value": 1, "expected": "a"}, "exactly one of"),
        ("regex", {"pattern": "(unclosed"}, "invalid regex"),
        ("max_words", {"limit": "50"}, "whole number"),
        ("max_words", {"limit": True}, "whole number"),
        ("json_schema", {"schema": {"type": "object", "properties": {"a": {"type": "str"}}}}, "unknown schema type(s) ['str']"),
        ("json_schema", {"schema": {"type": "array", "items": {"type": ["string", "int"]}}}, "['int']"),
        ("json_schema", {"schema": "object"}, "must be a mapping"),
        ("json_schema", {"schema": SCHEMA}, None),
    ],
)
def test_validate_check(type_, params, problem):
    result = validate_check(type_, params)
    assert result is None if problem is None else problem in result


def test_loader_rejects_bad_check(tmp_path):
    with pytest.raises(TaskError, match=r"checks\[0\] \(is_jsonn\): unknown check type"):
        load_task(make_task(tmp_path, yaml_text=TASK_YAML.replace("is_json", "is_jsonn")))
