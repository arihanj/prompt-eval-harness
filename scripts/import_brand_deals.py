"""Build tasks/brand_deal_extraction/cases.jsonl from the n8n-brand-deal-triage sample data.

Usage: python scripts/import_brand_deals.py <path to n8n-brand-deal-triage>

The emails and the answer key come from that repo. Two fields are mapped to this task's rules
(prompts/v2.md): budget_usd is null unless the email states US dollars, and priority is
derived as high = clean offer >= $5,000, medium = other clean offer, low = red flag or non-deal.
Only is_deal, brand, budget_usd and priority are kept as the answer key.
"""
import json
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "tasks" / "brand_deal_extraction" / "cases.jsonl"


def to_expected(answer: dict) -> dict:
    deal = bool(answer["is_deal"])
    budget = answer["budget_usd"] if deal and answer.get("currency_original") == "USD" else None
    flags = answer.get("red_flags") or []
    if not deal or flags:
        priority = "low"
    else:
        priority = "high" if (budget or 0) >= 5000 else "medium"
    return {
        "is_deal": deal,
        "brand": answer["brand"] if deal else None,
        "budget_usd": budget,
        "priority": priority,
    }  # only the fields the rubric treats as ground truth; the judge checks the rest against the email


def main(src: str) -> None:
    data = Path(src) / "sample_data"
    answers = json.loads((data / "expected.json").read_text(encoding="utf-8"))
    lines = []
    for key, answer in sorted(answers.items()):
        email = (data / "emails" / f"{key}.txt").read_text(encoding="utf-8").strip()
        case = {"id": f"e{key}", "input": email, "expected": to_expected(answer), "tags": [answer["category"]]}
        lines.append(json.dumps(case, ensure_ascii=False))
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {len(lines)} cases to {OUT}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
