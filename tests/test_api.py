import pytest
from fastapi.testclient import TestClient

from careguard.api import MAX_TEXT_LENGTH, app

client = TestClient(app)


def test_health():
    assert client.get("/health").json() == {"status": "healthy"}


def test_verify_response_includes_evidence_and_reasons():
    transcript = "  Monthly check-in. No fever but headache."
    response = client.post("/verify", json={
        "transcript": transcript, "summary": "Monthly check-in. No headache."
    })
    assert response.status_code == 200
    body = response.json()
    assert body["review_required"] is True
    assert body["review_reasons"] == ["contradicted_claims"]
    mention = body["claim_evidence"]["transcript"][1]
    assert mention["status"] == "positive"
    assert transcript[mention["start"]:mention["end"]] == "headache"


@pytest.mark.parametrize("payload", [
    {"transcript": "", "summary": "valid"},
    {"transcript": "valid", "summary": "  \n "},
    {"transcript": "x" * (MAX_TEXT_LENGTH + 1), "summary": "valid"},
    {"transcript": "valid", "summary": "x" * (MAX_TEXT_LENGTH + 1)},
    {"transcript": 123, "summary": "valid"},
    {"transcript": "valid"},
])
def test_invalid_inputs(payload):
    assert client.post("/verify", json=payload).status_code == 422
