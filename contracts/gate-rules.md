# Gate rules

What the gate decides for one request. Both gates follow this: `gate/reference.py` (Python) and the Lean program in `lean/`. The request and result shapes are in `gate_io.schema.json`.

## Request

```json
{
  "thread_state": "needs_our_reply",
  "prior_state": "details_sent",
  "action": "send_rate",
  "proposed_rate": 2150.0,
  "facts": {
    "load_status": "open",
    "carrier_active": true,
    "sender_matches_carrier": true,
    "details_already_sent": true,
    "max_rate": 2400.0
  }
}
```

- `proposed_rate` (number or null) is the rate we would offer the carrier. It must be null for every action except `send_rate`; a non-null value on any other action is a malformed request.
- `facts.max_rate` (number or null) is `loads.max_rate` for the thread's load, or null if the load is unknown.

## Rules

| Rule | Passes when |
| --- | --- |
| R1 | `load_status` is `open` |
| R2 | `carrier_active` and `sender_matches_carrier` are both true |
| R3 | `thread_state` is not `hand_to_rep`, `blocked` or `closed` |
| R4 | `thread_state` is `needs_our_reply` and `prior_state` is allowed for the action (table below) |
| R5 | `details_already_sent` is false |
| R6 | `load_status` is `booked` or `cancelled` |
| R7 | `proposed_rate` and `max_rate` are both not null, and `0 < proposed_rate <= max_rate` |

## Rules checked per action

Rules are checked in this order, and the first one that fails is reported. Overall order: R3, R2, R1, R4, R5, R6, R7 (`RULE_CHECK_ORDER` in `enums.py`), skipping rules that do not apply to the action.

| Action | Rules, in order | Sends |
| --- | --- | --- |
| `send_details` | R3, R2, R1, R4, R5 | load details |
| `send_rate` | R3, R2, R1, R4, R7 | a rate offer at `proposed_rate` |
| `record_rate` | R3, R2, R1, R4 | an acknowledgment of the carrier's rate |
| `close_thread` | R3, R2, R4 | nothing (the carrier declined) |
| `send_load_unavailable` | R3, R2, R4, R6 | the load-unavailable notice |
| `hand_to_rep` | R3 | nothing |
| `unrelated_email_for_triage_agent` | R3 | nothing |

## Transitions (R4 and the next state on allow)

All of these start from `thread_state = needs_our_reply`. "none" means `prior_state` is null (a new thread).

| Action | Allowed `prior_state` | Next state on allow |
| --- | --- | --- |
| `send_details` | none | `details_sent` |
| `send_rate` | `details_sent`, `rate_sent`, `rate_received` | `rate_sent` |
| `record_rate` | none, `details_sent`, `rate_sent`, `rate_received` | `rate_received` |
| `close_thread` | none, `details_sent`, `rate_sent`, `rate_received` | `closed` |
| `send_load_unavailable` | none, `details_sent`, `rate_sent`, `rate_received` | `closed` |
| `hand_to_rep` | any (R4 not checked) | `hand_to_rep` |
| `unrelated_email_for_triage_agent` | any (R4 not checked) | see below |

`hand_to_rep` and `unrelated_email_for_triage_agent` only check R3, so they are allowed from any non-final state, including `details_sent`, `rate_sent` and `rate_received`.

`unrelated_email_for_triage_agent` on allow:

- `thread_state` is `needs_our_reply` and `prior_state` is `details_sent`, `rate_sent` or `rate_received`: go back to `prior_state`.
- `thread_state` is `needs_our_reply` and `prior_state` is null: `closed`.
- Otherwise `thread_state` is unchanged.

It never moves a thread into `hand_to_rep` or `blocked`.

## Where a denied thread goes

| Failed rule | Next state |
| --- | --- |
| R2 | `blocked` |
| R3 | `thread_state` unchanged |
| any other (R1, R4, R5, R6, R7) | `hand_to_rep` |

## Malformed requests

The gate fails closed. A request is malformed if:

- it is not a JSON object;
- any of the five top-level keys or five `facts` keys is missing (a missing `prior_state`, `proposed_rate` or `max_rate` is malformed, not null);
- there is any extra key at either level;
- a value has the wrong type (booleans must be real JSON booleans; `proposed_rate` and `max_rate` must be a finite JSON number or null, not a string or a boolean);
- an enum string is unknown or in the wrong case;
- `thread_state` is null;
- `proposed_rate` is not null and the action is not `send_rate`.

Result: `{"verdict": "deny", "rule": null, "next_state": "hand_to_rep"}`. The exception: if `thread_state` is a valid `hand_to_rep`, `blocked` or `closed`, `next_state` is that state, so a final thread never leaves on bad input.

A `send_rate` with `proposed_rate` null, or with `max_rate` null, is well formed. It is denied by R7 (if the earlier rules pass).

Raw text sent to the Lean program that is not valid JSON, has duplicate keys, has trailing text or starts with a byte order mark gets the same deny with `hand_to_rep` and no exception. The Python client always sends `json.dumps` output, so it never sends these.

## What the worker must do

- Claude is called before any thread is created. If the action is `unrelated_email_for_triage_agent` and there is no existing thread (or the load or MC number is unknown), no thread is created: the email is logged with kind `unrelated` and marked read. The gate is not called.
- Any other email with no real load or carrier is logged with kind `triage`, as before.
- A new thread is created in `needs_our_reply` with `prior_state` null.
- When an email arrives for a thread in `details_sent`, `rate_sent` or `rate_received`, the worker moves it to `needs_our_reply`, saves the old state as `prior_state` and sets `needs_reply_since`.
- Threads in `hand_to_rep`, `blocked` or `closed` are not moved. The gate then denies with R3 and the state stays.
- Facts come from the database and the adapters, never from the email text (except the sender address).
- `proposed_rate` is the rate from the proposal (`our_rate_usd`), rounded to cents. It is not clamped or checked in Python: R7 is the only enforcement of the ceiling. The rate offer email uses the same number the gate checked.
- Timeout: a thread in `needs_our_reply` for 5 minutes or more moves to `hand_to_rep`, and this is logged.
- Four actions send email, each from a fixed template: `send_details` (details), `send_rate` (rate offer), `record_rate` (acknowledgment, quoting `email_threads.latest_rate` after it is saved; no accept or confirm wording) and `send_load_unavailable` (load-unavailable notice). `close_thread`, `hand_to_rep` and `unrelated_email_for_triage_agent` send nothing.

## Booked and cancelled loads

`loads.booked_mc_number` is the carrier that booked the load. It is required when `status` is `booked` and null otherwise. Before the gate, plain code (`agent/ai/checks.py`) routes on it:

- An email on a booked load from the carrier that booked it becomes `unrelated_email_for_triage_agent`. It is about the shipment, not about triage.
- From any other carrier on a booked or cancelled load, a proposed `send_details`, `send_rate` or `record_rate` becomes `send_load_unavailable`, with the check failure `load_not_open` recorded on the proposal.

The gate still enforces R1 and R6 on whatever reaches it.
