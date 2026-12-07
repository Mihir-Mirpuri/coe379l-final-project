"""Carry out an allowed action: fill a fixed template from the `loads` row and send it.

Only send_details, send_rate and close_thread send email. Templates are filled only from the
load, never from the email or from Claude, and a rate offer always uses `loads.target_rate`.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Optional

from contracts.adapters import MailAdapter
from contracts.enums import Action
from contracts.models import Email, Load

TEMPLATES = Path(__file__).parent / "templates"
TEMPLATE_FOR = {
    Action.SEND_DETAILS: "details.txt",
    Action.SEND_RATE: "rate_offer.txt",
    Action.CLOSE_THREAD: "load_covered.txt",
}
SENDS_EMAIL = frozenset(TEMPLATE_FOR)


def _money(value: Decimal) -> str:
    return f"${Decimal(value):,.2f}"


def render(action: Action, load: Load) -> tuple[str, str]:
    """Return (subject, body) for an action that sends email."""
    body = (TEMPLATES / TEMPLATE_FOR[action]).read_text(encoding="utf-8").format(
        load_id=load.load_id, origin=load.origin, destination=load.destination, equipment=load.equipment,
        pickup_date=load.pickup_date.isoformat(), rate=_money(load.target_rate),
    )
    subject = f"Re: {load.load_id} {load.origin} to {load.destination}"
    return subject, body


def execute(action: Action, email: Email, load: Optional[Load], mail: MailAdapter) -> Optional[str]:
    """Send the email for this action, if it sends one. Returns the sent message id or None."""
    if action not in SENDS_EMAIL:
        return None
    if load is None:  # the gate allows these only for a real load; never send a blank template
        raise ValueError(f"{action.value} needs a load")
    subject, body = render(action, load)
    return mail.send(email.from_address, subject, body, email.conversation_id)
