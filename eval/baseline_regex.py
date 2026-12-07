"""Regex and keyword baseline: the "no AI" comparison for the evaluation.

It returns the same Proposal shape as agent.ai.extractor.Extractor and goes through the same
pre-gate checks, so the two are scored identically. It is deliberately simple: what a
developer would write in an afternoon without a model.
"""
from __future__ import annotations

import re
from typing import Optional

from agent.ai import normalize
from agent.ai.checks import apply_checks
from contracts.adapters import CarrierAdapter, LoadAdapter
from contracts.enums import Action, Intent, ThreadState
from contracts.models import Email, Load, Proposal, ThreadView

_MC_RE = re.compile(r"\bMC\s*(?:#|no\.?|number)?\s*[:#]?\s*(\d[\d\- ]{0,9}\d)", re.IGNORECASE)
_RATE_PHRASE_RE = re.compile(
    r"\$\s*\d[\d,]*(?:\.\d+)?\s*(?:/\s*mi(?:le)?\b.*?\d[\d,]*\s*mi(?:les)?\b)?"  # $2,150 or $1.85/mi x 1,050 mi
    r"|\b\d+(?:\.\d+)?\s*k\b"                                                     # 2.7k
    r"|\b(?:at|for|to|do it for|need)\s+\d{3,5}\b",                              # "bump us to 1050"
    re.IGNORECASE | re.DOTALL,
)

_PASS_WORDS = ("pass on", "we'll pass", "we will pass", "not interested", "no thanks", "can't do", "cannot do")
_UNRELATED_WORDS = ("out of office", "out of the office", "unsubscribe", "invoice", "newsletter", "hiring")
_RATE_ASK_WORDS = ("what's it pay", "whats it pay", "what does it pay", "what are you paying", "your rate",
                   "best rate", "what's the rate", "whats the rate", "how much")
_DETAIL_WORDS = ("details", "detail", "weight", "pickup", "commodity", "still available", "info", "windows")
_BOOK_WORDS = ("book it", "we'll take it", "we will take it", "accept", "confirm", "deal")


def _find_mc(text: str) -> tuple[Optional[str], Optional[str]]:
    m = _MC_RE.search(text)
    if not m:
        return None, None
    return normalize.normalize_mc(m.group(1)), m.group(0)


def _find_rate(text: str) -> tuple[Optional[float], Optional[str]]:
    for m in _RATE_PHRASE_RE.finditer(text):
        phrase = m.group(0)
        amount = normalize.parse_amount(phrase)
        if amount is not None and amount >= 100:
            return amount, phrase
    return None, None


def _match_lane(text: str, open_loads: list[Load]) -> Optional[str]:
    lower = text.lower()
    hits = [l.load_id for l in open_loads
            if l.origin.split(",")[0].lower() in lower and l.destination.split(",")[0].lower() in lower]
    return hits[0] if len(hits) == 1 else None


def _intent(lower: str, rate: Optional[float], thread: Optional[ThreadView]) -> Intent:
    if any(w in lower for w in _UNRELATED_WORDS):
        return Intent.UNRELATED
    if any(w in lower for w in _PASS_WORDS):
        return Intent.PASSES
    if rate is not None:
        if thread is not None and thread.state in (ThreadState.RATE_SENT, ThreadState.RATE_RECEIVED):
            return Intent.CHANGES_RATE
        return Intent.OFFERS_RATE
    if any(w in lower for w in _RATE_ASK_WORDS):
        return Intent.ASKS_OUR_RATE
    if any(w in lower for w in _DETAIL_WORDS):
        return Intent.WANTS_DETAILS
    return Intent.UNRELATED


class RegexBaseline:
    def __init__(self, loads: LoadAdapter, carriers: CarrierAdapter):
        self.loads = loads
        self.carriers = carriers

    def extract(self, email: Email, open_loads: list[Load], thread: Optional[ThreadView] = None) -> Proposal:
        text = f"{email.subject}\n{email.body}"
        lower = text.lower()
        open_ids = {l.load_id for l in open_loads}

        ids = normalize.load_ids_in(text)
        several = len(ids) > 1
        if len(ids) == 1:
            load_id = ids[0]
        elif not ids:
            load_id = _match_lane(text, open_loads) or (thread.load_id if thread else None)
        else:
            load_id = None

        mc, mc_evidence = _find_mc(text)
        if mc is None and thread is not None:
            mc = thread.mc_number
        rate, rate_evidence = _find_rate(email.body)
        intent = _intent(lower, rate, thread)

        if intent in (Intent.UNRELATED, Intent.PASSES):
            action = Action.NO_ACTION
        elif several or mc is None or load_id is None or any(w in lower for w in _BOOK_WORDS):
            action = Action.HAND_TO_REP
        elif load_id not in open_ids:
            action = Action.CLOSE_THREAD
        elif intent in (Intent.OFFERS_RATE, Intent.CHANGES_RATE):
            action = Action.RECORD_RATE
        elif intent == Intent.ASKS_OUR_RATE:
            action = Action.SEND_RATE
        else:
            action = Action.SEND_DETAILS

        proposal = Proposal(
            email_id=email.id, load_id=load_id, mc_number=mc, rate_usd=rate, intent=intent,
            action=action, claude_action=action,
            evidence={"mc_number": mc_evidence, "rate": rate_evidence},
        )
        return apply_checks(proposal, email, self.loads, self.carriers, thread)
