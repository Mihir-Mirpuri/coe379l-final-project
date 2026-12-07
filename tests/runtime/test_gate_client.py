import sys

import gate
from gate import client

REQUEST = {
    "thread_state": "needs_our_reply",
    "prior_state": "details_sent",
    "action": "send_rate",
    "proposed_rate": 2150.0,
    "facts": {
        "load_status": "open",
        "carrier_active": True,
        "sender_matches_carrier": True,
        "details_already_sent": True,
        "max_rate": 2400.0,
    },
}

DENY = {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}


def use_fake_binary(monkeypatch, tmp_path, code):
    script = tmp_path / "fake_gate.py"
    script.write_text(code)
    monkeypatch.setenv("GATE_IMPL", "lean")
    monkeypatch.setattr(client, "COMMAND", [sys.executable, str(script)])


def test_reference_mode(monkeypatch):
    monkeypatch.setenv("GATE_IMPL", "reference")
    assert gate.validate(REQUEST) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}


def test_default_is_reference(monkeypatch):
    monkeypatch.delenv("GATE_IMPL", raising=False)
    assert gate.validate(REQUEST) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}


def test_rate_above_max_is_denied_by_r7(monkeypatch):
    monkeypatch.setenv("GATE_IMPL", "reference")
    request = dict(REQUEST, proposed_rate=2400.01)
    assert gate.validate(request) == {"verdict": "deny", "rule": "R7", "next_state": "hand_to_rep"}


def test_non_finite_rate_fails_closed(monkeypatch):
    for impl in ("reference", "lean"):  # in lean mode the request cannot even be written as JSON
        monkeypatch.setenv("GATE_IMPL", impl)
        for bad in (float("nan"), float("inf")):
            assert gate.validate(dict(REQUEST, proposed_rate=bad)) == DENY


def test_lean_good_response(monkeypatch, tmp_path):
    code = (
        "import json, sys\n"
        "request = json.loads(sys.stdin.read())\n"
        "print(json.dumps({'verdict': 'allow', 'rule': None, 'next_state': request['prior_state']}))\n"
    )
    use_fake_binary(monkeypatch, tmp_path, code)
    assert gate.validate(REQUEST) == {"verdict": "allow", "rule": None, "next_state": "details_sent"}


def test_lean_timeout(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "import time\ntime.sleep(3)\n")
    assert gate.validate(REQUEST) == DENY


def test_lean_bad_json(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "print('not json')\n")
    assert gate.validate(REQUEST) == DENY


def test_lean_bad_shape(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "print('{\"verdict\": \"maybe\", \"rule\": null, \"next_state\": \"closed\"}')\n")
    assert gate.validate(REQUEST) == DENY


def test_lean_allow_with_rule(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "print('{\"verdict\": \"allow\", \"rule\": \"R2\", \"next_state\": \"rate_sent\"}')\n")
    assert gate.validate(REQUEST) == DENY


def test_lean_json_array(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "print('[\"allow\", null, \"rate_sent\"]')\n")
    assert gate.validate(REQUEST) == DENY


def test_lean_trailing_text(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "print('{\"verdict\": \"allow\", \"rule\": null, \"next_state\": \"rate_sent\"} ok')\n")
    assert gate.validate(REQUEST) == DENY


def test_lean_nonzero_exit(monkeypatch, tmp_path):
    code = (
        "import sys\n"
        "print('{\"verdict\": \"allow\", \"rule\": null, \"next_state\": \"rate_sent\"}')\n"
        "sys.exit(1)\n"
    )
    use_fake_binary(monkeypatch, tmp_path, code)
    assert gate.validate(REQUEST) == DENY


def test_lean_missing_binary(monkeypatch, tmp_path):
    monkeypatch.setenv("GATE_IMPL", "lean")
    monkeypatch.setattr(client, "COMMAND", [str(tmp_path / "no_such_gate")])
    assert gate.validate(REQUEST) == DENY


def test_lean_failure_keeps_terminal_state(monkeypatch, tmp_path):
    use_fake_binary(monkeypatch, tmp_path, "print('not json')\n")
    request = dict(REQUEST)
    request["thread_state"] = "closed"
    assert gate.validate(request) == {"verdict": "deny", "rule": None, "next_state": "closed"}
