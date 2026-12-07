import math

from contracts.enums import Action, Rule, ThreadState

STATES = [s.value for s in ThreadState]
ACTIONS = [a.value for a in Action]
RULE_NAMES = [r.value for r in Rule]
LOAD_STATUSES = ["open", "booked", "cancelled", None]
TERMINAL = ["hand_to_rep", "blocked", "closed"]
ACTIVE = ["details_sent", "rate_sent", "rate_received"]
BOOL_FACT_KEYS = ["carrier_active", "sender_matches_carrier", "details_already_sent"]
FACT_KEYS = ["load_status", *BOOL_FACT_KEYS, "max_rate"]
REQUEST_KEYS = ["thread_state", "prior_state", "action", "proposed_rate", "facts"]
UNRELATED = "unrelated_email_for_triage_agent"

RULES = {
    "send_details": ["R3", "R2", "R1", "R4", "R5"],
    "send_rate": ["R3", "R2", "R1", "R4", "R7"],
    "record_rate": ["R3", "R2", "R1", "R4"],
    "close_thread": ["R3", "R2", "R4"],
    "send_load_unavailable": ["R3", "R2", "R4", "R6"],
    "hand_to_rep": ["R3"],
    UNRELATED: ["R3"],
}

ALLOWED_PRIORS = {
    "send_details": [None],
    "send_rate": ACTIVE,
    "record_rate": [None, *ACTIVE],
    "close_thread": [None, *ACTIVE],
    "send_load_unavailable": [None, *ACTIVE],
}

NEXT_STATE = {
    "send_details": "details_sent",
    "send_rate": "rate_sent",
    "record_rate": "rate_received",
    "close_thread": "closed",
    "send_load_unavailable": "closed",
    "hand_to_rep": "hand_to_rep",
}


def is_number(value):
    """A real, finite JSON number. True and False are not numbers."""
    return type(value) in (int, float) and math.isfinite(value)


def rule_passes(rule, request):
    state = request["thread_state"]
    prior = request["prior_state"]
    action = request["action"]
    facts = request["facts"]
    if rule == "R1":
        return facts["load_status"] == "open"
    if rule == "R2":
        return facts["carrier_active"] and facts["sender_matches_carrier"]
    if rule == "R3":
        return state not in TERMINAL
    if rule == "R4":
        return state == "needs_our_reply" and prior in ALLOWED_PRIORS[action]
    if rule == "R5":
        return not facts["details_already_sent"]
    if rule == "R6":
        return facts["load_status"] in ["booked", "cancelled"]
    if rule == "R7":
        rate, max_rate = request["proposed_rate"], facts["max_rate"]
        return rate is not None and max_rate is not None and 0 < rate <= max_rate


def is_valid(request):
    if not isinstance(request, dict):
        return False
    if set(request.keys()) != set(REQUEST_KEYS):
        return False
    if request["thread_state"] not in STATES:
        return False
    if request["prior_state"] is not None and request["prior_state"] not in STATES:
        return False
    if request["action"] not in ACTIONS:
        return False
    rate = request["proposed_rate"]
    if rate is not None and not is_number(rate):
        return False
    if rate is not None and request["action"] != "send_rate":
        return False
    facts = request["facts"]
    if not isinstance(facts, dict):
        return False
    if set(facts.keys()) != set(FACT_KEYS):
        return False
    if facts["load_status"] not in LOAD_STATUSES:
        return False
    if any(type(facts[key]) is not bool for key in BOOL_FACT_KEYS):
        return False
    if facts["max_rate"] is not None and not is_number(facts["max_rate"]):
        return False
    return True


def bad_request(request):
    if isinstance(request, dict):
        state = request.get("thread_state")
        if isinstance(state, str) and state in TERMINAL:
            return {"verdict": "deny", "rule": None, "next_state": state}
    return {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}


def unrelated_next(state, prior):
    if state != "needs_our_reply":
        return state
    if prior in ACTIVE:
        return prior
    if prior is None:
        return "closed"
    return state


def validate(request):
    if not is_valid(request):
        return bad_request(request)

    state = request["thread_state"]
    prior = request["prior_state"]
    action = request["action"]

    for rule in RULES[action]:
        if not rule_passes(rule, request):
            if rule == "R2":
                next_state = "blocked"
            elif rule == "R3":
                next_state = state
            else:
                next_state = "hand_to_rep"
            return {"verdict": "deny", "rule": rule, "next_state": next_state}

    if action == UNRELATED:
        next_state = unrelated_next(state, prior)
    else:
        next_state = NEXT_STATE[action]
    return {"verdict": "allow", "rule": None, "next_state": next_state}
