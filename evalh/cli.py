"""Command-line interface: `evalh list | run | report`."""
import typer
from rich.console import Console
from rich.table import Table

from evalh.loader import TaskError, find_tasks, load_task

app = typer.Typer(help="Compare prompt versions on a fixed test set.", no_args_is_help=True)
console = Console()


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
def run(task: str) -> None:
    """Run every prompt version of TASK over its cases."""


@app.command()
def report(task: str) -> None:
    """Write the HTML report for TASK's latest run."""
