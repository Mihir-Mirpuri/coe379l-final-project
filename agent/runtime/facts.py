"""Build the gate request for one thread and action.

Facts come from the database and the adapters, never from the email text; the only thing taken
from the email is the sender address, which the mail system reports, not the carrier.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Optional

from contracts.adapters import CarrierAdapter, LoadAdapter
from contracts.enums import Action, AuthorityStatus
from contracts.models import Email

from agent.runtime.store import Thread

CENT = Decimal("0.01")


def in_cents(amount) -> Optional[Decimal]:
    """A dollar amount rounded to whole cents, or None if it is not a finite number.

    For a rate offer, the gate is given this rounded value and the reply quotes the same value,
    so what R7 checks is exactly what the carrier reads.
    """
    if amount is None or isinstance(amount, bool):
        return None
    try:
        value = Decimal(str(amount))
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def gate_request(thread: Thread, action: Action, email: Email, loads: LoadAdapter,
                 carriers: CarrierAdapter, proposed_rate: Optional[Decimal] = None) -> dict:
    """`proposed_rate` is passed on only for send_rate; the gate rejects it on any other action."""
    load = loads.get(thread.load_id)
    carrier = carriers.get(thread.mc_number)
    sender = email.from_address.strip().lower()
    send_rate = action == Action.SEND_RATE and proposed_rate is not None
    return {
        "thread_state": thread.state.value,
        "prior_state": thread.prior_state.value if thread.prior_state else None,
        "action": action.value,
        "proposed_rate": float(proposed_rate) if send_rate else None,
        "facts": {
            "load_status": load.status if load else None,
            "carrier_active": bool(carrier and carrier.authority_status == AuthorityStatus.ACTIVE.value),
            "sender_matches_carrier": bool(carrier and sender in {a.lower() for a in carrier.dispatch_emails}),
            "details_already_sent": thread.details_sent,
            "max_rate": float(load.max_rate) if load else None,
        },
    }
