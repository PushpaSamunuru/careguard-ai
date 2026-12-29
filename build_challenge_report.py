"""Render a human-readable report from a completed frozen challenge run."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from evaluate_challenge import load_cases, summarize

ROOT = Path(__file__).parent


def pct(x):
    return "—" if x is None else f"{x:.1%}"


def cell(text):
    return str(text).replace("|", "\\|").replace("\n", " ")


def render(dataset: Path, output: Path) -> str:
    cases = {case["id"]: case for case in load_cases(dataset)}
    report = json.loads((output / "challenge_metrics.json").read_text())
    rows = [json.loads(line) for line in (output / "challenge_predictions.jsonl").read_text().splitlines() if line.strip()]
    if hashlib.sha256(dataset.read_bytes()).hexdigest() != report["dataset_sha256"]:
        raise ValueError("Dataset differs from evaluated version")
    if len(rows) != len(cases) or set(row["id"] for row in rows) != set(cases):
        raise ValueError("Predictions do not cover exactly the frozen cases")
    for row in rows:
        if any(row[key] != cases[row["id"]][key] for key in ("pair_id", "family", "category", "expected_review")):
            raise ValueError("Prediction metadata does not match dataset")
    if summarize(rows) != report["overall"]:
        raise ValueError("Stored aggregate metrics disagree with predictions")
    overall = report["overall"]
    rules, hybrid = overall["rules"], overall["hybrid"]
    comp = overall["comparison"]
    runtime = report["runtime"]
    families = report["by_family"]
    lines = [
        "# CareGuard AI — paired synthetic challenge evaluation",
        "",
        f"**{overall['cases']} summary cases · {rules['pairs']} unique transcripts · {len(families)} scenario families**",
        "",
        "This fixed, developer-authored synthetic challenge measures whether a summary contains a deliberately changed or unsupported fact. Each transcript has a factually supported summary and one challenged summary. Pairs are correlated and not 240 independent conversations. No real patients or medical decisions are represented. The challenge is not clinical validation or an independently authored holdout.",
        "",
        "## Overall results",
        "",
        "| Metric | Rules | Hybrid NLP |",
        "| --- | ---: | ---: |",
        f"| Correct cases | {rules['tp']+rules['tn']}/{overall['cases']} | {hybrid['tp']+hybrid['tn']}/{overall['cases']} |",
        f"| Accuracy | {pct(rules['accuracy'])} | {pct(hybrid['accuracy'])} |",
        f"| Precision | {pct(rules['precision'])} | {pct(hybrid['precision'])} |",
        f"| Recall | {pct(rules['recall'])} | {pct(hybrid['recall'])} |",
        f"| F1 | {rules['f1']:.3f} | {hybrid['f1']:.3f} |",
        f"| Both summaries correctly distinguished | {rules['both_pair_members_correct']}/{rules['pairs']} | {hybrid['both_pair_members_correct']}/{hybrid['pairs']} |",
        f"| Median latency | {rules['latency_ms']['p50']:.3f} ms | {hybrid['latency_ms']['p50']:.3f} ms |",
        f"| P95 latency | {rules['latency_ms']['p95']:.3f} ms | {hybrid['latency_ms']['p95']:.3f} ms |",
        "",
        f"Hybrid identified **{comp['new_true_positives']} additional changed summaries** and added **{comp['new_false_positives']} review flags on supported summaries**. It removed {comp['lost_rule_flags']} existing rule flags. Because it only adds flags, recall cannot decrease, but false-positive review burden can increase.",
        "",
        "### Confusion matrices (positive = changed/unsupported summary)",
        "",
        "| Actual | Rules: review | Rules: no review | Hybrid: review | Hybrid: no review |",
        "| --- | ---: | ---: | ---: | ---: |",
        f"| Changed summary | {rules['tp']} TP | {rules['fn']} FN | {hybrid['tp']} TP | {hybrid['fn']} FN |",
        f"| Supported summary | {rules['fp']} FP | {rules['tn']} TN | {hybrid['fp']} FP | {hybrid['tn']} TN |",
        "",
        "## Results by scenario family",
        "",
        "Each family has five paired transcripts (five supported and five challenged summaries).",
        "",
        "| Family | Rules TP / FP / FN / TN | Hybrid TP / FP / FN / TN | Rules F1 | Hybrid F1 |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    def quadruple(m):
        return " / ".join(str(m[key]) for key in ("tp", "fp", "fn", "tn"))
    for name, group in families.items():
        r, h = group["rules"], group["hybrid"]
        lines.append(f"| {name.replace('_',' ')} | {quadruple(r)} | {quadruple(h)} | {r['f1']:.3f} | {h['f1']:.3f} |")
    lines.extend(["", "## Results by source label", "", "| Source label | Cases | Rules F1 | Hybrid F1 | Hybrid false positives | Hybrid false negatives |", "| --- | ---: | ---: | ---: | ---: | ---: |"])
    for name, group in report["by_category"].items():
        r, h = group["rules"], group["hybrid"]
        lines.append(f"| {name.replace('_',' ')} | {group['cases']} | {r['f1']:.3f} | {h['f1']:.3f} | {h['fp']} | {h['fn']} |")
    lines.extend([
        "", "## Error analysis", "",
        "A false negative is a changed summary that received no review flag. A false positive is a factually supported summary that received a review flag under this benchmark's factual-support label. Some such flags reflect intentional operational abstention (e.g. missing category, uncertain speaker or historical mentions), not proof that the rule is clinically inappropriate.",
        "", f"Rules: {rules['fp']} false positives and {rules['fn']} false negatives. Hybrid: {hybrid['fp']} false positives and {hybrid['fn']} false negatives.",
        "", "### Hybrid false negatives", "",
    ])
    false_negatives = [row for row in rows if row["expected_review"] and not row["hybrid_review"]]
    if not false_negatives:
        lines.append("None observed in this fixed challenge. This is not proof of absence on other inputs.")
    else:
        lines.extend(["| Case | Source | Changed summary | Intended error | NLI labels |", "| --- | --- | --- | --- | --- |"])
        for row in false_negatives:
            case = cases[row["id"]]
            lines.append("| " + " | ".join(cell(v) for v in [row["id"], case["transcript"], case["summary"], case["label_reason"], ", ".join(row["semantic_labels"])]) + " |")
    lines.extend(["", "### Hybrid false positives — first 12 in dataset order", ""])
    false_positives = [row for row in rows if not row["expected_review"] and row["hybrid_review"]]
    if not false_positives:
        lines.append("None observed in this fixed challenge.")
    else:
        lines.extend(["| Case | Supported summary | Review reasons |", "| --- | --- | --- |"])
        for row in false_positives[:12]:
            lines.append("| " + " | ".join(cell(v) for v in [row["id"], cases[row["id"]]["summary"], ", ".join(row["hybrid_reasons"])]) + " |")
    lines.extend([
        "", "All errors (including every rules-only error) can be reproduced from [paired dataset](../data/challenge_pairs.tsv), [case predictions](challenge_predictions.jsonl), and [metric report](challenge_metrics.json). The error tables are descriptive, not post hoc relabeling.",
        "", "## Reproduction and limitations", "",
        f"- Dataset SHA-256: `{report['dataset_sha256']}`",
        f"- Model revisions: `{report['models']['embedding_revision']}` and `{report['models']['nli_revision']}`.",
        f"- Runtime: Python {runtime['python']}, PyTorch {runtime['torch']}, Sentence Transformers {runtime['sentence_transformers']}, Transformers {runtime['transformers']}, {runtime['torch_threads']} CPU threads.",
        f"- Model loading: {runtime['model_load_ms']/1000:.2f} seconds; two warmup calls excluded. Latency is warmed sequential in-process timing (not an HTTP load test or cloud SLA).",
        "- Model weights and thresholds were fixed before this run; no training or selection was performed on the challenge cases. Dataset is nevertheless authored by the development workflow, not an independent external benchmark.",
        "- Positive/negative prevalence is intentionally balanced. Precision and workload will vary with prevalence in real usage; results must not be extrapolated to patient care.",
        "- Sentence-level retrieval may miss cross-sentence relationships, speaker attribution, corrections, and subtle factual differences. Rule-triggered review may be useful even when gold factual support is present.",
        "",
        "Re-run with cached local models:",
        "",
        "```bash",
        "python evaluate_challenge.py --threads 2",
        "python build_challenge_report.py",
        "```",
        "",
    ])
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT / "data/challenge_pairs.tsv")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    args = parser.parse_args()
    (args.output_dir / "challenge_report.md").write_text(render(args.dataset, args.output_dir), encoding="utf-8")
