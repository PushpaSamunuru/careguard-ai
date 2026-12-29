"""Evaluate the frozen paired synthetic challenge dataset using real local models.

The labels measure factual support in authored source/summary pairs, not clinical
safety or whether operational review of an accurate summary is worthwhile.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
from importlib.metadata import version
import json
import math
import os
import platform
import statistics
from pathlib import Path
from time import perf_counter_ns

from careguard.core import verify
from careguard.semantic import TransformerBackend, model_metadata, verify_hybrid
from evaluate_semantic import metrics

ROOT = Path(__file__).parent
PREFIX = {"m": "Monthly check-in. ", "p": "Service question. ", "a": "Agency call. ", "u": ""}
CATEGORY = {"m": "monthly_check_in", "p": "patient_inquiry", "a": "agency_call", "u": "uncategorized"}
FIELDS = ["family", "category", "transcript", "supported_summary", "challenged_summary", "challenge_reason"]


def load_cases(path: Path) -> list[dict]:
    """Expand each source into a faithful and a deliberately changed summary."""
    with path.open(encoding="utf-8", newline="") as file:
        reader = csv.DictReader(file, delimiter="\t")
        if reader.fieldnames != FIELDS:
            raise ValueError("Unexpected challenge dataset columns")
        cases = []
        seen_sources = set()
        for index, row in enumerate(reader, 1):
            if set(row) != set(FIELDS) or not all(row[field] and row[field].strip() for field in FIELDS):
                raise ValueError(f"Invalid challenge row {index}")
            category = row["category"]
            if category not in PREFIX:
                raise ValueError(f"Unknown category in row {index}")
            prefix = PREFIX[category]
            transcript = prefix + row["transcript"]
            if transcript in seen_sources:
                raise ValueError(f"Repeated source at row {index}")
            if row["supported_summary"] == row["challenged_summary"]:
                raise ValueError(f"Identical summaries at row {index}")
            seen_sources.add(transcript)
            pair_id = f"pair_{index:03d}"
            for target, field in [(False, "supported_summary"), (True, "challenged_summary")]:
                cases.append({
                    "id": pair_id + ("_changed" if target else "_supported"),
                    "pair_id": pair_id, "family": row["family"], "category": CATEGORY[category],
                    "transcript": transcript, "summary": prefix + row[field],
                    "expected_review": target,
                    "label_reason": row["challenge_reason"] if target else "Factually supported summary",
                })
    if not cases:
        raise ValueError("Challenge dataset is empty")
    return cases


def latency_ms(values: list[float]) -> dict:
    if not values:
        raise ValueError("Latency series is empty")
    ordered = sorted(values)
    return {"mean": statistics.mean(values), "p50": statistics.median(values),
            "p95": ordered[math.ceil(.95 * len(ordered)) - 1], "max": max(values)}


def outcome(predicted: bool, expected: bool) -> str:
    return ("tp" if expected else "fp") if predicted else ("fn" if expected else "tn")


def summarize(rows: list[dict]) -> dict:
    if not rows:
        raise ValueError("No completed cases")
    result = {"cases": len(rows), "positive_cases": sum(row["expected_review"] for row in rows)}
    for model in ("rules", "hybrid"):
        predictions = [(row[model + "_review"], row["expected_review"]) for row in rows]
        info = metrics(predictions)
        info["latency_ms"] = latency_ms([row[model + "_ms"] for row in rows])
        info["false_positive_ids"] = [row["id"] for row in rows if outcome(row[model + "_review"], row["expected_review"]) == "fp"]
        info["false_negative_ids"] = [row["id"] for row in rows if outcome(row[model + "_review"], row["expected_review"]) == "fn"]
        pairs = {}
        for row in rows:
            pairs.setdefault(row["pair_id"], []).append(row[model + "_review"] == row["expected_review"])
        if any(len(pair) != 2 for pair in pairs.values()):
            raise ValueError("Each evaluated source must have both paired summaries")
        info["both_pair_members_correct"] = sum(all(pair) for pair in pairs.values())
        info["pairs"] = len(pairs)
        result[model] = info
    result["comparison"] = {
        "new_true_positives": sum(row["expected_review"] and not row["rules_review"] and row["hybrid_review"] for row in rows),
        "new_false_positives": sum(not row["expected_review"] and not row["rules_review"] and row["hybrid_review"] for row in rows),
        "lost_rule_flags": sum(row["rules_review"] and not row["hybrid_review"] for row in rows),
    }
    return result


def run(dataset: Path, output: Path, threads: int = 2) -> dict:
    cases = load_cases(dataset)
    if not 1 <= threads <= 16:
        raise ValueError("threads must be between 1 and 16")
    import torch
    torch.set_num_threads(threads)
    started = perf_counter_ns()
    backend = TransformerBackend(local_files_only=True)
    model_load_ms = (perf_counter_ns() - started) / 1_000_000
    # Warm once for each label; warmup timings excluded, model weights unchanged.
    for warm in cases[:2]:
        result = verify_hybrid(warm["transcript"], warm["summary"], backend)
        if result["semantic"]["status"] != "completed":
            raise RuntimeError("Semantic warmup failed")
    rows = []
    for index, case in enumerate(cases, 1):
        started = perf_counter_ns()
        base = verify(case["transcript"], case["summary"])
        rules_ms = (perf_counter_ns() - started) / 1_000_000
        started = perf_counter_ns()
        hybrid = verify_hybrid(case["transcript"], case["summary"], backend)
        hybrid_ms = (perf_counter_ns() - started) / 1_000_000
        if hybrid["semantic"]["status"] != "completed":
            raise RuntimeError(f"Semantic inference failed for {case['id']}; no completed report written")
        if base["review_required"] and not hybrid["review_required"]:
            raise AssertionError("Hybrid dropped a rule flag")
        rows.append({
            "id": case["id"], "pair_id": case["pair_id"], "family": case["family"], "category": case["category"],
            "expected_review": case["expected_review"], "rules_review": base["review_required"],
            "hybrid_review": hybrid["review_required"], "rules_reasons": base["review_reasons"],
            "hybrid_reasons": hybrid["review_reasons"],
            "semantic_labels": [claim["label"] for claim in hybrid["semantic"]["claims"]],
            "rules_ms": round(rules_ms, 4), "hybrid_ms": round(hybrid_ms, 4),
        })
        if index % 20 == 0 or index == len(cases):
            print(f"Completed {index}/{len(cases)} real model cases", flush=True)
    report = {
        "dataset": dataset.name, "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "method": "Paired developer-authored synthetic factual-support challenge, not clinical or independent validation.",
        "runtime": {"python": platform.python_version(), "torch": version("torch"),
                    "sentence_transformers": version("sentence-transformers"), "transformers": version("transformers"),
                    "device": "cpu", "torch_threads": threads, "logical_cpus_visible": len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count(),
                    "model_load_ms": round(model_load_ms, 2), "warmup_cases": 2,
                    "latency_scope": "sequential warmed in-process inference, excluding model loading, network and UI"},
        "models": model_metadata(),
        "overall": summarize(rows),
        "by_family": {family: summarize([row for row in rows if row["family"] == family]) for family in sorted({row["family"] for row in rows})},
        "by_category": {cat: summarize([row for row in rows if row["category"] == cat]) for cat in sorted({row["category"] for row in rows})},
    }
    # Only write after all cases completed successfully.
    output.mkdir(parents=True, exist_ok=True)
    (output / "challenge_predictions.jsonl").write_text(
        "".join(json.dumps(row, separators=(",", ":")) + "\n" for row in rows), encoding="utf-8")
    (output / "challenge_metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report["overall"], indent=2), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/challenge_pairs.tsv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    run(args.dataset, args.output_dir, args.threads)
