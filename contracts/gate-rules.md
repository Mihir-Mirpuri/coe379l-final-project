# Gate rules

What the gate decides for one request. Both gates follow this: `gate/reference.py` (Python) and the Lean program in `lean/`. The request and result shapes are in `gate_io.schema.json`.

## Rules

| Rule | Passes when |
| --- | --- |
| R1 | `load_status` is `open` |
| R2 | `carrier_active` and `sender_matches_carrier` are both true |
| R3 | `thread_state` is not `hand_to_rep`, `blocked` or `closed` |
| R4 | `thread_state` is `awaiting_reply` and `prior_state` is allowed for the action (table below) |
| R5 | `details_already_sent` is false |
| R6 | `load_status` is `booked` or `cancelled` |

## Rules checked per action

Rules are checked in this order, and the first one that fails is reported. Overall order: R3, R2, R1, R4, R5, R6 (`RULE_CHECK_ORDER` in `enums.py`), skipping rules that do not apply to the action.

| Action | Rules, in order |
| --- | --- |
| `send_details` | R3, R2, R1, R4, R5 |
| `send_rate` | R3, R2, R1, R4 |
| `record_rate` | R3, R2, R1, R4 |
| `close_thread` | R3, R2, R4, R6 (no R1) |
| `hand_to_rep` | R3 |
| `no_action` | R3 |

## Transitions (R4 and the next state on allow)

All of these start from `thread_state = awaiting_reply`. "none" means `prior_state` is null (a new thread).

| Action | Allowed `prior_state` | Next state on allow |
| --- | --- | --- |
| `send_details` | none | `details_sent` |
| `send_rate` | `details_sent` | `rate_sent` |
| `record_rate` | none, `details_sent`, `rate_sent`, `rate_received` | `rate_received` |
| `close_thread` | none, `details_sent`, `rate_sent`, `rate_received` | `closed` |
| `hand_to_rep` | any (R4 not checked) | `hand_to_rep` |
| `no_action` | any (R4 not checked) | see below |

`hand_to_rep` and `no_action` only check R3, so they are allowed from any non-final state, including `details_sent`, `rate_sent` and `rate_received`.

`no_action` on allow:

- If `thread_state` is `awaiting_reply`: go back to `prior_state` if it is `details_sent`, `rate_sent` or `rate_received`. Otherwise (null or any other prior) stay in `awaiting_reply`.
- Otherwise `thread_state` is unchanged.

`no_action` never moves a thread into `hand_to_rep`, `blocked` or `closed`.

## Where a denied thread goes

| Failed rule | Next state |
| --- | --- |
| R2 | `blocked` |
| R3 | `thread_state` unchanged |
| any other | `hand_to_rep` |

## Malformed requests

The gate fails closed. A request is malformed if:

- it is not a JSON object;
- any of the four top-level keys or four `facts` keys is missing (a missing `prior_state` is malformed, not null);
- there is any extra key at either level;
- a value has the wrong type (booleans must be real JSON booleans);
- an enum string is unknown or in the wrong case;
- `thread_state` is null.

Result: `{"verdict": "deny", "rule": null, "next_state": "hand_to_rep"}`. The exception: if `thread_state` is a valid `hand_to_rep`, `blocked` or `closed`, `next_state` is that state, so a final thread never leaves on bad input.

Raw text sent to the Lean program that is not valid JSON, has duplicate keys, has trailing text or starts with a byte order mark gets the same deny with `hand_to_rep` and no exception. The Python client always sends `json.dumps` output, so it never sends these.

## What the worker must do

- A new thread is created in `awaiting_reply` with `prior_state` null.
- When an email arrives for a thread in `details_sent`, `rate_sent` or `rate_received`, the worker moves it to `awaiting_reply`, saves the old state as `prior_state` and sets `awaiting_since`.
- Threads in `hand_to_rep`, `blocked` or `closed` are not moved. The gate then denies with R3 and the state stays.
- Facts come from the database and the adapters, never from the email text (except the sender address).
- Timeout: a thread in `awaiting_reply` for 5 minutes or more moves to `hand_to_rep`, and this is logged.
- Only `send_details` (details), `send_rate` (rate offer, always `loads.target_rate`) and `close_thread` (load covered notice) send email. `record_rate`, `hand_to_rep` and `no_action` send nothing.
