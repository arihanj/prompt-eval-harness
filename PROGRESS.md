# Progress

One line per phase. A new Claude Code session reads this first and resumes from the first unfinished phase.
Build spec: `~/Downloads/03-prompt-eval-harness.md`, plus the owner's overrides: no API-key setup or cost reports, no system installs except git/gh, manual steps saved for the end.

| Phase | Status | Date | Notes |
| --- | --- | --- | --- |
| 0. Machine setup | Done | 2026-12-21 | git 2.54, Python 3.14, gh 2.108 installed; gh logged in. Workspace is this folder. |
| 1. Scope and plan | Done | 2026-12-21 | PLAN.md written (Fable). |
| 2. GitHub repo setup | Partial | 2026-12-21 | Private repo with description, topics and 10 phase issues; MIT, .gitignore, gitleaks pre-commit. Secret scanning and push protection wait for the owner. |
| 3. Environment and skeleton | Done | 2026-12-21 | `pip install -e .` and `evalh --help` work. |
| 4. Task format and example data | Done | 2026-12-21 | Loader with clear errors; ticket_triage (30 cases, v1-v3); brand_deal_extraction (21 emails imported from the n8n repo, v1-v2); `evalh list` works. |
| 5. Rule checks | Done | 2026-12-21 | is_json, json_schema, field_equals, contains, not_contains, regex, max_words; validated at load time; 56 tests pass. |
| 6. Runner, cache and cost | Done | 2026-12-21 | 4 concurrent calls, SDK retries 429/5xx with backoff, sha256 cache, demo replay, cost from usage x pricing.yaml. Live run recorded with 0 errors; a replay makes 0 API calls and takes about 3 seconds. |
| 7. AI judge | Done | 2026-12-21 | Sonnet 5.5 judge with structured {score, reason}, blind to version, cached; `--judge-check`; combined score. A failed verdict is left out of the average and reported. Every recorded answer has a score. |
| 8. Report | Done | 2026-12-21 | Rich table with best version in bold; single-file HTML (winner, 3 key numbers, bars, failures by check, click-to-expand grid, cost/latency). `docs/example_report.html` comes from the recorded live run. |
| 9. Tests, CI and findings | Partial | 2026-12-21 | 111 tests, 98% coverage on evalh/; CI runs them on Python 3.11 and 3.14 with no key, including a replay of the whole demo recording. FINDINGS.md waits for the owner. |
| 10. README and publishing | Partial | 2026-12-21 | README has the real results, screenshot and links. Demo GIF, final checks and going public wait for the owner. |

## Waiting on the owner

Do these in order; Claude does everything in between.

1. **Secret scanning** (1 min): repo Settings → Code security → turn on Secret scanning and Push protection. If GitHub does not offer them while the repo is private, do this right after going public.
2. **Demo GIF**: screen-record `evalh run tasks/ticket_triage` then `evalh report tasks/ticket_triage --open` and save it as `docs/demo.gif`. Claude then adds it to the README.
3. **FINDINGS.md**: write 3 to 5 sentences per heading, in your own words, with numbers from `docs/example_report.html`.
4. **Going public**: Claude removes the working notes from this file, runs the final checks (history scan, fresh-clone quick start, CI green) and asks you; only on your yes does the repo go public. Then: social preview image, pin the repo, resume line.
