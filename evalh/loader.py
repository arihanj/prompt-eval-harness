"""Load and validate task folders: task.yaml, prompts/<version>.md, cases.jsonl."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from evalh.checks import validate_check

TASKS_DIR = Path("tasks")


class TaskError(Exception):
    """A task folder is missing a file or has invalid content."""


class CheckConfig(BaseModel):
    """One rule check: `type` names it, every other key is a parameter."""

    model_config = ConfigDict(extra="allow")
    type: str

    @property
    def params(self) -> dict:
        return dict(self.model_extra or {})


class JudgeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    weight: float = Field(ge=0, le=1)
    rubric: str


class TaskConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str = ""
    input_field: str
    max_tokens: int = Field(default=400, gt=0)
    checks: list[CheckConfig] = []
    judge: JudgeConfig | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    input: str
    expected: dict = {}
    tags: list[str] = []


@dataclass
class Task:
    config: TaskConfig
    path: Path
    prompts: dict[str, str]  # version name -> prompt template
    cases: list[Case]

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def placeholder(self) -> str:
        return "{{" + self.config.input_field + "}}"

    def render(self, version: str, case: Case) -> str:
        return self.prompts[version].replace(self.placeholder, case.input)


def _fmt(err: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in err.errors())


def resolve(task: str | Path) -> Path:
    """Accept a folder path or a bare task name under tasks/."""
    for candidate in (Path(task), TASKS_DIR / str(task)):
        if (candidate / "task.yaml").is_file():
            return candidate
    raise TaskError(f"No task folder found for '{task}' (looked for task.yaml). Run `evalh list`.")


def load_cases(path: Path) -> list[Case]:
    if not path.is_file():
        raise TaskError(f"{path}: missing (one JSON object per line with 'input' and 'expected')")
    cases: list[Case] = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            if isinstance(raw, dict):
                raw.setdefault("id", f"case-{n:02d}")
            cases.append(Case.model_validate(raw))
        except json.JSONDecodeError as e:
            raise TaskError(f"{path} line {n}: invalid JSON ({e.msg})") from None
        except ValidationError as e:
            raise TaskError(f"{path} line {n}: {_fmt(e)}") from None
    if not cases:
        raise TaskError(f"{path}: no cases")
    ids = [c.id for c in cases]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise TaskError(f"{path}: duplicate case ids {dupes}")
    return cases


def load_task(task: str | Path) -> Task:
    path = resolve(task)
    cfg_file = path / "task.yaml"
    try:
        raw = yaml.safe_load(cfg_file.read_text(encoding="utf-8")) or {}
        config = TaskConfig.model_validate(raw)
    except yaml.YAMLError as e:
        raise TaskError(f"{cfg_file}: invalid YAML ({e})") from None
    except ValidationError as e:
        raise TaskError(f"{cfg_file}: {_fmt(e)}") from None
    for i, check in enumerate(config.checks):
        problem = validate_check(check.type, check.params)
        if problem:
            raise TaskError(f"{cfg_file}: checks[{i}] ({check.type}): {problem}")

    files = sorted((path / "prompts").glob("*.md"), key=lambda p: (len(p.stem), p.stem))
    prompts = {p.stem: p.read_text(encoding="utf-8") for p in files}
    if not prompts:
        raise TaskError(f"{path / 'prompts'}: no prompt files (expected v1.md, v2.md, ...)")
    placeholder = "{{" + config.input_field + "}}"
    for version, text in prompts.items():
        if placeholder not in text:
            raise TaskError(f"{path / 'prompts' / (version + '.md')}: missing the {placeholder} placeholder")

    return Task(config, path, prompts, load_cases(path / "cases.jsonl"))


def find_tasks(root: Path = TASKS_DIR) -> list[Path]:
    """Folders under root that contain a task.yaml."""
    return sorted(p for p in root.iterdir() if (p / "task.yaml").is_file()) if root.is_dir() else []
