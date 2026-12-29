from fastapi import FastAPI
from pydantic import BaseModel, Field, field_validator
from careguard.core import verify

app = FastAPI(
    title="CareGuard AI",
    description="Synthetic-data call-summary verification prototype. Not for clinical use or real patient data.",
    version="0.3.0",
)

MAX_TEXT_LENGTH = 20_000


class VerificationRequest(BaseModel):
    transcript: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)
    summary: str = Field(min_length=1, max_length=MAX_TEXT_LENGTH)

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


@app.post("/verify")
def verify_summary(request: VerificationRequest):
    return verify(request.transcript, request.summary)


@app.get("/")
def home():
    return {
        "message": "Welcome to CareGuard AI",
        "status": "running",
        "documentation": "/docs",
    }
