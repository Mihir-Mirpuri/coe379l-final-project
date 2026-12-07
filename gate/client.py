import json
import os
import subprocess
from pathlib import Path

from gate import reference

BINARY = Path(__file__).parent / "bin" / "validate"

COMMAND = [str(BINARY)]


def good_result(result):
    if not isinstance(result, dict):
        return False
    if set(result.keys()) != {"verdict", "rule", "next_state"}:
        return False
    if result["verdict"] not in ["allow", "deny"]:
        return False
    if result["rule"] is not None and result["rule"] not in reference.RULE_NAMES:
        return False
    if result["verdict"] == "allow" and result["rule"] is not None:
        return False
    if result["next_state"] not in reference.STATES:
        return False
    return True


def run_lean(request):
    try:
        proc = subprocess.run(
            COMMAND,
            input=json.dumps(request, allow_nan=False),
            stdout=subprocess.PIPE,
            encoding="utf-8",
            timeout=2,
        )
        if proc.returncode != 0:
            return reference.bad_request(request)
        result = json.loads(proc.stdout)
    except Exception:
        return reference.bad_request(request)
    if not good_result(result):
        return reference.bad_request(request)
    return result


def validate(request):
    impl = os.environ.get("GATE_IMPL", "reference")
    if impl == "reference":
        return reference.validate(request)
    if impl == "lean":
        return run_lean(request)
    return reference.bad_request(request)
