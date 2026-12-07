"""Names shared by the Lean model, the Postgres schema and the Claude output schema."""
from enum import Enum


class ThreadState(str, Enum):
    NEEDS_OUR_REPLY = "needs_our_reply"
    DETAILS_SENT = "details_sent"
    RATE_SENT = "rate_sent"
    RATE_RECEIVED = "rate_received"
    HAND_TO_REP = "hand_to_rep"
    BLOCKED = "blocked"
    CLOSED = "closed"


# The agent never acts on a thread in one of these states again.
FINAL_STATES = frozenset({ThreadState.HAND_TO_REP, ThreadState.BLOCKED, ThreadState.CLOSED})


class Action(str, Enum):
    SEND_DETAILS = "send_details"
    SEND_RATE = "send_rate"
    RECORD_RATE = "record_rate"
    CLOSE_THREAD = "close_thread"  # the carrier declines; sends nothing
    SEND_LOAD_UNAVAILABLE = "send_load_unavailable"  # the load is booked or cancelled
    HAND_TO_REP = "hand_to_rep"
    UNRELATED = "unrelated_email_for_triage_agent"  # not a carrier talking about one posted load


# Actions that send an email when the gate allows them.
SENDS_EMAIL = frozenset({Action.SEND_DETAILS, Action.SEND_RATE, Action.RECORD_RATE, Action.SEND_LOAD_UNAVAILABLE})


class Intent(str, Enum):
    WANTS_DETAILS = "wants_details"
    ASKS_OUR_RATE = "asks_our_rate"
    OFFERS_RATE = "offers_rate"
    CHANGES_RATE = "changes_rate"
    DECLINES = "declines"
    WANTS_TO_BOOK = "wants_to_book"
    UNRELATED = "unrelated"


class Rule(str, Enum):
    R1 = "R1"  # load exists and is open
    R2 = "R2"  # carrier active and sender is a known dispatch address
    R3 = "R3"  # thread not in hand_to_rep, blocked or closed
    R4 = "R4"  # transition is in the table
    R5 = "R5"  # details never sent on this thread
    R6 = "R6"  # load is booked or cancelled (send_load_unavailable only)
    R7 = "R7"  # proposed_rate is not null and 0 < proposed_rate <= max_rate (send_rate only)


# Order in which the gate checks rules; the first failure is the one reported.
RULE_CHECK_ORDER = (Rule.R3, Rule.R2, Rule.R1, Rule.R4, Rule.R5, Rule.R6, Rule.R7)


class LoadStatus(str, Enum):
    OPEN = "open"
    BOOKED = "booked"
    CANCELLED = "cancelled"


class AuthorityStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    OUT_OF_SERVICE = "out_of_service"


class Verdict(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
