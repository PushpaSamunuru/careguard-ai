"""Evaluate locally authored synthetic cases; never use real patient data."""
import argparse
import json
from pathlib import Path

from careguard.core import verify

ROOT = Path(__file__).parent


def evaluate(path: Path) -> bool:
    cases = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not cases:
        raise ValueError(f"No cases in {path}")
    correct = true_pos = false_pos = false_neg = passed = 0
    for case in cases:
        result = verify(case["transcript"], case["summary"])
        predicted = result["review_required"]
        expected = case["expected_review"]
        correct += result["transcript_category"] == case["true_category"]
        true_pos += predicted and expected
        false_pos += predicted and not expected
        false_neg += not predicted and expected
        checks = [
            predicted == expected,
            result["transcript_category"] == case["true_category"],
        ]
        for key, expected_value in case.get("expected_fields", {}).items():
            checks.append(result[key] == expected_value)
        passed += all(checks)
        print(case["id"], result["transcript_category"], result["reason"], "PASS" if all(checks) else "FAIL")
    print(f"\nDataset: {path.name}")
    print(f"Case checks: {passed}/{len(cases)}")
    print(f"Category accuracy: {correct}/{len(cases)} = {correct/len(cases):.1%}")
    print(f"Review precision: {true_pos}/{true_pos + false_pos} = {true_pos/(true_pos+false_pos):.1%}" if true_pos+false_pos else "Review precision: undefined")
    print(f"Review recall: {true_pos}/{true_pos + false_neg} = {true_pos/(true_pos+false_neg):.1%}" if true_pos+false_neg else "Review recall: undefined")
    print("Note: hand-crafted synthetic regression cases, not independent validation.")
    return passed == len(cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/cases.jsonl")
    args = parser.parse_args()
    raise SystemExit(0 if evaluate(args.dataset) else 1)
