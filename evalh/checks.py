"""Rule checks: small named functions configured from task.yaml.

Every check gets the model output (text), the case's expected answer (dict) and its own
parameters from task.yaml, and returns (passed, reason). A check with a `field` parameter
looks at that key of the output parsed as JSON; without one it looks at the whole text.
"""
from __future__ import annotations

import inspect
import json
import re
from dataclasses import dataclass
from typing import Any, Callable

CHECKS: dict[str, Callable[..., tuple[bool, str]]] = {}
_UNSET: Any = object()
NOT_JSON = "output is not valid JSON"  # the reason given by every check that needed JSON and could not run
_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n(.*?)\n\s*```\s*$", re.S)


@dataclass
class CheckResult:
    name: str
    passed: bool
    reason: str


def check(fn: Callable[..., tuple[bool, str]]) -> Callable[..., tuple[bool, str]]:
    CHECKS[fn.__name__] = fn
    return fn


def parse_json(output: str) -> Any:
    """Parse output as JSON, allowing one surrounding ``` fence. Raises ValueError."""
    match = _FENCE.match(output)
    return json.loads(match.group(1) if match else output)


def _target(output: str, field: str | None) -> tuple[Any, str | None]:
    """The value a check looks at: the whole output, or one field of it. Returns (value, error)."""
    if field is None:
        return output, None
    try:
        data = parse_json(output)
    except ValueError:
        return None, NOT_JSON
    if not isinstance(data, dict) or field not in data:
        return None, f"field '{field}' is missing"
    return data[field], None


def _text(value: Any) -> str:
    return value if isinstance(value, str) else json.dumps(value)


@check
def is_json(output: str, answer: dict) -> tuple[bool, str]:
    try:
        parse_json(output)
    except ValueError as e:
        return False, f"not valid JSON ({getattr(e, 'msg', e)})"
    return True, "valid JSON"


_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None), "number": (int, float), "integer": int}


def schema_errors(value: Any, schema: dict, path: str = "$") -> list[str]:
    # shortcut: supports type, enum, required, properties, items, additionalProperties only; use jsonschema if a task needs more.
    names = schema.get("type")
    if names:
        names = names if isinstance(names, list) else [names]
        is_bool = isinstance(value, bool)
        if not any(isinstance(value, _TYPES[t]) and not (is_bool and t in ("number", "integer")) for t in names):
            return [f"{path} should be {' or '.join(names)}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path} = {value!r} is not one of {schema['enum']}"]
    errors: list[str] = []
    if isinstance(value, dict):
        props = schema.get("properties", {})
        errors += [f"{path}.{k} is required" for k in schema.get("required", []) if k not in value]
        for key, sub in props.items():
            if key in value:
                errors += schema_errors(value[key], sub, f"{path}.{key}")
        if schema.get("additionalProperties") is False:
            errors += [f"{path}.{k} is not allowed" for k in value if k not in props]
    if isinstance(value, list) and "items" in schema:
        for i, item in enumerate(value):
            errors += schema_errors(item, schema["items"], f"{path}[{i}]")
    return errors


@check
def json_schema(output: str, answer: dict, schema: dict) -> tuple[bool, str]:
    try:
        data = parse_json(output)
    except ValueError:
        return False, NOT_JSON
    errors = schema_errors(data, schema)
    return (False, "; ".join(errors[:3])) if errors else (True, "matches the schema")


def _same(a: Any, b: Any, ignore_case: bool) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b  # True must not equal 1
    if ignore_case and isinstance(a, str) and isinstance(b, str):
        return a.strip().casefold() == b.strip().casefold()
    return a == b  # 5000 == 5000.0


@check
def field_equals(output: str, answer: dict, field: str, expected: str = _UNSET, value: Any = _UNSET, ignore_case: bool = False) -> tuple[bool, str]:
    """Compare one output field with a literal `value`, or with the case's expected[`expected`]."""
    if value is _UNSET:
        if expected not in answer:
            return False, f"case has no expected '{expected}'"
        value = answer[expected]
    got, error = _target(output, field)
    if error:
        return False, error
    if _same(got, value, ignore_case):
        return True, f"{field} = {got!r}"
    return False, f"{field} is {got!r}, expected {value!r}"


@check
def contains(output: str, answer: dict, text: str, field: str | None = None, ignore_case: bool = False) -> tuple[bool, str]:
    got, error = _target(output, field)
    if error:
        return False, error
    haystack, needle = (_text(got).casefold(), text.casefold()) if ignore_case else (_text(got), text)
    return (True, f"contains '{text}'") if needle in haystack else (False, f"does not contain '{text}'")


@check
def not_contains(output: str, answer: dict, text: str, field: str | None = None, ignore_case: bool = False) -> tuple[bool, str]:
    passed, reason = contains(output, answer, text, field, ignore_case)
    if reason.startswith((NOT_JSON, "field '")):
        return False, reason
    return (False, f"contains '{text}'") if passed else (True, f"does not contain '{text}'")


@check
def regex(output: str, answer: dict, pattern: str, field: str | None = None) -> tuple[bool, str]:
    got, error = _target(output, field)
    if error:
        return False, error
    if re.search(pattern, _text(got)):
        return True, f"matches /{pattern}/"
    return False, f"does not match /{pattern}/"


@check
def max_words(output: str, answer: dict, limit: int, field: str | None = None) -> tuple[bool, str]:
    got, error = _target(output, field)
    if error:
        return False, error
    words = len(_text(got).split())
    return words <= limit, f"{words} words (limit {limit})"


def _unknown_types(schema) -> list:
    if not isinstance(schema, dict):
        return []
    names = schema.get("type", [])
    found = [t for t in (names if isinstance(names, list) else [names]) if t not in _TYPES]
    for sub in [*schema.get("properties", {}).values(), schema.get("items")]:
        found += _unknown_types(sub)
    return found


def validate_check(type_: str, params: dict) -> str | None:
    """Why a check config from task.yaml is unusable, or None if it is fine."""
    fn = CHECKS.get(type_)
    if fn is None:
        return f"unknown check type; known types: {', '.join(sorted(CHECKS))}"
    try:
        inspect.signature(fn).bind("output", {}, **params)
    except TypeError as e:
        return f"bad parameters ({e})"
    if "pattern" in params:
        try:
            re.compile(params["pattern"])
        except re.error as e:
            return f"invalid regex ({e})"
    if "limit" in params and (isinstance(params["limit"], bool) or not isinstance(params["limit"], int)):
        return "'limit' must be a whole number"
    if "schema" in params:
        if not isinstance(params["schema"], dict):
            return "'schema' must be a mapping"
        unknown = _unknown_types(params["schema"])
        if unknown:
            return f"unknown schema type(s) {unknown}; use {sorted(_TYPES)}"
    if type_ == "field_equals" and ("expected" in params) == ("value" in params):
        return "give exactly one of 'expected' (a key of the case's expected answer) or 'value'"
    return None


def run_checks(output: str, answer: dict, checks: list) -> list[CheckResult]:
    """Run every configured check (loader.CheckConfig items) on one output."""
    results = []
    for c in checks:
        params = c.params
        name = f"{c.type}:{params['field']}" if "field" in params else c.type
        passed, reason = CHECKS[c.type](output, answer, **params)
        results.append(CheckResult(name, bool(passed), reason))
    return results


def rule_score(results: list[CheckResult]) -> float | None:
    """Share of checks passed; None when the task has no checks."""
    return sum(r.passed for r in results) / len(results) if results else None
