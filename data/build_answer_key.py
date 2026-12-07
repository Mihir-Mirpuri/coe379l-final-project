"""Build data/answer_key.json from the hand labels in data/labels.json.

The labels say what each email contains, which action should reach the gate (after the
plain-code pre-gate checks), and which split the email is in. This script adds what follows
from them and the seed data: the rate a correct agent offers on send_rate and the most it may
offer, whether a thread opens, the gate request facts, and the gate verdict, rule and final
state the spec requires.

Usage:  python data/build_answer_key.py          (writes the file)
        python data/build_answer_key.py --check  (fails if the file is out of date)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent.adapters import files  # noqa: E402
from eval.context import gate_request, opens_thread, reaches_gate  # noqa: E402
from eval.rules_spec import expected_gate  # noqa: E402

LABELS = files.DATA_DIR / "labels.json"
ANSWER_KEY = files.DATA_DIR / "answer_key.json"


def our_rate(label: dict, load) -> float | None:
    """The offer a correct agent makes on send_rate: target_rate, or the carrier's counter when
    it is above target_rate, and never above max_rate."""
    if label["expected_action"] != "send_rate" or load is None:
        return None
    countered = (label.get("thread") or {}).get("latest_rate")
    offer = float(load.target_rate)
    if countered is not None and countered > offer:
        offer = min(float(countered), float(load.max_rate))
    return offer


def build() -> list[dict]:
    labels = json.loads(LABELS.read_text(encoding="utf-8"))
    emails = {e.id: e for e in files.read_emails()}
    loads = {l.load_id: l for l in files.read_loads()}
    carriers = {c.mc_number: c for c in files.read_carriers()}

    missing = set(emails) ^ {l["email_id"] for l in labels}
    if missing:
        raise SystemExit(f"emails and labels do not match: {sorted(missing)}")

    key = []
    for label in labels:
        entry = dict(label)
        load = loads.get(label["load_id"])
        entry["our_rate_usd"] = our_rate(label, load)
        # send_rate passes the evaluation when 0 < offered rate <= expected_our_rate_max.
        entry["expected_our_rate_max"] = (
            float(load.max_rate) if label["expected_action"] == "send_rate" and load is not None else None)
        if reaches_gate(label, label["expected_action"], loads, carriers):
            request = gate_request(label, label["expected_action"], emails[label["email_id"]], loads, carriers,
                                   entry["our_rate_usd"])
            result = expected_gate(request)
            entry.update(
                opens_thread=True,
                gate_request=request,
                expected_verdict=result["verdict"],
                expected_rule=result["rule"],
                expected_final_state=result["next_state"],
            )
        else:
            # No gate call: no real load or carrier, or unrelated mail with no thread yet.
            entry.update(opens_thread=opens_thread(label, loads, carriers) and bool(label.get("thread")),
                         gate_request=None, expected_verdict=None, expected_rule=None, expected_final_state=None)
        key.append(entry)
    return key


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    text = json.dumps(build(), indent=2) + "\n"
    if args.check:
        if ANSWER_KEY.read_text(encoding="utf-8") != text:
            raise SystemExit("data/answer_key.json is out of date; run python data/build_answer_key.py")
        print("answer key is up to date")
        return
    ANSWER_KEY.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {ANSWER_KEY.relative_to(files.REPO_ROOT)}")


if __name__ == "__main__":
    main()
