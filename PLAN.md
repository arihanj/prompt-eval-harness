# prompt-eval-harness: plan

Command: `evalh`

## Problem

"Is prompt v3 actually better than v1, on which cases, and at what cost?"

Most prompt changes are judged by trying two or three inputs and going with a feeling. That misses regressions: a change that fixes one case often breaks another. This tool answers the question with a fixed test set, repeatable scoring and a report.

## User

Anyone shipping an LLM feature who edits prompts and needs evidence before merging the change.

## How it works

1. A **task** is a folder: `task.yaml` (checks, judge rubric), `prompts/v1.md, v2.md, ...` and a set of test cases, each with an input and the expected answer.
2. The **runner** fills each prompt version with each case input and calls the model under test (`SUBJECT_MODEL`, default `claude-haiku-5-5`).
3. **Rule checks** score each answer mechanically: valid JSON, matches the schema, fields equal the expected values, word limits.
4. An **AI judge** (`JUDGE_MODEL`, default `claude-sonnet-5-5`) scores each answer 1 to 5 against the task rubric, with a short reason.
5. Scores combine: `rule_score * (1 - judge_weight) + (judge_score / 5) * judge_weight`, where `rule_score` is the share of checks passed.
6. The **report** (terminal and HTML) ranks the versions and shows per-case failures, cost and latency.

Every response is cached on disk in `.cache/`, keyed by `sha256(model + filled-in prompt + call settings)`. `DEMO_MODE=true` (the default) replays saved responses from `demo_cache/`, so the tool runs with no API key.

## Phases

Live status: [PROGRESS.md](PROGRESS.md).

- [x] 0. Machine setup
- [x] 1. Scope and plan
- [x] 2. GitHub repo setup
- [x] 3. Environment and skeleton
- [x] 4. Task format and example data
- [x] 5. Rule checks
- [x] 6. Runner, cache and cost
- [x] 7. AI judge
- [x] 8. Report
- [x] 9. Tests, CI and findings
- [x] 10. README and publishing

## Success criteria

- Both example tasks (`ticket_triage`, `brand_deal_extraction`) run end to end.
- The report ranks the prompt versions and shows where each one fails.
- A cached re-run makes zero API calls and finishes in under 5 seconds.
- A full live run costs under $0.40. (Result: met for `ticket_triage` on its own without `--judge-check`, not for both tasks together. See [FINDINGS.md](FINDINGS.md).)

## Decisions

| Decision | Why |
|---|---|
| Models are env settings (`SUBJECT_MODEL`, `JUDGE_MODEL`) | Swapping a model is a config change, not a code change. |
| No sampling parameters | Both models reject `temperature` and `top_p` with a 400. Repeatability comes from the on-disk cache instead, and `--judge-check` re-judges 10 random cases and reports how often the score changes. |
| The judge is blind to the prompt version | It cannot favour the version it expects to win. |
| The judge scores one output at a time | No position or contrast effects from side-by-side comparison; each score is cacheable on its own. |
| The judge returns structured JSON (`reason`, then `score` 1 to 5) | No parsing of free text, and the reason goes straight into the report. The reason comes first so the score follows from it. |
| Rule checks and the judge are combined, not either alone | Rules are exact but shallow; the judge sees quality but can drift. The weight is set per task. |

## Out of scope

- Web UI
- Fine-tuning
- Providers other than Anthropic

## Risks

| Risk | Mitigation |
|---|---|
| Judge bias (lenient, or swayed by length and style) | Blind to version, one output at a time, explicit 1-to-5 rubric per task, exact-match rule checks carry at least half the score, `--judge-check` measures score stability. |
| Flaky outputs (the same prompt can answer differently, with no temperature control) | Responses are cached, so a report is reproducible. Scores are compared across the whole test set, not single cases. A fresh run without the cache shows the real variance. |
| Cost | Cheap model under test, short `max_tokens`, cache means each call is paid for once, demo mode costs nothing, per-run cost shown in the report. |
| Test-set leakage into prompt examples | Worked examples in prompts use scenarios written separately from the test cases; a test checks that the opening of each case input does not appear in any prompt. |
