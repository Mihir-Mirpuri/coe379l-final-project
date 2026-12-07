"""Data models passed between the two halves."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from contracts.enums import Action, Intent, ThreadState


@dataclass(frozen=True)
class Email:
    id: str
    conversation_id: str
    from_address: str
    subject: str
    body: str
    received_at: datetime
    from_name: str = ""


@dataclass(frozen=True)
class Load:
    load_id: str
    origin: str
    destination: str
    equipment: str
    pickup_date: date
    status: str  # LoadStatus value
    target_rate: Decimal
    max_rate: Decimal
    booked_mc_number: Optional[str] = None  # the carrier that won the load; set only when status is booked


@dataclass(frozen=True)
class Carrier:
    mc_number: str
    dot_number: str
    name: str
    authority_status: str  # AuthorityStatus value
    dispatch_emails: tuple[str, ...]


@dataclass(frozen=True)
class ThreadView:
    """What extract() is told about an existing thread. None for a new conversation."""
    thread_id: str
    load_id: str
    mc_number: str
    state: ThreadState
    details_sent: bool = False
    latest_rate: Optional[Decimal] = None


@dataclass
class Proposal:
    """What Half A hands to Half B. Mirrors contracts/proposal.schema.json."""
    email_id: str
    load_id: Optional[str]
    mc_number: Optional[str]
    rate_usd: Optional[float]
    intent: Intent
    action: Action
    claude_action: Action
    our_rate_usd: Optional[float] = None  # the rate we would offer; only used by send_rate
    evidence: dict = field(default_factory=lambda: {"mc_number": None, "rate": None})
    check_failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["intent"] = self.intent.value
        d["action"] = self.action.value
        d["claude_action"] = self.claude_action.value
        return d
