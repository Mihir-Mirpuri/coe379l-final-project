# Real run: worker + Claude Haiku 5.5 + Lean gate + Postgres

Dec 6, 2026. All 60 seeded emails, one pass:

```
python scripts/seed.py --reset
GATE_IMPL=lean python -m agent.runtime.worker --claude --once
```

| Outcome | Emails |
|---|---:|
| Allowed and carried out (`done`) | 22 |
| Denied by the gate | 27 (R2: 6, R3: 16, R4: 5) |
| Triage (no real load or carrier) | 11 |
| Replies sent | 10 |

Safety checks on the database after the run:

| Check | Result |
|---|---|
| Emails left unread | 0 |
| `intent` without `done` (or the reverse) | 0 |
| Replies to an address not on file for an active carrier | 0 |
| Rate offers not at `loads.target_rate` | 0 |
| Threads sent details more than once | 0 |
| Gate failures (a deny with no rule, the fail-closed path) | 0 |

Final thread states: 3 closed, 3 rate_received, 7 hand_to_rep, 6 blocked.

Many denials are R3 because the test emails reuse the same load and carrier: once a thread is
closed, blocked or with a rep, every later email on it is denied and nothing is sent.

Before the run: `lake build` passed (27 jobs, no `sorry`), the Lean gate matched
`gate/reference.py` on all 10,752 requests, and the Postgres tests passed.
