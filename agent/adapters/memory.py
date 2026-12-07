"""In-memory adapters: the stand-in Half B uses until the Postgres adapters are merged.

They implement contracts.adapters exactly and need no database.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timezone
from typing import Iterable, Optional

from contracts.models import Carrier, Email, Load
from agent.adapters import files


class InMemoryMail:
    def __init__(self, inbox: Iterable[Email] = ()):
        self._inbox: dict[str, Email] = {e.id: e for e in inbox}
        self._read: set[str] = set()
        self.sent: list[dict] = []
        self._ids = itertools.count(1)

    def add(self, email: Email) -> None:
        self._inbox[email.id] = email

    def fetch_unread(self) -> list[Email]:
        unread = [e for e in self._inbox.values() if e.id not in self._read]
        return sorted(unread, key=lambda e: e.received_at)

    def mark_read(self, email_id: str) -> None:
        if email_id not in self._inbox:
            raise KeyError(email_id)
        self._read.add(email_id)

    def send(self, to: str, subject: str, body: str, conversation_id: str) -> str:
        message_id = f"sent_{next(self._ids):05d}"
        self.sent.append({
            "id": message_id,
            "to": to,
            "subject": subject,
            "body": body,
            "conversation_id": conversation_id,
            "sent_at": datetime.now(timezone.utc),
        })
        return message_id


class InMemoryLoads:
    def __init__(self, loads: Iterable[Load]):
        self._loads = {l.load_id: l for l in loads}

    def get(self, load_id: str) -> Optional[Load]:
        return self._loads.get(load_id)

    def list_open(self) -> list[Load]:
        return [l for l in self._loads.values() if l.status == "open"]


class InMemoryCarriers:
    def __init__(self, carriers: Iterable[Carrier]):
        self._carriers = {c.mc_number: c for c in carriers}

    def get(self, mc_number: str) -> Optional[Carrier]:
        return self._carriers.get(mc_number)


def from_seed_files() -> tuple[InMemoryMail, InMemoryLoads, InMemoryCarriers]:
    """All three adapters filled from data/seed and data/emails."""
    return (
        InMemoryMail(files.read_emails()),
        InMemoryLoads(files.read_loads()),
        InMemoryCarriers(files.read_carriers()),
    )
