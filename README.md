# CareGuard AI

**Healthcare Call-Summary Verification API** · **Rule-based prototype v0.3.0**

[Live API documentation](https://careguard-ai-3ibv.onrender.com/docs) · [GitHub source](https://github.com/PushpaSamunuru/careguard-ai)

CareGuard AI is a Python and FastAPI prototype that compares call transcripts with AI-generated summaries, flags potential inconsistencies, and indicates when a human should review the result. It is designed as a *demonstration of verification and evaluation techniques* using synthetic examples.

> **Important:** This is a limited, rule-based prototype, **not** a clinically validated tool or medical device. It is not intended for clinical decisions or production processing of protected health information. Do not submit real patient data to the publicly accessible demo.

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

```text
Synthetic transcript + generated summary
                 |
                 v
         FastAPI POST /verify
                 |
                 v
           verify() logic
          /      |       \
   Classify   Symptoms   Symptom polarity
   call type   present    / negation
          \      |       /
                 v
     Review decision + reason
                 |
                 v
            JSON response
```

The verification logic lives in `src/careguard/core.py` and the HTTP interface in `src/careguard/api.py`. The app uses deterministic regular-expression matching; it does **not** call an LLM for its verification decisions.

## API endpoints

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/` | Service information |
| GET | `/health` | Basic health response |
| POST | `/verify` | Compare transcript and summary |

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
uvicorn careguard.api:app --reload
```

Open http://127.0.0.1:8000/docs.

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

**68 automated tests passed** locally. Regression test counts include the 27 dataset checks; these are not an additional independent benchmark. The edge cases were authored during development and all use one call category, so neither set establishes generalization, clinical reliability, or real-world effectiveness.

## Limitations and future work

- Fixed categories and a small symptom vocabulary.
- Regex-based polarity checks can fail with negation scope, paraphrases, multiple speakers, or complex sentences.
- Unknown categories are conservatively flagged for review.
- No independent benchmark, clinical validation, authentication, or production patient-data safeguards.
- Future improvements: independently authored diverse tests, stronger semantic verification and paraphrase coverage, an interactive synthetic-data review interface, and production safeguards. GitHub Actions runs the automated tests on pushes and pull requests targeting main.

## Project links

- **Live demo:** https://careguard-ai-3ibv.onrender.com/docs
- **Repository:** https://github.com/PushpaSamunuru/careguard-ai
- **Developer portfolio:** https://pushpasamunuru.com/
