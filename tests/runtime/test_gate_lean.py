import json
import os
import subprocess
from pathlib import Path

import pytest

from gate import client
from tests.runtime.test_gate_scenarios import GATE_CASES, MALFORMED_CASES

BIN = Path(client.__file__).parent / "bin"


def binary_exists(name):
    path = BIN / name
    return path.exists() or path.with_suffix(".exe").exists()


pytestmark = pytest.mark.skipif(
    not binary_exists("validate") and not os.environ.get("CI"),
    reason="lean gate not built",
)


def run_binary(text):
    proc = subprocess.run(client.COMMAND, input=text, stdout=subprocess.PIPE, encoding="utf-8", timeout=2)
    assert proc.returncode == 0
    return json.loads(proc.stdout)


@pytest.mark.parametrize("case", GATE_CASES, ids=[c["name"] for c in GATE_CASES])
def test_lean_gate_case(monkeypatch, case):
    monkeypatch.setenv("GATE_IMPL", "lean")
    assert client.validate(case["request"]) == case["expected"]


@pytest.mark.parametrize("case", MALFORMED_CASES, ids=[c["name"] for c in MALFORMED_CASES])
def test_lean_malformed_case(case):
    assert run_binary(case["raw"]) == case["expected"]


def test_lean_nan_keeps_blocked(monkeypatch):
    monkeypatch.setenv("GATE_IMPL", "lean")
    request = {
        "thread_state": "blocked",
        "prior_state": None,
        "action": "send_details",
        "proposed_rate": None,
        "facts": {
            "load_status": "open",
            "carrier_active": float("nan"),
            "sender_matches_carrier": True,
            "details_already_sent": False,
            "max_rate": 2400.0,
        },
    }
    assert client.validate(request) == {"verdict": "deny", "rule": None, "next_state": "blocked"}
