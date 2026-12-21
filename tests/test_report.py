from evalh.checks import NOT_JSON, CheckResult
from evalh.report import best_version, count_failures, print_summary, render_html, write_html
from evalh.runner import DEMO_MISS, CaseResult, RunResult, summarize

OK = [CheckResult("is_json", True, "valid JSON")]
BAD = [CheckResult("is_json", False, "not valid JSON (Expecting value)")]


def make_run() -> RunResult:
    results = [
        CaseResult("v1", "c1", "<script>alert(1)</script>", None, BAD, 0.0, 2, "Not JSON.", 0.16, 100, 20, 400, 0.00002, 0.001),
        CaseResult("v1", "c2", "", "APIError: boom", [], None),
        CaseResult("v2", "c1", '{"a": 1}', None, OK, 1.0, 5, "Correct and complete.", 1.0, 120, 30, 600, 0.00003, 0.001),
        CaseResult("v2", "c2", '{"a": 2}', None, OK, 1.0, 4, "Summary misses a detail.", 0.92, 120, 30, 800, 0.00003, 0.001),
    ]
    cases = [{"id": "c1", "input": "first <b>input</b>", "expected": {}, "tags": ["tricky"]},
             {"id": "c2", "input": "second input", "expected": {}, "tags": []}]
    return RunResult(task="demo", description="A demo task.", subject_model="claude-haiku-5-5", judge_model="claude-sonnet-5-5",
                     demo=False, versions=["v1", "v2"], cases=cases, results=results,
                     judge_check={"sampled": 2, "compared": 2, "changed": 1, "max_change": 1, "rows": []})


def test_summary_rows_and_winner():
    rows = {r["version"]: r for r in summarize(make_run())}
    assert rows["v1"]["errors"] == 1 and rows["v1"]["pass_rate"] == 0 and rows["v1"]["combined"] == 0.16
    assert rows["v2"]["judge"] == 4.5 and rows["v2"]["latency_ms"] == 700 and rows["v2"]["tokens"] == 300
    assert best_version(list(rows.values())) == "v2"
    assert best_version([{"version": "v1", "combined": None}]) is None


def test_html_report():
    html = render_html(make_run())
    assert "<b>v2</b> wins with a combined score of <b>0.96</b>, up from 0.16 for v1." in html
    assert "<script>alert(1)</script>" not in html and "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "first &lt;b&gt;input&lt;/b&gt;" in html
    assert '<td class="num fail">1 / 1</td>' in html  # v1 failed is_json on its one answered case
    assert "APIError: boom" in html and ">error<" in html
    assert "4/5. Summary misses a detail." in html
    assert "changed the score on 1 (largest change 1 point)" in html
    assert "http://" not in html and "https://" not in html  # self-contained: no CDN or external assets


def test_write_html_and_terminal_summary(tmp_path, capsys):
    path = write_html(make_run(), tmp_path / "reports")
    assert path.name.startswith("demo_") and path.suffix == ".html" and path.read_text(encoding="utf-8").startswith("<!DOCTYPE html>")
    print_summary(make_run())
    out = capsys.readouterr().out
    assert "v2" in out and "0.960" in out and "700 ms" in out


def test_invalid_json_is_counted_once_in_the_failure_table():
    def result(version, case_id, category, json_ok=True):
        blocked = CheckResult("field_equals:category", False, NOT_JSON)
        checks = [CheckResult("is_json", json_ok, "x"), CheckResult("field_equals:category", category, "x") if json_ok else blocked]
        return CaseResult(version, case_id, "x", None, checks, 0.0)

    results = [
        result("v1", "c1", False, json_ok=False), result("v1", "c2", False, json_ok=False), result("v1", "c3", False),
        result("v2", "c1", False, json_ok=False), result("v2", "c2", False, json_ok=False), result("v2", "c3", False, json_ok=False),
    ]
    # [failed, answers the check could read]
    assert count_failures(results, ["v1", "v2"]) == {
        "is_json": {"v1": [2, 3], "v2": [3, 3]},
        "field_equals:category": {"v1": [1, 1], "v2": [0, 0]},
    }


def test_invalid_json_gets_its_own_row_when_the_task_has_no_is_json_check():
    checks = [CheckResult("field_equals:a", False, NOT_JSON), CheckResult("max_words:b", False, NOT_JSON)]
    results = [CaseResult("v1", "c1", "prose", None, checks, 0.0),
               CaseResult("v1", "c2", "{}", None, [CheckResult("field_equals:a", True, "x"), CheckResult("max_words:b", True, "x")], 1.0)]
    assert count_failures(results, ["v1"]) == {
        "is_json": {"v1": [1, 2]}, "field_equals:a": {"v1": [0, 1]}, "max_words:b": {"v1": [0, 1]}}


def test_html_shows_a_failed_judge_as_unscored():
    run = make_run()
    run.results[3].judge_score, run.results[3].judge_reason, run.results[3].combined = None, "judge error: boom", None
    html = render_html(run)
    assert "The judge gave no usable score for 1 answer" in html
    assert ">no score<" in html and "judge error: boom" in html and "0/5" not in html and "-/5" not in html
    assert "The judge gave no usable score" not in render_html(make_run())


def test_two_checks_with_one_name_count_each_answer_once():
    def result(case_id, *passed):
        return CaseResult("v1", case_id, "x", None, [CheckResult("contains", p, "x") for p in passed], 0.0)

    assert count_failures([result("c1", False, False), result("c2", True, True)], ["v1"]) == {"contains": {"v1": [1, 2]}}


def test_every_judge_call_failing_is_announced(capsys):
    run = make_run()
    for r in run.results:
        r.judge_score, r.judge_reason, r.combined = None, f"judge error: {DEMO_MISS}", None
    html = render_html(run)
    assert "The judge gave no usable score for 3 answers" in html and "1 answers errored" in html and "wins with" not in html
    print_summary(run)  # also what `evalh report` prints
    out = " ".join(capsys.readouterr().out.split())
    assert "no usable score for 3 answers" in out and "re-record with scripts/record_demo.py" in out
