"""Bounded, content-free telemetry for a single CareGuard process."""
from __future__ import annotations

import json
import logging
from time import perf_counter

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram
from starlette.requests import Request
from starlette.responses import JSONResponse

REGISTRY = CollectorRegistry()
REQUESTS = Counter("careguard_http_requests_total", "HTTP responses", ["method", "route", "status_class"], registry=REGISTRY)
LATENCY = Histogram(
    "careguard_http_request_duration_seconds", "HTTP response creation duration",
    ["method", "route"], registry=REGISTRY,
    buckets=(.005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 30),
)
VERIFICATIONS = Counter(
    "careguard_verifications_total", "Completed verification responses",
    ["mode", "semantic_status", "review"], registry=REGISTRY,
)
VERIFY_DURATION = Histogram(
    "careguard_verification_duration_seconds", "Verification execution duration",
    ["mode"], registry=REGISTRY, buckets=(.001, .005, .01, .025, .05, .1, .25, .5, 1, 2.5, 5, 10, 30),
)
SEMANTIC_ENABLED = Gauge("careguard_semantic_enabled", "Semantic inference configured (0 or 1)", registry=REGISTRY)
SEMANTIC_READY = Gauge("careguard_semantic_ready", "Local semantic inference warmed successfully (0 or 1)", registry=REGISTRY)

# Log only explicit event fields. No request bodies, query, URL, IP, header,
# exception message, source text, IDs, or user-controlled metric labels.
LOGGER = logging.getLogger("careguard")
if not LOGGER.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    LOGGER.addHandler(handler)
LOGGER.setLevel(logging.INFO)
LOGGER.propagate = False

ROUTES = {"/", "/health", "/ready", "/semantic/status", "/verify", "/verify/batch", "/dashboard", "/dashboard/batch", "/dashboard-assets",
          "/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
METHODS = {"GET", "POST", "HEAD", "OPTIONS", "PUT", "PATCH", "DELETE"}
SEMANTIC_STATUSES = {"completed", "unavailable", "input_limit", "busy"}


def event(name: str, **fields) -> None:
    LOGGER.info(json.dumps({"event": name, **fields}, separators=(",", ":")))


def route_label(request: Request) -> str:
    route = getattr(request.scope.get("route"), "path", None)
    if route in ROUTES:
        return route
    # Starlette static mounts may not populate scope.route; map only the fixed
    # prefix, never the requested asset name.
    if request.scope.get("path", "").startswith("/dashboard-assets/"):
        return "/dashboard-assets"
    return "other"


async def observe_http(request: Request, call_next):
    # Prometheus scrapes must not inflate request counters.
    if request.url.path == "/metrics":
        return await call_next(request)
    started = perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    except Exception:
        # Do not emit arbitrary exception messages or traceback locals, which
        # could contain the submitted synthetic text (or unintended real data).
        return JSONResponse({"detail": "Internal server error"}, status_code=500)
    finally:
        duration = perf_counter() - started
        method = request.method if request.method in METHODS else "OTHER"
        route = route_label(request)
        status_class = f"{status // 100}xx" if 100 <= status <= 599 else "other"
        REQUESTS.labels(method, route, status_class).inc()
        LATENCY.labels(method, route).observe(duration)
        if route not in {"/health", "/ready"}:
            event("http_request", method=method, route=route, status=status, duration_ms=round(duration * 1000, 3))


def observe_verification(mode: str, result: dict, elapsed: float) -> None:
    semantic = result.get("semantic", {}).get("status")
    status = ("not_requested" if mode == "rules" else
              semantic if semantic in SEMANTIC_STATUSES else "unavailable")
    review = "required" if result["review_required"] else "not_flagged"
    VERIFICATIONS.labels(mode, status, review).inc()
    VERIFY_DURATION.labels(mode).observe(elapsed)
    event("verification", mode=mode, semantic_status=status, review=review, duration_ms=round(elapsed * 1000, 3))


def observe_engine(enabled: bool, ready: bool) -> None:
    SEMANTIC_ENABLED.set(int(enabled))
    SEMANTIC_READY.set(int(enabled and ready))
