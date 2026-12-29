"""API-level tests for ordered, bounded synthetic batch verification."""
import pytest
from fastapi.testclient import TestClient

from careguard import api
from careguard.api import MAX_BATCH_ITEMS, MAX_BATCH_TEXT_LENGTH, MAX_TEXT_LENGTH

client = TestClient(api.app)
SUPPORTED = {"transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. No fever."}
CHANGED = {"transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. Caller has fever."}


def test_batch_matches_individual_results_and_counts():
    items = [SUPPORTED, CHANGED, SUPPORTED]
    body = client.post("/verify/batch", json={"items": items}).json()
    assert body["mode"] == "rules"
    assert (body["total"], body["review_required"], body["not_flagged"], body["semantic_incomplete"]) == (3, 1, 2, 0)
    assert [entry["index"] for entry in body["results"]] == [0, 1, 2]
    assert [entry["result"] for entry in body["results"]] == [
        client.post("/verify", json=item).json() for item in items
    ]


@pytest.mark.parametrize("payload", [
    {},
    {"items": []},
    {"items": [SUPPORTED] * (MAX_BATCH_ITEMS + 1)},
    {"items": [SUPPORTED, {"transcript": " ", "summary": "text"}]},
    {"items": [{"transcript": "x" * (MAX_TEXT_LENGTH + 1), "summary": "text"}]},
    {"items": [SUPPORTED], "mode": "unknown"},
    {"items": [{**SUPPORTED, "mode": "hybrid"}]},
    {"items": [{"transcript": "x" * MAX_TEXT_LENGTH, "summary": "y" * MAX_TEXT_LENGTH}] * 3},
])
def test_invalid_batch_is_rejected_before_inference(monkeypatch, payload):
    calls = []
    monkeypatch.setattr(api, "run_verification", lambda *args: calls.append(args))
    assert client.post("/verify/batch", json=payload).status_code == 422
    assert calls == []


def test_exact_batch_limits(monkeypatch):
    calls = []
    def fake(t, s, mode):
        calls.append((t, s, mode))
        return {"review_required": False}
    monkeypatch.setattr(api, "run_verification", fake)
    length = MAX_BATCH_TEXT_LENGTH // (MAX_BATCH_ITEMS * 2)
    items = [{"transcript": "x" * length, "summary": "y" * length}] * MAX_BATCH_ITEMS
    assert client.post("/verify/batch", json={"items": items}).status_code == 200
    assert len(calls) == MAX_BATCH_ITEMS


def test_invalid_nested_field_redacts_value_and_keeps_index():
    marker = "SYNTHETIC_PRIVATE_MARKER"
    response = client.post("/verify/batch", json={"items": [SUPPORTED, {"transcript": [marker], "summary": "text"}]})
    assert response.status_code == 422
    assert marker not in response.text
    assert response.json()["detail"][0]["loc"] == ["body", "items", 1, "transcript"]


def test_hybrid_unavailable_is_counted_and_review_required(monkeypatch):
    monkeypatch.setenv("CAREGUARD_SEMANTIC_ENABLED", "0")
    result = client.post("/verify/batch", json={"items": [SUPPORTED, CHANGED], "mode": "hybrid"}).json()
    assert (result["total"], result["review_required"], result["semantic_incomplete"]) == (2, 2, 2)
    assert all(item["result"]["semantic"]["status"] == "unavailable" for item in result["results"])


def test_hybrid_busy_does_not_silently_pass():
    assert api._HYBRID_SLOT.acquire(blocking=False)
    try:
        result = client.post("/verify/batch", json={"items": [SUPPORTED], "mode": "hybrid"}).json()
    finally:
        api._HYBRID_SLOT.release()
    assert result["semantic_incomplete"] == result["review_required"] == 1
    assert result["results"][0]["result"]["semantic"]["status"] == "busy"


def test_unexpected_error_does_not_return_partial_success(monkeypatch):
    marker = "SYNTHETIC_PRIVATE_MARKER"
    def fail(*args):
        raise RuntimeError(marker)
    monkeypatch.setattr(api, "run_verification", fail)
    response = client.post("/verify/batch", json={"items": [SUPPORTED]})
    assert response.status_code == 500
    assert marker not in response.text


def test_batch_metrics_keep_bounded_route_label():
    client.post("/verify/batch", json={"items": [SUPPORTED]})
    metrics = client.get("/metrics").text
    assert 'route="/verify/batch"' in metrics
    assert "Monthly check-in" not in metrics
