"""Optional local semantic retrieval + NLI for synthetic call-summary review.

Model loading is opt-in, uses pinned revisions and local weights by default.
Scores are model outputs, not calibrated probabilities of factual correctness.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
from functools import lru_cache
import math
import os
import re
from threading import Lock
from typing import Protocol, Sequence

from careguard.core import verify

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
NLI_MODEL = "cross-encoder/nli-deberta-v3-xsmall"
NLI_REVISION = "a150876415327c80daeff35ca6f68f5ed8cf5c24"
LABELS = {"contradiction", "entailment", "neutral"}
MAX_SOURCE_SPANS = 48
MAX_CLAIM_SPANS = 12
MAX_SPAN_CHARS = 600
TOP_K = 3
MIN_SIMILARITY = 0.25
SCORE_THRESHOLD = 0.80
MIN_MARGIN = 0.15
_MODEL_LOCK = Lock()
_BACKEND_WARM = False


@dataclass(frozen=True)
class Span:
    text: str
    start: int
    end: int


class SemanticBackend(Protocol):
    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]: ...
    def score(self, pairs: Sequence[tuple[str, str]]) -> Sequence[dict[str, float]]: ...


class SemanticInputLimit(ValueError):
    """A model input is too large to verify without silent truncation."""


def split_spans(text: str) -> list[Span]:
    """Approximate sentence/line claims with exact original Python offsets."""
    spans = []
    start = 0
    for boundary in list(re.finditer(r"(?<=[.!?;])\s+|\n+", text)) + [None]:
        end = boundary.start() if boundary else len(text)
        chunk = text[start:end]
        stripped = chunk.strip()
        if stripped:
            left = start + len(chunk) - len(chunk.lstrip())
            spans.append(Span(stripped, left, left + len(stripped)))
        if boundary:
            start = boundary.end()
    return spans


def _normalize(vector: Sequence[float]) -> list[float]:
    values = [float(value) for value in vector]
    norm = math.sqrt(sum(value * value for value in values))
    if not math.isfinite(norm) or norm == 0:
        raise ValueError("Invalid embedding")
    return [value / norm for value in values]


def _cosine(left: list[float], right: list[float]) -> float:
    if len(left) != len(right):
        raise ValueError("Embedding dimensions differ")
    return max(-1.0, min(1.0, sum(a * b for a, b in zip(left, right))))


def _decision(scores: dict[str, float]) -> tuple[str, float]:
    if set(scores) != LABELS or any(not math.isfinite(x) or x < 0 or x > 1 for x in scores.values()):
        raise ValueError("Invalid NLI scores")
    if not math.isclose(sum(scores.values()), 1.0, abs_tol=0.001):
        raise ValueError("NLI scores must sum to one")
    ranked = sorted(scores, key=scores.get, reverse=True)
    best, second = ranked[:2]
    score = scores[best]
    label = best if score >= SCORE_THRESHOLD and score - scores[second] >= MIN_MARGIN else "uncertain"
    return label, score


def analyze(transcript: str, summary: str, backend: SemanticBackend) -> list[dict]:
    source, claims = split_spans(transcript), split_spans(summary)
    if not source or not claims:
        raise SemanticInputLimit("Both texts need at least one span")
    if len(source) > MAX_SOURCE_SPANS or len(claims) > MAX_CLAIM_SPANS or any(
        len(span.text) > MAX_SPAN_CHARS for span in source + claims
    ):
        raise SemanticInputLimit("Semantic span limits exceeded")

    vectors = [_normalize(row) for row in backend.embed([span.text for span in source + claims])]
    if len(vectors) != len(source) + len(claims):
        raise ValueError("Unexpected embedding count")
    candidates = []
    pairs = []
    for claim_index, claim in enumerate(claims):
        similarities = [
            (_cosine(vectors[source_index], vectors[len(source) + claim_index]), source_index)
            for source_index in range(len(source))
        ]
        selected = sorted(similarities, key=lambda value: (-value[0], value[1]))[:TOP_K]
        # Do not treat an unrelated passage as sufficient evidence.
        chosen = [(similarity, index) for similarity, index in selected if similarity >= MIN_SIMILARITY]
        candidates.append([(similarity, index, len(pairs) + offset) for offset, (similarity, index) in enumerate(chosen)])
        pairs.extend((source[index].text, claim.text) for similarity, index in chosen)

    scored = list(backend.score(pairs)) if pairs else []
    if len(scored) != len(pairs):
        raise ValueError("Unexpected NLI result count")
    results = []
    for claim, selected in zip(claims, candidates):
        evidence = []
        for similarity, index, score_index in selected:
            scores = scored[score_index]
            label, score = _decision(scores)
            evidence.append({
                **asdict(source[index]), "similarity": round(similarity, 4),
                "label": label, "score": round(score, 4),
                "scores": {key: round(value, 4) for key, value in scores.items()},
            })
        labels = {row["label"] for row in evidence}
        # Conflicting retrieved evidence cannot be resolved by taking a maximum.
        if "contradiction" in labels and "entailment" in labels:
            decision = "uncertain"
        elif "contradiction" in labels:
            decision = "contradiction"
        elif "entailment" in labels:
            decision = "entailment"
        elif labels == {"neutral"}:
            decision = "neutral"
        else:
            decision = "uncertain"
        results.append({**asdict(claim), "label": decision, "evidence": evidence})
    return results


class TransformerBackend:
    """CPU inference using Sentence Transformers retrieval and an NLI classifier."""

    def __init__(self, *, local_files_only: bool = True):
        import torch
        from sentence_transformers import SentenceTransformer
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.embedding = SentenceTransformer(
            EMBEDDING_MODEL, revision=EMBEDDING_REVISION, device="cpu",
            local_files_only=local_files_only, trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )
        self.tokenizer = AutoTokenizer.from_pretrained(
            NLI_MODEL, revision=NLI_REVISION, local_files_only=local_files_only,
            trust_remote_code=False,
        )
        self.model = AutoModelForSequenceClassification.from_pretrained(
            NLI_MODEL, revision=NLI_REVISION, local_files_only=local_files_only,
            trust_remote_code=False, use_safetensors=True,
        ).to("cpu").eval()
        self.labels = {int(index): label.lower() for index, label in self.model.config.id2label.items()}
        if set(self.labels.values()) != LABELS or len(self.labels) != 3:
            raise ValueError("Unexpected NLI model labels")

    def embed(self, texts: Sequence[str]) -> Sequence[Sequence[float]]:
        tokenized = self.embedding.tokenizer(list(texts), truncation=False, add_special_tokens=True)
        if any(len(ids) > self.embedding.max_seq_length for ids in tokenized["input_ids"]):
            raise SemanticInputLimit("Embedding input exceeds model token limit")
        return self.embedding.encode(
            list(texts), normalize_embeddings=True, batch_size=16,
            show_progress_bar=False, convert_to_numpy=True,
        ).tolist()

    def score(self, pairs: Sequence[tuple[str, str]]) -> Sequence[dict[str, float]]:
        results = []
        max_tokens = min(512, self.model.config.max_position_embeddings)
        for start in range(0, len(pairs), 8):
            batch = pairs[start:start + 8]
            premises, hypotheses = zip(*batch)
            raw = self.tokenizer(list(premises), list(hypotheses), truncation=False)
            if any(len(ids) > max_tokens for ids in raw["input_ids"]):
                raise SemanticInputLimit("NLI pair exceeds model token limit")
            tokens = self.tokenizer(
                list(premises), list(hypotheses), padding=True, truncation=False, return_tensors="pt",
            )
            with self.torch.inference_mode():
                values = self.torch.softmax(self.model(**tokens).logits, dim=-1).tolist()
            results.extend({self.labels[index]: float(score) for index, score in enumerate(row)} for row in values)
        return results


def enabled() -> bool:
    return os.getenv("CAREGUARD_SEMANTIC_ENABLED", "").lower() in {"1", "true", "yes"}


@lru_cache(maxsize=1)
def _get_backend() -> TransformerBackend:
    return TransformerBackend(local_files_only=True)


def backend_ready() -> bool:
    """True only after real local inference completed successfully."""
    return _BACKEND_WARM


def prepare_backend() -> bool:
    """Warm and validate cached weights with fixed synthetic text, never user input."""
    global _BACKEND_WARM
    try:
        with _MODEL_LOCK:
            analyze("Monthly check-in.", "Monthly check-in.", _get_backend())
        _BACKEND_WARM = True
    except Exception:
        _BACKEND_WARM = False
    return _BACKEND_WARM


def model_metadata() -> dict:
    return {
        "embedding_model": EMBEDDING_MODEL, "embedding_revision": EMBEDDING_REVISION,
        "nli_model": NLI_MODEL, "nli_revision": NLI_REVISION,
        "top_k": TOP_K, "min_similarity": MIN_SIMILARITY,
        "score_threshold": SCORE_THRESHOLD, "min_margin": MIN_MARGIN,
    }


def verify_hybrid(transcript: str, summary: str, backend: SemanticBackend | None = None) -> dict:
    """Keep baseline flags; add semantic review or abstain if unavailable."""
    global _BACKEND_WARM
    result = verify(transcript, summary)
    semantic = {"status": "unavailable", "claims": [], **model_metadata()}
    added = []
    if backend is None and not enabled():
        semantic["message"] = "Semantic verification is disabled on this server; rule checks ran."
        added.append("semantic_unavailable")
    else:
        try:
            # One inference at a time per process; no request data in logs or caches.
            with _MODEL_LOCK:
                claims = analyze(transcript, summary, backend if backend is not None else _get_backend())
            if backend is None:
                _BACKEND_WARM = True
            semantic.update(status="completed", claims=claims)
            labels = {claim["label"] for claim in claims}
            if "contradiction" in labels:
                added.append("semantic_contradiction")
            if "neutral" in labels:
                added.append("semantic_unverified")
            if "uncertain" in labels:
                added.append("semantic_uncertain")
        except SemanticInputLimit:
            semantic.update(status="input_limit", message="Semantic input exceeds supported limits; rule checks ran.")
            added.append("semantic_unavailable")
        except Exception:
            if backend is None:
                _BACKEND_WARM = False
            semantic["message"] = "Semantic models or inference are unavailable; rule checks ran."
            added.append("semantic_unavailable")
    result["review_reasons"].extend(added)
    result["review_required"] = bool(result["review_reasons"])
    if result["review_reasons"]:
        result["reason"] = result["review_reasons"][0]
    result["semantic"] = semantic
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prepare optional local CareGuard semantic models")
    parser.add_argument("--download", action="store_true", help="Explicitly download pinned model weights")
    args = parser.parse_args()
    if not args.download:
        parser.error("Pass --download to prepare models")
    TransformerBackend(local_files_only=False)
    print("Pinned semantic models prepared.")
