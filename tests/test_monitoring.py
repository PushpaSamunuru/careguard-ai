import io
import json
import logging

from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

import careguard.api as api
from careguard.monitoring import LOGGER

client = TestClient(api.app)
SAFE_INPUT = {"transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. Caller has fever."}


def read_metrics():
    response = client.get("/metrics")
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    return response.text


def sample(metrics_text, name, labels):
    for family in text_string_to_metric_families(metrics_text):
        for item in family.samples:
            if item.name == name and item.labels == labels:
                return item.value
    return 0


def test_rules_readiness_and_liveness_compatible(monkeypatch):
    monkeypatch.delenv("CAREGUARD_SEMANTIC_ENABLED", raising=False)
    assert client.get("/ready").json() == {"status": "ready", "semantic": "disabled"}
    assert client.get("/health").json() == {"status": "healthy"}


def test_hybrid_readiness_requires_successful_warmup(monkeypatch):
    monkeypatch.setenv("CAREGUARD_SEMANTIC_ENABLED", "1")
    monkeypatch.setattr(api, "backend_ready", lambda: False)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json()["semantic"] == "not_ready"
    assert client.get("/health").status_code == 200
    monkeypatch.setattr(api, "backend_ready", lambda: True)
    assert client.get("/ready").json() == {"status": "ready", "semantic": "ready"}


def test_startup_prepares_configured_model(monkeypatch):
    called = []
    monkeypatch.setenv("CAREGUARD_SEMANTIC_ENABLED", "1")
    monkeypatch.setattr(api, "prepare_backend", lambda: called.append(True) or True)
    monkeypatch.setattr(api, "backend_ready", lambda: True)
    with TestClient(api.app) as running:
        assert running.get("/ready").status_code == 200
    assert called == [True]


def test_metrics_record_counts_latency_and_review_without_content(monkeypatch):
    monkeypatch.delenv("CAREGUARD_METRICS_TOKEN", raising=False)
    before = read_metrics()
    response = client.post("/verify", json=SAFE_INPUT)
    assert response.json()["review_required"]
    after = read_metrics()
    labels = {"method": "POST", "route": "/verify", "status_class": "2xx"}
    assert sample(after, "careguard_http_requests_total", labels) == sample(before, "careguard_http_requests_total", labels) + 1
    verify_labels = {"mode": "rules", "semantic_status": "not_requested", "review": "required"}
    assert sample(after, "careguard_verifications_total", verify_labels) == sample(before, "careguard_verifications_total", verify_labels) + 1
    assert sample(after, "careguard_verification_duration_seconds_count", {"mode": "rules"}) >= 1
    assert "Monthly check-in" not in after and "fever" not in after
    assert 'route="/metrics"' not in after


def test_logs_and_invalid_inputs_do_not_echo_submitted_values(monkeypatch):
    monkeypatch.delenv("CAREGUARD_METRICS_TOKEN", raising=False)
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    LOGGER.addHandler(handler)
    marker = "DO_NOT_LOG_SYNTHETIC_ABC123"
    try:
        client.post("/verify", json={"transcript": f"Monthly check-in. {marker}", "summary": "Monthly check-in."})
        invalid = client.post("/verify", json={"transcript": [marker], "summary": "text"})
        assert invalid.status_code == 422 and marker not in invalid.text
        client.get("/" + marker + "?q=" + marker)
        monkeypatch.setattr(api, "verify", lambda *args: (_ for _ in ()).throw(RuntimeError(marker)))
        error = client.post("/verify", json=SAFE_INPUT)
        assert error.status_code == 500 and marker not in error.text
        metrics = read_metrics()
        assert marker not in metrics and marker not in stream.getvalue()
        events = [json.loads(line) for line in stream.getvalue().splitlines()]
        assert any(e["event"] == "http_request" and e["route"] == "other" for e in events)
        assert any(e["event"] == "http_request" and e["status"] == 500 for e in events)
    finally:
        LOGGER.removeHandler(handler)


def test_metrics_optional_bearer_token(monkeypatch):
    monkeypatch.setenv("CAREGUARD_METRICS_TOKEN", "test-private-token")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer wrong"}).status_code == 401
    response = client.get("/metrics", headers={"Authorization": "Bearer test-private-token"})
    assert response.status_code == 200 and "test-private-token" not in response.text


def test_busy_hybrid_preserves_baseline_and_requires_review(monkeypatch):
    monkeypatch.setenv("CAREGUARD_SEMANTIC_ENABLED", "1")
    assert api._HYBRID_SLOT.acquire(blocking=False)
    try:
        response = client.post("/verify", json={**SAFE_INPUT, "mode": "hybrid"})
        result = response.json()
        assert response.status_code == 200
        assert result["semantic"]["status"] == "busy"
        assert result["contradicted_claims"] == ["fever"]
        assert result["review_required"] and "semantic_unavailable" in result["review_reasons"]
    finally:
        api._HYBRID_SLOT.release()
