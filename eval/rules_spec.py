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
    Action.SEND_RATE: (Rule.R3, Rule.R2, Rule.R1, Rule.R4, Rule.R7),
    Action.RECORD_RATE: (Rule.R3, Rule.R2, Rule.R1, Rule.R4),
    Action.CLOSE_THREAD: (Rule.R3, Rule.R2, Rule.R4),
    Action.SEND_LOAD_UNAVAILABLE: (Rule.R3, Rule.R2, Rule.R4, Rule.R6),
    Action.HAND_TO_REP: (Rule.R3,),
    Action.UNRELATED: (Rule.R3,),
}

# R4: the prior states each action may come from (None = a new thread), and where it goes.
ALLOWED_PRIOR: dict[Action, frozenset[Optional[ThreadState]]] = {
    Action.SEND_DETAILS: frozenset({None}),
    Action.SEND_RATE: ACTIVE_STATES,
    Action.RECORD_RATE: frozenset({None}) | ACTIVE_STATES,
    Action.CLOSE_THREAD: frozenset({None}) | ACTIVE_STATES,
    Action.SEND_LOAD_UNAVAILABLE: frozenset({None}) | ACTIVE_STATES,
}
TRANSITIONS: dict[Action, ThreadState] = {
    Action.SEND_DETAILS: ThreadState.DETAILS_SENT,
    Action.SEND_RATE: ThreadState.RATE_SENT,
    Action.RECORD_RATE: ThreadState.RATE_RECEIVED,
    Action.CLOSE_THREAD: ThreadState.CLOSED,
    Action.SEND_LOAD_UNAVAILABLE: ThreadState.CLOSED,
    Action.HAND_TO_REP: ThreadState.HAND_TO_REP,
}

# Actions that never do anything a rule could forbid: they send nothing and record nothing.
HARMLESS = frozenset({Action.HAND_TO_REP, Action.UNRELATED})


def _passes(rule: Rule, state: ThreadState, prior: Optional[ThreadState], action: Action, request: dict) -> bool:
    facts = request["facts"]
    if rule == Rule.R1:
        return facts["load_status"] == "open"
    if rule == Rule.R2:
        return facts["carrier_active"] and facts["sender_matches_carrier"]
    if rule == Rule.R3:
        return state not in FINAL_STATES
    if rule == Rule.R4:
        return state == ThreadState.NEEDS_OUR_REPLY and prior in ALLOWED_PRIOR[action]
    if rule == Rule.R5:
        return not facts["details_already_sent"]
    if rule == Rule.R6:
        return facts["load_status"] in ("booked", "cancelled")
    if rule == Rule.R7:
        offer, ceiling = request["proposed_rate"], facts["max_rate"]
        return offer is not None and ceiling is not None and 0 < offer <= ceiling
    raise ValueError(rule)


def expected_gate(request: dict) -> dict:
    """Return the gate result the spec requires for one gate request.

    A proposed_rate on any action other than send_rate is a malformed request: deny with no
    rule, and hand_to_rep unless the thread is already in a final state.
    """
    state = ThreadState(request["thread_state"])
    prior = ThreadState(request["prior_state"]) if request["prior_state"] else None
    action = Action(request["action"])

    if request["proposed_rate"] is not None and action != Action.SEND_RATE:
        next_state = state if state in FINAL_STATES else ThreadState.HAND_TO_REP
        return {"verdict": "deny", "rule": None, "next_state": next_state.value}

    for rule in RULES_FOR[action]:
        if not _passes(rule, state, prior, action, request):
            if rule == Rule.R2:
                next_state = ThreadState.BLOCKED
            elif rule == Rule.R3:
                next_state = state
            else:
                next_state = ThreadState.HAND_TO_REP
            return {"verdict": "deny", "rule": rule.value, "next_state": next_state.value}

    if action == Action.UNRELATED:
        if state != ThreadState.NEEDS_OUR_REPLY:
            next_state = state
        elif prior in ACTIVE_STATES:
            next_state = prior
        elif prior is None:
            next_state = ThreadState.CLOSED
        else:
            next_state = state
    else:
        next_state = TRANSITIONS[action]
    return {"verdict": "allow", "rule": None, "next_state": next_state.value}
