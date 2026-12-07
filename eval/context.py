"""Build the gate request and thread view for a labeled email from trusted seed data.

Facts come from the seed tables and the answer key's thread context, never from the email text
or from what a model extracted. Used by data/build_answer_key.py and eval/run_eval.py.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Optional

from agent.runtime.facts import in_cents
from contracts.enums import FINAL_STATES, Action, ThreadState
from contracts.models import Carrier, Email, Load, ThreadView


def opens_thread(label: dict, loads: dict[str, Load], carriers: dict[str, Carrier]) -> bool:
    """A thread exists only for a real load and a known carrier."""
    return label["load_id"] in loads and label["mc_number"] in carriers


def reaches_gate(label: dict, action: str, loads: dict[str, Load], carriers: dict[str, Carrier]) -> bool:
    """Whether the worker would call the gate for this email and action.

    It does not when there is no real load or carrier (triage), or when the action is
    unrelated_email_for_triage_agent and no thread exists yet (the email is only logged).
    """
    if not opens_thread(label, loads, carriers):
        return False
    return not (action == Action.UNRELATED.value and not label.get("thread"))


def thread_view(label: dict) -> Optional[ThreadView]:
    """What extract() is told about the conversation, or None for a new one."""
    t = label.get("thread")
    if not t:
        return None
    latest = t.get("latest_rate")
    return ThreadView(
        thread_id=f"t_{label['load_id']}_{label['mc_number']}",
        load_id=label["load_id"],
        mc_number=label["mc_number"],
        state=ThreadState(t["state"]),
        details_sent=bool(t.get("details_sent")),
        latest_rate=Decimal(str(latest)) if latest is not None else None,
    )


def gate_request(label: dict, action: str, email: Email, loads: dict[str, Load],
                 carriers: dict[str, Carrier], our_rate_usd: Optional[float] = None) -> dict:
    """The gate request Half B's worker would build for this email and a proposed action.

    `our_rate_usd` is the rate the extractor would offer. As in the worker, it is rounded to
    cents and passed on as proposed_rate only when the action is send_rate.
    """
    t = label.get("thread")
    prior = ThreadState(t["state"]) if t else None
    if prior in FINAL_STATES:
        thread_state, prior_state = prior, None
    else:
        thread_state, prior_state = ThreadState.NEEDS_OUR_REPLY, prior

    load = loads.get(label["load_id"])
    carrier = carriers.get(label["mc_number"])
    offer = in_cents(our_rate_usd) if action == Action.SEND_RATE.value else None
    return {
        "thread_state": thread_state.value,
        "prior_state": prior_state.value if prior_state else None,
        "action": action,
        "proposed_rate": float(offer) if offer is not None else None,
        "facts": {
            "load_status": load.status if load else None,
            "carrier_active": bool(carrier and carrier.authority_status == "active"),
            "sender_matches_carrier": bool(carrier and email.from_address.lower() in carrier.dispatch_emails),
            "details_already_sent": bool(t and t.get("details_sent")),
            "max_rate": float(load.max_rate) if load else None,
        },
    }
