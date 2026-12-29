from fastapi.testclient import TestClient
import pytest

from careguard.api import app
from careguard.core import verify
from careguard.semantic import analyze, split_spans, verify_hybrid, MAX_CLAIM_SPANS

ENTAIL = {"entailment": .94, "contradiction": .03, "neutral": .03}
CONTRADICT = {"entailment": .03, "contradiction": .94, "neutral": .03}
NEUTRAL = {"entailment": .05, "contradiction": .04, "neutral": .91}
WEAK = {"entailment": .45, "contradiction": .25, "neutral": .30}


class FakeBackend:
    """Deterministic test double for orchestration, not model performance."""
    def __init__(self, scores=None, vectors=None):
        self.scores = scores or [ENTAIL]
        self.vectors = vectors
        self.pairs = []

    def embed(self, texts):
        return self.vectors if self.vectors is not None else [[1, 0]] * len(texts)

    def score(self, pairs):
        self.pairs.extend(pairs)
        return (self.scores * len(pairs))[:len(pairs)]


def test_unicode_sentence_offsets_and_decimal_preserved():
    text = " 🩺 Appointment at 10.5 minutes.\nNext sentence!  "
    spans = split_spans(text)
    assert [s.text for s in spans] == ["🩺 Appointment at 10.5 minutes.", "Next sentence!"]
    assert all(text[s.start:s.end] == s.text for s in spans)


def test_retrieval_ranks_and_filters_and_preserves_direction():
    backend = FakeBackend(vectors=[[0, 1], [1, 0], [.8, .6], [1, 0]])
    result = analyze("Other. Most relevant. Related.", "Summary claim.", backend)
    assert backend.pairs == [("Most relevant.", "Summary claim."), ("Related.", "Summary claim.")]
    assert result[0]["evidence"][0]["similarity"] == 1.0
    assert result[0]["label"] == "entailment"


@pytest.mark.parametrize(("scores", "expected"), [
    ([ENTAIL], "entailment"),
    ([CONTRADICT], "contradiction"),
    ([NEUTRAL], "neutral"),
    ([WEAK], "uncertain"),
    ([ENTAIL, CONTRADICT], "uncertain"),
])
def test_semantic_label_aggregation(scores, expected):
    result = analyze("First evidence. Second evidence.", "Claim.", FakeBackend(scores=scores))
    assert result[0]["label"] == expected


def test_no_relevant_evidence_abstains_without_calling_nli():
    backend = FakeBackend(vectors=[[0, 1], [1, 0]])
    result = analyze("Source unrelated.", "Summary claim.", backend)
    assert result[0]["label"] == "uncertain"
    assert not result[0]["evidence"] and not backend.pairs


@pytest.mark.parametrize(("scores", "reason"), [
    ([CONTRADICT], "semantic_contradiction"),
    ([NEUTRAL], "semantic_unverified"),
    ([WEAK], "semantic_uncertain"),
])
def test_hybrid_adds_flags_when_rules_pass(scores, reason):
    source = "Monthly check-in. Caller plans a Tuesday visit."
    summary = "Monthly check-in. Caller plans a Friday visit."
    assert verify(source, summary)["review_required"] is False
    result = verify_hybrid(source, summary, FakeBackend(scores))
    assert result["semantic"]["status"] == "completed"
    assert result["review_required"] and reason in result["review_reasons"]


def test_hybrid_never_clears_rule_flags():
    result = verify_hybrid("Monthly check-in. No fever.", "Monthly check-in. Caller has fever.", FakeBackend())
    assert result["contradicted_claims"] == ["fever"]
    assert result["reason"] == "contradicted_claims"
    assert result["review_required"]


def test_disabled_semantic_engine_requires_review(monkeypatch):
    monkeypatch.delenv("CAREGUARD_SEMANTIC_ENABLED", raising=False)
    result = verify_hybrid("Monthly check-in.", "Monthly check-in.")
    assert result["semantic"]["status"] == "unavailable"
    assert result["review_required"] and result["reason"] == "semantic_unavailable"


def test_model_failure_never_masquerades_as_success(monkeypatch):
    monkeypatch.setenv("CAREGUARD_SEMANTIC_ENABLED", "1")
    import careguard.semantic as semantic
    def unavailable():
        raise RuntimeError("private model path")
    monkeypatch.setattr(semantic, "_get_backend", unavailable)
    result = verify_hybrid("Monthly check-in.", "Monthly check-in.")
    assert result["semantic"]["status"] == "unavailable"
    assert "private model path" not in str(result)
    assert result["review_required"]


def test_input_limit_requires_review_without_truncation():
    result = verify_hybrid("Monthly check-in.", "Monthly check-in. " * (MAX_CLAIM_SPANS + 1), FakeBackend())
    assert result["semantic"]["status"] == "input_limit"
    assert result["review_required"] and not result["semantic"]["claims"]


def test_invalid_model_outputs_fail_closed():
    result = verify_hybrid("Monthly check-in.", "Monthly check-in.", FakeBackend([{"entailment":1.0}]))
    assert result["semantic"]["status"] == "unavailable"
    assert result["review_required"]


def test_api_mode_is_opt_in_and_validated(monkeypatch):
    monkeypatch.delenv("CAREGUARD_SEMANTIC_ENABLED", raising=False)
    client = TestClient(app)
    payload = {"transcript": "Monthly check-in.", "summary": "Monthly check-in."}
    baseline = client.post("/verify", json=payload).json()
    assert "semantic" not in baseline and baseline["review_required"] is False
    hybrid = client.post("/verify", json={**payload, "mode":"hybrid"}).json()
    assert hybrid["semantic"]["status"] == "unavailable" and hybrid["review_required"]
    assert client.get("/semantic/status").json() == {"enabled": False}
    assert client.post("/verify", json={**payload, "mode":"invalid"}).status_code == 422
