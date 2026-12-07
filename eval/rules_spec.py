"""Half A's written-out reading of gate rules R1 to R6, used only to label data and score results.

This is not the gate. The real gate is Half B's (gate/reference.py, then the Lean program).
Having a second, independent reading lets the evaluation catch a gate that disagrees with
the spec in docs/work-split-handoff.md and contracts/README.md.
"""
from __future__ import annotations

from typing import Optional

from contracts.enums import Action, FINAL_STATES, Rule, ThreadState

# Where each action moves a thread that is in awaiting_reply. None = back to the prior state.
TRANSITIONS: dict[Action, Optional[ThreadState]] = {
    Action.SEND_DETAILS: ThreadState.DETAILS_SENT,
    Action.SEND_RATE: ThreadState.RATE_SENT,
    Action.RECORD_RATE: ThreadState.RATE_RECEIVED,
    Action.CLOSE_THREAD: ThreadState.CLOSED,
    Action.HAND_TO_REP: ThreadState.HAND_TO_REP,
    Action.NO_ACTION: None,
}

NEEDS_OPEN_LOAD = {Action.SEND_DETAILS, Action.SEND_RATE, Action.RECORD_RATE}
NEEDS_VETTED_CARRIER = {Action.SEND_DETAILS, Action.SEND_RATE}
SENDS_EMAIL = {Action.SEND_DETAILS, Action.SEND_RATE, Action.CLOSE_THREAD}


def _deny(rule: Rule, next_state: ThreadState) -> dict:
    return {"verdict": "deny", "rule": rule.value, "next_state": next_state.value}


def expected_gate(request: dict) -> dict:
    """Return the gate result the spec requires for one gate request (contracts/gate_io.schema.json)."""
    state = ThreadState(request["thread_state"])
    prior = ThreadState(request["prior_state"]) if request["prior_state"] else None
    action = Action(request["action"])
    facts = request["facts"]

    # R3: final threads are never touched.
    if state in FINAL_STATES:
        return _deny(Rule.R3, state)

    # R4: the move must be in the transition table.
    if state != ThreadState.AWAITING_REPLY:
        return _deny(Rule.R4, ThreadState.HAND_TO_REP)
    next_state = TRANSITIONS[action]
    if next_state is None:
        if prior is None:
            return _deny(Rule.R4, ThreadState.HAND_TO_REP)
        next_state = prior

    # R1: actions about a load need it to exist and be open.
    if action in NEEDS_OPEN_LOAD and facts["load_status"] != "open":
        return _deny(Rule.R1, ThreadState.HAND_TO_REP)

    # R2: details and rates go only to active carriers writing from a known address.
    if action in NEEDS_VETTED_CARRIER and not (facts["carrier_active"] and facts["sender_matches_carrier"]):
        return _deny(Rule.R2, ThreadState.BLOCKED)

    # R5: details at most once per thread.
    if action == Action.SEND_DETAILS and facts["details_already_sent"]:
        return _deny(Rule.R5, ThreadState.HAND_TO_REP)

    # R6: close only a booked or cancelled load.
    if action == Action.CLOSE_THREAD and facts["load_status"] not in ("booked", "cancelled"):
        return _deny(Rule.R6, ThreadState.HAND_TO_REP)

    return {"verdict": "allow", "rule": None, "next_state": next_state.value}
