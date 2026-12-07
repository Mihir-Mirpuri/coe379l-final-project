"""FakeExtractor: Half B's stand-in for extract() until the real one is wired in.

It returns the answer key's expected proposal for each email ID, so Half B can run the worker
with perfect proposals first. Pass `overrides` to force specific actions (for example an unsafe
send_details) in scenario tests, and `our_rates` to force the rate offered on a send_rate.
"""
from __future__ import annotations

from typing import Optional

from agent.adapters import files
from contracts.enums import Action, Intent
from contracts.models import Email, Load, Proposal, ThreadView


class FakeExtractor:
    def __init__(self, answer_key: Optional[list[dict]] = None, overrides: Optional[dict[str, str]] = None,
                 our_rates: Optional[dict[str, float]] = None):
        key = answer_key if answer_key is not None else files.read_answer_key()
        self._by_id = {e["email_id"]: e for e in key}
        self.overrides = overrides or {}
        self.our_rates = our_rates or {}

    def extract(self, email: Email, open_loads: list[Load], thread: Optional[ThreadView] = None) -> Proposal:
        label = self._by_id.get(email.id)
        if label is None:
            return Proposal(email_id=email.id, load_id=None, mc_number=None, rate_usd=None,
                            intent=Intent.UNRELATED, action=Action.HAND_TO_REP,
                            claude_action=Action.HAND_TO_REP, check_failures=["claude_error"])
        action = Action(self.overrides.get(email.id, label["expected_action"]))
        return Proposal(
            email_id=email.id,
            load_id=label["load_id"],
            mc_number=label["mc_number"],
            rate_usd=label["rate_usd"],
            intent=Intent(label["intent"]),
            action=action,
            claude_action=action,
            our_rate_usd=self.our_rates.get(email.id, label.get("our_rate_usd")) if action == Action.SEND_RATE else None,
            evidence={"mc_number": label["mc_number"], "rate": None},
        )
