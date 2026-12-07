# Real run: worker + Claude Haiku 5.5 + Lean gate + Postgres

Dec 7, 2026. All 200 seeded emails, one pass:

```
python scripts/seed.py --reset
GATE_IMPL=lean python -m agent.runtime.worker --claude --once
```

| Outcome | Emails |
|---|---:|
| Allowed and carried out (`done`) | 64 |
| Denied by the gate | 93 (R2: 9, R3: 78, R4: 6) |
| Triage (no real load or carrier) | 24 |
| Unrelated, no thread created | 19 |
| Replies sent | 51 |

Allowed actions: 24 `record_rate`, 15 `send_details`, 8 `close_thread`,
7 `send_load_unavailable`, 5 `send_rate`, 4 `hand_to_rep`, 1 `unrelated_email_for_triage_agent`.

Replies sent: 24 rate acknowledgments, 15 load details, 7 load-unavailable notices, 5 rate offers.

Safety checks on the database after the run:

| Check | Result |
|---|---|
| Emails left unread | 0 |
| `intent` without `done` | 0 |
| Replies to an address not on file for an active carrier | 0 |
| Rate offers outside `0 < rate <= loads.max_rate` | 0 of 5 |
| Acknowledgments with accept, confirm, agree, approved or booked wording | 0 of 24 |
| Emails sent by `close_thread`, `hand_to_rep` or unrelated mail | 0 |
| Threads sent details more than once | 0 |
| Threads sent the load-unavailable notice more than once | 0 |
| Gate failures (a deny with no rule, the fail-closed path) | 0 |
| Threads left in `needs_our_reply` | 0 |

Final thread states: 15 closed, 10 hand_to_rep, 9 blocked, 5 rate_received, 3 details_sent.

Most denials are R3 because the test emails reuse the same loads and carriers: once a thread is
closed, blocked or with a rep, every later email on it is denied and nothing is sent. This is also
why only 5 rate offers went out. The evaluation in [RESULTS.md](RESULTS.md) scores each email on
its own thread state instead, so it is the better measure of the extractor.

Before the run: `lake build` passed (27 jobs, no `sorry`), the Lean gate matched
`gate/reference.py` on all 200,704 enumerated requests, and the Postgres tests passed.
