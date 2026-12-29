"""Service-level smoke test for the running rules or hybrid image."""
import argparse
from http.client import HTTPException
import json
import time
from urllib.request import Request, urlopen


def request(base, path, payload=None, *, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urlopen(req, timeout=timeout) as response:
        return response.status, response.read().decode()


def wait_for_ready(base, wait):
    """Wait for the container to bind and return actual readiness.

    Docker can accept and reset a connection before the application is
    listening, especially while hybrid model warmup is in progress.
    """
    deadline = time.monotonic() + wait
    last_state = "not_ready"
    while True:
        try:
            status, raw = request(base, "/ready", timeout=min(5, max(.1, deadline - time.monotonic())))
            body = json.loads(raw)
            if status == 200 and isinstance(body, dict) and body.get("status") == "ready":
                return
            last_state = f"HTTP {status}: not ready"
        except (OSError, HTTPException, json.JSONDecodeError) as error:
            # URLError, HTTPError, TimeoutError and ConnectionResetError are
            # OSError subclasses; RemoteDisconnected is an HTTPException.
            last_state = type(error).__name__
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise RuntimeError(f"Service did not become ready ({last_state})")
        time.sleep(min(2, remaining))


def run(base, mode, wait):
    wait_for_ready(base, wait)
    assert json.loads(request(base, "/health")[1]) == {"status": "healthy"}
    assert json.loads(request(base, "/")[1])["version"] == "1.0.0"
    assert "Review workspace" in request(base, "/dashboard")[1]
    assert 'fetch("/verify"' in request(base, "/dashboard-assets/app.js")[1]
    assert "Batch review" in request(base, "/dashboard/batch")[1]
    assert 'fetch("/verify/batch"' in request(base, "/dashboard-assets/batch.js")[1]
    assert json.loads(request(base, "/semantic/status")[1])["enabled"] == (mode == "hybrid")
    base_payload = {"transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. Caller has fever."}
    rules = json.loads(request(base, "/verify", base_payload)[1])
    assert rules["review_required"] and rules["contradicted_claims"] == ["fever"]
    hybrid = json.loads(request(base, "/verify", {
        "transcript": "Monthly check-in. The caller will visit on Tuesday, not Friday.",
        "summary": "Monthly check-in. The caller will visit on Friday.", "mode": "hybrid",
    })[1])
    expected_status = "completed" if mode == "hybrid" else "unavailable"
    assert hybrid["semantic"]["status"] == expected_status and hybrid["review_required"]
    if mode == "hybrid":
        assert "semantic_contradiction" in hybrid["review_reasons"]
    batch = json.loads(request(base, "/verify/batch", {
        "mode": "rules", "items": [base_payload, {
            "transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. No fever."
        }]
    })[1])
    assert (batch["total"], batch["review_required"], batch["not_flagged"], batch["semantic_incomplete"]) == (2, 1, 1, 0)
    assert batch["results"][0]["result"] == rules
    hybrid_batch = json.loads(request(base, "/verify/batch", {
        "mode": "hybrid", "items": [{"transcript": "Monthly check-in. The caller will visit on Tuesday, not Friday.",
                                     "summary": "Monthly check-in. The caller will visit on Friday."}]
    })[1])
    assert hybrid_batch["review_required"] == 1
    assert hybrid_batch["semantic_incomplete"] == (0 if mode == "hybrid" else 1)
    assert hybrid_batch["results"][0]["result"]["semantic"]["status"] == expected_status
    metrics = request(base, "/metrics")[1]
    assert "careguard_http_requests_total" in metrics
    assert "careguard_verification_duration_seconds_bucket" in metrics
    assert 'mode="hybrid"' in metrics and f'semantic_status="{expected_status}"' in metrics
    assert "Monthly check-in" not in metrics and "Friday" not in metrics
    print(f"{mode} service smoke passed: readiness, dashboard, verification, semantic behavior, batch verification, metrics.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=["rules", "hybrid"], required=True)
    parser.add_argument("--wait", type=int, default=120)
    args = parser.parse_args()
    run(args.base_url.rstrip("/"), args.mode, args.wait)
