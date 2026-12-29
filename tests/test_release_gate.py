import pytest

from ci.release_gate import assess, frozen_cases, validate_batch
from careguard.core import verify


def test_frozen_rules_replay_matches_every_case():
    _, cases, baseline = frozen_cases()
    flags = [verify(c["transcript"], c["summary"])["review_required"] for c in cases]
    report = assess("rules", cases, baseline, flags)
    assert report["passed"]
    assert report["metrics"]["tp"] == 23
    assert report["metrics"]["fp"] == 14
    assert report["metrics"]["fn"] == 97
    assert report["metrics"]["tn"] == 106


def test_frozen_hybrid_baseline_passes_gate():
    _, cases, baseline = frozen_cases()
    report = assess("hybrid", cases, baseline, [r["hybrid_review"] for r in baseline])
    assert report["passed"]
    assert report["metrics"]["recall"] == 113 / 120


def test_rule_drift_fails_even_if_overall_metrics_equal():
    _, cases, baseline = frozen_cases()
    flags = [r["rules_review"] for r in baseline]
    a = next(i for i, c in enumerate(cases) if c["expected_review"] and flags[i])
    b = next(i for i, c in enumerate(cases) if c["expected_review"] and not flags[i])
    flags[a], flags[b] = flags[b], flags[a]
    report = assess("rules", cases, baseline, flags)
    assert not report["passed"]
    assert report["metrics"]["tp"] == 23
    assert len(report["case_ids_changed_from_baseline"]) == 2


def test_hybrid_gate_rejects_low_recall_and_lost_rules():
    _, cases, baseline = frozen_cases()
    report = assess("hybrid", cases, baseline, [False] * len(cases))
    assert not report["passed"]
    assert "recall_below_floor" in report["failures"]
    assert "lost_frozen_rule_flags" in report["failures"]


def response():
    return {"mode": "hybrid", "total": 1, "review_required": 1, "not_flagged": 0,
            "semantic_incomplete": 0, "results": [
                {"index": 0, "result": {"review_required": True, "semantic": {"status": "completed"}}}
            ]}


def test_complete_result_is_accepted():
    assert validate_batch(response(), "hybrid", 1) == [True]


@pytest.mark.parametrize("mutation", [
    lambda r: r.update(total=2),
    lambda r: r.update(results=[]),
    lambda r: r["results"][0].update(index=1),
    lambda r: r["results"][0]["result"].update(review_required="true"),
    lambda r: r["results"][0]["result"]["semantic"].update(status="busy"),
    lambda r: r.update(review_required=0),
    lambda r: r.update(semantic_incomplete=1),
])
def test_batch_gate_rejects_invalid_or_incomplete_result(mutation):
    result = response()
    mutation(result)
    with pytest.raises(ValueError):
        validate_batch(result, "hybrid", 1)


def test_gate_rejects_partial_run():
    _, cases, baseline = frozen_cases()
    with pytest.raises(ValueError, match="Incomplete"):
        assess("rules", cases, baseline, [])
