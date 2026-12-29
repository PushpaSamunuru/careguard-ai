import pytest

from careguard.core import extract_claim_evidence, extract_claim_statuses, verify


@pytest.mark.parametrize(("sentence", "expected"), [
    ("No fever but headache.", {"fever": "negative", "headache": "positive"}),
    ("No fever, headache, or dizziness.", {"fever": "negative", "headache": "negative", "dizziness": "negative"}),
    ("Denies having chest pain.", {"chest_pain": "negative"}),
    ("Does not have fever.", {"fever": "negative"}),
    ("Denies fever and reports headache.", {"fever": "negative", "headache": "positive"}),
    ("No fever. Headache reported.", {"fever": "negative", "headache": "positive"}),
    ("No fever; headache reported.", {"fever": "negative", "headache": "positive"}),
    ("No fever\nHeadache reported.", {"fever": "negative", "headache": "positive"}),
    ("Fever was denied.", {"fever": "negative"}),
    ("Could fever be possible?", {"fever": "uncertain"}),
    ("History of fever.", {"fever": "uncertain"}),
    ("Mother has fever.", {"fever": "uncertain"}),
    ("No longer has fever.", {"fever": "uncertain"}),
    ("Denies fever. Later reports fever.", {"fever": "mixed"}),
])
def test_polarity_scope(sentence, expected):
    assert extract_claim_statuses(sentence) == expected


def test_contrast_contradiction_is_flagged():
    result = verify("Monthly check-in. No fever but headache.",
                    "Monthly check-in. No headache.")
    assert result["contradicted_claims"] == ["headache"]
    assert result["reason"] == "contradicted_claims"


@pytest.mark.parametrize("statement", [
    "Caller denies fever. Caller later reports fever.",
    "Caller asks whether fever is possible.",
    "Caller has a history of fever.",
])
def test_ambiguous_claims_require_review_with_correct_reason(statement):
    result = verify("Monthly check-in. " + statement, "Monthly check-in. Caller reports fever.")
    assert result["review_required"]
    assert result["ambiguous_claims"] == ["fever"]
    assert result["contradicted_claims"] == []
    assert result["reason"] == "ambiguous_claims"


def test_reports_all_reasons_not_just_first():
    result = verify("Agency call. Caller denies fever. Caller has headache.",
                    "Monthly check-in. Caller reports fever and dizziness.")
    assert result["review_reasons"] == ["category_mismatch", "contradicted_claims", "unsupported_claims"]
    assert result["reason"] == "category_mismatch"


def test_offsets_point_to_original_case_sensitive_mentions():
    text = "  Monthly check-in. No FEVER but headache. Fever later."
    evidence = extract_claim_evidence(text)
    assert [item["text"] for item in evidence] == ["FEVER", "headache", "Fever"]
    for item in evidence:
        assert text[item["start"]:item["end"]] == item["text"]
