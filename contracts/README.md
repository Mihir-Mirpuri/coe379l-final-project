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
| `gate-rules.md` | What the gate decides: rules per action, transitions, where denied threads go, malformed requests |

## Decisions added beyond the handoff doc

These were not settled in the handoff doc. Half B should confirm or change them.

1. **Rule check order and per-action rules.** The gate checks R3, R2, R1, R4, R5, R6 in that order, only the rules that apply to the action, and reports the first failure (`RULE_CHECK_ORDER` in `enums.py`; full rules in [gate-rules.md](gate-rules.md)).
   - R2 also covers `close_thread`, because it sends the load-covered email (T2: nothing is sent when R2 fails).
   - R2 comes before R4, so a carrier that fails R2 is always `blocked`.
2. **`no_action`.** `no_action` only checks R3 ([gate-rules.md](gate-rules.md)).
   - On a new thread it allows and the thread stays in `awaiting_reply`; if nothing else arrives, the timeout hands it to a rep.
   - It never moves a thread into `hand_to_rep`, `blocked` or `closed`.
3. **Check failure names.** `proposal.schema.json` lists the exact names `extract()` puts in `check_failures`.
4. **`action_log.kind`.** Besides `intent` and `done`, the log allows `denied`, `timeout`, `triage` and `recovery`.
5. **Append-only log.** A trigger in `schema.sql` rejects every `UPDATE` and `DELETE` on `action_log`.
