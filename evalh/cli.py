"""Command-line interface: `evalh list | run | report`."""
import typer

app = typer.Typer(help="Compare prompt versions on a fixed test set.", no_args_is_help=True)


@app.command("list")
def list_tasks() -> None:
    """List tasks with their prompt versions and case counts."""


@app.command()
def run(task: str) -> None:
    """Run every prompt version of TASK over its cases."""


@app.command()
def report(task: str) -> None:
    """Write the HTML report for TASK's latest run."""
