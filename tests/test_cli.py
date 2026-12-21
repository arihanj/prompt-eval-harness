import pytest
from typer.testing import CliRunner

from evalh import cli
from evalh.runner import Caller
from tests.test_judge import TASK_YAML, FakeClient
from tests.test_loader import make_task
from tests.test_runner import CASES

runner = CliRunner()


@pytest.fixture
def project(tmp_path, monkeypatch):
    """A temp project folder with one task, a fake API client, and no browser."""
    make_task(tmp_path / "tasks", yaml_text=TASK_YAML, prompts={"v1": "A: {{text}}", "v2": "B: {{text}}"}, cases=CASES)
    monkeypatch.chdir(tmp_path)
    fake = FakeClient()
    monkeypatch.setattr(cli, "Caller", lambda demo, use_cache: Caller(demo=demo, use_cache=use_cache, client=fake))
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    return fake, opened


def evalh(*args, demo=True):
    return runner.invoke(cli.app, list(args), env={"DEMO_MODE": "true" if demo else "false",
                                                   "SUBJECT_MODEL": "claude-haiku-5-5", "JUDGE_MODEL": "claude-sonnet-5-5"})


def test_list(project):
    result = evalh("list")
    assert result.exit_code == 0 and "demo" in result.output and "v1, v2" in result.output


def test_demo_mode_without_recordings_explains_itself(project):
    result = evalh("run", "demo")
    assert result.exit_code == 1 and "demo_cache/ has no recorded responses" in result.output
    assert project[0].calls == []


def test_live_run_then_cached_rerun_then_report(project, tmp_path):
    fake, opened = project
    first = evalh("run", "tasks/demo", "--judge-check", demo=False)
    assert first.exit_code == 0, first.output
    assert "Live: " in first.output and "Judge check:" in first.output and (tmp_path / "reports" / "demo_latest.json").is_file()
    assert len(fake.calls) == 6

    again = evalh("run", "demo", demo=False)
    assert "Live: 0 API calls, 6 answers from cache" in again.output and "Spent $0.0000" in again.output
    assert len(fake.calls) == 6

    report = evalh("report", "demo", "--open")
    assert report.exit_code == 0 and "Wrote" in report.output
    html_files = list((tmp_path / "reports").glob("demo_*.html"))
    assert len(html_files) == 1 and opened == [html_files[0].resolve().as_uri()]


def test_failed_judge_is_reported(project):
    project[0].verdict = lambda n: "not json"
    result = evalh("run", "demo", demo=False)
    assert result.exit_code == 0 and "The judge gave no usable score for 6 answers" in " ".join(result.output.split())


def test_versions_limit_and_errors(project):
    result = evalh("run", "demo", "--versions", "v2", "--limit", "1", demo=False)
    assert result.exit_code == 0 and len(project[0].calls) == 1
    assert evalh("run", "demo", "--versions", "v7", demo=False).exit_code == 1
    assert "No task folder found" in evalh("run", "nope").output


def test_report_needs_a_run(project):
    result = evalh("report", "demo")
    assert result.exit_code == 1 and "Run `evalh run demo` first" in result.output


def test_limit_must_be_positive(project):
    assert evalh("run", "demo", "--limit", "0", demo=False).exit_code == 2 and project[0].calls == []  # 0 must not mean "all"


def test_error_text_keeps_square_brackets(project, tmp_path):
    (tmp_path / "tasks" / "demo" / "task.yaml").write_text("name: demo\nschema: {required: [label]\n", encoding="utf-8")
    assert "[label]" in evalh("run", "demo").output
