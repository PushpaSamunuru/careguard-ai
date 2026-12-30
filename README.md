# CareGuard AI

**Healthcare Call-Summary Verification Workspace & API** · **Rule-based + optional semantic NLP portfolio prototype v1.0.0**

[Live API documentation](https://careguard-ai-3ibv.onrender.com/docs) · [GitHub source](https://github.com/PushpaSamunuru/careguard-ai)

CareGuard AI is a Python and FastAPI prototype that compares call transcripts with AI-generated summaries, flags potential inconsistencies, and indicates when a human should review the result. It is designed as a *demonstration of verification and evaluation techniques* using synthetic examples.

> **Important:** This is a limited, rule-based prototype, **not** a clinically validated tool or medical device. It is not intended for clinical decisions or production processing of protected health information. Do not submit real patient data to the publicly accessible demo.

## v1.0 — reproducible portfolio release candidate

The [release guide](docs/release-v1.0.md) summarizes the architecture, honest benchmark results, limitations and release checklist. Container CI now runs all **240 frozen synthetic cases through the live batch API** after startup. Rules decisions must match the committed baseline; hybrid inference must be complete, preserve frozen rule flags, and satisfy explicit regression floors. CI uploads JSON gate reports for both engines. These checks measure regression on a developer-authored dataset, not clinical validity.

```bash
python -m ci.release_gate --mode rules --output gate-rules.json
# Use --mode hybrid only with the hybrid service enabled and ready.
```

The release candidate version does not imply a tagged or deployed release; verify the running service's version at `/`.

## Interactive review workspace

V0.4 adds a responsive browser interface, served by the same FastAPI app at **`/dashboard`**. Start the app locally and visit http://127.0.0.1:8000/dashboard. The hosted dashboard uses the same path when the corresponding version is deployed to Render.

- Edit side-by-side synthetic transcript and summary inputs.
- Choose a synthetic example covering contradiction, unsupported claims, ambiguity, category mismatch, or no rule-based flags.
- Run the actual `POST /verify` endpoint; results are not hard-coded in the interface.
- Inspect human-review findings, categories, and source-offset highlights.
- Expand the raw API response or export the synthetic input and verification result as JSON.
- Edits invalidate old results and disable export until the next verification succeeds.

The dashboard does not persist inputs or reports in browser storage, and it makes no third-party requests. Exported reports contain both input texts. Do not enter or export real patient data. The default backend remains a limited rule-based prototype. Hybrid NLP is optional and explicitly disabled by default.

## v0.9 — interactive batch review workspace

Open [the local batch workspace](http://127.0.0.1:8000/dashboard/batch) or use the **Batch review** navigation link. Add or remove synthetic call pairs, load three demo pairs, choose the engine, run the actual batch API, view aggregate review counts, filter flagged cases, inspect each original text and full API evidence, and export the entire verified batch. All input and result state is in memory; edits, case changes and engine changes invalidate results and abort the browser request. Export includes source text and all results, regardless of filter. There is no server-side history, persistence, authentication, or clinical validation.

The browser smoke suite exercises real API integration, literal text handling, filtered exports, stale responses, retries, validation, and mobile layout. The existing single-summary workspace remains available.

## v0.8 — batch verification

Use `POST /verify/batch` to review multiple synthetic transcript/summary pairs with a single request. The response preserves input order, returns the complete ordinary verification result for every item, and reports the total, number requiring review, number not flagged, and number with incomplete semantic analysis. The batch-wide mode defaults to rules; hybrid uses the existing optional offline models and fail-closed fallback.

```json
{
  "mode": "rules",
  "items": [
    {"transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. No fever."},
    {"transcript": "Monthly check-in. No fever.", "summary": "Monthly check-in. Caller has fever."}
  ]
}
```

Submit via Swagger at `/docs` or a local HTTP client. This example returns `total: 2`, `review_required: 1`, `not_flagged: 1`, and `semantic_incomplete: 0`. Each `results` entry has a zero-based `index` and the full `result`. There is no input persistence or background job queue. The API does not return a successful partial batch after an unexpected execution error.

Limits: 1–10 items, up to 20,000 characters per text, at most 80,000 combined text characters; validation occurs before any inference. Items are processed sequentially using the same per-item concurrency guard and monitoring as `/verify`. Busy or unavailable hybrid cases explicitly require review. These application-level limits do not replace reverse-proxy body-size, authentication or rate limits for a shared deployment. Do not send real patient information; returned evidence may contain source text. A not-flagged item is not guaranteed factually correct.

## v0.7 — containerization, readiness and monitoring

CareGuard now includes two Docker build targets (lightweight rules and offline CPU hybrid), a local Prometheus Compose stack, separate health/readiness probes, bounded request and inference metrics, content-free JSON event logging, a single hybrid request slot with explicit busy fallback, and optional bearer protection for metrics.

See the [deployment and monitoring guide](docs/deployment.md) for architecture, Docker and Compose commands, PromQL, alert rules, hosting advice and resource limits. The existing rule-only API stays compatible. Container CI builds both targets and runs service smoke tests; it does not perform production deployment.

## v0.6 — advanced synthetic challenge evaluation

A fixed **240-case challenge** covers 120 distinct synthetic transcripts, each paired with a factually supported and a deliberately changed summary. There are 24 scenario families: temporal and quantity changes, negation, conditional and quoted statements, speaker attribution, explicit corrections, cross-sentence evidence, administrative tasks, and more. The dataset was frozen before real offline inference; model weights and thresholds were not changed.

| Review-flag metric | Rules | Hybrid NLP |
| --- | ---: | ---: |
| Correct cases | 129/240 | 195/240 |
| Accuracy | 53.75% | 81.25% |
| Precision | 62.16% | 74.83% |
| Recall | 19.17% | 94.17% |
| F1 | 0.293 | 0.834 |
| False positives (supported summaries flagged) | 14 | 38 |
| False negatives (changed summaries missed) | 97 | 7 |
| Both members of pair correct | 11/120 | 78/120 |

The hybrid system detected 90 additional changed summaries and added 24 review flags on supported summaries. It did not remove any rule flags. Hybrid warmed median CPU inference was about 182 ms; P95 was about 269 ms on the recorded two-thread run. These are local in-process measurements, not deployment guarantees.

**Read the [full evaluation report](reports/challenge_report.md)** for confusion matrices, 24-family breakdown, category results, all seven missed changes, examples of unnecessary review flags, detailed timing and limitations. The [paired dataset](data/challenge_pairs.tsv), [per-case predictions](reports/challenge_predictions.jsonl) and [metrics JSON](reports/challenge_metrics.json) are included.

The labels concern factual support, not clinical safety. Intentional operational abstention can count as a false positive here. The pairs are correlated, balanced, and developer-authored, not independent clinical examples; these metrics do not establish real-world reliability. Speaker attribution, correction handling, and temporal semantics remain concrete failure modes.

Reproduce with the cached models using:

```bash
python evaluate_challenge.py --threads 2
python build_challenge_report.py
```

## Optional hybrid NLP verification

**Pipeline:** split the summary into approximate sentence-level claims; retrieve up to three transcript sentences using normalized embedding cosine similarity; use directional NLI with the transcript as premise and summary as hypothesis; preserve all rule flags and add semantic review reasons.

Pretrained models (pinned revisions in `src/careguard/semantic.py`):

- [Sentence Transformers all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2): embedding retrieval.
- [DeBERTa v3 xsmall NLI cross-encoder](https://huggingface.co/cross-encoder/nli-deberta-v3-xsmall): entailment, contradiction and neutral scores.

The local CPU inference path uses safe tensors, disables remote model code, and loads cached weights only during requests. Weak, conflicting or missing evidence triggers uncertainty; hybrid model failures or disabled configuration explicitly require review rather than silently passing. The policy uses a cosine threshold of 0.25, NLI score threshold of 0.80, and margin of 0.15. These are experimental thresholds, not calibrated confidence guarantees. The pipeline rejects over-limit spans/token pairs instead of silently truncating. It is limited to 48 transcript spans, 12 summary spans, and 600 characters per span, plus each model's token limit.

### Enable hybrid locally (optional)

Run the existing installation first. On CPU, the tested PyTorch version is 2.9.1. The semantic extra caps PyTorch below 2.10 for compatibility with the selected NLI implementation.

```bash
python -m pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu
python -m pip install -e ".[dev,semantic]"
python -m careguard.semantic --download
```

Explicit model preparation requires internet access and downloads roughly 374 MB of model weights, plus tokenizers and dependencies. The models are then cached locally; no user input is sent to a model hosting API. Ensure the target server has enough memory and CPU for two models. Keep the lightweight rule-only deployment if resources are insufficient.

**Linux/macOS:**

```bash
export CAREGUARD_SEMANTIC_ENABLED=1
export HF_HUB_OFFLINE=1
export TRANSFORMERS_OFFLINE=1
uvicorn careguard.api:app --host 127.0.0.1 --port 8000
```

**Windows PowerShell:**

```powershell
$env:CAREGUARD_SEMANTIC_ENABLED="1"
$env:HF_HUB_OFFLINE="1"
$env:TRANSFORMERS_OFFLINE="1"
uvicorn careguard.api:app --host 127.0.0.1 --port 8000
```

Choose **Hybrid NLP** in the dashboard and try "Changed visit day (NLP)". Rule mode remains the default, and existing API clients are unchanged. To request hybrid verification explicitly:

```json
{
  "transcript": "Monthly check-in. The caller will visit on Tuesday, not Friday.",
  "summary": "Monthly check-in. The caller will visit on Friday.",
  "mode": "hybrid"
}
```

The hybrid response includes a `semantic` object with status, model identifiers/revisions, thresholds, per-sentence labels, exact source offsets, candidate cosine similarities and NLI scores. The original rule fields remain present. `semantic_unavailable` indicates that the requested transformer analysis did not complete.

### Earlier 16-case model smoke benchmark (v0.5)

```bash
python evaluate_semantic.py --output data/semantic_benchmark_results.json
```

Actual offline CPU model inference on 16 developer-authored synthetic cases (10 require review and 6 do not):

| Review flag metric | Rules only | Hybrid NLP |
| --- | --- | --- |
| Correct cases | 7/16 | 16/16 |
| Precision | 1/1 | 10/10 |
| Recall | 1/10 | 10/10 |
| F1 | 0.182 | 1.000 |

Per-case results are in [semantic_benchmark_results.json](data/semantic_benchmark_results.json). The comparison targets limitations of the symptom-based rules, such as changed appointment dates and invented administrative details. It evaluates **binary review flags**, not the accuracy of every semantic label. The dataset was authored during development; these results do not establish generalization or clinical performance. A larger independent benchmark with complex/multispeaker cases and error analysis is still needed.

## What it checks

- **Call classification:** identifies `monthly_check_in`, `agency_call`, `patient_inquiry`, or `other` using phrase patterns.
- **Category mismatch:** flags cases where the generated summary names a different recognized call category.
- **Unsupported symptom mentions:** detects selected symptoms present in the summary but not mentioned in the transcript.
- **Contradictory symptom mentions:** compares simple positive/negative status for selected symptoms, such as *denies chest pain* vs. *reported chest pain*.
- **Ambiguity detection:** flags mixed polarity and selected question, history, conditional, and other-person patterns for review.
- **Evidence:** returns matched symptom spans, heuristic status, and source offsets for both texts.
- **Human-review flag:** returns `review_required`, the primary `reason`, and all `review_reasons`.

The current symptom vocabulary covers chest pain, shortness of breath, fever, dizziness, and headache. Negation uses limited text patterns with sentence and contrast boundaries; complex context, speaker attribution, phrasing, and clinical meaning are **not** reliably handled. A result without flagged issues is not proof that a summary is correct.

## Try the live API

**Swagger UI:** https://careguard-ai-3ibv.onrender.com/docs

Open **POST /verify**, select **Try it out**, paste this synthetic request, then click **Execute**:

```json
{
  "transcript": "The caller denies having chest pain.",
  "summary": "The caller reported chest pain."
}
```

Example legacy v0.2 response (the existing hosted demo may still return this shape until v0.3 is deployed):

```json
{
  "transcript_category": "other",
  "summary_category": "other",
  "category_mismatch": false,
  "unsupported_claims": [],
  "contradicted_claims": ["chest_pain"],
  "review_required": true,
  "reason": "contradicted_claims"
}
```

A matching summary of the same statement produces `contradicted_claims: []`, but may still require review because the call category is `other` and evidence is insufficient for category classification.

> The public Render free-tier instance may sleep when idle, so the first request can be slow.

## v0.3 response additions

The original response fields remain available. The new version also returns:

| Field | Meaning |
| --- | --- |
| `ambiguous_claims` | Known symptom concepts with uncertain or mixed mentions in either input |
| `review_reasons` | All detected review reasons, in priority order; empty when none are detected |
| `claim_evidence` | Separate transcript and summary arrays of matches, each with `claim`, `status`, `start`, `end`, and `text` |

Offsets use zero-based Python string indices with an exclusive end, pointing to the original input (including whitespace). Status is a heuristic label: `positive`, `negative`, or `uncertain` for an individual mention. Multiple conflicting labels aggregate to mixed and trigger review. Evidence identifies matched words, not proof of the claim's truth. Blank, whitespace-only, and over-20,000-character input fields are rejected with HTTP 422.

## Architecture

### Verification pipeline

```mermaid
flowchart TD
    INPUT["Synthetic call transcript and AI summary"]
    UI["Review dashboard or batch workspace"]
    API["FastAPI: /verify and /verify/batch"]
    VAL["Validate inputs and select verification mode"]
    RULES["Deterministic rules: call type, symptoms, negation"]
    MODE{"Hybrid requested?"}
    READY{"Model available and input supported?"}
    RET["MiniLM: retrieve candidate evidence"]
    NLI["DeBERTa NLI: assess factual support"]
    FALLBACK["Preserve rule findings and require human review"]
    MERGE["Combine rule findings and optional semantic findings"]
    RESULT["Review decision, reasons and evidence offsets"]
    OUT["JSON response, review dashboard and export"]
    METRICS["Content-free logs and Prometheus metrics"]

    INPUT --> UI --> API --> VAL --> RULES --> MODE
    MODE -->|No| MERGE
    MODE -->|Yes| READY
    READY -->|Yes| RET --> NLI --> MERGE
    READY -->|No / busy / failure| FALLBACK --> MERGE
    NLI -->|Inference failure| FALLBACK
    MERGE --> RESULT --> OUT
    API -.-> METRICS
    RESULT -.-> METRICS

    classDef input fill:#e0f2fe,stroke:#0369a1,color:#0c4a6e
    classDef service fill:#ede9fe,stroke:#7c3aed,color:#3b0764
    classDef model fill:#ccfbf1,stroke:#0f766e,color:#134e4a
    classDef warning fill:#fef3c7,stroke:#b45309,color:#78350f
    classDef output fill:#dcfce7,stroke:#15803d,color:#14532d
    classDef telemetry fill:#f1f5f9,stroke:#64748b,color:#334155
    class INPUT,UI input
    class API,VAL,RULES,MODE,READY service
    class RET,NLI model
    class FALLBACK warning
    class MERGE,RESULT,OUT output
    class METRICS telemetry
```

Every verification preserves deterministic rule flags. Optional hybrid inference retrieves candidate transcript evidence using MiniLM and evaluates sentence-level factual support with DeBERTa NLI. If inference is unavailable, busy, exceeds its input limits, or fails, the API preserves rule findings and explicitly requires review. An unflagged result does not establish factual accuracy.

The HTTP interface lives in `src/careguard/api.py`, deterministic checks in `src/careguard/core.py`, and the optional model pipeline in `src/careguard/semantic.py`. Batch requests run the same pipeline for each validated pair and aggregate review counts. No generative LLM or paid model API is required.

### Deployment and evaluation

```mermaid
flowchart LR
    REPO["GitHub repository"]
    CI["GitHub Actions"]
    TEST["Python and Chromium tests"]
    RULES["Rules Docker container"]
    HYBRID["Offline hybrid Docker container"]
    GATE["240-case synthetic API regression gates"]
    ARTIFACT["CI benchmark reports"]
    RENDER["Render public demo: rules mode"]

    REPO --> CI
    CI --> TEST
    CI --> RULES --> GATE
    CI --> HYBRID --> GATE
    GATE --> ARTIFACT
    REPO -->|Merged main| RENDER
```

Both container modes are evaluated in CI; the current hosted Render demo uses the lightweight rules mode. See the [v1.0 release guide](docs/release-v1.0.md) and [benchmark report](reports/challenge_report.md) for performance and limitations.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Service information |
| GET | `/health` | Liveness response |
| GET | `/ready` | Readiness (503 when configured semantic engine is not ready) |
| GET | `/metrics` | Prometheus text metrics |
| GET | `/dashboard` | Interactive synthetic-data workspace |
| GET | `/dashboard/batch` | Interactive batch verification and review |
| POST | `/verify` | Compare transcript and summary; optional `mode: "hybrid"` |
| POST | `/verify/batch` | Verify 1–10 synthetic pairs, with aggregate review counts |
| GET | `/semantic/status` | Whether semantic mode is configured on this process |

## Run locally

Requires **Python 3.11+**.

```bash
git clone https://github.com/PushpaSamunuru/careguard-ai.git
cd careguard-ai
python -m venv .venv
```

Activate the environment:

**Windows PowerShell**
```powershell
.\.venv\Scripts\Activate.ps1
```

**macOS / Linux**
```bash
source .venv/bin/activate
```

Install dependencies and launch the API:

```bash
python -m pip install -e ".[dev]"
uvicorn careguard.api:app --reload --no-access-log
```

Open http://127.0.0.1:8000/dashboard for the workspace or http://127.0.0.1:8000/docs for Swagger.

## Tests and evaluation

```bash
python -m pytest -q
python evaluate.py
```

The repository includes original unit tests, new polarity/evidence and API-validation tests, and parameterized synthetic regressions. Run the separate edge-case evaluation:

```bash
python evaluate.py --dataset data/edge_cases.jsonl
```

Local v0.3 verification:

| Synthetic regression set | Case checks | Category accuracy | Review precision | Review recall |
| --- | --- | --- | --- | --- |
| Original | 13/13 | 13/13 | 5/5 | 5/5 |
| Edge cases | 14/14 | 14/14 | 11/11 | 11/11 |

**125 automated tests passed** locally in v0.9, up from 123 in v0.8. Batch tests cover ordered results, review totals, validation boundaries, content-free errors, explicit hybrid fallback and bounded telemetry. Native rules and real offline hybrid service smoke tests and the real hybrid browser smoke test passed. Prometheus 3.5.0 successfully scraped the local service, and promtool validated the config (local target/path substitution) and all four alerts. The Docker image build and Compose execution require Docker-enabled CI; they were not run locally. The challenge tests verify dataset balance, pair identity, metric calculations, and report consistency; the 240-case model evaluation is run separately. Semantic orchestration unit tests use deterministic test doubles; the separate 16-case benchmark above runs real pretrained models. The suite also covers dashboard routing, static assets, and service-link coverage. Regression test counts include the 27 dataset checks; these are not an additional independent benchmark. The edge cases were authored during development and all use one call category, so neither set establishes generalization, clinical reliability, or real-world effectiveness.

### Browser smoke test (optional)

With the API running locally:

```bash
python -m pip install -e ".[browser]"
python -m playwright install chromium
python tests/browser_smoke.py --url http://127.0.0.1:8000
python tests/browser_batch_smoke.py --url http://127.0.0.1:8000
```

The smoke script exercises five rule scenarios, the hybrid NLP case (or explicit unavailable fallback), source highlighting (including Unicode offsets), JSON export, stale-result invalidation, error recovery and mobile layout. For a server configured with cached models, add `--hybrid` to check real model inference.

## Limitations and future work

- Fixed categories and a small symptom vocabulary.
- Regex-based polarity checks can fail with negation scope, paraphrases, multiple speakers, or complex sentences.
- Unknown categories are conservatively flagged for review.
- No independent benchmark, clinical validation, authentication, or production patient-data safeguards.
- Future improvements: improve speaker attribution, temporal state and correction handling on new datasets; obtain independently authored evaluation cases, deployment monitoring, and production safeguards. GitHub Actions runs the automated tests on pushes and pull requests targeting main.

## Project links

- **Live demo:** https://careguard-ai-3ibv.onrender.com/docs
- **Repository:** https://github.com/PushpaSamunuru/careguard-ai
- **Developer portfolio:** https://pushpasamunuru.com/
