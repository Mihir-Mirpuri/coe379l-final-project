"""The compiled Lean gate and gate/reference.py must agree on every enumerated request.

proposed_rate and max_rate are numbers, so the request space is no longer finite. The test
enumerates every thread state, prior state, action and fact combination, crossed with the
rate cases that matter for R7: no rate, a negative rate, zero, a small positive rate, the
target rate, one cent either side of max_rate and max_rate itself, each with max_rate present
or null. That includes every malformed combination (a proposed_rate on an action that is not
send_rate), where both gates must fail closed in the same way.
"""
import json
import os
import random
import subprocess
from pathlib import Path

import pytest

from gate import client, reference

BIN = Path(client.__file__).parent / "bin"

TARGET_RATE, MAX_RATE = 2150.0, 2400.0
PROPOSED_RATES = [None, -1, 0, 1, TARGET_RATE, MAX_RATE - 0.01, MAX_RATE, MAX_RATE + 0.01]
MAX_RATES = [None, MAX_RATE]
DOMAIN_SIZE = 7 * 8 * 7 * 4 * 2 * 2 * 2 * len(PROPOSED_RATES) * len(MAX_RATES)  # 200,704


def binary_exists(name):
    path = BIN / name
    return path.exists() or path.with_suffix(".exe").exists()


pytestmark = pytest.mark.skipif(
    not binary_exists("validate") and not os.environ.get("CI"),
    reason="lean gate not built",
)


def all_requests():
    requests = []
    for state in reference.STATES:
        for prior in reference.STATES + [None]:
            for action in reference.ACTIONS:
                for load_status in reference.LOAD_STATUSES:
                    for active in [True, False]:
                        for sender in [True, False]:
                            for details in [True, False]:
                                for proposed_rate in PROPOSED_RATES:
                                    for max_rate in MAX_RATES:
                                        requests.append({
                                            "thread_state": state,
                                            "prior_state": prior,
                                            "action": action,
                                            "proposed_rate": proposed_rate,
                                            "facts": {
                                                "load_status": load_status,
                                                "carrier_active": active,
                                                "sender_matches_carrier": sender,
                                                "details_already_sent": details,
                                                "max_rate": max_rate,
                                            },
                                        })
    return requests


def test_domain_size():
    assert len(reference.STATES) == 7 and len(reference.ACTIONS) == 7
    assert len(all_requests()) == DOMAIN_SIZE == 200704


def test_domain_reaches_every_verdict_and_rule():
    """The enumeration is only worth something if it exercises every rule, including R7."""
    seen = {(r["verdict"], r["rule"]) for r in map(reference.validate, all_requests())}
    assert seen == {("allow", None), ("deny", None), *(("deny", rule) for rule in reference.RULE_NAMES)}


def test_lean_matches_reference_exhaustive():
    requests = all_requests()
    text = "\n".join(json.dumps(r) for r in requests) + "\n"
    proc = subprocess.run(
        [str(BIN / "validate"), "--batch"],
        input=text,
        stdout=subprocess.PIPE,
        encoding="utf-8",
        timeout=600,
    )
    assert proc.returncode == 0
    lines = proc.stdout.splitlines()
    assert len(lines) == len(requests)
    mismatches = []
    for request, line in zip(requests, lines):
        if json.loads(line) != reference.validate(request):
            mismatches.append((request, line))
    assert mismatches == []


def test_lean_cli_sample(monkeypatch):
    monkeypatch.setenv("GATE_IMPL", "lean")
    requests = random.Random(0).sample(all_requests(), 50)
    for request in requests:
        assert client.validate(request) == reference.validate(request)
