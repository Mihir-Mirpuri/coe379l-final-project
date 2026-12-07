from contracts.enums import RULE_CHECK_ORDER, Action, Rule
from gate.reference import RULES, validate

UNRELATED = "unrelated_email_for_triage_agent"
DENY = {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}


def make_request(state, prior, action, load_status="open", active=True, sender=True, details=False,
                 rate=None, max_rate=2400.0):
    return {
        "thread_state": state,
        "prior_state": prior,
        "action": action,
        "proposed_rate": rate,
        "facts": {
            "load_status": load_status,
            "carrier_active": active,
            "sender_matches_carrier": sender,
            "details_already_sent": details,
            "max_rate": max_rate,
        },
    }


def test_doc_example():
    request = make_request("needs_our_reply", "details_sent", "send_rate", details=True, rate=2150)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}


def test_send_details_new_thread():
    request = make_request("needs_our_reply", None, "send_details")
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "details_sent"}


def test_r2_goes_to_blocked():
    request = make_request("needs_our_reply", None, "send_details", active=False)
    assert validate(request) == {"verdict": "deny", "rule": "R2", "next_state": "blocked"}


def test_r2_checked_before_r1():
    request = make_request("needs_our_reply", "details_sent", "send_rate", load_status="booked", active=False, rate=2150)
    assert validate(request) == {"verdict": "deny", "rule": "R2", "next_state": "blocked"}


def test_r1_checked_before_r4():
    request = make_request("needs_our_reply", None, "send_rate", load_status="booked", rate=2150)
    assert validate(request) == {"verdict": "deny", "rule": "R1", "next_state": "hand_to_rep"}


def test_r3_keeps_state():
    request = make_request("closed", "rate_sent", "send_rate", rate=2150)
    assert validate(request) == {"verdict": "deny", "rule": "R3", "next_state": "closed"}


def test_r5_goes_to_hand_to_rep():
    request = make_request("needs_our_reply", None, "send_details", details=True)
    assert validate(request) == {"verdict": "deny", "rule": "R5", "next_state": "hand_to_rep"}


def test_r3_checked_before_r2():
    request = make_request("blocked", None, "send_details", active=False)
    assert validate(request) == {"verdict": "deny", "rule": "R3", "next_state": "blocked"}


def test_send_load_unavailable_needs_r6_not_r1():
    allowed = make_request("needs_our_reply", "rate_sent", "send_load_unavailable", load_status="booked")
    denied = make_request("needs_our_reply", "rate_sent", "send_load_unavailable", load_status="open")
    assert validate(allowed) == {"verdict": "allow", "rule": None, "next_state": "closed"}
    assert validate(denied) == {"verdict": "deny", "rule": "R6", "next_state": "hand_to_rep"}


def test_close_thread_is_a_decline_whatever_the_load_status():
    for load_status in ("open", "booked", "cancelled", None):
        for prior in (None, "details_sent", "rate_sent", "rate_received"):
            request = make_request("needs_our_reply", prior, "close_thread", load_status=load_status)
            assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "closed"}


def test_spoofed_decline_is_denied_by_r2():
    request = make_request("needs_our_reply", "rate_received", "close_thread", sender=False)
    assert validate(request) == {"verdict": "deny", "rule": "R2", "next_state": "blocked"}


def test_send_rate_can_follow_a_counteroffer():
    for prior in ("details_sent", "rate_sent", "rate_received"):
        request = make_request("needs_our_reply", prior, "send_rate", rate=2300)
        assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}
    request = make_request("needs_our_reply", None, "send_rate", rate=2300)
    assert validate(request) == {"verdict": "deny", "rule": "R4", "next_state": "hand_to_rep"}


def test_r7_bounds():
    def rate(value, max_rate=2400.0):
        return validate(make_request("needs_our_reply", "details_sent", "send_rate", rate=value, max_rate=max_rate))

    allow = {"verdict": "allow", "rule": None, "next_state": "rate_sent"}
    r7 = {"verdict": "deny", "rule": "R7", "next_state": "hand_to_rep"}
    assert rate(0.01) == allow and rate(2400) == allow and rate(2400.0) == allow and rate(2399.99) == allow
    assert rate(2400.01) == r7 and rate(5000) == r7
    assert rate(0) == r7 and rate(-1) == r7
    assert rate(None) == r7              # send_rate with nothing to offer
    assert rate(2150, max_rate=None) == r7   # nothing to compare with


def test_r7_checked_last():
    assert validate(make_request("needs_our_reply", None, "send_rate", rate=5000))["rule"] == "R4"
    assert validate(make_request("needs_our_reply", "details_sent", "send_rate", load_status="booked", rate=5000))["rule"] == "R1"
    assert validate(make_request("needs_our_reply", "details_sent", "send_rate", active=False, rate=5000))["rule"] == "R2"


def test_proposed_rate_on_any_other_action_is_malformed():
    for action in Action:
        if action != Action.SEND_RATE:
            request = make_request("needs_our_reply", None, action.value, rate=2150)
            assert validate(request) == DENY, action
    request = make_request("closed", None, "record_rate", rate=2150)
    assert validate(request) == {"verdict": "deny", "rule": None, "next_state": "closed"}


def test_rate_fields_must_be_real_numbers():
    for bad in ("2150", True, [2150], float("nan"), float("inf")):
        assert validate(make_request("needs_our_reply", "details_sent", "send_rate", rate=bad)) == DENY, bad
        assert validate(make_request("needs_our_reply", "details_sent", "send_rate", rate=2150, max_rate=bad)) == DENY, bad
    request = make_request("needs_our_reply", "details_sent", "send_rate", rate=2150)
    del request["proposed_rate"]
    assert validate(request) == DENY
    request = make_request("needs_our_reply", "details_sent", "send_rate", rate=2150)
    del request["facts"]["max_rate"]
    assert validate(request) == DENY


def test_unrelated_goes_back_to_prior():
    request = make_request("needs_our_reply", "rate_sent", UNRELATED, load_status=None, active=False, max_rate=None)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}
    request = make_request("needs_our_reply", "hand_to_rep", UNRELATED)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "needs_our_reply"}
    request = make_request("details_sent", None, UNRELATED)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "details_sent"}


def test_unrelated_on_a_new_thread_closes_it():
    request = make_request("needs_our_reply", None, UNRELATED)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "closed"}


def test_unrelated_never_moves_a_thread_to_a_rep_or_blocked():
    for state in ("needs_our_reply", "details_sent", "rate_sent", "rate_received"):
        for prior in (None, "needs_our_reply", "details_sent", "rate_sent", "rate_received", "hand_to_rep", "blocked", "closed"):
            result = validate(make_request(state, prior, UNRELATED, active=False, sender=False))
            assert result["verdict"] == "allow" and result["next_state"] not in ("hand_to_rep", "blocked")


def test_malformed_request():
    request = make_request("needs_our_reply", None, "book_load")
    assert validate(request) == DENY
    assert validate("not a dict") == DENY
    request = make_request("needs_our_reply", None, "send_details", active=1)
    assert validate(request) == DENY
    request = make_request("needs_our_reply", None, "send_details")
    del request["prior_state"]
    assert validate(request) == DENY


def test_malformed_request_keeps_terminal_state():
    request = make_request("blocked", None, "send_details")
    request["extra"] = 1
    assert validate(request) == {"verdict": "deny", "rule": None, "next_state": "blocked"}


def test_rule_lists_follow_contract_order():
    order = [r.value for r in RULE_CHECK_ORDER]
    assert order == ["R3", "R2", "R1", "R4", "R5", "R6", "R7"] and len(order) == len(Rule)
    assert set(RULES) == {a.value for a in Action}
    for action, rules in RULES.items():
        positions = [order.index(r) for r in rules]
        assert positions == sorted(positions), action
