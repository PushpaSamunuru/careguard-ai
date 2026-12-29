"""Evaluate the frozen synthetic benchmark through the running batch API.

No inference mocks are used by this command. It fails closed on incomplete
responses or unexpected rule drift, and compares hybrid metrics to explicit
engineering floors. These gates are not clinical safety criteria.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import Request, urlopen

from evaluate_challenge import load_cases
from evaluate_semantic import metrics

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "data/challenge_pairs.tsv"
BASELINE = ROOT / "reports/challenge_metrics.json"
PREDICTIONS = ROOT / "reports/challenge_predictions.jsonl"
FLOORS = {"accuracy": .78, "precision": .70, "recall": .90, "f1": .80}
BATCH_SIZE = 10


def frozen_cases():
    digest = hashlib.sha256(DATASET.read_bytes()).hexdigest()
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    cases = load_cases(DATASET)
    rows = [json.loads(line) for line in PREDICTIONS.read_text(encoding="utf-8").splitlines()]
    if (digest != baseline["dataset_sha256"] or len(cases) != 240 or len(rows) != 240
            or any(case["id"] != row["id"] or case["expected_review"] != row["expected_review"]
                   for case, row in zip(cases, rows))):
        raise ValueError("Frozen dataset or baseline alignment changed")
    if any(type(row[key]) is not bool for row in rows for key in ("rules_review", "hybrid_review")):
        raise ValueError("Invalid frozen prediction")
    return digest, cases, rows


def request_batch(base, mode, cases):
    payload = {"mode": mode, "items": [
        {"transcript": case["transcript"], "summary": case["summary"]} for case in cases
    ]}
    request = Request(base.rstrip("/") + "/verify/batch", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urlopen(request, timeout=120) as response:
        return json.load(response)


def validate_batch(response, mode, count):
    if not isinstance(response, dict) or response.get("mode") != mode or response.get("total") != count:
        raise ValueError("Unexpected batch metadata")
    entries = response.get("results")
    if not isinstance(entries, list) or len(entries) != count:
        raise ValueError("Incomplete batch results")
    flags = []
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or type(entry.get("index")) is not int or entry["index"] != i:
            raise ValueError("Invalid result ordering")
        result = entry.get("result")
        if not isinstance(result, dict) or type(result.get("review_required")) is not bool:
            raise ValueError("Invalid review decision")
        if mode == "hybrid":
            semantic = result.get("semantic")
            if not isinstance(semantic, dict) or semantic.get("status") != "completed":
                raise ValueError("Hybrid inference incomplete")
        flags.append(result["review_required"])
    if (response.get("review_required") != sum(flags)
            or response.get("not_flagged") != count - sum(flags)
            or response.get("semantic_incomplete") != 0):
        raise ValueError("Batch aggregate does not match individual results")
    return flags


def assess(mode, cases, baseline, flags):
    if mode not in ("rules", "hybrid") or len(cases) != len(baseline) or len(flags) != len(cases) or not cases:
        raise ValueError("Incomplete evaluation")
    if any(type(flag) is not bool for flag in flags):
        raise ValueError("Invalid review decision")
    report = metrics([(flag, case["expected_review"]) for case, flag in zip(cases, flags)])
    changed = [case["id"] for case, row, flag in zip(cases, baseline, flags)
               if flag != row[mode + "_review"]]
    lost_rules = [case["id"] for case, row, flag in zip(cases, baseline, flags)
                  if row["rules_review"] and not flag]
    reasons = []
    if mode == "rules" and changed:
        reasons.append("frozen_rule_decisions_changed")
    if mode == "hybrid":
        if lost_rules:
            reasons.append("lost_frozen_rule_flags")
        for name, minimum in FLOORS.items():
            if report[name] is None or report[name] < minimum:
                reasons.append(name + "_below_floor")
    return {
        "mode": mode, "cases": len(cases), "metrics": report,
        "case_ids_changed_from_baseline": changed, "lost_frozen_rule_flag_ids": lost_rules,
        "hybrid_metric_floors": FLOORS if mode == "hybrid" else None,
        "passed": not reasons, "failures": reasons,
        "limitation": "Developer-authored synthetic regression gate, not independent or clinical validation.",
    }


def run(base, mode):
    digest, cases, baseline = frozen_cases()
    flags = []
    for start in range(0, len(cases), BATCH_SIZE):
        items = cases[start:start + BATCH_SIZE]
        flags.extend(validate_batch(request_batch(base, mode, items), mode, len(items)))
        print(f"Evaluated {len(flags)}/{len(cases)} {mode} cases", flush=True)
    report = assess(mode, cases, baseline, flags)
    report["dataset_sha256"] = digest
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=["rules", "hybrid"], required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    # A failed/incomplete run must never leave a previous success report.
    args.output.unlink(missing_ok=True)
    report = run(args.base_url, args.mode)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"mode": args.mode, "metrics": report["metrics"], "passed": report["passed"]}, indent=2))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
