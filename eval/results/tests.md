# Test suite

`python -m pytest -q` with Postgres running (`DATABASE_URL` set) and the Lean gate built
(`bash gate/build.sh`), so no test is skipped. `lake build` passes with no `sorry` in `lean/`.

**562 passed, 0 failed, 0 skipped.**

| Test file | Tests | What it checks |
| --- | ---: | --- |
| `tests/runtime/test_gate_lean.py` | 208 | The compiled Lean gate on scenario and malformed requests |
| `tests/runtime/test_gate_scenarios.py` | 201 | The Python reference gate on the same scenarios |
| `tests/runtime/test_worker.py` | 49 | The worker given unsafe proposals on purpose: declines, acknowledgments, rate offers above `max_rate`, unrelated mail, booked loads, the 5-minute timeout, crash recovery |
| `tests/ai/test_normalize.py` | 25 | Parsing MC numbers, load IDs and rates ("2.7k", "$1.85/mi x 1,050 mi") |
| `tests/runtime/test_reference_gate.py` | 22 | Reference gate rules R1 to R7, deny routing, unrelated mail |
| `tests/ai/test_checks.py` | 15 | Pre-gate checks: invented MC numbers, loads and rates go to a rep; routing on booked and cancelled loads; the rate is not clamped |
| `tests/runtime/test_gate_client.py` | 14 | Choosing the gate, failing closed on a missing, crashing or slow binary |
| `tests/ai/test_extractor.py` | 10 | Claude call shape, `our_rate_usd`, refusals and API errors go to a rep, caching |
| `tests/ai/test_eval.py` | 7 | Answer key (200 emails, 50 dev and 150 test), evaluation scoring, baseline never executes unsafe actions |
| `tests/runtime/test_gate_twin.py` | 4 | All 200,704 enumerated requests give the same result from the Lean and Python gates |
| `tests/runtime/test_worker_postgres.py` | 3 | The full seeded inbox through the worker and Postgres, the `booked_mc_number` constraint, the dashboard's two lists |
| `tests/ai/test_memory_adapters.py` | 2 | In-memory inbox, loads and carriers |
| `tests/ai/test_postgres_adapters.py` | 2 | Postgres adapters and the insert-only action log |

## The twin test

`test_gate_twin.py` enumerates every combination of 7 thread states, 8 prior states (including
none), 7 actions, 4 load statuses (including none), 3 boolean facts, 8 values of `proposed_rate`
(null, -1, 0, 1, `target_rate`, `max_rate - 0.01`, `max_rate`, `max_rate + 0.01`) and 2 values of
`max_rate` (null, positive): 7 x 8 x 7 x 4 x 2 x 2 x 2 x 8 x 2 = **200,704 requests**. The compiled
Lean gate and `gate/reference.py` return the same verdict, rule and next state on every one. This
includes the requests that are malformed because `proposed_rate` is set on an action other than
`send_rate`.
