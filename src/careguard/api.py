from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from careguard.core import verify
from careguard.semantic import enabled, verify_hybrid

app = FastAPI(
    title="CareGuard AI",
    description="Synthetic-data call-summary verification prototype. Not for clinical use or real patient data.",
    version="0.6.0",
)

MAX_TEXT_LENGTH = 20_000
DASHBOARD_DIR = Path(__file__).with_name("dashboard")
app.mount("/dashboard-assets", StaticFiles(directory=DASHBOARD_DIR), name="dashboard-assets")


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
        # Preserve original offsets for evidence.
        return value


@app.get("/health")
def health():
    return {"status": "healthy"}


@app.get("/semantic/status")
def semantic_status():
    return {"enabled": enabled()}


@app.post("/verify")
def verify_summary(request: VerificationRequest):
    if request.mode == "hybrid":
        return verify_hybrid(request.transcript, request.summary)
    return verify(request.transcript, request.summary)


@app.get("/")
def home():
    return {
        "message": "Welcome to CareGuard AI",
        "status": "running",
        "documentation": "/docs",
        "dashboard": "/dashboard",
    }
