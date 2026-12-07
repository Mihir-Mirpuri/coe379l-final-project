# Test suite

`python -m pytest -q` with Postgres running (`DATABASE_URL` set) and the Lean gate built
(`bash gate/build.sh`), so no test is skipped. `lake build` passes with no `sorry` in `lean/`.

**399 passed, 0 failed, 0 skipped.**

| Test file | Tests | What it checks |
| --- | ---: | --- |
| `tests/runtime/test_gate_lean.py` | 151 | The compiled Lean gate on scenario and malformed requests |
| `tests/runtime/test_gate_scenarios.py` | 146 | The Python reference gate on the same scenarios |
| `tests/ai/test_normalize.py` | 25 | Parsing MC numbers, load IDs and rates ("2.7k", "$1.85/mi x 1,050 mi") |
| `tests/runtime/test_worker.py` | 24 | The worker given unsafe proposals on purpose, the 5-minute timeout, crash recovery |
| `tests/runtime/test_reference_gate.py` | 13 | Reference gate rules and deny routing |
| `tests/runtime/test_gate_client.py` | 12 | Choosing the gate, failing closed on a missing, crashing or slow binary |
| `tests/ai/test_checks.py` | 8 | Pre-gate checks: invented MC numbers, loads and rates go to a rep |
| `tests/ai/test_eval.py` | 6 | Answer key, evaluation scoring, baseline never executes unsafe actions |
| `tests/ai/test_extractor.py` | 6 | Claude call shape, refusals and API errors go to a rep, caching |
| `tests/runtime/test_gate_twin.py` | 3 | All 10,752 possible requests give the same result from the Lean and Python gates |
| `tests/ai/test_memory_adapters.py` | 2 | In-memory inbox, loads and carriers |
| `tests/ai/test_postgres_adapters.py` | 2 | Postgres adapters and the insert-only action log |
| `tests/runtime/test_worker_postgres.py` | 1 | The full seeded inbox through the worker and Postgres |
