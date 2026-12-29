"""Run real pinned local models and compare review flags to synthetic labels.

This authored regression set is not independent validation. No mock inference is
used in this script; it exits if the semantic model is unavailable.
"""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
import platform
from pathlib import Path

from careguard.core import verify
from careguard.semantic import TransformerBackend, model_metadata, verify_hybrid

ROOT = Path(__file__).parent


def metrics(predictions):
    tp = sum(pred and truth for pred, truth in predictions)
    fp = sum(pred and not truth for pred, truth in predictions)
    fn = sum(not pred and truth for pred, truth in predictions)
    tn = sum(not pred and not truth for pred, truth in predictions)
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "accuracy": (tp + tn) / len(predictions),
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
    }


def evaluate(dataset: Path, output: Path | None = None) -> dict:
    cases = [json.loads(line) for line in dataset.read_text().splitlines() if line.strip()]
    if not cases:
        raise ValueError("Dataset is empty")
    backend = TransformerBackend(local_files_only=True)
    baseline, hybrid = [], []
    rows = []
    for case in cases:
        base = verify(case["transcript"], case["summary"])
        result = verify_hybrid(case["transcript"], case["summary"], backend)
        if result["semantic"]["status"] != "completed":
            raise RuntimeError(f"Semantic inference unavailable for {case['id']}; benchmark aborted")
        expected = case["expected_review"]
        baseline.append((base["review_required"], expected))
        hybrid.append((result["review_required"], expected))
        row = {
            "id": case["id"], "expected_review": expected,
            "rules_review": base["review_required"], "hybrid_review": result["review_required"],
            "review_reasons": result["review_reasons"],
            "semantic_labels": [claim["label"] for claim in result["semantic"]["claims"]],
        }
        rows.append(row)
        print(json.dumps(row), flush=True)
    report = {
        "dataset": dataset.name, "dataset_sha256": hashlib.sha256(dataset.read_bytes()).hexdigest(),
        "cases": len(rows), "models": model_metadata(),
        "runtime": {"python": platform.python_version(), "torch": version("torch"),
                    "sentence_transformers": version("sentence-transformers"),
                    "transformers": version("transformers"), "device": "cpu"},
        "rules": metrics(baseline), "hybrid": metrics(hybrid), "results": rows,
        "limitation": "Developer-authored synthetic cases; not an independent or clinical benchmark.",
    }
    print(json.dumps({k: v for k, v in report.items() if k != "results"}, indent=2), flush=True)
    if output:
        output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/semantic_cases.jsonl")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    evaluate(args.dataset, args.output)
