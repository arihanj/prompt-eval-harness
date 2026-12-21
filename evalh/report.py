"""Terminal (rich) and self-contained HTML reports."""
import time
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from rich.console import Console
from rich.table import Table

from evalh.checks import NOT_JSON
from evalh.runner import DEMO_MISS, CaseResult, RunResult, summarize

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
    unjudged = sum(r["unjudged"] for r in rows)
    if unjudged:
        hint = " Some verdicts are not in demo_cache/: re-record with scripts/record_demo.py." if any(DEMO_MISS in (r.judge_reason or "") for r in run.results) else ""
        console.print(f"[yellow]The judge gave no usable score for {unjudged} answer{'' if unjudged == 1 else 's'}, "
                      f"left out of the judge and combined averages.{hint}[/yellow]")


def _cell(r: CaseResult | None) -> dict:
    if r is None or r.error:
        return {"cls": "grey", "label": "error", "error": r.error if r else "not run"}
    score = r.combined
    return {
        "cls": "grey" if score is None else "green" if score >= 0.8 else "amber" if score >= 0.5 else "red",
        "label": "no score" if score is None else f"{score:.2f}",
        "output": r.output,
        "failed": [f"{c.name}: {c.reason}" for c in r.checks if not c.passed],
        "judge": r.judge_reason if r.judge_score is None else f"{r.judge_score}/5. {r.judge_reason}",
        "error": None,
    }


def count_failures(results: list[CaseResult], versions: list[str]) -> dict[str, dict[str, list[int]]]:
    """{check: {version: [failed, answers checked]}}.

    Invalid JSON is one mistake, so it counts once, under is_json, and not again for every check that needed JSON.
    """
    table: dict[str, dict[str, list[int]]] = {}
    every_check = [c for r in results for c in r.checks]
    add_json_row = any(c.reason == NOT_JSON for c in every_check) and not any(c.name == "is_json" for c in every_check)

    def count(name: str, version: str, failed: bool, checked: bool = True) -> None:
        cell = table.setdefault(name, {v: [0, 0] for v in versions})[version]
        cell[0] += failed
        cell[1] += checked

    for r in results:
        if add_json_row and r.checks:
            count("is_json", r.version, any(c.reason == NOT_JSON for c in r.checks))
        for name in dict.fromkeys(c.name for c in r.checks):  # two checks can share a name; count the answer once
            read = [c for c in r.checks if c.name == name and c.reason != NOT_JSON]
            count(name, r.version, any(not c.passed for c in read), bool(read))
    return table


def render_html(run: RunResult) -> str:
    rows = summarize(run)
    by_version = {r["version"]: r for r in rows}
    best = by_version.get(best_version(rows))
    cells = {(r.version, r.case_id): r for r in run.results}
    return TEMPLATES.get_template("report.html.j2").render(
        run=run,
        rows=rows,
        best=best,
        first=by_version.get(run.versions[0]),
        failures=count_failures(run.results, run.versions),
        grid=[{"case": c, "cells": [_cell(cells.get((v, c["id"]))) for v in run.versions]} for c in run.cases],
        judge_cost=sum(r.judge_cost_usd for r in run.results) + (run.judge_check or {}).get("cost_usd", 0),
        total_errors=sum(1 for r in run.results if r.error),
        unjudged=sum(r["unjudged"] for r in rows),
        pct=lambda x: "-" if x is None else f"{x:.0%}",
        ms=lambda x: "-" if x is None else f"{x:,.0f} ms",
    )


def write_html(run: RunResult, folder: Path = Path("reports")) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{run.task}_{time.strftime('%Y%m%d_%H%M%S')}.html"
    path.write_text(render_html(run), encoding="utf-8")
    return path
