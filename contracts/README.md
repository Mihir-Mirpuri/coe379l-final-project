# Shared contracts

**Status: draft by Half A. Half B must review and approve before relying on it.**

These files are the only things the two halves share. Change them only through a pull request that both people approve. Background is in `docs/work-split-handoff.md`.

| File | What it defines |
| --- | --- |
| `enums.py` | Thread states, actions, intents, rules R1 to R6, the order rules are checked in |
| `models.py` | `Email`, `Load`, `Carrier`, `ThreadView`, `Proposal` |
| `adapters.py` | `MailAdapter`, `LoadAdapter`, `CarrierAdapter` interfaces |
| `proposal.schema.json` | The `Proposal` that `extract()` returns |
| `gate_io.schema.json` | The gate's request and result |
| `db/schema.sql` | The six Postgres tables |

## Decisions added beyond the handoff doc

These were not settled in the handoff doc. Half B should confirm or change them.

1. **Rule check order.** The gate checks R3, R4, R1, R2, R5, R6 in that order and reports the first failure. R3 comes first so a thread already in a final state is never moved. (`RULE_CHECK_ORDER` in `enums.py`.)
2. **`no_action` on a new thread.** A `no_action` on a thread with `prior_state = null` fails R4 and goes to `hand_to_rep`, because there is no earlier state to return to.
3. **Check failure names.** `proposal.schema.json` lists the exact names `extract()` puts in `check_failures`.
4. **`action_log.kind`.** Besides `intent` and `done`, the log allows `denied`, `timeout`, `triage` and `recovery`.
5. **Append-only log.** A trigger in `schema.sql` rejects every `UPDATE` and `DELETE` on `action_log`.
