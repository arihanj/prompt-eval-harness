"""Command-line interface: `evalh list | run | report`."""
import os
from pathlib import Path

import typer
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

from evalh.loader import TaskError, find_tasks, load_task
from evalh.runner import DEMO_MISS, Caller, RunAborted, run_task

app = typer.Typer(help="Compare prompt versions on a fixed test set.", no_args_is_help=True)
console = Console()
REPORTS_DIR = Path("reports")


def settings() -> tuple[bool, str, str]:
    """(demo mode, subject model, judge model) from the environment and .env."""
    load_dotenv()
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
) -> None:
    """Run every prompt version of TASK over its cases, then score them."""
    from evalh.report import print_summary

    demo, subject_model, judge_model = settings()
    t = _load(task)
    caller = Caller(demo=demo, use_cache=not no_cache)
    try:
        result = run_task(t, caller, subject_model, judge_model if t.config.judge else None,
                          versions=versions.split(",") if versions else None, limit=limit)
    except RunAborted as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(1) from None
    if demo and all(r.error == DEMO_MISS for r in result.results):
        console.print(f"[yellow]Demo mode, but demo_cache/ has no recorded responses for {t.name}.[/yellow] "
                      "Set DEMO_MODE=false and ANTHROPIC_API_KEY in .env for a live run, or record the demo with scripts/record_demo.py.")
        raise typer.Exit(1)
    path = result.save(REPORTS_DIR / f"{t.name}_latest.json")
    print_summary(result)
    cached = sum(r.cached for r in result.results)
    subject_cost = sum(r.cost_usd for r in result.results)
    judge_cost = sum(r.judge_cost_usd for r in result.results)
    mode = "Demo mode (replayed, no API calls)" if demo else f"Live: {result.api_calls} API calls, {cached} answers from cache"
    console.print(f"{mode}. {result.seconds:.1f}s. Cost ${subject_cost + judge_cost:.4f} "
                  f"(model under test ${subject_cost:.4f}, judge ${judge_cost:.4f}). Saved {path}")


@app.command()
def report(task: str) -> None:
    """Write the HTML report for TASK's latest run."""
