"""Interfaces for the systems the agent talks to. Half A implements them; Half B calls them."""
from __future__ import annotations

from typing import Optional, Protocol

from contracts.models import Carrier, Email, Load


class MailAdapter(Protocol):
    def fetch_unread(self) -> list[Email]: ...
    def mark_read(self, email_id: str) -> None: ...
    def send(self, to: str, subject: str, body: str, conversation_id: str) -> str:
        """Send an email and return its message id."""
        ...


class LoadAdapter(Protocol):
    def get(self, load_id: str) -> Optional[Load]: ...
    def list_open(self) -> list[Load]: ...


class CarrierAdapter(Protocol):
    def get(self, mc_number: str) -> Optional[Carrier]: ...
