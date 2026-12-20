"""Terminal (rich) and self-contained HTML reports."""
import time
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from rich.console import Console
from rich.table import Table

from evalh.runner import CaseResult, RunResult, summarize

console = Console()
TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"), autoescape=select_autoescape(["html", "j2"]))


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


def _cell(r: CaseResult | None) -> dict:
    if r is None or r.error:
        return {"cls": "grey", "label": "error", "error": r.error if r else "not run"}
    score = r.combined or 0
    return {
        "cls": "green" if score >= 0.8 else "amber" if score >= 0.5 else "red",
        "label": f"{score:.2f}",
        "output": r.output,
        "failed": [f"{c.name}: {c.reason}" for c in r.checks if not c.passed],
        "judge": None if r.judge_reason is None else f"{r.judge_score or '-'}/5. {r.judge_reason}",
        "error": None,
    }


def render_html(run: RunResult) -> str:
    rows = summarize(run)
    by_version = {r["version"]: r for r in rows}
    best = by_version.get(best_version(rows))
    cells = {(r.version, r.case_id): r for r in run.results}
    answered = {v: sum(1 for r in run.results if r.version == v and not r.error) for v in run.versions}
    failures: dict[str, dict[str, int]] = {}
    for r in run.results:
        for c in r.checks:
            failures.setdefault(c.name, dict.fromkeys(run.versions, 0))[r.version] += not c.passed
    return TEMPLATES.get_template("report.html.j2").render(
        run=run,
        rows=rows,
        best=best,
        first=by_version.get(run.versions[0]),
        failures=failures,
        answered=answered,
        grid=[{"case": c, "cells": [_cell(cells.get((v, c["id"]))) for v in run.versions]} for c in run.cases],
        judge_cost=sum(r.judge_cost_usd for r in run.results) + (run.judge_check or {}).get("cost_usd", 0),
        total_errors=sum(1 for r in run.results if r.error),
        pct=lambda x: "-" if x is None else f"{x:.0%}",
        ms=lambda x: "-" if x is None else f"{x:,.0f} ms",
    )


def write_html(run: RunResult, folder: Path = Path("reports")) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{run.task}_{time.strftime('%Y%m%d_%H%M%S')}.html"
    path.write_text(render_html(run), encoding="utf-8")
    return path
