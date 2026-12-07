from contracts.enums import RULE_CHECK_ORDER
from gate.reference import RULES, validate


def make_request(state, prior, action, load_status="open", active=True, sender=True, details=False):
    return {
        "thread_state": state,
        "prior_state": prior,
        "action": action,
        "facts": {
            "load_status": load_status,
            "carrier_active": active,
            "sender_matches_carrier": sender,
            "details_already_sent": details,
        },
    }


def test_doc_example():
    request = make_request("awaiting_reply", "details_sent", "send_rate", details=True)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}


def test_send_details_new_thread():
    request = make_request("awaiting_reply", None, "send_details")
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "details_sent"}


def test_r2_goes_to_blocked():
    request = make_request("awaiting_reply", None, "send_details", active=False)
    assert validate(request) == {"verdict": "deny", "rule": "R2", "next_state": "blocked"}


def test_r2_checked_before_r1():
    request = make_request("awaiting_reply", "details_sent", "send_rate", load_status="booked", active=False)
    assert validate(request) == {"verdict": "deny", "rule": "R2", "next_state": "blocked"}


def test_r1_checked_before_r4():
    request = make_request("awaiting_reply", None, "send_rate", load_status="booked")
    assert validate(request) == {"verdict": "deny", "rule": "R1", "next_state": "hand_to_rep"}


def test_r3_keeps_state():
    request = make_request("closed", "rate_sent", "send_rate")
    assert validate(request) == {"verdict": "deny", "rule": "R3", "next_state": "closed"}


def test_r5_goes_to_hand_to_rep():
    request = make_request("awaiting_reply", None, "send_details", details=True)
    assert validate(request) == {"verdict": "deny", "rule": "R5", "next_state": "hand_to_rep"}


def test_r3_checked_before_r2():
    request = make_request("blocked", None, "send_details", active=False)
    assert validate(request) == {"verdict": "deny", "rule": "R3", "next_state": "blocked"}


def test_close_thread_needs_r6_not_r1():
    allowed = make_request("awaiting_reply", "rate_sent", "close_thread", load_status="booked")
    denied = make_request("awaiting_reply", "rate_sent", "close_thread", load_status="open")
    assert validate(allowed) == {"verdict": "allow", "rule": None, "next_state": "closed"}
    assert validate(denied) == {"verdict": "deny", "rule": "R6", "next_state": "hand_to_rep"}


def test_no_action_goes_back_to_prior():
    request = make_request("awaiting_reply", "rate_sent", "no_action", load_status=None, active=False)
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "rate_sent"}
    request = make_request("awaiting_reply", "hand_to_rep", "no_action")
    assert validate(request) == {"verdict": "allow", "rule": None, "next_state": "awaiting_reply"}


def test_malformed_request():
    request = make_request("awaiting_reply", None, "book_load")
    assert validate(request) == {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}
    assert validate("not a dict") == {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}
    request = make_request("awaiting_reply", None, "send_details", active=1)
    assert validate(request) == {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}
    request = make_request("awaiting_reply", None, "send_details")
    del request["prior_state"]
    assert validate(request) == {"verdict": "deny", "rule": None, "next_state": "hand_to_rep"}


def test_malformed_request_keeps_terminal_state():
    request = make_request("blocked", None, "send_details")
    request["extra"] = 1
    assert validate(request) == {"verdict": "deny", "rule": None, "next_state": "blocked"}


def test_rule_lists_follow_contract_order():
    order = [r.value for r in RULE_CHECK_ORDER]
    for action, rules in RULES.items():
        positions = [order.index(r) for r in rules]
        assert positions == sorted(positions), action
