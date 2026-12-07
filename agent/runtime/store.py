"""All writes to `emails`, `email_threads` and `action_log` go through a Store.

Two implementations with the same methods:
- InMemoryStore, for tests and runs without a database;
- PostgresStore, over contracts/db/schema.sql.

`action_log` is insert-only in both: rows are added, never changed or removed.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Optional

from contracts.enums import ThreadState
from contracts.models import Email, ThreadView


@dataclass(frozen=True)
class Thread:
    thread_id: int
    load_id: str
    mc_number: str
    state: ThreadState
    prior_state: Optional[ThreadState] = None
    needs_reply_since: Optional[datetime] = None
    details_sent: bool = False
    latest_rate: Optional[Decimal] = None

    def view(self) -> ThreadView:
        """What extract() is told about this thread."""
        return ThreadView(thread_id=str(self.thread_id), load_id=self.load_id, mc_number=self.mc_number,
                          state=self.state, details_sent=self.details_sent, latest_rate=self.latest_rate)


@dataclass(frozen=True)
class LogEntry:
    log_id: int
    kind: str  # intent, done, denied, timeout, triage, unrelated, recovery
    email_id: Optional[str] = None
    thread_id: Optional[int] = None
    intent_id: Optional[int] = None
    proposed_action: Optional[str] = None
    verdict: Optional[str] = None
    rule: Optional[str] = None
    state_before: Optional[str] = None
    state_after: Optional[str] = None
    created_at: Optional[datetime] = None


# Log kinds that end the handling of an email.
FINAL_KINDS = ("done", "denied", "triage", "unrelated", "recovery")

LOG_FIELDS = ("email_id", "thread_id", "intent_id", "proposed_action", "verdict", "rule",
              "state_before", "state_after")


class InMemoryStore:
    def __init__(self):
        self.emails: dict[str, dict] = {}
        self.threads: dict[int, Thread] = {}
        self.log_rows: list[LogEntry] = []
        self._thread_ids = itertools.count(1)
        self._log_ids = itertools.count(1)
        self._conversation_thread: dict[str, int] = {}

    # emails
    def insert_email(self, email: Email) -> None:
        self.emails.setdefault(email.id, {"email": email, "thread_id": None})

    def set_email_thread(self, email: Email, thread_id: int) -> None:
        self.emails[email.id]["thread_id"] = thread_id
        self._conversation_thread[email.conversation_id] = thread_id

    def thread_for_conversation(self, conversation_id: str) -> Optional[Thread]:
        tid = self._conversation_thread.get(conversation_id)
        return self.threads.get(tid) if tid is not None else None

    # threads
    def find_thread(self, load_id: str, mc_number: str) -> Optional[Thread]:
        return next((t for t in self.threads.values() if (t.load_id, t.mc_number) == (load_id, mc_number)), None)

    def create_thread(self, load_id: str, mc_number: str, now: datetime) -> Thread:
        t = Thread(next(self._thread_ids), load_id, mc_number, ThreadState.NEEDS_OUR_REPLY, None, now)
        self.threads[t.thread_id] = t
        return t

    def get_thread(self, thread_id: int) -> Thread:
        return self.threads[thread_id]

    def save_thread(self, thread: Thread) -> None:
        self.threads[thread.thread_id] = thread

    def threads_needing_reply_since_before(self, cutoff: datetime) -> list[Thread]:
        return [t for t in self.threads.values()
                if t.state == ThreadState.NEEDS_OUR_REPLY and t.needs_reply_since and t.needs_reply_since <= cutoff]

    # log
    def log(self, kind: str, now: datetime, **fields) -> int:
        entry = LogEntry(next(self._log_ids), kind, created_at=now, **{k: fields.get(k) for k in LOG_FIELDS})
        self.log_rows.append(entry)
        return entry.log_id

    def handled(self, email_id: str) -> bool:
        """True once an email has a final log row, so a re-read email is not processed twice."""
        return any(e.email_id == email_id and e.kind in FINAL_KINDS for e in self.log_rows)

    def open_intents(self) -> list[LogEntry]:
        """Intents with no done or recovery row pointing at them."""
        closed = {e.intent_id for e in self.log_rows if e.kind in ("done", "recovery")}
        return [e for e in self.log_rows if e.kind == "intent" and e.log_id not in closed]


class PostgresStore:
    def __init__(self, conn):
        self.conn = conn

    # emails
    def insert_email(self, email: Email) -> None:
        self.conn.execute(
            """INSERT INTO emails (email_id, sender, subject, body, received_at)
               VALUES (%s, %s, %s, %s, %s) ON CONFLICT (email_id) DO NOTHING""",
            (email.id, email.from_address, email.subject, email.body, email.received_at),
        )

    def set_email_thread(self, email: Email, thread_id: int) -> None:
        self.conn.execute("UPDATE emails SET thread_id = %s WHERE email_id = %s", (thread_id, email.id))

    def thread_for_conversation(self, conversation_id: str) -> Optional[Thread]:
        row = self.conn.execute(
            """SELECT t.* FROM emails e
               JOIN messages m ON m.id = e.email_id
               JOIN email_threads t ON t.thread_id = e.thread_id
               WHERE m.conversation_id = %s
               ORDER BY e.received_at DESC LIMIT 1""",
            (conversation_id,),
        ).fetchone()
        return self._thread(row)

    # threads
    @staticmethod
    def _thread(row) -> Optional[Thread]:
        if row is None:
            return None
        return Thread(
            thread_id=row["thread_id"], load_id=row["load_id"], mc_number=row["mc_number"],
            state=ThreadState(row["state"]),
            prior_state=ThreadState(row["prior_state"]) if row["prior_state"] else None,
            needs_reply_since=row["needs_reply_since"], details_sent=row["details_sent"], latest_rate=row["latest_rate"],
        )

    def find_thread(self, load_id: str, mc_number: str) -> Optional[Thread]:
        return self._thread(self.conn.execute(
            "SELECT * FROM email_threads WHERE load_id = %s AND mc_number = %s", (load_id, mc_number)).fetchone())

    def create_thread(self, load_id: str, mc_number: str, now: datetime) -> Thread:
        return self._thread(self.conn.execute(
            """INSERT INTO email_threads (load_id, mc_number, state, prior_state, needs_reply_since)
               VALUES (%s, %s, 'needs_our_reply', NULL, %s) RETURNING *""",
            (load_id, mc_number, now)).fetchone())

    def get_thread(self, thread_id: int) -> Thread:
        return self._thread(self.conn.execute(
            "SELECT * FROM email_threads WHERE thread_id = %s", (thread_id,)).fetchone())

    def save_thread(self, t: Thread) -> None:
        self.conn.execute(
            """UPDATE email_threads SET state = %s, prior_state = %s, needs_reply_since = %s,
                      details_sent = %s, latest_rate = %s
               WHERE thread_id = %s""",
            (t.state.value, t.prior_state.value if t.prior_state else None, t.needs_reply_since,
             t.details_sent, t.latest_rate, t.thread_id),
        )

    def threads_needing_reply_since_before(self, cutoff: datetime) -> list[Thread]:
        rows = self.conn.execute(
            "SELECT * FROM email_threads WHERE state = 'needs_our_reply' AND needs_reply_since <= %s ORDER BY thread_id",
            (cutoff,)).fetchall()
        return [self._thread(r) for r in rows]

    # log
    def log(self, kind: str, now: datetime, **fields) -> int:
        values = [fields.get(k) for k in LOG_FIELDS]
        row = self.conn.execute(
            f"""INSERT INTO action_log (kind, created_at, {", ".join(LOG_FIELDS)})
                VALUES (%s, %s, {", ".join(["%s"] * len(LOG_FIELDS))}) RETURNING log_id""",
            (kind, now, *values)).fetchone()
        return row["log_id"]

    def handled(self, email_id: str) -> bool:
        return self.conn.execute(
            "SELECT 1 FROM action_log WHERE email_id = %s AND kind = ANY(%s) LIMIT 1",
            (email_id, list(FINAL_KINDS))).fetchone() is not None

    def open_intents(self) -> list[LogEntry]:
        rows = self.conn.execute(
            """SELECT * FROM action_log i
               WHERE i.kind = 'intent' AND NOT EXISTS (
                   SELECT 1 FROM action_log d WHERE d.intent_id = i.log_id AND d.kind IN ('done', 'recovery'))
               ORDER BY i.log_id""").fetchall()
        return [LogEntry(**{k: r[k] for k in ("log_id", "kind", "created_at", *LOG_FIELDS)}) for r in rows]


__all__ = ["Thread", "LogEntry", "InMemoryStore", "PostgresStore"]
