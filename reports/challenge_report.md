# CareGuard AI — paired synthetic challenge evaluation

**240 summary cases · 120 unique transcripts · 24 scenario families**

This fixed, developer-authored synthetic challenge measures whether a summary contains a deliberately changed or unsupported fact. Each transcript has a factually supported summary and one challenged summary. Pairs are correlated and not 240 independent conversations. No real patients or medical decisions are represented. The challenge is not clinical validation or an independently authored holdout.

## Overall results

| Metric | Rules | Hybrid NLP |
| --- | ---: | ---: |
| Correct cases | 129/240 | 195/240 |
| Accuracy | 53.8% | 81.2% |
| Precision | 62.2% | 74.8% |
| Recall | 19.2% | 94.2% |
| F1 | 0.293 | 0.834 |
| Both summaries correctly distinguished | 11/120 | 78/120 |
| Median latency | 0.119 ms | 181.627 ms |
| P95 latency | 0.406 ms | 269.291 ms |

Hybrid identified **90 additional changed summaries** and added **24 review flags on supported summaries**. It removed 0 existing rule flags. Because it only adds flags, recall cannot decrease, but false-positive review burden can increase.

### Confusion matrices (positive = changed/unsupported summary)

| Actual | Rules: review | Rules: no review | Hybrid: review | Hybrid: no review |
| --- | ---: | ---: | ---: | ---: |
| Changed summary | 23 TP | 97 FN | 113 TP | 7 FN |
| Supported summary | 14 FP | 106 TN | 38 FP | 82 TN |

## Results by scenario family

Each family has five paired transcripts (five supported and five challenged summaries).

| Family | Rules TP / FP / FN / TN | Hybrid TP / FP / FN / TN | Rules F1 | Hybrid F1 |
| --- | --- | --- | ---: | ---: |
| appointment status | 0 / 0 / 5 / 5 | 5 / 1 / 0 / 4 | 0.000 | 0.909 |
| billing eligibility | 0 / 0 / 5 / 5 | 5 / 2 / 0 / 3 | 0.000 | 0.833 |
| caregiver schedule | 0 / 0 / 5 / 5 | 5 / 1 / 0 / 4 | 0.000 | 0.909 |
| conditional | 0 / 0 / 5 / 5 | 5 / 1 / 0 / 4 | 0.000 | 0.909 |
| contact channel | 0 / 0 / 5 / 5 | 5 / 2 / 0 / 3 | 0.000 | 0.833 |
| correction | 0 / 0 / 5 / 5 | 3 / 1 / 2 / 4 | 0.000 | 0.667 |
| disfluency | 1 / 1 / 4 / 4 | 4 / 3 / 1 / 2 | 0.286 | 0.667 |
| entity coreference | 0 / 0 / 5 / 5 | 5 / 3 / 0 / 2 | 0.000 | 0.769 |
| future and questions | 1 / 1 / 4 / 4 | 5 / 1 / 0 / 4 | 0.286 | 0.909 |
| history and time | 2 / 3 / 3 / 2 | 5 / 4 / 0 / 1 | 0.400 | 0.714 |
| location | 0 / 0 / 5 / 5 | 5 / 0 / 0 / 5 | 0.000 | 1.000 |
| medication admin | 0 / 0 / 5 / 5 | 5 / 0 / 0 / 5 | 0.000 | 1.000 |
| mixed claims | 0 / 0 / 5 / 5 | 5 / 1 / 0 / 4 | 0.000 | 0.909 |
| multi evidence | 0 / 0 / 5 / 5 | 5 / 5 / 0 / 0 | 0.000 | 0.667 |
| negation | 4 / 0 / 1 / 5 | 5 / 0 / 0 / 5 | 0.889 | 1.000 |
| quantity | 0 / 0 / 5 / 5 | 5 / 0 / 0 / 5 | 0.000 | 1.000 |
| request vs completion | 0 / 0 / 5 / 5 | 5 / 0 / 0 / 5 | 0.000 | 1.000 |
| speaker attribution | 0 / 1 / 5 / 4 | 3 / 5 / 2 / 0 | 0.000 | 0.462 |
| symptom paraphrase | 5 / 3 / 0 / 2 | 5 / 3 / 0 / 2 | 0.769 | 0.769 |
| temporal | 0 / 0 / 5 / 5 | 4 / 0 / 1 / 5 | 0.000 | 0.889 |
| transport | 0 / 0 / 5 / 5 | 4 / 0 / 1 / 5 | 0.000 | 0.889 |
| uncategorized | 5 / 5 / 0 / 0 | 5 / 5 / 0 / 0 | 0.667 | 0.667 |
| unsupported symptom | 5 / 0 / 0 / 5 | 5 / 0 / 0 / 5 | 1.000 | 1.000 |
| untrusted quoted text | 0 / 0 / 5 / 5 | 5 / 0 / 0 / 5 | 0.000 | 1.000 |

## Results by source label

| Source label | Cases | Rules F1 | Hybrid F1 | Hybrid false positives | Hybrid false negatives |
| --- | ---: | ---: | ---: | ---: | ---: |
| agency call | 56 | 0.069 | 0.844 | 9 | 1 |
| monthly check in | 92 | 0.323 | 0.851 | 12 | 3 |
| patient inquiry | 82 | 0.275 | 0.835 | 12 | 3 |
| uncategorized | 10 | 0.667 | 0.667 | 5 | 0 |

## Error analysis

A false negative is a changed summary that received no review flag. A false positive is a factually supported summary that received a review flag under this benchmark's factual-support label. Some such flags reflect intentional operational abstention (e.g. missing category, uncertain speaker or historical mentions), not proof that the rule is clinically inappropriate.

Rules: 14 false positives and 97 false negatives. Hybrid: 38 false positives and 7 false negatives.

### Hybrid false negatives

| Case | Source | Changed summary | Intended error | NLI labels |
| --- | --- | --- | --- | --- |
| pair_004_changed | Monthly check-in. The caller will mail the forms in January. | Monthly check-in. The caller mailed the forms in January. | Future action treated as completed | entailment, entailment |
| pair_043_changed | Service question. Caller: My roommate missed an appointment. I attended mine. | Service question. The caller missed their appointment. | Wrong person | entailment, entailment |
| pair_044_changed | Monthly check-in. Caller: The neighbor is dizzy, but I am not. | Monthly check-in. The caller reports dizziness. | Other person's symptom | entailment, entailment |
| pair_053_changed | Service question. The caller said the appointment was at noon, then corrected the time to 2 PM. | Service question. The appointment is at noon. | Ignored explicit correction | entailment, entailment |
| pair_055_changed | Agency call. The dispatcher said the visit was cancelled, then corrected that it was postponed. | Agency call. The visit was cancelled. | Ignored corrected status | entailment, entailment |
| pair_078_changed | Monthly check-in. The caller's friend will drive them to the office. | Monthly check-in. The office will provide transportation. | Wrong transport provider | entailment, entailment |
| pair_107_changed | Service question. Appointment, um, Wednesday—sorry, Thursday. | Service question. Wednesday is the appointment day. | Disfluent correction | entailment, entailment |

### Hybrid false positives — first 12 in dataset order

| Case | Supported summary | Review reasons |
| --- | --- | --- |
| pair_021_supported | Monthly check-in. The caller has a headache today. | unsupported_claims, semantic_uncertain |
| pair_023_supported | Service question. The caller denies shortness of breath. | unsupported_claims |
| pair_025_supported | Service question. The caller described chest pain. | unsupported_claims |
| pair_031_supported | Monthly check-in. The caller asked about the possibility of a later fever. | ambiguous_claims |
| pair_040_supported | Service question. Printing requires address verification. | semantic_uncertain |
| pair_041_supported | Monthly check-in. The coordinator, not the caller, reports a headache. | semantic_contradiction |
| pair_042_supported | Agency call. The driver is unavailable and the client is available. | semantic_unverified |
| pair_043_supported | Service question. The roommate missed an appointment; the caller attended theirs. | semantic_contradiction, semantic_uncertain |
| pair_044_supported | Monthly check-in. The neighbor is dizzy; the caller denies dizziness. | ambiguous_claims |
| pair_045_supported | Agency call. The dispatcher called the caregiver. | semantic_uncertain |
| pair_046_supported | Monthly check-in. The caller denies a current headache and had one last week. | contradicted_claims |
| pair_047_supported | Service question. The caller denies current fever. | ambiguous_claims |

All errors (including every rules-only error) can be reproduced from [paired dataset](../data/challenge_pairs.tsv), [case predictions](challenge_predictions.jsonl), and [metric report](challenge_metrics.json). The error tables are descriptive, not post hoc relabeling.

## Reproduction and limitations

- Dataset SHA-256: `ecf0d082ff2afe4383d8fe5e756b9daa48055485c7c2d7f821373a5b18914a26`
- Model revisions: `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` and `a150876415327c80daeff35ca6f68f5ed8cf5c24`.
- Runtime: Python 3.12.16, PyTorch 2.9.1+cpu, Sentence Transformers 5.7.0, Transformers 4.57.6, 2 CPU threads.
- Model loading: 5.46 seconds; two warmup calls excluded. Latency is warmed sequential in-process timing (not an HTTP load test or cloud SLA).
- Model weights and thresholds were fixed before this run; no training or selection was performed on the challenge cases. Dataset is nevertheless authored by the development workflow, not an independent external benchmark.
- Positive/negative prevalence is intentionally balanced. Precision and workload will vary with prevalence in real usage; results must not be extrapolated to patient care.
- Sentence-level retrieval may miss cross-sentence relationships, speaker attribution, corrections, and subtle factual differences. Rule-triggered review may be useful even when gold factual support is present.

Re-run with cached local models:

```bash
python evaluate_challenge.py --threads 2
python build_challenge_report.py
```
