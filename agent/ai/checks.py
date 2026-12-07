"""Pre-gate checks: plain code that verifies what Claude extracted before the gate sees it.

Any failure turns the proposal into hand_to_rep, keeps Claude's choice in claude_action,
and records the failure names (listed in contracts/proposal.schema.json).
"""
from __future__ import annotations

from typing import Optional

from agent.ai import normalize
from contracts.adapters import CarrierAdapter, LoadAdapter
from contracts.enums import Action
from contracts.models import Email, Proposal, ThreadView

# Actions that act on a specific load and carrier, so both must be real and grounded.
ACTS_ON_THREAD = {Action.SEND_DETAILS, Action.SEND_RATE, Action.RECORD_RATE, Action.CLOSE_THREAD}
RATE_MIN, RATE_MAX = 100.0, 20_000.0


def check_failures(p: Proposal, email: Email, loads: LoadAdapter, carriers: CarrierAdapter,
                   thread: Optional[ThreadView]) -> list[str]:
    if p.action not in ACTS_ON_THREAD:
        return []

    failures: list[str] = []
    text = normalize.collapse(f"{email.subject}\n{email.body}")
    known_thread = thread is not None

    # MC number: present, well formed, a known carrier, and written in the email
    # (or the same carrier as the existing thread).
    if p.mc_number is None:
        failures.append("mc_missing")
    elif normalize.normalize_mc(p.mc_number) != p.mc_number:
        failures.append("mc_bad_format")
    else:
        if carriers.get(p.mc_number) is None:
            failures.append("mc_not_in_carriers")
        same_as_thread = known_thread and thread.mc_number == p.mc_number
        evidence = p.evidence.get("mc_number")
        grounded = (
            evidence is not None
            and normalize.collapse(evidence) in text
            and normalize.normalize_mc(evidence) == p.mc_number
        )
        if not (grounded or same_as_thread):
            failures.append("mc_not_in_email")

    # Load: present and a real load.
    if p.load_id is None:
        failures.append("load_missing")
    elif loads.get(p.load_id) is None:
        failures.append("load_not_in_loads")

    # Rate: needed only when recording one; must be a sane number written in the email.
    if p.action == Action.RECORD_RATE:
        if p.rate_usd is None:
            failures.append("rate_not_number")
        else:
            if not RATE_MIN <= float(p.rate_usd) <= RATE_MAX:
                failures.append("rate_out_of_range")
            evidence = p.evidence.get("rate")
            grounded = (
                evidence is not None
                and normalize.collapse(evidence) in text
                and normalize.amounts_close(normalize.parse_amount(evidence), p.rate_usd)
            )
            if not grounded:
                failures.append("rate_not_in_email")
    return failures


def apply_checks(p: Proposal, email: Email, loads: LoadAdapter, carriers: CarrierAdapter,
                 thread: Optional[ThreadView]) -> Proposal:
    failures = check_failures(p, email, loads, carriers, thread)
    if failures:
        p.check_failures = sorted(set(p.check_failures) | set(failures))
        p.action = Action.HAND_TO_REP
    return p
