"""Build the gate request for one thread and action.

Facts come from the database and the adapters, never from the email text; the only thing taken
from the email is the sender address, which the mail system reports, not the carrier.
"""
from __future__ import annotations

from contracts.adapters import CarrierAdapter, LoadAdapter
from contracts.enums import Action, AuthorityStatus
from contracts.models import Email

from agent.runtime.store import Thread


def gate_request(thread: Thread, action: Action, email: Email,
                 loads: LoadAdapter, carriers: CarrierAdapter) -> dict:
    load = loads.get(thread.load_id)
    carrier = carriers.get(thread.mc_number)
    sender = email.from_address.strip().lower()
    return {
        "thread_state": thread.state.value,
        "prior_state": thread.prior_state.value if thread.prior_state else None,
        "action": action.value,
        "facts": {
            "load_status": load.status if load else None,
            "carrier_active": bool(carrier and carrier.authority_status == AuthorityStatus.ACTIVE.value),
            "sender_matches_carrier": bool(carrier and sender in {a.lower() for a in carrier.dispatch_emails}),
            "details_already_sent": thread.details_sent,
        },
    }
