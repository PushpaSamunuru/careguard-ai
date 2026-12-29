# CareGuard AI v1.0 — portfolio release candidate

CareGuard compares synthetic healthcare-related call transcripts with generated summaries, flags potential factual-support issues, and exposes candidate evidence for human review. The version number marks a portfolio milestone, **not** clinical readiness, a safety certification, or production patient-data approval.

## Capabilities

- Python/FastAPI single and batch verification, validated requests, rule evidence with source offsets.
- Optional offline CPU semantic NLP: MiniLM retrieval and DeBERTa NLI; explicit review on unavailable, busy, or over-limit inference.
- Browser review workspaces with evidence, review filters, stale-result invalidation and JSON export.
- Separate container targets, readiness/liveness endpoints, content-free logs and Prometheus metrics.
- Frozen, reproducible synthetic evaluation with a release-gate report for each Docker target.

## Evaluation evidence and caveats

The existing [240-case paired benchmark](../reports/challenge_report.md) was measured at v0.6 with actual cached models. It contains 120 unique transcripts, each with two summaries, across 24 scenario families. These are correlated developer-authored examples, not independent clinical data.

| Metric | Rules | Hybrid NLP |
| --- | ---: | ---: |
| Accuracy | 53.75% | 81.25% |
| Recall | 19.17% | 94.17% |
| F1 | 0.293 | 0.834 |
| False negatives | 97 | 7 |
| False positives | 14 | 38 |

Hybrid identified 90 additional changed summaries while generating 24 additional review flags on supported summaries. The false negatives include temporal, speaker, and correction errors. This tradeoff is why a review flag is not a medical determination, and a lack of flags is not proof of accuracy.

## Release regression gate

Each container CI job sends the frozen cases to the running `/verify/batch` endpoint in groups of ten. All 240 responses must be ordered and complete, and response totals must match individual flags.

- **Rules:** all 240 review decisions must match the committed rule baseline.
- **Hybrid:** every item must complete real semantic inference, none of the frozen rule flags may be lost, and accuracy must be at least 0.78, precision 0.70, recall 0.90, and F1 0.80.
- The hybrid thresholds are deliberately stated engineering tolerances below the recorded baseline, not clinical targets. Per-case changes from the baseline are retained in the CI artifact for review, even if the floors pass.
- A complete evaluation produces a content-free JSON summary with dataset hash, metrics, drift case IDs, and pass/fail. An incomplete evaluation fails rather than presenting partial results as a successful benchmark.

Run against a locally started instance, from the repository root:

```bash
python -m ci.release_gate --mode rules --output gate-rules.json
# With a separately started, ready hybrid-enabled server:
python -m ci.release_gate --mode hybrid --output gate-hybrid.json
```

CI uploads the two JSON gate reports as workflow artifacts. Re-running the release gate measures the running service; it does not replace the detailed historical evaluation report.

## Release checklist

1. Open the v1.0 pull request and wait for Python, browser, rules container and hybrid container checks.
2. Review both evaluation artifacts, including any changed case IDs.
3. Merge the release candidate. Create the v1.0.0 tag/release from the verified main commit if desired.
4. Deploy the lightweight rules image or Python app to the existing Render demo. Hybrid requires sufficient CPU, memory and preloaded weights.
5. Verify the deployed root reports version 1.0.0, both dashboards load, and only synthetic demo inputs are used. Check readiness and metrics access as appropriate.

No tag, GitHub release, or hosting change is implied by opening a pull request. No real patient information should be submitted to the demo.

## Portfolio description

CareGuard AI is a healthcare-related summary verification prototype featuring deterministic rules, optional offline transformer retrieval/NLI, FastAPI batch processing, review dashboards, Docker, CI and Prometheus monitoring. On a 240-case developer-authored synthetic challenge, hybrid verification achieved 94.17% recall and 0.834 F1, with 7 false negatives and 38 false positives. The system is not clinically validated.
