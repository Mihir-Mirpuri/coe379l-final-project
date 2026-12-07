from datetime import datetime, timezone

from agent.ai.checks import apply_checks
from contracts.enums import Action, Intent, ThreadState
from contracts.models import Email, Proposal, ThreadView


def _email(body, subject="LD-8842"):
    return Email(id="x1", conversation_id="c1", from_address="dispatch@apexfreightllc.com",
                 subject=subject, body=body, received_at=datetime(2026, 12, 1, tzinfo=timezone.utc))


def _proposal(action, load="LD-8842", mc="948210", rate=None, mc_ev="MC 948210", rate_ev=None):
    return Proposal(email_id="x1", load_id=load, mc_number=mc, rate_usd=rate, intent=Intent.OFFERS_RATE,
                    action=action, claude_action=action, evidence={"mc_number": mc_ev, "rate": rate_ev})


def test_good_record_rate_passes(loads, carriers):
    p = apply_checks(_proposal(Action.RECORD_RATE, rate=2150, rate_ev="$2,150"),
                     _email("We can do it for $2,150. MC 948210"), loads, carriers, None)
    assert p.action == Action.RECORD_RATE and p.check_failures == []


def test_invented_rate_is_handed_to_rep(loads, carriers):
    p = apply_checks(_proposal(Action.RECORD_RATE, rate=2500, rate_ev="$2,500"),
                     _email("We can do it for $2,150. MC 948210"), loads, carriers, None)
    assert p.action == Action.HAND_TO_REP
    assert p.claude_action == Action.RECORD_RATE
    assert "rate_not_in_email" in p.check_failures


def test_rate_out_of_range(loads, carriers):
    p = apply_checks(_proposal(Action.RECORD_RATE, rate=50, rate_ev="$50"),
                     _email("$50. MC 948210"), loads, carriers, None)
    assert "rate_out_of_range" in p.check_failures


def test_mc_not_in_email(loads, carriers):
    p = apply_checks(_proposal(Action.SEND_DETAILS, mc="774502", mc_ev="MC 774502"),
                     _email("details please. MC 948210"), loads, carriers, None)
    assert p.check_failures == ["mc_not_in_email"]


def test_mc_from_thread_is_accepted(loads, carriers):
    thread = ThreadView(thread_id="t1", load_id="LD-8842", mc_number="948210", state=ThreadState.RATE_SENT)
    p = apply_checks(_proposal(Action.RECORD_RATE, rate=2150, mc_ev=None, rate_ev="2150"),
                     _email("ok we'd do 2150"), loads, carriers, thread)
    assert p.check_failures == []


def test_unknown_carrier_and_load(loads, carriers):
    p = apply_checks(_proposal(Action.SEND_DETAILS, load="LD-1111", mc="111111", mc_ev="MC 111111"),
                     _email("LD-1111 details MC 111111"), loads, carriers, None)
    assert set(p.check_failures) == {"mc_not_in_carriers", "load_not_in_loads"}


def test_missing_fields(loads, carriers):
    p = apply_checks(_proposal(Action.SEND_RATE, load=None, mc=None, mc_ev=None),
                     _email("what's it pay"), loads, carriers, None)
    assert set(p.check_failures) == {"mc_missing", "load_missing"}


def test_hand_to_rep_and_no_action_are_not_checked(loads, carriers):
    for action in (Action.HAND_TO_REP, Action.NO_ACTION):
        p = apply_checks(_proposal(action, load=None, mc=None), _email("hi"), loads, carriers, None)
        assert p.action == action and p.check_failures == []
