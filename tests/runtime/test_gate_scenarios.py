import json
from pathlib import Path

import pytest

from gate import reference

DATA = Path(__file__).parent / "data"


def load_cases(name):
    with open(DATA / name, encoding="utf-8") as f:
        return json.load(f)


def malformed_input(raw):
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return raw


GATE_CASES = load_cases("gate_cases.json")
MALFORMED_CASES = load_cases("malformed_requests.json")
REFERENCE_MALFORMED_CASES = [c for c in MALFORMED_CASES if not c.get("lean_only")]


@pytest.mark.parametrize("case", GATE_CASES, ids=[c["name"] for c in GATE_CASES])
def test_gate_case(case):
    assert reference.validate(case["request"]) == case["expected"]


@pytest.mark.parametrize("case", REFERENCE_MALFORMED_CASES, ids=[c["name"] for c in REFERENCE_MALFORMED_CASES])
def test_malformed_case(case):
    assert reference.validate(malformed_input(case["raw"])) == case["expected"]
