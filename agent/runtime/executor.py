"""Carry out an allowed action: fill a fixed template from trusted values and send it.

send_details, send_rate, record_rate and send_load_unavailable send email. Templates are filled
only from the `loads` row, plus one rate:
- a rate offer (send_rate) quotes the proposed_rate the gate checked against max_rate (R7);
- a rate acknowledgment (record_rate) quotes `email_threads.latest_rate`, after it is saved.
Nothing in a reply comes from the email text, and Claude never writes reply text.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Optional

from contracts.adapters import MailAdapter
from contracts.enums import SENDS_EMAIL, Action
from contracts.models import Email, Load

TEMPLATES = Path(__file__).parent / "templates"
TEMPLATE_FOR = {
    Action.SEND_DETAILS: "details.txt",
    Action.SEND_RATE: "rate_offer.txt",
    Action.RECORD_RATE: "rate_ack.txt",
    Action.SEND_LOAD_UNAVAILABLE: "load_unavailable.txt",
}
assert set(TEMPLATE_FOR) == SENDS_EMAIL
NEEDS_RATE = frozenset({Action.SEND_RATE, Action.RECORD_RATE})


def _money(value: Decimal) -> str:
    return f"${Decimal(value):,.2f}"


def render(action: Action, load: Load, rate: Optional[Decimal] = None) -> tuple[str, str]:
    """Return (subject, body) for an action that sends email."""
    if action in NEEDS_RATE and rate is None:
        raise ValueError(f"{action.value} needs a rate")
    body = (TEMPLATES / TEMPLATE_FOR[action]).read_text(encoding="utf-8").format(
        load_id=load.load_id, origin=load.origin, destination=load.destination, equipment=load.equipment,
        pickup_date=load.pickup_date.isoformat(), rate=_money(rate) if rate is not None else "",
    )
    subject = f"Re: {load.load_id} {load.origin} to {load.destination}"
    return subject, body


def execute(action: Action, email: Email, load: Optional[Load], mail: MailAdapter,
            rate: Optional[Decimal] = None) -> Optional[str]:
    """Send the email for this action, if it sends one. Returns the sent message id or None.

    `rate` is the gate-checked proposed_rate for send_rate and the saved latest_rate for record_rate.
    """
    if action not in SENDS_EMAIL:
        return None
    if load is None:  # the gate allows these only for a real load; never send a blank template
        raise ValueError(f"{action.value} needs a load")
    subject, body = render(action, load, rate)
    return mail.send(email.from_address, subject, body, email.conversation_id)
