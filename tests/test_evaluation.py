import json
from pathlib import Path
import pytest
from careguard.core import verify

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    json.loads(line)
    for name in ("cases.jsonl", "edge_cases.jsonl")
    for line in (ROOT / "data" / name).read_text(encoding="utf-8").splitlines()
    if line.strip()
]


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_synthetic_regressions(case):
    result = verify(case["transcript"], case["summary"])
    assert result["transcript_category"] == case["true_category"]
    assert result["review_required"] == case["expected_review"]
    for key, value in case.get("expected_fields", {}).items():
        assert result[key] == value
