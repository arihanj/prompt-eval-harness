# prompt-eval-harness

Run several versions of a prompt over a fixed test set, score every answer with rule checks and an LLM judge, and get a report that shows which version wins, where each one fails, and what it costs.

[![tests](https://github.com/arihanj/prompt-eval-harness/actions/workflows/tests.yml/badge.svg)](https://github.com/arihanj/prompt-eval-harness/actions/workflows/tests.yml)

![HTML report for the ticket_triage task: v3 wins, with key numbers, a score bar per version and a table of failed checks](docs/report.png)

## Why evals matter

Changing a prompt by trying two or three inputs and going with a feeling misses regressions: the edit that fixes one case often breaks another. A fixed test set with repeatable scoring turns "v3 feels better" into "v3 passes more of the 30 cases than v1, here is what it costs, and here are the cases it still gets wrong". This tool makes that comparison one command, with the cost and latency of each version next to its quality.

## How it works

```
task folder (prompts v1..v3 + test cases + rubric)
      │
      ▼
runner: every version × every case ──► Claude Haiku 5.5 answers (cached on disk)
      │
      ├─► rule checks: valid JSON? right category? under 50 words?
      └─► judge: Claude Sonnet 5.5 scores 1–5 against the rubric, with a short reason
      │
      ▼
report: terminal table + single-file HTML (scores, failures, cost, latency per version)
```

- **Combined score** per answer = rule score × (1 − judge weight) + (judge score ÷ 5) × judge weight. The rule score is the share of checks passed; the weight is set per task. If the judge fails on an answer, that answer is left out of the average and the report says so.
- **Judge bias controls:** the judge never sees which version wrote the answer, scores one answer at a time, and returns structured JSON with its reason before its score, so the score is written with the reason already on the page. `--judge-check` re-judges 10 random answers and reports how often the score changes.
- **Repeatable and cheap:** every response is cached in `.cache/` under `sha256(model + filled-in prompt + call settings)`, so a re-run makes zero API calls and changing one prompt only re-runs that prompt. Both models reject `temperature`, so the cache is what makes reports reproducible.
- **Demo mode** (`DEMO_MODE=true`, the default) replays responses recorded from a real run in `demo_cache/`, so the quick start needs no API key and costs nothing.

## Quick start (no API key needed)

```bash
git clone https://github.com/arihanj/prompt-eval-harness && cd prompt-eval-harness
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e .
evalh run tasks/ticket_triage
evalh report tasks/ticket_triage --open
```

`evalh list` shows the available tasks. To run the tests (no key needed): `pip install -e ".[dev]"`, then `pytest`. To run live, copy `.env.example` to `.env`, put your key after `ANTHROPIC_API_KEY=` and set `DEMO_MODE=false`. Options: `--versions v1,v3`, `--limit 5`, `--no-cache`, `--judge-check`. Each live run prints what it spent, from `response.usage` × [`pricing.yaml`](evalh/pricing.yaml).

## Example tasks

| Task | Cases | Versions | What it tests |
| --- | --- | --- | --- |
| `ticket_triage` | 30 fictional support tickets for "Kettlebird", a made-up smart-kitchen brand | v1 (vague), v2 (JSON format), v3 (format + definitions + 2 examples + edge-case rules) | Category (6), urgency (3) and a summary as JSON. Tricky cases: angry but low urgency, polite but urgent, two issues in one ticket, account takeover, a prompt injection. |
| `brand_deal_extraction` | 21 fictional brand emails, reused from my n8n brand-deal triage project (`scripts/import_brand_deals.py`) | v1 (vague), v2 (schema + rules) | Deal terms as JSON; scams, non-deals and an injection attempt. |

## Results

Recorded live on 2026-12-21 with Claude Haiku 5.5 answering and Claude Sonnet 5.5 judging. `evalh run <task>` replays the same numbers without a key.

| Task | Version | Passes every check | Judge (1-5) | Combined score | Avg latency | Cost of answers |
| --- | --- | --- | --- | --- | --- | --- |
| `ticket_triage` | v1 | 0 of 30 | 2.17 | 0.173 | 2,171 ms | $0.0042 |
| `ticket_triage` | v2 | 20 of 30 | 4.33 | 0.907 | 1,402 ms | $0.0017 |
| `ticket_triage` | **v3** | **27 of 30** | **4.80** | **0.972** | **989 ms** | **$0.0048** |
| `brand_deal_extraction` | v1 | 0 of 21 | 1.00 | 0.100 | 2,302 ms | $0.0048 |
| `brand_deal_extraction` | **v2** | **18 of 21** | **4.67** | **0.955** | **847 ms** | **$0.0038** |

- **v1 is a low bar.** Its prompt never asks for JSON, so all its answers fail every check and the judge marks them down for the same reason. 13 of its 30 ticket answers and 19 of its 21 brand-deal answers also hit the token limit and were cut off. The fairer comparison on tickets is v2 against v3.
- **What v3 fixed:** all 10 of v2's failed tickets had the wrong urgency. v3 fixed 7 of them and broke none that v2 passed. The 3 left are also urgency mistakes.
- **Why v3 does better:** it is told the urgency definitions the test set is marked against, plus rules and examples; v2 is not. So this shows the value of writing your definitions into the prompt, not how v3 would do on tickets unlike these.
- **Speed:** v2 and v3 are about equally fast. Six slow calls raise v2's average; the medians are 914 ms for v2 and 981 ms for v3.
- **Cost:** the table covers the answers only. Judging costs far more: about $0.39 against $0.01 for the ticket task.
- **The judge:** it writes its reason before its score. In an earlier recording the score came first, and in 4 of the 60 v2 and v3 ticket verdicts it gave a 4 while its own reason argued for a 5. I put the reason first and told the judge the score must match it, and now 0 of 60 do. It also became more lenient: it gives those tickets a 5 exactly when every rule check passes. Re-judging 10 random answers per task (`--judge-check`) changed 1 of 10 ticket scores, by 1 point, and 0 of 10 brand-deal scores.
- **Small sample:** 30 and 21 cases, one answer per case. Treat small gaps between versions with care.

Full report for the ticket task: [docs/example_report.html](docs/example_report.html) (download it and open it in a browser).

What the numbers mean, where each version went wrong and what the limits are: [FINDINGS.md](FINDINGS.md). Raw results: [docs/runs/](docs/runs/).

## Write your own task

```
tasks/my_task/
  task.yaml        # settings, checks, judge rubric
  prompts/v1.md    # one file per version; {{input_field}} marks where the case input goes
  prompts/v2.md
  cases.jsonl      # one case per line
```

```yaml
# task.yaml
name: my_task
description: One line about the task.
input_field: ticket            # prompts contain {{ticket}}
max_tokens: 300
checks:
  - type: is_json
  - type: json_schema
    schema: {type: object, required: [label]}
  - type: field_equals
    field: label
    expected: label            # compare with the case's expected.label (or `value: x` for a literal)
  - type: max_words
    field: summary
    limit: 50
judge:
  weight: 0.4                  # 0 = rules only (no judge calls), 1 = judge only
  rubric: |
    5 - label correct and summary accurate ...
    1 - ...
```

```json
{"id": "t01", "input": "My card was charged twice today.", "expected": {"label": "billing"}, "tags": ["polite_but_urgent"]}
```

| Check | Parameters | Passes when |
| --- | --- | --- |
| `is_json` | | the output parses as JSON (one surrounding code fence is allowed) |
| `json_schema` | `schema` | the JSON matches the schema (type, enum, required, properties, items, additionalProperties) |
| `field_equals` | `field`, `expected` or `value`, `ignore_case` | the field equals the case's expected value or the literal |
| `contains` / `not_contains` | `text`, `field`, `ignore_case` | the text (or field) does / does not contain `text` |
| `regex` | `pattern`, `field` | the text (or field) matches the pattern |
| `max_words` | `limit`, `field` | the text (or field) has at most `limit` words |

`evalh list` validates every task and prints a clear error for a bad file, a missing placeholder or an unknown check.

## Tech stack

Python 3.11+, the Anthropic Python SDK (Claude Haiku 5.5 under test, Claude Sonnet 5.5 as judge, both set in `.env`), Typer, Rich, Pydantic, Jinja2, pytest. CI runs the tests on every push with no API key.

## What I would build next

- **Pairwise comparisons:** show the judge two versions' answers side by side (in both orders) to catch differences a 1–5 scale flattens.
- **A CI gate:** fail a pull request when a prompt change lowers the combined score on the test set.
- **More providers:** run the same task against other model APIs to compare quality per dollar.

## License

MIT
