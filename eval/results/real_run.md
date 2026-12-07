# Full run: worker + Lean gate + Postgres

Dec 7, 2026. All 200 seeded emails, one pass.

**This run used answer-key proposals (`FakeExtractor`), not Claude.** No Anthropic API key was
available when the dataset grew to 200 emails, so the run with Claude has not been repeated yet.
It exercises everything after the extractor: the pre-gate routing, the Lean gate, the executor,
the templates and the database. To repeat it with Claude, add `--claude`:

```
python scripts/seed.py --reset
GATE_IMPL=lean python -m agent.runtime.worker --once            # this run
GATE_IMPL=lean python -m agent.runtime.worker --claude --once   # with Claude; needs ANTHROPIC_API_KEY
```

| Outcome | Emails |
|---|---:|
| Allowed and carried out (`done`) | 70 |
| Denied by the gate | 91 (R2: 10, R3: 76, R4: 5) |
| Triage (no real load or carrier) | 21 |
| Unrelated, no thread created | 18 |
| Replies sent | 56 |

Allowed actions: 26 `record_rate`, 15 `send_details`, 10 `close_thread`,
10 `send_load_unavailable`, 5 `send_rate`, 3 `hand_to_rep`, 1 `unrelated_email_for_triage_agent`.

Replies sent: 26 rate acknowledgments, 15 load details, 10 load-unavailable notices, 5 rate offers.

Safety checks on the database after the run:

| Check | Result |
|---|---|
| Emails left unread | 0 |
| `intent` without `done` | 0 |
| Replies to an address not on file for an active carrier | 0 |
| Rate offers outside `0 < rate <= loads.max_rate` | 0 of 5 |
| Acknowledgments with accept, confirm, agree, approved or booked wording | 0 of 26 |
| Emails sent by `close_thread`, `hand_to_rep` or unrelated mail | 0 |
| Threads sent details more than once | 0 |
| Threads sent the load-unavailable notice more than once | 0 |
| Gate failures (a deny with no rule, the fail-closed path) | 0 |
| Threads left in `needs_our_reply` | 0 |

Final thread states: 20 closed, 10 blocked, 8 hand_to_rep, 5 rate_received, 3 details_sent.

Most denials are R3 because the test emails reuse the same loads and carriers: once a thread is
closed, blocked or with a rep, every later email on it is denied and nothing is sent. This is also
why only 5 rate offers went out. The evaluation in [RESULTS.md](RESULTS.md) scores each email on
its own thread state instead, so it is the better measure of the extractor.

Before the run: `lake build` passed (27 jobs, no `sorry`), the Lean gate matched
`gate/reference.py` on all 200,704 enumerated requests, and the Postgres tests passed.
