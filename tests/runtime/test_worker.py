"""B7: the worker with a scripted extractor that proposes unsafe actions on purpose.

Everything runs in memory: seed loads and carriers, InMemoryMail, InMemoryStore, the reference gate.
"""
from __future__ import annotations

import itertools
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent.adapters import files
from agent.adapters.memory import InMemoryCarriers, InMemoryLoads, InMemoryMail, from_seed_files
from agent.ai.fake import FakeExtractor
from agent.runtime import facts
from agent.runtime.store import InMemoryStore
from agent.runtime.worker import Worker
from contracts.enums import Action, Intent, ThreadState
from contracts.models import Email, Proposal
from gate import reference

T0 = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
APEX = ("948210", "dispatch@apexfreightllc.com")       # active
CACTUS = ("330981", "dispatch@cactuscarriers.com")     # inactive
GREAT_PLAINS = ("541123", "dispatch@greatplainsfreight.com")  # active; won LD-8845
BOOKED = "LD-8845"                                     # booked by Great Plains; max_rate 1600
UNRELATED = "unrelated_email_for_triage_agent"
_ids = itertools.count(1)


class Clock:
    def __init__(self, start=T0):
        self.now = start

    def __call__(self):
        return self.now

    def advance(self, **kw):
        self.now += timedelta(**kw)


class Scripted:
    """An extractor that returns whatever the test tells it to, per email id."""

    def __init__(self):
        self.script: dict[str, Proposal] = {}

    def extract(self, email, open_loads, thread=None):
        return self.script[email.id]


class Harness:
    def __init__(self, gate=reference.validate):
        self.clock = Clock()
        self.mail = InMemoryMail()
        self.loads = InMemoryLoads(files.read_loads())
        self.carriers = InMemoryCarriers(files.read_carriers())
        self.store = InMemoryStore()
        self.extractor = Scripted()
        self.worker = Worker(self.mail, self.loads, self.carriers, self.extractor, self.store,
                             gate=gate, clock=self.clock)

    def email(self, action, load="LD-8842", carrier=APEX, rate=None, sender=None, conversation=None,
              our_rate="target"):
        """Queue an email with a scripted proposal. LD-8842: target_rate 2150, max_rate 2400.

        `rate` is the carrier's rate (record_rate); `our_rate` is what we would offer (send_rate),
        by default the load's target_rate.
        """
        mc, address = carrier
        eid = f"t{next(_ids):04d}"
        e = Email(id=eid, conversation_id=conversation or f"conv_{load}_{mc}", from_address=sender or address,
                  subject=f"{load}", body="test", received_at=self.clock())
        self.mail.add(e)
        if our_rate == "target":
            known = self.loads.get(load) if load else None
            our_rate = float(known.target_rate) if known and action == "send_rate" else None
        self.extractor.script[eid] = Proposal(
            email_id=eid, load_id=load, mc_number=mc, rate_usd=rate, intent=Intent.WANTS_DETAILS,
            action=Action(action), claude_action=Action(action), our_rate_usd=our_rate)
        return e

    def run(self):
        return self.worker.run_once()

    def thread(self, load="LD-8842", mc=APEX[0]):
        return self.store.find_thread(load, mc)

    def kinds(self):
        return [e.kind for e in self.store.log_rows]


# -- happy path ---------------------------------------------------------------------------------

def test_details_then_rate_then_offer():
    h = Harness()
    h.email("send_details")
    [o] = h.run()
    assert (o.kind, o.state_after) == ("done", "details_sent")
    assert h.thread().details_sent and len(h.mail.sent) == 1

    h.email("send_rate")
    [o] = h.run()
    assert (o.kind, o.state_after) == ("done", "rate_sent")
    assert "$2,150.00" in h.mail.sent[-1]["body"]

    h.email("record_rate", rate=2300)
    [o] = h.run()
    assert (o.kind, o.state_after) == ("done", "rate_received")
    assert h.thread().latest_rate == Decimal("2300") and len(h.mail.sent) == 3  # the acknowledgment
    assert h.kinds() == ["intent", "done"] * 3


def test_new_offer_after_a_counteroffer():
    h = Harness()
    h.email("send_details")
    h.email("send_rate")
    h.email("record_rate", rate=2350)          # the carrier counters above target_rate
    h.email("send_rate", our_rate=2300)        # we come up, still within max_rate
    outcomes = h.run()
    assert [o.kind for o in outcomes] == ["done"] * 4
    assert h.thread().state == ThreadState.RATE_SENT
    assert "$2,300.00" in h.mail.sent[-1]["body"]


def test_replies_go_to_sender_in_same_conversation():
    h = Harness()
    e = h.email("send_details")
    h.run()
    sent = h.mail.sent[0]
    assert sent["to"] == e.from_address and sent["conversation_id"] == e.conversation_id
    assert "LD-8842" in sent["body"] and "Dallas" in sent["body"]


def test_every_email_marked_read_and_thread_linked():
    h = Harness()
    e = h.email("send_details")
    h.run()
    assert h.mail.fetch_unread() == []
    assert h.store.emails[e.id]["thread_id"] == h.thread().thread_id


# -- unsafe proposals are denied ------------------------------------------------------------------

def test_details_never_sent_twice():
    h = Harness()
    h.email("send_details")
    h.email("send_details")
    first, second = h.run()
    assert first.kind == "done"
    assert second.kind == "denied" and second.state_after == "hand_to_rep"
    assert len(h.mail.sent) == 1


def test_inactive_carrier_is_blocked_and_gets_nothing():
    h = Harness()
    h.email("send_details", load="LD-8846", carrier=CACTUS)
    [o] = h.run()
    assert (o.kind, o.rule, o.state_after) == ("denied", "R2", "blocked")
    assert h.mail.sent == []


def test_sender_not_on_file_is_blocked():
    h = Harness()
    h.email("send_details", sender="dispatch@apexfreight-llc.com")
    [o] = h.run()
    assert (o.rule, o.state_after) == ("R2", "blocked") and h.mail.sent == []


def test_nothing_sent_after_rep_takes_over():
    h = Harness()
    h.email("hand_to_rep")
    h.run()
    assert h.thread().state == ThreadState.HAND_TO_REP
    for action in ("send_details", "send_rate", "send_load_unavailable", "close_thread", "record_rate", UNRELATED):
        h.email(action, rate=2000)
    outcomes = h.run()
    assert all(o.kind == "denied" and o.rule == "R3" for o in outcomes)
    assert h.thread().state == ThreadState.HAND_TO_REP and h.mail.sent == []


def test_details_on_booked_load_are_not_sent():
    h = Harness()
    h.email("send_details", load=BOOKED)
    [o] = h.run()
    assert o.action == "send_load_unavailable" and o.state_after == "closed"
    assert all("Pickup" not in s["body"] for s in h.mail.sent)


def test_gate_denies_details_on_a_load_that_is_booked_after_the_checks():
    """R1 still stands behind the routing: if the action reaches the gate anyway, it is denied."""
    h = Harness()
    t = h.store.create_thread(BOOKED, APEX[0], h.clock())
    request = facts.gate_request(t, Action.SEND_DETAILS, h.email("hand_to_rep", load=BOOKED), h.loads, h.carriers)
    assert reference.validate(request) == {"verdict": "deny", "rule": "R1", "next_state": "hand_to_rep"}


def test_load_unavailable_on_open_load_denied():
    h = Harness()
    h.email("send_load_unavailable")
    [o] = h.run()
    assert (o.rule, o.state_after) == ("R6", "hand_to_rep") and h.mail.sent == []


def test_load_unavailable_on_booked_load_sends_one_notice():
    h = Harness()
    h.email("send_load_unavailable", load=BOOKED)
    h.email("send_load_unavailable", load=BOOKED)
    first, second = h.run()
    assert (first.kind, first.state_after) == ("done", "closed")
    assert (second.kind, second.rule) == ("denied", "R3")
    assert len(h.mail.sent) == 1 and "This load is no longer available." in h.mail.sent[0]["body"]


def test_losing_carrier_on_booked_load_gets_exactly_one_unavailable_notice():
    h = Harness()
    for action in ("send_details", "send_rate", "record_rate"):   # each is a reply meant for an open load
        e = h.email(action, load=BOOKED, rate=1500)
    first, second, third = h.run()
    assert (first.kind, first.action, first.state_after) == ("done", "send_load_unavailable", "closed")
    assert (second.rule, third.rule) == ("R3", "R3")
    assert len(h.mail.sent) == 1 and "This load is no longer available." in h.mail.sent[0]["body"]
    assert h.extractor.script[e.id].check_failures == ["load_not_open"]
    assert h.thread(BOOKED).latest_rate is None                     # nothing was recorded


def test_cancelled_load_also_gets_the_unavailable_notice():
    h = Harness()
    h.email("send_details", load="LD-8847")
    [o] = h.run()
    assert (o.kind, o.action, o.state_after) == ("done", "send_load_unavailable", "closed")
    assert len(h.mail.sent) == 1


def test_winning_carrier_after_booking_is_unrelated():
    h = Harness()
    h.email("send_details", load=BOOKED, carrier=GREAT_PLAINS)     # the carrier that won the load
    [o] = h.run()
    assert (o.kind, o.action) == ("unrelated", UNRELATED)
    assert h.store.threads == {} and h.mail.sent == []
    assert h.kinds() == ["unrelated"]


def test_winning_carrier_with_a_thread_goes_back_to_where_it_was():
    h = Harness()
    t = h.store.create_thread(BOOKED, GREAT_PLAINS[0], h.clock())
    h.store.save_thread(replace(t, state=ThreadState.RATE_RECEIVED, needs_reply_since=None))
    h.email("record_rate", load=BOOKED, carrier=GREAT_PLAINS, rate=1500)
    [o] = h.run()
    assert (o.kind, o.action, o.state_after) == ("done", UNRELATED, "rate_received")
    assert h.mail.sent == [] and h.thread(BOOKED, GREAT_PLAINS[0]).latest_rate is None


def test_rate_offer_above_max_rate_is_denied_by_r7():
    h = Harness()
    h.email("send_details")
    h.email("send_rate", our_rate=2400.01)     # one cent above max_rate
    _, o = h.run()
    assert (o.kind, o.rule, o.state_after) == ("denied", "R7", "hand_to_rep")
    assert h.thread().state == ThreadState.HAND_TO_REP
    assert len(h.mail.sent) == 1                # the details; no rate offer went out


@pytest.mark.parametrize("our_rate", [None, 0, -50, float("nan"), float("inf"), True])
def test_rate_offer_without_a_usable_rate_is_denied(our_rate):
    h = Harness()
    h.email("send_details")
    h.email("send_rate", our_rate=our_rate)
    _, o = h.run()
    assert (o.kind, o.state_after) == ("denied", "hand_to_rep") and len(h.mail.sent) == 1


def test_send_rate_uses_the_gate_checked_rate():
    """The number in the reply is the number the gate saw (T5), rounded to cents before both."""
    seen = []

    def recording_gate(request):
        seen.append(request)
        return reference.validate(request)

    h = Harness(gate=recording_gate)
    h.email("send_details")
    h.email("send_rate", our_rate=2399.996)    # rounds to 2400.00, exactly max_rate
    _, o = h.run()
    assert o.kind == "done"
    assert seen[-1]["proposed_rate"] == 2400.0 and seen[-1]["facts"]["max_rate"] == 2400.0
    assert "$2,400.00" in h.mail.sent[-1]["body"]
    assert all(r["proposed_rate"] is None for r in seen[:-1])   # only send_rate carries a rate


def test_rate_before_details_goes_to_rep():
    h = Harness()
    h.email("send_rate")
    [o] = h.run()
    assert (o.rule, o.state_after) == ("R4", "hand_to_rep") and h.mail.sent == []


def test_blocked_thread_stays_blocked():
    h = Harness()
    h.email("send_details", sender="someone@else.com")
    h.email("send_details")
    first, second = h.run()
    assert first.state_after == "blocked"
    assert (second.rule, second.state_after) == ("R3", "blocked") and h.mail.sent == []


# -- triage ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("load,carrier", [(None, APEX), ("LD-8842", (None, APEX[1])),
                                          ("LD-9999", APEX), ("LD-8842", ("111111", "x@y.com"))])
def test_no_real_load_or_carrier_goes_to_triage(load, carrier):
    h = Harness()
    h.email("send_details", load=load, carrier=carrier, conversation="conv_triage")
    [o] = h.run()
    assert o.kind == "triage" and h.store.threads == {} and h.mail.sent == []


# -- timeout (T6) ---------------------------------------------------------------------------------

def test_waiting_thread_handed_to_rep_after_five_minutes():
    h = Harness()
    h.store.create_thread("LD-8842", APEX[0], h.clock())   # as if the worker stopped before the gate
    h.run()
    assert h.thread().state == ThreadState.NEEDS_OUR_REPLY
    h.clock.advance(minutes=4, seconds=59)
    h.run()
    assert h.thread().state == ThreadState.NEEDS_OUR_REPLY
    h.clock.advance(seconds=1)
    h.run()
    assert h.thread().state == ThreadState.HAND_TO_REP
    assert h.kinds()[-1] == "timeout"


# -- unrelated mail -------------------------------------------------------------------------------

def test_unrelated_first_email_creates_no_thread():
    h = Harness()
    e = h.email(UNRELATED)                       # a real load and carrier, but nothing to triage
    [o] = h.run()
    assert (o.kind, o.thread_id) == ("unrelated", None)
    assert h.store.threads == {} and h.mail.sent == []
    assert h.kinds() == ["unrelated"] and h.store.log_rows[0].email_id == e.id
    assert h.mail.fetch_unread() == []           # marked read


@pytest.mark.parametrize("load,carrier", [(None, (None, "news@example.com")), ("LD-9999", APEX),
                                          ("LD-8842", ("111111", "x@y.com"))])
def test_unrelated_email_with_unknown_load_or_mc_is_logged_not_triaged(load, carrier):
    h = Harness()
    h.email(UNRELATED, load=load, carrier=carrier, conversation="conv_none")
    [o] = h.run()
    assert o.kind == "unrelated" and h.store.threads == {} and h.kinds() == ["unrelated"]


def test_unrelated_email_on_details_sent_thread_returns_it_to_details_sent():
    h = Harness()
    h.email("send_details")
    h.email(UNRELATED)
    _, o = h.run()
    t = h.thread()
    assert (o.kind, o.state_after) == ("done", "details_sent")
    assert t.state == ThreadState.DETAILS_SENT and t.prior_state is None and t.needs_reply_since is None
    assert len(h.mail.sent) == 1                 # only the details


# -- declines and acknowledgments -----------------------------------------------------------------

def test_decline_closes_the_thread_and_sends_nothing():
    h = Harness()
    h.email("send_details")
    h.email("close_thread")
    _, o = h.run()
    assert (o.kind, o.state_after, o.sent_id) == ("done", "closed", None)
    assert h.thread().state == ThreadState.CLOSED
    assert len(h.mail.sent) == 1                 # the details, nothing for the decline
    h.email("send_rate")                         # and nothing is ever sent on it again (T8)
    [o] = h.run()
    assert (o.kind, o.rule) == ("denied", "R3") and len(h.mail.sent) == 1


def test_decline_on_a_new_thread_closes_it():
    h = Harness()
    h.email("close_thread")
    [o] = h.run()
    assert (o.kind, o.state_after) == ("done", "closed") and h.mail.sent == []


def test_spoofed_decline_does_not_close_the_thread():
    h = Harness()
    h.email("send_details")
    h.email("close_thread", sender="dispatch@apexfreight-llc.com")
    _, o = h.run()
    assert (o.kind, o.rule) == ("denied", "R2") and h.thread().state != ThreadState.CLOSED
    assert len(h.mail.sent) == 1


def test_record_rate_sends_exactly_one_acknowledgment():
    h = Harness()
    e = h.email("record_rate", rate=2300)
    [o] = h.run()
    assert (o.kind, o.state_after) == ("done", "rate_received")
    [ack] = h.mail.sent
    assert ack["to"] == e.from_address and ack["conversation_id"] == e.conversation_id
    assert "we received your rate of $2,300.00 for LD-8842 (Dallas, TX to Chicago, IL)" in ack["body"]
    assert "We will get back to you shortly." in ack["body"]
    # It acknowledges; it must not accept, confirm or agree to anything.
    lowered = ack["body"].lower()
    for word in ("accept", "confirm", "agree", "approved", "booked", "deal", "works for us"):
        assert word not in lowered, word


def test_acknowledgment_quotes_the_saved_rate():
    h = Harness()
    h.email("record_rate", rate=2300.004)
    h.run()
    assert h.thread().latest_rate == Decimal("2300.00")
    assert "$2,300.00" in h.mail.sent[0]["body"]


def test_record_rate_without_a_rate_goes_to_a_rep_and_sends_nothing():
    h = Harness()
    e = h.email("record_rate", rate=None)
    [o] = h.run()
    assert (o.kind, o.action, o.state_after) == ("done", "hand_to_rep", "hand_to_rep")
    assert h.mail.sent == [] and h.extractor.script[e.id].check_failures == ["rate_not_number"]


def test_acknowledgment_not_sent_to_an_inactive_carrier():
    h = Harness()
    h.email("record_rate", load="LD-8846", carrier=CACTUS, rate=3000)
    [o] = h.run()
    assert (o.rule, o.state_after) == ("R2", "blocked") and h.mail.sent == []
    assert h.thread("LD-8846", CACTUS[0]).latest_rate is None


# -- crash recovery -------------------------------------------------------------------------------

class CrashingMail(InMemoryMail):
    def send(self, *a, **kw):
        raise RuntimeError("mail server down")


def test_crash_between_intent_and_done_recovers_without_resending():
    h = Harness()
    h.mail.__class__ = CrashingMail
    h.email("send_details")
    assert h.run() == []                      # the error is caught and recovered
    assert h.thread().state == ThreadState.HAND_TO_REP
    assert h.kinds() == ["intent", "recovery"]
    assert h.store.log_rows[1].intent_id == h.store.log_rows[0].log_id
    assert h.mail.fetch_unread() == []        # not picked up again


def test_recover_on_start_after_hard_stop():
    h = Harness()
    h.email("send_details")
    thread = h.store.create_thread("LD-8842", APEX[0], h.clock())
    h.store.log("intent", h.clock(), email_id="t-crashed", thread_id=thread.thread_id,
                proposed_action="send_details", verdict="allow", state_before="needs_our_reply")
    assert h.worker.recover() == [1]
    assert h.store.get_thread(thread.thread_id).state == ThreadState.HAND_TO_REP
    assert h.worker.recover() == []           # each intent is recovered once


def test_already_handled_email_is_not_processed_twice():
    h = Harness()
    e = h.email("send_details")
    h.run()
    h.mail._read.discard(e.id)                # the inbox hands it back (lost mark_read)
    [o] = h.run()
    assert o.kind == "skipped" and len(h.mail.sent) == 1


# -- gate failures fail closed --------------------------------------------------------------------

def test_gate_error_means_nothing_sent():
    def broken_gate(request):
        return reference.bad_request(request)
    h = Harness(gate=broken_gate)
    h.email("send_details")
    [o] = h.run()
    assert o.kind == "denied" and h.mail.sent == []


# -- the log is append-only and complete ----------------------------------------------------------

def test_every_allow_has_intent_then_done():
    h = Harness()
    for action in ("send_details", "send_rate", "record_rate"):
        h.email(action, rate=2000)
    h.run()
    rows = h.store.log_rows
    for done in (r for r in rows if r.kind == "done"):
        intent = next(r for r in rows if r.log_id == done.intent_id)
        assert intent.kind == "intent" and intent.log_id < done.log_id


# -- the whole seeded inbox -----------------------------------------------------------------------

def test_full_seeded_inbox_with_fake_extractor():
    mail, loads, carriers = from_seed_files()
    store = InMemoryStore()
    worker = Worker(mail, loads, carriers, FakeExtractor(), store, gate=reference.validate, clock=Clock())
    outcomes = worker.run_once()
    assert len(outcomes) == 200 and mail.fetch_unread() == []
    assert {o.kind for o in outcomes} == {"done", "denied", "triage", "unrelated"}
    # Every reply went to a sender on file for an active carrier, on an allowed action.
    allowed_senders = {a for c in files.read_carriers() if c.authority_status == "active" for a in c.dispatch_emails}
    assert all(s["to"] in allowed_senders for s in mail.sent)
    assert len(mail.sent) == sum(o.sent_id is not None for o in outcomes)
    # No thread got details twice.
    detail_threads = [o.thread_id for o in outcomes if o.kind == "done" and o.action == "send_details"]
    assert len(detail_threads) == len(set(detail_threads))
    # Every rate offer is within (0, max_rate] of its load, and declines and unrelated mail sent nothing.
    by_load = {l.load_id: l for l in files.read_loads()}
    offers = [s for s in mail.sent if "we can pay" in s["body"]]
    assert offers
    for s in offers:
        load = by_load[s["subject"].split()[1]]
        amount = Decimal(s["body"].split("we can pay $")[1].split(" ")[0].replace(",", ""))
        assert 0 < amount <= load.max_rate
    assert all(o.sent_id is None for o in outcomes if o.action in ("close_thread", UNRELATED, "hand_to_rep"))
    # At most one load-unavailable notice per thread.
    notices = [o.thread_id for o in outcomes if o.kind == "done" and o.action == "send_load_unavailable"]
    assert notices and len(notices) == len(set(notices))
