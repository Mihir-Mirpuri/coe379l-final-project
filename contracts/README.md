# Shared contracts

**Status: draft by Half A. Half B must review and approve before relying on it.**

These files are the only things the two halves share. Change them only through a pull request that both people approve. Background is in `docs/work-split-handoff.md`.

| File | What it defines |
| --- | --- |
| `enums.py` | Thread states, the seven actions, intents, rules R1 to R7, the order rules are checked in |
| `models.py` | `Email`, `Load`, `Carrier`, `ThreadView`, `Proposal` |
| `adapters.py` | `MailAdapter`, `LoadAdapter`, `CarrierAdapter` interfaces |
| `proposal.schema.json` | The `Proposal` that `extract()` returns |
| `gate_io.schema.json` | The gate's request and result |
| `db/schema.sql` | The six Postgres tables |
| `gate-rules.md` | What the gate decides: rules per action, transitions, where denied threads go, malformed requests |

## Decisions added beyond the handoff doc

These were not settled in the handoff doc. Half B should confirm or change them.

1. **Rule check order and per-action rules.** The gate checks R3, R2, R1, R4, R5, R6, R7 in that order, only the rules that apply to the action, and reports the first failure (`RULE_CHECK_ORDER` in `enums.py`; full rules in [gate-rules.md](gate-rules.md)).
   - R2 covers every action that sends email (`send_details`, `send_rate`, `record_rate`, `send_load_unavailable`) and also `close_thread` (T2: nothing is sent when R2 fails).
   - R2 comes before R4, so a carrier that fails R2 is always `blocked`.
2. **`unrelated_email_for_triage_agent`.** It only checks R3 ([gate-rules.md](gate-rules.md)).
   - With no existing thread the worker creates none and does not call the gate; the email is logged with kind `unrelated`.
   - On a thread we had already answered, the thread goes back to its prior state. On a new thread with no prior state, the thread is closed.
   - It never moves a thread into `hand_to_rep` or `blocked`.
3. **Check failure names.** `proposal.schema.json` lists the exact names `extract()` puts in `check_failures`, including `our_rate_missing` and `load_not_open`.
4. **`action_log.kind`.** Besides `intent` and `done`, the log allows `denied`, `timeout`, `triage`, `recovery` and `unrelated`.
5. **Append-only log.** A trigger in `schema.sql` rejects every `UPDATE` and `DELETE` on `action_log`.

## Design update (seven actions, R7)

All of these changed together in one pull request, for both owners to review.

1. **State rename.** `needs_our_reply` is the state where a carrier is waiting on us; the column is `email_threads.needs_reply_since`.
2. **Seven actions** (`enums.py`, both JSON schemas, `schema.sql`). `close_thread` now means the carrier declined and sends nothing. The notice for a booked or cancelled load is `send_load_unavailable`. `record_rate` sends an acknowledgment. `unrelated_email_for_triage_agent` is for mail that is not about a load. The Python enum member is `Action.UNRELATED`; its value is the full name.
3. **R7 and the rate fields.** The gate request has a top-level `proposed_rate` (number or null; must be null except for `send_rate`) and `facts.max_rate` (number or null). `Proposal` and `proposal.schema.json` have `our_rate_usd`, the rate Claude wants to offer. Nothing in Python clamps it.
4. **`loads.booked_mc_number`.** Nullable, references `carriers`, and a CHECK makes it required exactly when `status` is `booked`. `carriers` is now created before `loads` in `schema.sql` because of this reference. `Load` in `models.py` has the same field.
5. **Intents.** `declines` replaces the old decline intent, and `wants_to_book` is new.
6. **Rounding.** The worker rounds `our_rate_usd` to cents before building the gate request, so the gate checks exactly the number that the email quotes.
