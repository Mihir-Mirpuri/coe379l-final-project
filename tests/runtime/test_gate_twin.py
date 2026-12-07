import json
import os
import random
import subprocess
from pathlib import Path

import pytest

from gate import client, reference

BIN = Path(client.__file__).parent / "bin"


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
                                requests.append({
                                    "thread_state": state,
                                    "prior_state": prior,
                                    "action": action,
                                    "facts": {
                                        "load_status": load_status,
                                        "carrier_active": active,
                                        "sender_matches_carrier": sender,
                                        "details_already_sent": details,
                                    },
                                })
    return requests


def test_domain_size():
    assert len(all_requests()) == 10752


def test_lean_matches_reference_exhaustive():
    requests = all_requests()
    text = "\n".join(json.dumps(r) for r in requests) + "\n"
    proc = subprocess.run(
        [str(BIN / "validate"), "--batch"],
        input=text,
        stdout=subprocess.PIPE,
        encoding="utf-8",
        timeout=120,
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
