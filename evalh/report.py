"""Terminal (rich) and self-contained HTML reports."""
from rich.console import Console
from rich.table import Table

from evalh.runner import RunResult, summarize

console = Console()


def _fmt(value, spec: str, suffix: str = "") -> str:
    return "-" if value is None else f"{value:{spec}}{suffix}"


def best_version(rows: list[dict]) -> str | None:
    scored = [r for r in rows if r["combined"] is not None]
    return max(scored, key=lambda r: r["combined"])["version"] if scored else None


def print_summary(run: RunResult) -> None:
    """One row per version; the best combined score in bold."""
    rows = summarize(run)
    best = best_version(rows)
    table = Table(title=f"{run.task}: {len(run.cases)} cases, model {run.subject_model}")
    for col in ("version", "pass rate", "judge (1-5)", "combined", "avg latency", "tokens", "cost", "errors"):
        table.add_column(col, justify="left" if col == "version" else "right")
    for r in rows:
        table.add_row(
            r["version"], _fmt(r["pass_rate"], ".0%"), _fmt(r["judge"], ".2f"), _fmt(r["combined"], ".3f"),
            _fmt(r["latency_ms"], ",.0f", " ms"), f"{r['tokens']:,}", f"${r['cost_usd']:.4f}", str(r["errors"]),
            style="bold" if r["version"] == best else None,
        )
    console.print(table)
