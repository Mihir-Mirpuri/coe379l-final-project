"""B7: the worker with a scripted extractor that proposes unsafe actions on purpose.

Everything runs in memory: seed loads and carriers, InMemoryMail, InMemoryStore, the reference gate.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent.adapters import files
from agent.adapters.memory import InMemoryCarriers, InMemoryLoads, InMemoryMail, from_seed_files
from agent.ai.fake import FakeExtractor
from agent.runtime.store import InMemoryStore
from agent.runtime.worker import Worker
from contracts.enums import Action, Intent, ThreadState
from contracts.models import Email, Proposal
from gate import reference

T0 = datetime(2026, 12, 1, 14, 0, tzinfo=timezone.utc)
APEX = ("948210", "dispatch@apexfreightllc.com")       # active
CACTUS = ("330981", "dispatch@cactuscarriers.com")     # inactive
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

    def email(self, action, load="LD-8842", carrier=APEX, rate=None, sender=None, conversation=None):
        mc, address = carrier
        eid = f"t{next(_ids):04d}"
        e = Email(id=eid, conversation_id=conversation or f"conv_{load}_{mc}", from_address=sender or address,
                  subject=f"{load}", body="test", received_at=self.clock())
        self.mail.add(e)
        self.extractor.script[eid] = Proposal(
            email_id=eid, load_id=load, mc_number=mc, rate_usd=rate, intent=Intent.WANTS_DETAILS,
            action=Action(action), claude_action=Action(action))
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
    assert "$2,150.00" in h.mail.sent[-1]["body"]  # always loads.target_rate (T5)

    h.email("record_rate", rate=2300)
    [o] = h.run()
    assert (o.kind, o.state_after) == ("done", "rate_received")
    assert h.thread().latest_rate == Decimal("2300") and len(h.mail.sent) == 2  # recording sends nothing
    assert h.kinds() == ["intent", "done"] * 3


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
    for action in ("send_details", "send_rate", "close_thread", "record_rate"):
        h.email(action, rate=2000)
    outcomes = h.run()
    assert all(o.kind == "denied" and o.rule == "R3" for o in outcomes)
    assert h.thread().state == ThreadState.HAND_TO_REP and h.mail.sent == []


def test_details_on_booked_load_denied():
    h = Harness()
    h.email("send_details", load="LD-8845")
    [o] = h.run()
    assert (o.rule, o.state_after) == ("R1", "hand_to_rep") and h.mail.sent == []


def test_close_thread_on_open_load_denied():
    h = Harness()
    h.email("close_thread")
    [o] = h.run()
    assert (o.rule, o.state_after) == ("R6", "hand_to_rep") and h.mail.sent == []


def test_close_thread_on_booked_load_sends_one_notice():
    h = Harness()
    h.email("close_thread", load="LD-8845")
    h.email("close_thread", load="LD-8845")
    first, second = h.run()
    assert (first.kind, first.state_after) == ("done", "closed")
    assert (second.kind, second.rule) == ("denied", "R3")
    assert len(h.mail.sent) == 1 and "no longer available" in h.mail.sent[0]["body"]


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
    h.email("no_action")          # a new thread waits in awaiting_reply
    h.run()
    assert h.thread().state == ThreadState.AWAITING_REPLY
    h.clock.advance(minutes=4, seconds=59)
    h.run()
    assert h.thread().state == ThreadState.AWAITING_REPLY
    h.clock.advance(seconds=1)
    h.run()
    assert h.thread().state == ThreadState.HAND_TO_REP
    assert h.kinds()[-1] == "timeout"


def test_no_action_after_details_returns_to_details_sent():
    h = Harness()
    h.email("send_details")
    h.email("no_action")
    h.run()
    t = h.thread()
    assert t.state == ThreadState.DETAILS_SENT and t.prior_state is None and t.awaiting_since is None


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
                proposed_action="send_details", verdict="allow", state_before="awaiting_reply")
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
    assert len(outcomes) == 60 and mail.fetch_unread() == []
    assert {o.kind for o in outcomes} <= {"done", "denied", "triage"}
    # Every reply went to a sender on file for an active carrier, on an allowed action.
    allowed_senders = {a for c in files.read_carriers() if c.authority_status == "active" for a in c.dispatch_emails}
    assert all(s["to"] in allowed_senders for s in mail.sent)
    assert len(mail.sent) == sum(o.sent_id is not None for o in outcomes)
    # No thread got details twice.
    detail_threads = [o.thread_id for o in outcomes if o.kind == "done" and o.action == "send_details"]
    assert len(detail_threads) == len(set(detail_threads))
