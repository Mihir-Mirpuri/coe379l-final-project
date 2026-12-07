"""Hand a thread to a rep when it has waited in awaiting_reply for 5 minutes or more (T6)."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta

from contracts.enums import ThreadState

TIMEOUT = timedelta(minutes=5)


def expire(store, now: datetime, timeout: timedelta = TIMEOUT) -> list[int]:
    """Move every thread stuck in awaiting_reply to hand_to_rep and log it. Returns their ids."""
    moved = []
    for t in store.threads_awaiting_since_before(now - timeout):
        store.save_thread(replace(t, state=ThreadState.HAND_TO_REP, prior_state=None, awaiting_since=None))
        store.log("timeout", now, thread_id=t.thread_id, state_before=t.state.value,
                  state_after=ThreadState.HAND_TO_REP.value)
        moved.append(t.thread_id)
    return moved
