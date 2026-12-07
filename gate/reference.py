from contracts.enums import Action, Rule, ThreadState

STATES = [s.value for s in ThreadState]
ACTIONS = [a.value for a in Action]
RULE_NAMES = [r.value for r in Rule]
LOAD_STATUSES = ["open", "booked", "cancelled", None]
TERMINAL = ["hand_to_rep", "blocked", "closed"]
FACT_KEYS = ["load_status", "carrier_active", "sender_matches_carrier", "details_already_sent"]
REQUEST_KEYS = ["thread_state", "prior_state", "action", "facts"]

RULES = {
    "send_details": ["R3", "R2", "R1", "R4", "R5"],
    "send_rate": ["R3", "R2", "R1", "R4"],
    "record_rate": ["R3", "R2", "R1", "R4"],
    "close_thread": ["R3", "R2", "R4", "R6"],
    "hand_to_rep": ["R3"],
    "no_action": ["R3"],
}

ALLOWED_PRIORS = {
    "send_details": [None],
    "send_rate": ["details_sent"],
    "record_rate": [None, "details_sent", "rate_sent", "rate_received"],
    "close_thread": [None, "details_sent", "rate_sent", "rate_received"],
}

NEXT_STATE = {
    "send_details": "details_sent",
    "send_rate": "rate_sent",
    "record_rate": "rate_received",
    "close_thread": "closed",
    "hand_to_rep": "hand_to_rep",
}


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
        return state == "awaiting_reply" and prior in ALLOWED_PRIORS[action]
    if rule == "R5":
        return not facts["details_already_sent"]
    if rule == "R6":
        return facts["load_status"] in ["booked", "cancelled"]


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
    facts = request["facts"]
    if not isinstance(facts, dict):
        return False
    if set(facts.keys()) != set(FACT_KEYS):
        return False
    if facts["load_status"] not in LOAD_STATUSES:
        return False
    if any(type(facts[key]) is not bool for key in ["carrier_active", "sender_matches_carrier", "details_already_sent"]):
        return False
    return True


def bad_request(request):
    if isinstance(request, dict):
        state = request.get("thread_state")
        if isinstance(state, str) and state in TERMINAL:
            return {"verdict": "deny", "rule": None, "next_state": state}
    return {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}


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

    if action == "no_action":
        if state != "awaiting_reply":
            next_state = state
        elif prior in ["details_sent", "rate_sent", "rate_received"]:
            next_state = prior
        else:
            next_state = "awaiting_reply"
    else:
        next_state = NEXT_STATE[action]
    return {"verdict": "allow", "rule": None, "next_state": next_state}
