from collections import Counter
from pathlib import Path

import pytest

from evaluate_challenge import latency_ms, load_cases, outcome, summarize

ROOT = Path(__file__).resolve().parents[1]


def test_fixed_challenge_balanced_and_unique():
    cases = load_cases(ROOT / "data/challenge_pairs.tsv")
    assert len(cases) == 240
    assert len({case["id"] for case in cases}) == 240
    assert len({case["transcript"] for case in cases}) == 120
    assert len({case["family"] for case in cases}) == 24
    assert Counter(case["expected_review"] for case in cases) == {True: 120, False: 120}
    assert set(Counter((case["family"], case["expected_review"]) for case in cases).values()) == {5}
    for first, second in zip(cases[::2], cases[1::2]):
        assert first["pair_id"] == second["pair_id"]
        assert first["transcript"] == second["transcript"]
        assert first["summary"] != second["summary"]
        assert not first["expected_review"] and second["expected_review"]


@pytest.mark.parametrize(("prediction", "expected", "code"), [
    (True, True, "tp"), (True, False, "fp"), (False, True, "fn"), (False, False, "tn"),
])
def test_confusion_matrix_outcome(prediction, expected, code):
    assert outcome(prediction, expected) == code


def test_latency_nearest_rank():
    result = latency_ms(list(range(1, 21)))
    assert result == {"mean": 10.5, "p50": 10.5, "p95": 19, "max": 20}


def test_paired_metrics_compare_actual_predictions():
    rows = [
        {"id":"p1_good","pair_id":"p1","expected_review":False,"rules_review":False,"hybrid_review":False,"rules_ms":1,"hybrid_ms":10},
        {"id":"p1_bad","pair_id":"p1","expected_review":True,"rules_review":False,"hybrid_review":True,"rules_ms":2,"hybrid_ms":20},
        {"id":"p2_good","pair_id":"p2","expected_review":False,"rules_review":False,"hybrid_review":True,"rules_ms":3,"hybrid_ms":30},
        {"id":"p2_bad","pair_id":"p2","expected_review":True,"rules_review":True,"hybrid_review":True,"rules_ms":4,"hybrid_ms":40},
    ]
    result = summarize(rows)
    assert result["rules"]["recall"] == .5
    assert result["hybrid"]["recall"] == 1
    assert result["hybrid"]["precision"] == 2/3
    assert result["rules"]["both_pair_members_correct"] == 1
    assert result["hybrid"]["both_pair_members_correct"] == 1
    assert result["comparison"] == {"new_true_positives": 1, "new_false_positives": 1, "lost_rule_flags": 0}
    assert result["hybrid"]["false_positive_ids"] == ["p2_good"]


def test_dataset_rejects_invalid_rows(tmp_path):
    malformed = tmp_path / "bad.tsv"
    malformed.write_text("family\tcategory\ttranscript\tsupported_summary\tchallenged_summary\tchallenge_reason\nexample\tx\tSource\tSummary\tChanged\tError\n")
    with pytest.raises(ValueError, match="Unknown category"):
        load_cases(malformed)


def test_incomplete_pair_not_reported():
    row = {"id":"a","pair_id":"a","expected_review":False,"rules_review":False,"hybrid_review":False,"rules_ms":1,"hybrid_ms":2}
    with pytest.raises(ValueError, match="both paired"):
        summarize([row])


def test_committed_report_matches_predictions_and_frozen_dataset():
    from build_challenge_report import render
    output = ROOT / "reports"
    actual = (output / "challenge_report.md").read_text(encoding="utf-8")
    assert render(ROOT / "data/challenge_pairs.tsv", output) == actual


def test_committed_subgroups_match_rows_and_model_revision():
    import json
    from careguard.semantic import model_metadata

    output = ROOT / "reports"
    report = json.loads((output / "challenge_metrics.json").read_text())
    rows = [json.loads(line) for line in (output / "challenge_predictions.jsonl").read_text().splitlines()]
    assert report["models"] == model_metadata()
    assert report["overall"] == summarize(rows)
    for group_name, key in (("by_family", "family"), ("by_category", "category")):
        assert set(report[group_name]) == {row[key] for row in rows}
        for name, group in report[group_name].items():
            assert group == summarize([row for row in rows if row[key] == name])
    assert report["overall"]["comparison"]["lost_rule_flags"] == 0
