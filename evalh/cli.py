"""Command-line interface: `evalh list | run | report`."""
import os
import webbrowser
from pathlib import Path

import typer
from dotenv import find_dotenv, load_dotenv
from rich.console import Console
from rich.table import Table

from evalh.judge import judge_check as check_judge
from evalh.loader import TaskError, find_tasks, load_task
from evalh.runner import DEMO_MISS, Caller, RunAborted, RunResult, run_task, summarize

app = typer.Typer(help="Compare prompt versions on a fixed test set.", no_args_is_help=True)
console = Console()
REPORTS_DIR = Path("reports")


def settings() -> tuple[bool, str, str]:
    """(demo mode, subject model, judge model) from the environment and .env."""
    load_dotenv(find_dotenv(usecwd=True))
    demo = os.getenv("DEMO_MODE", "true").strip().lower() not in {"false", "0", "no", "off"}
    return demo, os.getenv("SUBJECT_MODEL", "claude-haiku-5-5"), os.getenv("JUDGE_MODEL", "claude-sonnet-5-5")


def _load(task: str):
    try:
        return load_task(task)
    except TaskError as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from None


@app.command("list")
def list_tasks() -> None:
    """List tasks with their prompt versions and case counts."""
    paths = find_tasks()
    if not paths:
        console.print("No tasks found under tasks/.")
        raise typer.Exit(1)
    table = Table(title="Tasks")
    table.add_column("task", no_wrap=True)
    for col in ("versions", "cases", "checks", "judge weight", "description"):
        table.add_column(col)
    for path in paths:
        try:
            t = load_task(path)
        except TaskError as e:
            table.add_row(path.name, "-", "-", "-", "-", f"[red]{e}[/red]")
            continue
        weight = f"{t.config.judge.weight:g}" if t.config.judge else "-"
        table.add_row(t.name, ", ".join(t.prompts), str(len(t.cases)), str(len(t.config.checks)), weight, t.config.description)
    console.print(table)


@app.command()
def run(
    task: str = typer.Argument(..., help="Task folder or name, e.g. tasks/ticket_triage"),
    versions: str = typer.Option(None, help="Comma-separated versions to run, e.g. v1,v3"),
    limit: int = typer.Option(None, help="Only run the first N cases"),
    no_cache: bool = typer.Option(False, "--no-cache", help="Ignore cached responses (live mode only)"),
    judge_check: bool = typer.Option(False, "--judge-check", help="Re-judge 10 random answers and report how often the score changes"),
) -> None:
    """Run every prompt version of TASK over its cases, then score them."""
    from evalh.report import print_summary

    demo, subject_model, judge_model = settings()
    t = _load(task)
    caller = Caller(demo=demo, use_cache=not no_cache)
    try:
        result = run_task(t, caller, subject_model, judge_model if t.config.judge else None,
                          versions=versions.split(",") if versions else None, limit=limit)
        if judge_check and t.config.judge:
            result.judge_check = check_judge(caller, judge_model, t.config.judge.rubric, t.cases, result.results)
            result.api_calls = caller.api_calls
    except RunAborted as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from None
    if demo and all(r.error == DEMO_MISS for r in result.results):
        console.print(f"[yellow]Demo mode, but demo_cache/ has no recorded responses for {t.name}.[/yellow] "
                      "Set DEMO_MODE=false and ANTHROPIC_API_KEY in .env for a live run, or record the demo with scripts/record_demo.py.")
        raise typer.Exit(1)
    path = result.save(REPORTS_DIR / f"{t.name}_latest.json")
    print_summary(result)
    if result.judge_check:
        jc = result.judge_check
        console.print(f"Judge check: score changed on {jc['changed']} of {jc['compared']} re-judged answers "
                      f"(largest change {jc['max_change']} point(s)).")
    rs = result.results
    errors = [r for r in rs if r.error]
    if errors:
        hint = " Some answers are not in demo_cache/: re-record with scripts/record_demo.py." if any(r.error == DEMO_MISS for r in errors) else ""
        console.print(f"[yellow]{len(errors)} answers failed and are left out of the scores, so versions may be compared on different cases.{hint}[/yellow]")
    unjudged = sum(r["unjudged"] for r in summarize(result))
    if unjudged:
        console.print(f"[yellow]The judge gave no usable score for {unjudged} answer{'' if unjudged == 1 else 's'}, "
                      "left out of the judge and combined averages.[/yellow]")
    jc = result.judge_check or {}
    full = sum(r.cost_usd + r.judge_cost_usd for r in rs) + jc.get("cost_usd", 0)
    spent = sum(r.cost_usd * (not r.cached) + r.judge_cost_usd * (not r.judge_cached) for r in rs) + jc.get("spent_usd", 0)
    mode = "Demo mode: replayed, no API calls" if demo else f"Live: {result.api_calls} API calls, {sum(r.cached for r in rs)} answers from cache"
    console.print(f"{mode}. {result.seconds:.1f}s. Spent ${0 if demo else spent:.4f} this run; "
                  f"a full uncached run costs ${full:.4f}. Saved {path}")


@app.command()
def report(
    task: str = typer.Argument(..., help="Task folder or name, e.g. tasks/ticket_triage"),
    open_: bool = typer.Option(False, "--open", help="Open the report in your browser"),
) -> None:
    """Write a self-contained HTML report for TASK's latest run."""
    from evalh.report import print_summary, write_html

    t = _load(task)
    latest = REPORTS_DIR / f"{t.name}_latest.json"
    if not latest.is_file():
        console.print(f"No run found for {t.name}. Run `evalh run {task}` first.")
        raise typer.Exit(1)
    result = RunResult.load(latest)
    print_summary(result)
    path = write_html(result, REPORTS_DIR)
    console.print(f"Wrote {path}")
    if open_:
        webbrowser.open(path.resolve().as_uri())
