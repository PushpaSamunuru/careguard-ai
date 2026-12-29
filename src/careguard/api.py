from contextlib import asynccontextmanager
import os
from pathlib import Path
import secrets
from threading import BoundedSemaphore
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, field_validator

from careguard.core import verify
from careguard.monitoring import REGISTRY, event, observe_engine, observe_http, observe_verification
from careguard.semantic import backend_ready, enabled, model_metadata, prepare_backend, verify_hybrid

# Prevent a backlog of heavyweight requests from occupying FastAPI worker threads.
# A busy request still receives the baseline decision and an explicit review flag.
_HYBRID_SLOT = BoundedSemaphore(1)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configured = enabled()
    ready = await run_in_threadpool(prepare_backend) if configured else False
    observe_engine(configured, ready)
    event("startup", semantic_enabled=configured, semantic_ready=ready)
    yield


app = FastAPI(
    title="CareGuard AI",
    description="Synthetic-data call-summary verification prototype. Not for clinical use or real patient data.",
    version="0.7.0",
    lifespan=lifespan,
)
app.middleware("http")(observe_http)

MAX_TEXT_LENGTH = 20_000
DASHBOARD_DIR = Path(__file__).with_name("dashboard")
app.mount("/dashboard-assets", StaticFiles(directory=DASHBOARD_DIR), name="dashboard-assets")


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default 422 payload may echo invalid input. Return field locations
    # and bounded error descriptions without any original values or context.
    errors = []
    for error in exc.errors():
        location = [part for part in error.get("loc", ()) if part in {"body", "transcript", "summary", "mode"}]
        errors.append({"loc": location or ["body"], "msg": "Invalid request field"})
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return FileResponse(
        DASHBOARD_DIR / "index.html",
        media_type="text/html",
        headers={
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


class VerificationRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    summary: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    mode: Literal["rules", "hybrid"] = "rules"

    @field_validator("transcript", "summary")
    @classmethod
    def must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must contain non-whitespace text")
        return value


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/ready")
def readiness():
    configured = enabled()
    ready = configured and backend_ready()
    observe_engine(configured, ready)
    is_ready = not configured or ready
    return JSONResponse(
        {"status": "ready" if is_ready else "not_ready",
         "semantic": "ready" if ready else "not_ready" if configured else "disabled"},
        status_code=200 if is_ready else 503,
    )


@app.get("/metrics", include_in_schema=False)
def metrics(request: Request):
    token = os.getenv("CAREGUARD_METRICS_TOKEN", "")
    authorization = request.headers.get("authorization", "")
    # Empty token means local/demo mode. For shared deployments, set a secret.
    if token and not secrets.compare_digest(
        authorization.encode("utf-8"), ("Bearer " + token).encode("utf-8")
    ):
        return JSONResponse({"detail": "Unauthorized"}, status_code=401,
                            headers={"WWW-Authenticate": "Bearer"})
    observe_engine(enabled(), backend_ready())
    return Response(generate_latest(REGISTRY), headers={"Content-Type": CONTENT_TYPE_LATEST})


@app.get("/semantic/status")
def semantic_status():
    return {"enabled": enabled()}


def busy_result(transcript: str, summary: str) -> dict:
    result = verify(transcript, summary)
    result["review_reasons"].append("semantic_unavailable")
    result["review_required"] = True
    result["reason"] = result["review_reasons"][0]
    result["semantic"] = {"status": "busy", "claims": [], **model_metadata(),
                          "message": "Semantic inference is busy; rule checks ran. Retry verification."}
    return result


@app.post("/verify")
def verify_summary(request: VerificationRequest):
    started = perf_counter()
    if request.mode == "hybrid":
        if not _HYBRID_SLOT.acquire(blocking=False):
            result = busy_result(request.transcript, request.summary)
        else:
            try:
                result = verify_hybrid(request.transcript, request.summary)
            finally:
                _HYBRID_SLOT.release()
    else:
        result = verify(request.transcript, request.summary)
    observe_engine(enabled(), backend_ready())
    observe_verification(request.mode, result, perf_counter() - started)
    return result


@app.get("/")
def home():
    return {
        "message": "Welcome to CareGuard AI",
        "status": "running",
        "documentation": "/docs",
        "dashboard": "/dashboard",
        "readiness": "/ready",
        "metrics": "/metrics",
    }
