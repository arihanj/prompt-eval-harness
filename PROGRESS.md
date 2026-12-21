# Progress

One line per phase. A new Claude Code session reads this first and resumes from the first unfinished phase.
Build spec: `~/Downloads/03-prompt-eval-harness.md`, plus the owner's overrides: no API-key setup or cost reports, no system installs except git/gh, manual steps saved for the end.

| Phase | Status | Date | Notes |
| --- | --- | --- | --- |
| 0. Machine setup | Partial | 2026-12-21 | git 2.54, Python 3.14, gh 2.108 installed. gh not logged in (morning step). Workspace is this folder. |
| 1. Scope and plan | Done (awaiting your review) | 2026-12-21 | PLAN.md written (Fable). |
| 2. GitHub repo setup | Partial | 2026-12-21 | Local repo, MIT, .gitignore, gitleaks pre-commit done. GitHub repo, 10 issues, push and secret scanning wait for `gh` login. |
| 3. Environment and skeleton | Done | 2026-12-21 | `pip install -e .` and `evalh --help` work. |
| 4. Task format and example data | Done | 2026-12-21 | Loader with clear errors; ticket_triage (30 cases, v1-v3); brand_deal_extraction (21 emails imported from the n8n repo, v1-v2); `evalh list` works. |
| 5. Rule checks | Done | 2026-12-21 | is_json, json_schema, field_equals, contains, not_contains, regex, max_words; validated at load time; 56 tests pass. |
| 6. Runner, cache and cost | Done (live check waits for your key) | 2026-12-21 | 4 concurrent calls, SDK retries 429/5xx with backoff, sha256 cache, demo replay, cost from usage x pricing.yaml. Cache-hit, demo, retry and cost tests pass with a mocked client. Live run not done: no API key by design. |
| 7. AI judge | Done (live check waits for your key) | 2026-12-21 | Sonnet 5.5 judge with structured {score, reason}, blind to version, cached; `--judge-check`; combined score; invalid-JSON fallback. 84 tests pass. |
| 8. Report | Done (example report waits for a real run) | 2026-12-21 | Rich table with best version in bold; single-file HTML (winner, 3 key numbers, bars, failures-by-check, click-to-expand grid, cost/latency). Layout checked at 1280px on a synthetic preview. `docs/example_report.html` is copied after the first real run. |
| 9. Tests, CI and findings | Partial | 2026-12-21 | 101 tests, 98% coverage on evalh/. GitHub Actions workflow (3.11 and 3.14, demo mode, no key) committed; green check waits for the push. FINDINGS.md headings ready for you to write. |
| 10. README and publishing | Partial | 2026-12-21 | README written (quick start, task format, roadmap); fresh clone with no .env installs and passes the tests; independent review done. Results table, screenshot and going public wait for the morning steps. |

## Waiting on the owner (morning list)

Do these in order; Claude does everything in between.

1. **GitHub login** (2 min): run `gh auth login --web --git-protocol https`, paste the code in the browser, approve. Then Claude creates the private repo `prompt-eval-harness` (description + topics), pushes `main`, opens the 10 phase issues and closes the finished ones, and fills in the `OWNER` placeholders in README.md.
2. **Secret scanning** (1 min): repo Settings → Code security → turn on Secret scanning and Push protection.
3. **Record the demo** (2 min): put your key after `ANTHROPIC_API_KEY=` in `.env` (Claude creates it from `.env.example`; it is git-ignored), then run `python scripts/record_demo.py`. Claude then commits `demo_cache/`, copies `docs/example_report.html` and `docs/ticket_triage_run.json`, takes `docs/report.png`, and writes the README results table from those real numbers.
4. **Demo GIF**: screen-record `evalh run tasks/ticket_triage` then `evalh report tasks/ticket_triage --open` and save it as `docs/demo.gif`.
5. **FINDINGS.md**: write 3 to 5 sentences per heading, in your own words, with numbers from the report.
6. **Going public**: Claude runs the final checks (history scan, fresh-clone quick start, CI green) and asks you; only on your yes does the repo go public. Then: social preview image, pin the repo, resume line.
