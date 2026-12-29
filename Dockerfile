# syntax=docker/dockerfile:1
FROM python:3.11-slim-bookworm AS builder
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"
WORKDIR /build
RUN python -m venv /opt/venv
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m pip install --no-cache-dir .

FROM builder AS hybrid-builder
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
ENV HF_HOME=/opt/models HF_HUB_DISABLE_XET=1 HF_HUB_DISABLE_TELEMETRY=1 \
    OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
# CPU-only, tested version; keep CUDA dependencies out of the image.
RUN python -m pip install --no-cache-dir torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu \
    && python -m pip install --no-cache-dir ".[semantic]" \
    && python -m careguard.semantic --download

FROM python:3.11-slim-bookworm AS runtime
ENV VIRTUAL_ENV=/opt/venv
ENV PATH="/opt/venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PORT=8000 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 TOKENIZERS_PARALLELISM=false
RUN groupadd --gid 10001 careguard \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin careguard
WORKDIR /home/careguard
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8000')+'/ready',timeout=4).close()"]
# One worker: Prometheus registry and model cache are process-local.
CMD ["sh", "-c", "exec uvicorn careguard.api:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-access-log"]

FROM runtime AS hybrid
USER root
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
USER 10001:10001
COPY --from=hybrid-builder /opt/venv /opt/venv
COPY --from=hybrid-builder --chown=10001:10001 /opt/models /opt/models
ENV CAREGUARD_SEMANTIC_ENABLED=1 HF_HOME=/opt/models \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1

# The final/default target does not include model weights or PyTorch.
FROM runtime AS rules
COPY --from=builder /opt/venv /opt/venv
ENV CAREGUARD_SEMANTIC_ENABLED=0
