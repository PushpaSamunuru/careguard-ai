# CareGuard AI v0.7 — deployment and monitoring

**Synthetic-data demonstration only.** Do not enter real patient data. Neither this container setup nor the model benchmark establishes clinical validation, HIPAA compliance, or production security.

## Architecture

```mermaid
flowchart LR
  U[Browser / API client] --> API[FastAPI single-worker service]
  API --> R[Rules baseline]
  API --> G{Hybrid requested?}
  G -->|No| R
  G -->|Enabled and available| E[Local MiniLM retrieval]
  E --> N[Local DeBERTa NLI]
  G -->|Busy or unavailable| F[Rules + review flag]
  R --> D[Review decision]
  N --> D
  F --> D
  API --> M[Bounded Prometheus metrics]
  API --> L[Content-free JSON events]
  P[Prometheus] -->|Scrape /metrics| M
```

The image targets share the same API and dashboard. The default rules target omits all transformer libraries and weights. The hybrid target includes CPU PyTorch, locally cached pinned models and inference dependencies. The service uses one worker for model memory and a process-local Prometheus registry; scale-out requires separate per-instance metrics and load balancing. Hybrid startup warms the model on fixed synthetic text before marking the model ready. A nonblocking single-inference slot avoids piling up expensive hybrid requests; crowded requests return rule evidence and an explicit `busy` human-review status.

## Docker (Linux containers)

Requires Docker with BuildKit and Docker Compose v2. Both image targets run as user/group 10001 and use an unprivileged port. Build the lightweight rules image:

```bash
docker build --target rules -t careguard:rules .
docker run --rm -p 127.0.0.1:8000:8000 careguard:rules
```

Open http://127.0.0.1:8000/dashboard. The unqualified Docker build selects the same rules target.

For actual CPU inference, stop the rules container and build the hybrid target:

```bash
docker build --target hybrid -t careguard:hybrid .
docker run --rm -p 127.0.0.1:8000:8000 careguard:hybrid
```

The hybrid build downloads the pinned model artifacts; expect hundreds of MB of weights plus CPU dependencies and adequate disk and memory. Inference runs offline inside the image. The Linux x86-64 CI matrix is the intended build target; other platforms are not yet validated. Model readiness is checked by the Docker health check. Startup may take longer than the rules image.

## Local monitoring stack

Rules engine + Prometheus:

```bash
docker compose up --build
```

For hybrid mode (Linux/macOS):

```bash
CAREGUARD_BUILD_TARGET=hybrid docker compose up --build
```

PowerShell:

```powershell
$env:CAREGUARD_BUILD_TARGET = "hybrid"
docker compose up --build
```

- App: http://127.0.0.1:8000/dashboard
- Prometheus: http://127.0.0.1:9090
- Prometheus targets: http://127.0.0.1:9090/targets
- Prometheus alerts: http://127.0.0.1:9090/alerts

Both published ports bind to local loopback. Prometheus scrapes the service over the internal Compose network every 15 seconds and retains metrics for seven days. The included demonstration alerts cover unavailable service, configured-but-unready semantics, verification 5xx errors and frequent hybrid fallback. No Alertmanager notification delivery is configured. Alert thresholds are illustrative rather than calibrated SLOs.

Stop with `docker compose down` (add `-v` only if you want to delete the local metrics volume).

## Health, readiness and observability

| Endpoint | Purpose |
| --- | --- |
| `GET /health` | Liveness (process answering) |
| `GET /ready` | 200 if rules mode is ready or the enabled hybrid model warmed successfully; 503 if configured hybrid is not ready |
| `GET /semantic/status` | Whether semantic mode is configured |
| `GET /metrics` | Prometheus text exposition |
| `POST /verify` | Rules or optional hybrid verification |

If models cannot be loaded, liveness remains healthy but readiness is 503. Rule checks can still run directly; requested hybrid checks fail closed into review. A subsequent successful local inference can restore model readiness. Failed input validation returns 422 without repeating submitted values. A `busy` semantic status is a retryable fallback, not a successful semantic inference.

### Example PromQL

Request rate by bounded route and status class:

```promql
sum by (route, status_class) (rate(careguard_http_requests_total[5m]))
```

95th percentile verification execution latency, seconds:

```promql
histogram_quantile(0.95, sum by (le, mode) (rate(careguard_verification_duration_seconds_bucket[5m])))
```

Verification results by engine mode, semantic status and review result:

```promql
sum by (mode, semantic_status, review) (rate(careguard_verifications_total[5m]))
```

Semantic model readiness:

```promql
careguard_semantic_ready
```

Metrics are process-local counters and histograms; they reset on restart. HTTP timing measures response construction (not complete streaming/download transfer). Verification timing includes rule checks plus requested semantic work. The benchmark's offline timings are measured separately and are not deployment guarantees.

Structured JSON events expose only fixed event names, bounded route and method labels, status, review decision, and duration. No raw request body, query string, client IP, headers, arbitrary exception message, model text or evidence is logged by application telemetry. Container startup disables Uvicorn access logs. Reverse proxies, hosting gateways and unrelated external logging systems must be configured separately.

By default, metrics are readable for the local demo. For shared hosting, set a strong `CAREGUARD_METRICS_TOKEN` **as a secret environment variable**, then configure the private scraper's bearer authorization using a secret file. Do not put credentials in this repository. Use private network access or an authenticated reverse proxy and TLS for public/shared deployment. This token protects only metrics; the synthetic demo verification endpoint is not an authenticated patient-data service.

## Render / other hosting

Do not replace existing hosting without testing the new image. Select the rules image (default target) if memory is constrained, including a lightweight free-tier demo. For Docker hosting, the entrypoint honors the host-supplied `PORT`; configure the health check path as `/ready`. For native Python hosting, install the package and use:

```bash
uvicorn careguard.api:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1 --no-access-log
```

For hybrid hosting, first allocate sufficient CPU and memory, prepare cached model artifacts as in the README, enable `CAREGUARD_SEMANTIC_ENABLED=1` and set offline model flags. Use readiness rather than liveness as the load balancer gate. The model is not downloaded on request.

## CI and local verification

GitHub Actions' Python test job runs the regular unit suite without model downloads. The new Container CI workflow builds both images, starts each with restricted capabilities, verifies the runtime user and exercises the real service (including semantic inference in the hybrid image). It also validates Compose and Prometheus configuration. It does not push images to a registry or automatically deploy to Render; those require an explicitly selected registry and host configuration.

The same service smoke script can run against a locally started native server:

```bash
python ci/smoke_service.py --mode rules
python ci/smoke_service.py --mode hybrid
```

Run each command against the matching service configuration. Local verification: 108 automated tests passed; both native service smoke modes and the hybrid browser smoke passed. A checksum-verified Prometheus 3.5.0 binary successfully scraped live rules-service counters, and promtool validated the config with local target/path substitutions and four alert rules. The container health check, Docker build and Compose stack still need a Docker-enabled host.
