# Progress

How the build went, one line per phase.

| Phase | Status | Date | Notes |
| --- | --- | --- | --- |
| 0. Machine setup | Done | 2026-12-21 | git, GitHub CLI, Python 3.14. |
| 1. Scope and plan | Done | 2026-12-21 | [PLAN.md](PLAN.md). |
| 2. GitHub repo setup | Done | 2026-12-21 | MIT license, topics, one issue per phase, gitleaks as a pre-commit hook, `.env` git-ignored from the first commit. |
| 3. Environment and skeleton | Done | 2026-12-21 | `pip install -e .` and `evalh --help` work. |
| 4. Task format and example data | Done | 2026-12-21 | Loader with clear errors; ticket_triage (30 cases, v1 to v3); brand_deal_extraction (21 emails, v1 and v2); `evalh list`. |
| 5. Rule checks | Done | 2026-12-21 | is_json, json_schema, field_equals, contains, not_contains, regex, max_words; validated at load time. |
| 6. Runner, cache and cost | Done | 2026-12-21 | 4 concurrent calls, retries with backoff on 429/5xx, sha256 cache, demo replay, cost from usage x pricing.yaml. |
| 7. AI judge | Done | 2026-12-21 | Sonnet 5.5, blind to the prompt version, reason before score, `--judge-check`. A failed verdict is left out of the average and reported. |
| 8. Report | Done | 2026-12-21 | Terminal table and a single-file HTML report. [Example](docs/example_report.html) from the recorded live run. |
| 9. Tests, CI and findings | Done | 2026-12-21 | 112 tests; CI on Python 3.11 and 3.14 with no API key, including a replay of the whole recording. [FINDINGS.md](FINDINGS.md). |
| 10. README and publishing | Done | 2026-12-21 | README with real results, quick start checked from a fresh clone, history scanned for secrets. A demo clip is still to be added. |
