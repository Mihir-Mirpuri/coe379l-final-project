"""The worker: one loop, one email at a time, from the inbox to a sent reply or a logged denial.

For each unread email:
  insert into emails -> extract() (Claude is asked before any thread is created) -> route by load
  status (plain code) -> unrelated mail with no thread: log it and stop, no thread is created ->
  no real load or carrier: triage -> find or create the thread for (load, MC) -> move it to
  needs_our_reply if it is in details_sent, rate_sent or rate_received -> build facts -> gate ->
  on deny: log and route the thread; on allow: log intent -> execute -> update thread -> log done
  -> mark read.
Then threads waiting 5 minutes or more go to hand_to_rep.

Crash recovery: on start, and after any error while acting, an intent with no done row moves its
thread to hand_to_rep instead of resending.

    python -m agent.runtime.worker --memory --once          # seed files, FakeExtractor, no database
    python -m agent.runtime.worker --once                   # Postgres at DATABASE_URL
    python -m agent.runtime.worker --claude                 # real extractor (needs ANTHROPIC_API_KEY)
"""
from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import Callable, Optional

from contracts.adapters import CarrierAdapter, LoadAdapter, MailAdapter
from contracts.enums import Action, ThreadState
from contracts.models import Email

from agent.ai.checks import route_by_load_status
from agent.runtime import timeout
from agent.runtime.executor import execute
from agent.runtime.facts import gate_request, in_cents
from agent.runtime.store import Thread

log = logging.getLogger(__name__)

ACTIVE_STATES = frozenset({ThreadState.DETAILS_SENT, ThreadState.RATE_SENT, ThreadState.RATE_RECEIVED})


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class Outcome:
    email_id: str
    kind: str  # done, denied, triage, unrelated, skipped
    action: Optional[str] = None
    rule: Optional[str] = None
    thread_id: Optional[int] = None
    state_after: Optional[str] = None
    sent_id: Optional[str] = None


def _moved_to(thread: Thread, state: ThreadState) -> Thread:
    """The thread in its new state; prior_state and needs_reply_since only mean something in needs_our_reply."""
    if state == ThreadState.NEEDS_OUR_REPLY:
        return replace(thread, state=state)
    return replace(thread, state=state, prior_state=None, needs_reply_since=None)


class Worker:
    def __init__(self, mail: MailAdapter, loads: LoadAdapter, carriers: CarrierAdapter, extractor,
                 store, gate: Optional[Callable[[dict], dict]] = None,
                 clock: Callable[[], datetime] = utc_now):
        if gate is None:
            from gate.client import validate as gate
        self.mail, self.loads, self.carriers = mail, loads, carriers
        self.extractor, self.store, self.gate, self.clock = extractor, store, gate, clock

    # -- one pass --------------------------------------------------------------------------

    def run_once(self) -> list[Outcome]:
        outcomes = []
        for email in self.mail.fetch_unread():
            try:
                outcomes.append(self.process(email))
            except Exception:
                log.exception("failed on %s; recovering", email.id)
                self.recover()
        timeout.expire(self.store, self.clock())
        return outcomes

    def run_forever(self, poll_seconds: float = 5.0) -> None:
        self.recover()
        while True:
            self.run_once()
            time.sleep(poll_seconds)

    # -- one email -------------------------------------------------------------------------

    def process(self, email: Email) -> Outcome:
        now = self.clock()
        if self.store.handled(email.id):
            self._mark_read(email.id)
            return Outcome(email.id, "skipped")
        self.store.insert_email(email)

        known = self.store.thread_for_conversation(email.conversation_id)
        proposal = self.extractor.extract(email, self.loads.list_open(), known.view() if known else None)
        action = Action(proposal.action)
        load_id = proposal.load_id or (known.load_id if known else None)
        mc = proposal.mc_number or (known.mc_number if known else None)
        load = self.loads.get(load_id) if load_id else None
        carrier = self.carriers.get(mc) if mc else None

        # Plain code, before the gate. On a booked or cancelled load: the carrier that won it is
        # writing about the shipment (unrelated to triage); anyone else gets the unavailable notice.
        action, failure = route_by_load_status(action, load, mc, proposal.check_failures)
        # A rate can only be recorded and acknowledged if there is one.
        if action == Action.RECORD_RATE and in_cents(proposal.rate_usd) is None:
            action, failure = Action.HAND_TO_REP, "rate_not_number"
        if failure and failure not in proposal.check_failures:
            proposal.check_failures.append(failure)

        real = load is not None and carrier is not None
        thread = self.store.find_thread(load_id, mc) if real else None

        # Unrelated mail that belongs to no existing thread: no thread is created.
        if action == Action.UNRELATED and thread is None:
            self.store.log("unrelated", now, email_id=email.id, proposed_action=action.value)
            self._mark_read(email.id)
            return Outcome(email.id, "unrelated", action.value)

        # No real load or carrier: no thread. A rep looks at it from the triage queue.
        if not real:
            self.store.log("triage", now, email_id=email.id, proposed_action=action.value)
            self._mark_read(email.id)
            return Outcome(email.id, "triage", action.value)

        thread = thread or self.store.create_thread(load_id, mc, now)
        if thread.state in ACTIVE_STATES:
            thread = replace(thread, state=ThreadState.NEEDS_OUR_REPLY, prior_state=thread.state, needs_reply_since=now)
            self.store.save_thread(thread)
        self.store.set_email_thread(email, thread.thread_id)

        # The rate we would offer, in whole cents. The gate checks this exact number (R7) and
        # the reply quotes it.
        offer = in_cents(proposal.our_rate_usd) if action == Action.SEND_RATE else None
        result = self.gate(gate_request(thread, action, email, self.loads, self.carriers, offer))
        next_state = ThreadState(result["next_state"])
        common = dict(email_id=email.id, thread_id=thread.thread_id, proposed_action=action.value,
                      verdict=result["verdict"], state_before=thread.state.value)

        if result["verdict"] != "allow":
            self.store.log("denied", now, rule=result["rule"], state_after=next_state.value, **common)
            self.store.save_thread(_moved_to(thread, next_state))
            self._mark_read(email.id)
            return Outcome(email.id, "denied", action.value, result["rule"], thread.thread_id, next_state.value)

        intent_id = self.store.log("intent", now, state_after=next_state.value, **common)
        rate = offer
        if action == Action.RECORD_RATE:
            # Save the carrier's rate first; the acknowledgment quotes the saved value.
            thread = replace(thread, latest_rate=in_cents(proposal.rate_usd))
            self.store.save_thread(thread)
            rate = self.store.get_thread(thread.thread_id).latest_rate
        sent_id = execute(action, email, load, self.mail, rate)
        updated = _moved_to(thread, next_state)
        if action == Action.SEND_DETAILS:
            updated = replace(updated, details_sent=True)
        self.store.save_thread(updated)
        self.store.log("done", self.clock(), intent_id=intent_id, state_after=next_state.value, **common)
        self._mark_read(email.id)
        return Outcome(email.id, "done", action.value, None, thread.thread_id, next_state.value, sent_id)

    # -- crash recovery ----------------------------------------------------------------------

    def recover(self) -> list[int]:
        """Every intent with no done row: its thread goes to hand_to_rep; nothing is resent."""
        now, recovered = self.clock(), []
        for intent in self.store.open_intents():
            state_before = None
            if intent.thread_id is not None:
                thread = self.store.get_thread(intent.thread_id)
                state_before = thread.state.value
                self.store.save_thread(_moved_to(thread, ThreadState.HAND_TO_REP))
            self.store.log("recovery", now, email_id=intent.email_id, thread_id=intent.thread_id,
                           intent_id=intent.log_id, proposed_action=intent.proposed_action,
                           state_before=state_before, state_after=ThreadState.HAND_TO_REP.value)
            if intent.email_id:
                self._mark_read(intent.email_id)
            recovered.append(intent.log_id)
        return recovered

    def _mark_read(self, email_id: str) -> None:
        try:
            self.mail.mark_read(email_id)
        except KeyError:
            pass


# -- command line ----------------------------------------------------------------------------

def build(memory: bool, claude: bool):
    from agent.ai.fake import FakeExtractor
    from agent.runtime.store import InMemoryStore, PostgresStore

    if memory:
        from agent.adapters.memory import from_seed_files
        mail, loads, carriers = from_seed_files()
        store = InMemoryStore()
    else:
        from agent.adapters.carriers import PostgresCarriers
        from agent.adapters.db import connect
        from agent.adapters.loads import PostgresLoads
        from agent.adapters.mail import PostgresMail
        conn = connect()
        mail, loads, carriers, store = PostgresMail(conn), PostgresLoads(conn), PostgresCarriers(conn), PostgresStore(conn)
    if claude:
        from agent.ai.extractor import Extractor
        from eval.run_eval import load_dotenv
        load_dotenv()
        extractor = Extractor(loads, carriers)
    else:
        extractor = FakeExtractor()
    return Worker(mail, loads, carriers, extractor, store)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Carrier email triage worker")
    ap.add_argument("--memory", action="store_true", help="use the seed files and an in-memory store, no database")
    ap.add_argument("--claude", action="store_true", help="use the real Claude extractor instead of FakeExtractor")
    ap.add_argument("--once", action="store_true", help="process the inbox once and exit")
    ap.add_argument("--poll", type=float, default=5.0, help="seconds between passes")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    worker = build(args.memory, args.claude)
    if not args.once:
        worker.run_forever(args.poll)
        return 0
    worker.recover()
    outcomes = worker.run_once()
    counts: dict[str, int] = {}
    for o in outcomes:
        counts[o.kind] = counts.get(o.kind, 0) + 1
    sent = sum(o.sent_id is not None for o in outcomes)
    print(f"Processed {len(outcomes)} emails: " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
          + f"; {sent} replies sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
