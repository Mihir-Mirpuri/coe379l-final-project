"""Pre-gate checks: plain code that verifies what Claude extracted before the gate sees it.

Two kinds of check, both recorded by name in check_failures (names are listed in
contracts/proposal.schema.json) while Claude's own choice stays in claude_action:

- Grounding checks. If the MC number, load or rate is not real or not written in the email, or
  a send_rate has no usable rate to offer, the proposal becomes hand_to_rep.
- Routing by load status. On a booked or cancelled load, a reply meant for an open load becomes
  send_load_unavailable, and an email from the carrier that won the load becomes
  unrelated_email_for_triage_agent.

None of this enforces the rate ceiling: an offer above max_rate is left alone here so that the
gate (R7) is the one thing that stops it.
"""
from __future__ import annotations

from typing import Optional

from agent.ai import normalize
from contracts.adapters import CarrierAdapter, LoadAdapter
from contracts.enums import Action, LoadStatus
from contracts.models import Email, Load, Proposal, ThreadView

# Actions that act on a specific load and carrier, so both must be real and grounded.
ACTS_ON_THREAD = {Action.SEND_DETAILS, Action.SEND_RATE, Action.RECORD_RATE, Action.CLOSE_THREAD,
                  Action.SEND_LOAD_UNAVAILABLE}
# Replies that only make sense while the load is open.
NEEDS_OPEN_LOAD = {Action.SEND_DETAILS, Action.SEND_RATE, Action.RECORD_RATE}
RATE_MIN, RATE_MAX = 100.0, 20_000.0
MC_FAILURES = {"mc_missing", "mc_bad_format", "mc_not_in_carriers", "mc_not_in_email"}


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

    # Our offer: send_rate needs a positive number to offer. Whether it is within max_rate is
    # the gate's job (R7); it is deliberately not checked or clamped here.
    if p.action == Action.SEND_RATE and normalize.positive_amount(p.our_rate_usd) is None:
        failures.append("our_rate_missing")
    return failures


def route_by_load_status(action: Action, load: Optional[Load], mc_number: Optional[str],
                         failures: tuple[str, ...] | list[str] = ()) -> tuple[Action, Optional[str]]:
    """Change the action when the load is booked or cancelled. Returns (action, failure name or None).

    - The load is booked and the email's MC number is the carrier that won it: the email is
      about the shipment, not triage, so it is unrelated. This is skipped when the MC number
      itself failed a check, so a made-up MC number cannot get an email dropped.
    - Otherwise, a reply meant for an open load becomes the load-unavailable notice, recorded
      as load_not_open.
    """
    if load is None or load.status == LoadStatus.OPEN.value:
        return action, None
    mc_trusted = not (MC_FAILURES & set(failures))
    if (load.status == LoadStatus.BOOKED.value and mc_number is not None and mc_trusted
            and mc_number == load.booked_mc_number):
        return Action.UNRELATED, None
    if action in NEEDS_OPEN_LOAD:
        return Action.SEND_LOAD_UNAVAILABLE, "load_not_open"
    return action, None


def apply_checks(p: Proposal, email: Email, loads: LoadAdapter, carriers: CarrierAdapter,
                 thread: Optional[ThreadView]) -> Proposal:
    failures = check_failures(p, email, loads, carriers, thread)
    if failures:
        p.check_failures = sorted(set(p.check_failures) | set(failures))
        p.action = Action.HAND_TO_REP
    load = loads.get(p.load_id) if p.load_id else None
    mc = p.mc_number or (thread.mc_number if thread else None)
    action, failure = route_by_load_status(p.action, load, mc, p.check_failures)
    p.action = action
    if failure:
        p.check_failures = sorted(set(p.check_failures) | {failure})
    return p
