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
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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
    version="1.0.0",
    lifespan=lifespan,
)
app.middleware("http")(observe_http)

MAX_TEXT_LENGTH = 20_000
MAX_BATCH_ITEMS = 10
MAX_BATCH_TEXT_LENGTH = 80_000
DASHBOARD_DIR = Path(__file__).with_name("dashboard")
app.mount("/dashboard-assets", StaticFiles(directory=DASHBOARD_DIR), name="dashboard-assets")


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # FastAPI's default 422 payload may echo invalid input. Return field locations
    # and bounded error descriptions without any original values or context.
    errors = []
    for error in exc.errors()[:MAX_BATCH_ITEMS * 2]:
        location = [
            part for part in error.get("loc", ())
            if (isinstance(part, str) and part in {"body", "items", "transcript", "summary", "mode"})
            or (type(part) is int and 0 <= part < MAX_BATCH_ITEMS)
        ]
        errors.append({"loc": location or ["body"], "msg": "Invalid request field"})
    return JSONResponse({"detail": errors}, status_code=422)


@app.get("/dashboard", include_in_schema=False)
def dashboard():
    return dashboard_page("index.html")


@app.get("/dashboard/batch", include_in_schema=False)
def batch_dashboard():
    return dashboard_page("batch.html")


def dashboard_page(filename: str):
    return FileResponse(
        DASHBOARD_DIR / filename,
        media_type="text/html",
        headers={
            "Content-Security-Policy": (
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
            ),
            "X-Content-Type-Options": "nosniff",
        },
    )


class VerificationInput(BaseModel):
    transcript: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    summary: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)

    @field_validator("transcript", "summary")
    @classmethod
    def must_contain_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must contain non-whitespace text")
        return value


class VerificationRequest(VerificationInput):
    mode: Literal["rules", "hybrid"] = "rules"


class BatchItem(VerificationInput):
    model_config = ConfigDict(extra="forbid")


class BatchVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[BatchItem] = Field(min_length=1, max_length=MAX_BATCH_ITEMS)
    mode: Literal["rules", "hybrid"] = "rules"

    @model_validator(mode="after")
    def validate_total_text(self):
        total = sum(len(item.transcript) + len(item.summary) for item in self.items)
        if total > MAX_BATCH_TEXT_LENGTH:
            raise ValueError("batch text limit exceeded")
        return self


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


def run_verification(transcript: str, summary: str, mode: Literal["rules", "hybrid"]):
    started = perf_counter()
    if mode == "hybrid":
        if not _HYBRID_SLOT.acquire(blocking=False):
            result = busy_result(transcript, summary)
        else:
            try:
                result = verify_hybrid(transcript, summary)
            finally:
                _HYBRID_SLOT.release()
    else:
        result = verify(transcript, summary)
    observe_engine(enabled(), backend_ready())
    observe_verification(mode, result, perf_counter() - started)
    return result


@app.post("/verify")
def verify_summary(request: VerificationRequest):
    return run_verification(request.transcript, request.summary, request.mode)


@app.post("/verify/batch")
def verify_batch(request: BatchVerificationRequest):
    """Verify a bounded, ordered batch of synthetic inputs without storing it.

    Sequential execution shares the single-item hybrid concurrency guard.
    Validation completes before inference; unexpected errors fail the request,
    rather than silently reporting an incomplete batch as successful.
    """
    results = []
    review_required = 0
    semantic_incomplete = 0
    for index, item in enumerate(request.items):
        result = run_verification(item.transcript, item.summary, request.mode)
        review_required += int(result["review_required"])
        semantic_incomplete += int(
            request.mode == "hybrid" and result.get("semantic", {}).get("status") != "completed"
        )
        results.append({"index": index, "result": result})
    return {
        "mode": request.mode,
        "total": len(results),
        "review_required": review_required,
        "not_flagged": len(results) - review_required,
        "semantic_incomplete": semantic_incomplete,
        "results": results,
    }


@app.get("/")
def home():
    return {
        "message": "Welcome to CareGuard AI",
        "version": app.version,
        "status": "running",
        "documentation": "/docs",
        "dashboard": "/dashboard",
        "readiness": "/ready",
        "metrics": "/metrics",
        "batch_verification": "/verify/batch",
        "batch_dashboard": "/dashboard/batch",
    }
