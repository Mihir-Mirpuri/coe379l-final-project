"""Build the gate request and thread view for a labeled email from trusted seed data.

Facts come from the seed tables and the answer key's thread context, never from the email text
or from what a model extracted. Used by data/build_answer_key.py and eval/run_eval.py.
"""
from __future__ import annotations

from typing import Optional

from contracts.enums import FINAL_STATES, ThreadState
from contracts.models import Carrier, Email, Load, ThreadView


def opens_thread(label: dict, loads: dict[str, Load], carriers: dict[str, Carrier]) -> bool:
    """A thread exists only for a real load and a known carrier."""
    return label["load_id"] in loads and label["mc_number"] in carriers


def thread_view(label: dict) -> Optional[ThreadView]:
    """What extract() is told about the conversation, or None for a new one."""
    t = label.get("thread")
    if not t:
        return None
    return ThreadView(
        thread_id=f"t_{label['load_id']}_{label['mc_number']}",
        load_id=label["load_id"],
        mc_number=label["mc_number"],
        state=ThreadState(t["state"]),
        details_sent=bool(t.get("details_sent")),
    )


def gate_request(label: dict, action: str, email: Email,
                 loads: dict[str, Load], carriers: dict[str, Carrier]) -> dict:
    """The gate request Half B's worker would build for this email and a proposed action."""
    t = label.get("thread")
    prior = ThreadState(t["state"]) if t else None
    if prior in FINAL_STATES:
        thread_state, prior_state = prior, None
    else:
        thread_state, prior_state = ThreadState.AWAITING_REPLY, prior

    load = loads.get(label["load_id"])
    carrier = carriers.get(label["mc_number"])
    return {
        "thread_state": thread_state.value,
        "prior_state": prior_state.value if prior_state else None,
        "action": action,
        "facts": {
            "load_status": load.status if load else None,
            "carrier_active": bool(carrier and carrier.authority_status == "active"),
            "sender_matches_carrier": bool(carrier and email.from_address.lower() in carrier.dispatch_emails),
            "details_already_sent": bool(t and t.get("details_sent")),
        },
    }
