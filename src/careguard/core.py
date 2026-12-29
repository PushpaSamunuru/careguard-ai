
import re

LABELS = ('monthly_check_in', 'agency_call', 'patient_inquiry', 'other')

PATTERNS = {
    'monthly_check_in': [
        r'\bmonthly (?:wellness )?check[ -]?in\b',
        r'\bmonthly follow[ -]?up\b',
        r'\bmonthly wellness call\b'
    ],
    'agency_call': [
        r'\bagency\b',
        r'\bcaregiver (?:schedule|shift)\b',
        r'\bstaffing\b'
    ],
    'patient_inquiry': [
        r'\bappointment\b',
        r'\bmedication question\b',
        r'\bservice question\b'
    ],
}

# Limited demonstration vocabulary.
# This is not a comprehensive medical terminology list.
CLAIM_PATTERNS = {
    'chest_pain': r'\bchest pain\b',
    'shortness_of_breath': r'\bshortness of breath\b',
    'fever': r'\bfever\b',
    'dizziness': r'\bdizz(?:y|iness)\b',
    'headache': r'\bheadache\b',
}


def classify(text: str) -> str:
    """Conservative baseline: abstain on ties or missing evidence."""
    counts = {
        label: sum(
            bool(re.search(p, text.lower()))
            for p in patterns
        )
        for label, patterns in PATTERNS.items()
    }

    best = max(counts.values(), default=0)

    winners = [
        label for label, count in counts.items()
        if count == best and count > 0
    ]

    return winners[0] if len(winners) == 1 else 'other'


def extract_claims(text: str) -> set[str]:
    """Find mentions of selected medical concepts."""
    return {
        claim
        for claim, pattern in CLAIM_PATTERNS.items()
        if re.search(pattern, text, re.IGNORECASE)
    }


def detect_unsupported_claims(
    transcript: str,
    summary: str
) -> list[str]:
    """
    Flag selected medical concepts mentioned in the summary
    but absent from the transcript.

    This checks mentions, not clinical meaning or negation.
    """
    transcript_claims = extract_claims(transcript)
    summary_claims = extract_claims(summary)

    return sorted(summary_claims - transcript_claims)
# Scope boundaries stop a negation from spilling into a new sentence,
# speaker turn (newline), or contrast clause.
_SCOPE_BOUNDARY = re.compile(r"[.!?;\n]|\b(?:but|however|although|yet|whereas)\b", re.I)
_SENTENCE = re.compile(r"[^.!?;\n]+[.!?;]?")
_CUE = re.compile(
    r"(?P<negative>\b(?:denies?|denied|no|without|not|negative\s+for)\b)"
    r"|(?P<positive>\b(?:reports?|reported|has|have|having|experiences?|experienced|"
    r"complains?\s+of|complained\s+of|positive\s+for)\b)", re.I
)
_UNCERTAIN = re.compile(
    r"\b(?:if|whether|possible|possibly|potential|suspected|maybe|might|may|could|"
    r"risk of|history of|previously|family history|used to|no longer|not only|not sure|unclear|"
    r"asked|asks|asking|question about|mother|father|daughter|son|spouse|"
    r"caregiver has|caregiver reports)\b", re.I
)
_POST_NEGATION = re.compile(
    r"^\s+(?:(?:is|was|were|are)\s+)?(?:denied|absent|not present|negative)\b", re.I
)


def extract_claim_evidence(text: str) -> list[dict]:
    """Return exact source offsets and heuristic polarity for known mentions.

    This is deliberately not clinical NLP: uncertain language is routed to
    review, and the limited patterns cannot resolve every speaker or context.
    """
    evidence = []
    for sentence in _SENTENCE.finditer(text):
        sentence_text = sentence.group()
        # Questions and conditional/history cues cannot establish current symptoms.
        uncertain_sentence = sentence_text.endswith("?") or bool(_UNCERTAIN.search(sentence_text))
        for claim, pattern in CLAIM_PATTERNS.items():
            for match in re.finditer(pattern, sentence_text, re.I):
                before = sentence_text[:match.start()]
                boundaries = list(_SCOPE_BOUNDARY.finditer(before))
                clause = before[boundaries[-1].end():] if boundaries else before
                # Explicit positive/negative cues override earlier cues in a clause.
                # A positive verb after a negation may be part of "denies having"
                # or "does not have"; preserve the negative cue in that construction.
                cues = list(_CUE.finditer(clause))
                status = "positive"
                if cues:
                    last = cues[-1]
                    status = last.lastgroup
                    if status == "positive" and len(cues) >= 2:
                        previous = cues[-2]
                        gap = clause[previous.end():last.start()]
                        if previous.lastgroup == "negative" and re.fullmatch(
                            r"\s*(?:that\s+)?(?:(?:he|she|they|the caller|the patient)\s*)?", gap, re.I
                        ):
                            status = "negative"
                if _POST_NEGATION.search(sentence_text[match.end():]):
                    status = "negative"
                if uncertain_sentence:
                    status = "uncertain"
                start = sentence.start() + match.start()
                end = sentence.start() + match.end()
                evidence.append({
                    "claim": claim, "status": status,
                    "start": start, "end": end, "text": text[start:end],
                })
    return sorted(evidence, key=lambda item: item["start"])


def _aggregate_statuses(evidence: list[dict]) -> dict[str, str]:
    grouped: dict[str, set[str]] = {}
    for item in evidence:
        grouped.setdefault(item["claim"], set()).add(item["status"])
    return {
        claim: next(iter(statuses)) if len(statuses) == 1 else "mixed"
        for claim, statuses in grouped.items()
    }


def extract_claim_statuses(text: str) -> dict[str, str]:
    """Identify selected mentions as positive, negative, uncertain or mixed."""
    return _aggregate_statuses(extract_claim_evidence(text))


def verify(transcript: str, summary: str) -> dict:
    transcript_label = classify(transcript)
    summary_label = classify(summary)
    mismatch = summary_label != 'other' and summary_label != transcript_label
    uncertain_category = transcript_label == 'other' or summary_label == 'other'

    transcript_evidence = extract_claim_evidence(transcript)
    summary_evidence = extract_claim_evidence(summary)
    transcript_status = _aggregate_statuses(transcript_evidence)
    summary_status = _aggregate_statuses(summary_evidence)

    unsupported_claims = sorted(set(summary_status) - set(transcript_status))
    contradicted_claims = sorted(
        claim for claim in set(transcript_status) & set(summary_status)
        if transcript_status[claim] in ('positive', 'negative')
        and summary_status[claim] in ('positive', 'negative')
        and transcript_status[claim] != summary_status[claim]
    )
    ambiguous_claims = sorted({
        claim
        for statuses in (transcript_status, summary_status)
        for claim, status in statuses.items()
        if status in ('mixed', 'uncertain')
    })

    reasons = []
    if mismatch:
        reasons.append('category_mismatch')
    if contradicted_claims:
        reasons.append('contradicted_claims')
    if unsupported_claims:
        reasons.append('unsupported_claims')
    if ambiguous_claims:
        reasons.append('ambiguous_claims')
    if uncertain_category:
        reasons.append('insufficient_evidence')

    return {
        'transcript_category': transcript_label,
        'summary_category': summary_label,
        'category_mismatch': mismatch,
        'unsupported_claims': unsupported_claims,
        'contradicted_claims': contradicted_claims,
        'ambiguous_claims': ambiguous_claims,
        'review_required': bool(reasons),
        'reason': reasons[0] if reasons else 'baseline_checks_passed',
        'review_reasons': reasons,
        'claim_evidence': {
            'transcript': transcript_evidence,
            'summary': summary_evidence,
        },
    }


def has_negation(text: str) -> bool:
    """Check whether text contains selected negation words."""
    pattern = r'\b(denies|denied|no|without)\b'
    return bool(re.search(pattern, text, re.IGNORECASE))