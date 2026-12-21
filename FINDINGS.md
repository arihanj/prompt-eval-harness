# Findings

I compared three prompts for sorting support tickets (30 cases) and two for pulling terms out of brand-deal emails (21 cases). Claude Haiku 5.5 answered, Claude Sonnet 5.5 judged, and I recorded everything on 2026-12-21. The numbers below come from the saved runs in [docs/runs/](docs/runs/), and the ticket run is easiest to read in [docs/example_report.html](docs/example_report.html).

## What changed between prompt versions

**v1 to v2: asking for JSON.** v1 asks what kind of issue a ticket is and how urgent it is, and nothing else. All 30 answers came back as prose, so none passed the checks and the combined score was 0.173. v2 asks for a JSON object and lists the allowed values. Every answer was then valid JSON with the right category, 20 of 30 tickets passed every check, and the combined score rose to 0.907. Most of that jump is about format. It does not show that v1's reading of the tickets was wrong.

**v2 to v3: saying what the words mean.** All 10 tickets that v2 failed had the wrong urgency and nothing else wrong. v2 lists low, medium and high but never defines them. v3 defines each level and adds rules for hard cases and two worked examples. It fixed 7 of the 10, broke none that v2 had passed, and scored 0.972 with 27 of 30 passing. The definitions, rules and examples went in together, so I cannot say which of them did the work.

**What v3 still gets wrong** is urgency on three tickets:

- t14: a politely worded report of a completely dead oven. It said medium, the answer is high.
- t16: a charge after the customer had cancelled. It said medium, the answer is high.
- t24: a question about replacing an expired card, 10 days before the subscription lapses. It said medium, the answer is low.

**Brand deals** followed the same pattern. v1 scored 0.100 with 0 of 21 passing. v2, with a schema and rules, scored 0.955 with 18 of 21 passing. Two of its three misses were the wrong priority (e03 and e10). In the third, e08, it took the $500 price per video as the budget instead of the $1,500 total.

## Making the judge give its reason before its score

In the first recording the judge wrote its score, then its reason. In 4 of the 60 verdicts on v2 and v3 tickets it gave a 4 and then argued for full marks (v2 t11 and t21, v3 t08 and t17). One of those reasons ends by saying the answer "warrants a 5".

I swapped the order so the reason comes first, added a line telling the judge that the score must match its reason, and re-recorded only the judge. The model's answers stayed the same. To count contradictions without grading my own change, I had three separate AI reviewers read all 264 old and new verdicts, shuffled and unlabelled. All three marked the same four v2 and v3 verdicts, all from the old judge. One reviewer also marked a fifth, the old judge's verdict on v1 t27. They listed a few more as borderline, nearly all on v1's prose answers and from both judges.

| Tickets, v2 and v3 | Score first | Reason first |
| --- | --- | --- |
| Verdicts that contradict their own reason | 4 of 60 | 0 of 60 |
| Verdicts scored 4 | 12 | 0 |
| v2 combined score | 0.891 | 0.907 |
| v3 combined score | 0.956 | 0.972 |
| Gap between v3 and v2 | 0.065 | 0.065 |

The contradictions went away and the ranking did not move. But the judge also became more lenient. All twelve 4s turned into 5s, and only four of them were contradictions. In the other eight the old judge had named a small flaw, usually a summary that inferred slightly more than the ticket said. In five of those eight the new judge mentions the same thing and calls it acceptable.

So I can say the judge is now consistent with itself on these tickets. I cannot say it is more accurate. It now gives them a 5 exactly when every rule check passes and a 3 when one fails, so there it tells me nothing the rule checks don't.

## Cost and speed

- v3's answers cost $0.0048 for 30 tickets and v2's cost $0.0017, because v3's prompt is much longer (36,291 input tokens over the 30 tickets against 5,121).
- Judging is where the money goes: $0.387 for the ticket run, against $0.011 for all 90 answers. The optional judge check adds $0.042.
- v2 and v3 are about equally fast. v2's average latency is higher (1,402 ms against 989 ms), but six slow calls cause that. The medians are 914 ms and 981 ms.

## Known limits

- **v1 is not a fair opponent.** It never asks for JSON, so it fails every check by design. 13 of its 30 ticket answers and 19 of its 21 brand-deal answers were also cut off at the token limit. The comparison that means something is v2 against v3.
- **v3 has seen the marking rules.** Its category and urgency definitions are nearly the same as the ones the judge marks against, its rules for hard cases cover the same kinds of tickets as the test set, and I have no held-out tickets. The brand-deal v2 prompt also repeats the rules it is marked on. The result shows that spelling out the task in the prompt helps, not how v3 would do on tickets unlike these.
- **The sample is small.** Each prompt answered each case once. A gap of a few tickets could look different on another run.
- **The judge is less steady on messy answers.** Re-judging 10 random answers per task changed 1 of 10 ticket scores, by 1 point, and 0 of 10 brand-deal scores. But 15 of the 30 scores for v1's prose answers changed between the two recordings, and I cannot separate the new order from ordinary variation there.
- **The cost target is only met for one task.** I aimed for a full live run under $0.40. The ticket task alone costs $0.397, or $0.439 with the optional `--judge-check`. Both tasks together cost $0.63, or $0.72 with it. These are token counts multiplied by list prices, not a bill.
- **The data is invented.** Every ticket and email is fictional.
