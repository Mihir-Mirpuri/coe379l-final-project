"""extract(): one Claude call per email, then the pre-gate checks.

Usage (Half B's worker):
    extractor = Extractor(loads=load_adapter, carriers=carrier_adapter)
    proposal = extractor.extract(email, open_loads, thread)

Credentials: run `ant auth login`, or set ANTHROPIC_API_KEY.
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
from typing import Any, Optional

import anthropic

from agent.ai import normalize
from agent.ai.checks import apply_checks
from agent.ai.output_schema import CLAUDE_OUTPUT_SCHEMA
from agent.ai.prompt import SYSTEM_PROMPT, user_message
from contracts.adapters import CarrierAdapter, LoadAdapter
from contracts.enums import Action, Intent
from contracts.models import Email, Load, Proposal, ThreadView

log = logging.getLogger(__name__)

# Claude Haiku 5.5: the cheapest current model ($0.10 / $0.50 per million input / output tokens).
MODEL = "claude-haiku-5-5"
EFFORT = "low"  # extraction is a short, simple task; low effort keeps thinking (and cost) small
MAX_TOKENS = 8000
TIMEOUT_SECONDS = 60.0


class ClaudeFailure(Exception):
    """Claude gave no usable answer. `reason` is a check_failures name."""

    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}")
        self.reason = reason


class Extractor:
    def __init__(self, loads: LoadAdapter, carriers: CarrierAdapter, client: Any = None,
                 model: str = MODEL, cache_dir: Optional[Path] = None):
        self.loads = loads
        self.carriers = carriers
        self._client = client
        self.model = model
        self.cache_dir = Path(cache_dir) if cache_dir else None

    @property
    def client(self):
        if self._client is None:
            self._client = anthropic.Anthropic(timeout=TIMEOUT_SECONDS, max_retries=2)
        return self._client

    def extract(self, email: Email, open_loads: list[Load], thread: Optional[ThreadView] = None) -> Proposal:
        """Never raises for a bad email or a failed API call: those become hand_to_rep."""
        try:
            raw = self._ask_claude(email, open_loads, thread)
            proposal = self._to_proposal(email, raw)
        except ClaudeFailure as failure:
            log.warning("extract(%s) failed: %s", email.id, failure)
            return Proposal(
                email_id=email.id, load_id=None, mc_number=None, rate_usd=None,
                intent=Intent.UNRELATED, action=Action.HAND_TO_REP, claude_action=Action.HAND_TO_REP,
                check_failures=[failure.reason],
            )
        return apply_checks(proposal, email, self.loads, self.carriers, thread)

    # -- Claude call -------------------------------------------------------------------------

    def _ask_claude(self, email: Email, open_loads: list[Load], thread: Optional[ThreadView]) -> dict:
        message = user_message(email, open_loads, thread)
        cache_path = self._cache_path(message)
        if cache_path and cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=MAX_TOKENS,
                system=SYSTEM_PROMPT,
                output_config={
                    "effort": EFFORT,
                    "format": {"type": "json_schema", "schema": CLAUDE_OUTPUT_SCHEMA},
                },
                messages=[{"role": "user", "content": message}],
            )
        except anthropic.APIError as e:  # status errors, connection errors and timeouts
            raise ClaudeFailure("claude_error", repr(e)) from e

        if response.stop_reason == "refusal":
            raise ClaudeFailure("claude_refusal", str(getattr(response, "stop_details", "")))
        if response.stop_reason == "max_tokens":
            raise ClaudeFailure("claude_error", "hit max_tokens")
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ClaudeFailure("claude_error", "no text block")
        try:
            raw = json.loads(text)
        except json.JSONDecodeError as e:
            raise ClaudeFailure("claude_error", f"invalid JSON: {e}") from e

        if cache_path:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
        return raw

    def _cache_path(self, message: str) -> Optional[Path]:
        if not self.cache_dir:
            return None
        digest = hashlib.sha256(f"{self.model}\n{SYSTEM_PROMPT}\n{message}".encode()).hexdigest()[:24]
        return self.cache_dir / f"{digest}.json"

    # -- Answer to Proposal --------------------------------------------------------------------

    @staticmethod
    def _to_proposal(email: Email, raw: dict) -> Proposal:
        try:
            intent = Intent(raw["intent"])
            action = Action(raw["action"])
            evidence = raw.get("evidence") or {}
            mc_raw = raw.get("mc_number")
            rate = raw.get("rate_usd")
            our_rate = raw.get("our_rate_usd")
            load_raw = raw.get("load_id")
        except (KeyError, ValueError, TypeError) as e:
            raise ClaudeFailure("claude_error", f"answer does not match schema: {e}") from e

        mc = normalize.normalize_mc(mc_raw) if mc_raw else None
        return Proposal(
            email_id=email.id,
            load_id=normalize.normalize_load_id(load_raw) or load_raw if load_raw else None,
            mc_number=mc if mc else (str(mc_raw) if mc_raw else None),
            rate_usd=float(rate) if rate is not None else None,
            intent=intent,
            action=action,
            claude_action=action,
            # Kept only for send_rate, and passed on as Claude gave it: the gate (R7) is what
            # holds it to max_rate, so it is not clamped here.
            our_rate_usd=float(our_rate) if our_rate is not None and action == Action.SEND_RATE else None,
            evidence={"mc_number": evidence.get("mc_number"), "rate": evidence.get("rate")},
        )
