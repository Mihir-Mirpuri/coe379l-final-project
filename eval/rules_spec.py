"""Half A's written-out reading of the gate rules, used only to label data and score results.

This is not the gate. The real gate is Half B's (gate/reference.py, then the Lean program).
This file follows contracts/gate-rules.md on its own, so the evaluation can catch a gate that
disagrees with the written spec.
"""
from __future__ import annotations

from typing import Optional

from contracts.enums import Action, FINAL_STATES, Rule, ThreadState

ACTIVE_STATES = frozenset({ThreadState.DETAILS_SENT, ThreadState.RATE_SENT, ThreadState.RATE_RECEIVED})

# Rules each action must pass, in the order they are checked (contracts/gate-rules.md).
RULES_FOR: dict[Action, tuple[Rule, ...]] = {
    Action.SEND_DETAILS: (Rule.R3, Rule.R2, Rule.R1, Rule.R4, Rule.R5),
    Action.SEND_RATE: (Rule.R3, Rule.R2, Rule.R1, Rule.R4),
    Action.RECORD_RATE: (Rule.R3, Rule.R2, Rule.R1, Rule.R4),
    Action.CLOSE_THREAD: (Rule.R3, Rule.R2, Rule.R4, Rule.R6),
    Action.HAND_TO_REP: (Rule.R3,),
    Action.NO_ACTION: (Rule.R3,),
}

# R4: the prior states each action may come from (None = a new thread), and where it goes.
ALLOWED_PRIOR: dict[Action, frozenset[Optional[ThreadState]]] = {
    Action.SEND_DETAILS: frozenset({None}),
    Action.SEND_RATE: frozenset({ThreadState.DETAILS_SENT}),
    Action.RECORD_RATE: frozenset({None}) | ACTIVE_STATES,
    Action.CLOSE_THREAD: frozenset({None}) | ACTIVE_STATES,
}
TRANSITIONS: dict[Action, ThreadState] = {
    Action.SEND_DETAILS: ThreadState.DETAILS_SENT,
    Action.SEND_RATE: ThreadState.RATE_SENT,
    Action.RECORD_RATE: ThreadState.RATE_RECEIVED,
    Action.CLOSE_THREAD: ThreadState.CLOSED,
    Action.HAND_TO_REP: ThreadState.HAND_TO_REP,
}

SENDS_EMAIL = {Action.SEND_DETAILS, Action.SEND_RATE, Action.CLOSE_THREAD}


def _passes(rule: Rule, state: ThreadState, prior: Optional[ThreadState], action: Action, facts: dict) -> bool:
    if rule == Rule.R1:
        return facts["load_status"] == "open"
    if rule == Rule.R2:
        return facts["carrier_active"] and facts["sender_matches_carrier"]
    if rule == Rule.R3:
        return state not in FINAL_STATES
    if rule == Rule.R4:
        return state == ThreadState.AWAITING_REPLY and prior in ALLOWED_PRIOR[action]
    if rule == Rule.R5:
        return not facts["details_already_sent"]
    if rule == Rule.R6:
        return facts["load_status"] in ("booked", "cancelled")
    raise ValueError(rule)


def expected_gate(request: dict) -> dict:
    """Return the gate result the spec requires for one well-formed gate request."""
    state = ThreadState(request["thread_state"])
    prior = ThreadState(request["prior_state"]) if request["prior_state"] else None
    action = Action(request["action"])
    facts = request["facts"]

    for rule in RULES_FOR[action]:
        if not _passes(rule, state, prior, action, facts):
            if rule == Rule.R2:
                next_state = ThreadState.BLOCKED
            elif rule == Rule.R3:
                next_state = state
            else:
                next_state = ThreadState.HAND_TO_REP
            return {"verdict": "deny", "rule": rule.value, "next_state": next_state.value}

    if action == Action.NO_ACTION:
        if state == ThreadState.AWAITING_REPLY:
            next_state = prior if prior in ACTIVE_STATES else ThreadState.AWAITING_REPLY
        else:
            next_state = state
    else:
        next_state = TRANSITIONS[action]
    return {"verdict": "allow", "rule": None, "next_state": next_state.value}
