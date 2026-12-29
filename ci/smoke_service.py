"""Service-level smoke test for the running rules or hybrid image."""
import argparse
import json
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError


def request(base, path, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(base + path, data=data, headers={"Content-Type": "application/json"} if data else {})
    with urlopen(req, timeout=30) as response:
        return response.status, response.read().decode()


def run(base, mode, wait):
    deadline = time.monotonic() + wait
    while True:
        try:
            status, raw = request(base, "/ready")
            if status == 200 and json.loads(raw)["status"] == "ready":
                break
        except (HTTPError, URLError, TimeoutError):
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("Service did not become ready")
        time.sleep(2)
    assert json.loads(request(base, "/health")[1]) == {"status": "healthy"}
    assert "Review workspace" in request(base, "/dashboard")[1]
    assert 'fetch("/verify"' in request(base, "/dashboard-assets/app.js")[1]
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
    metrics = request(base, "/metrics")[1]
    assert "careguard_http_requests_total" in metrics
    assert "careguard_verification_duration_seconds_bucket" in metrics
    assert 'mode="hybrid"' in metrics and f'semantic_status="{expected_status}"' in metrics
    assert "Monthly check-in" not in metrics and "Friday" not in metrics
    print(f"{mode} service smoke passed: readiness, dashboard, verification, semantic behavior, metrics.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--mode", choices=["rules", "hybrid"], required=True)
    parser.add_argument("--wait", type=int, default=120)
    args = parser.parse_args()
    run(args.base_url.rstrip("/"), args.mode, args.wait)
