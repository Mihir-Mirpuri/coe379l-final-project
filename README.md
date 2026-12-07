# Carrier Email Triage

Claude reads carrier emails and proposes one action; a Lean-verified gate decides whether it
runs. The work is split in two halves; see [docs/work-split-handoff.md](docs/work-split-handoff.md).

- **Half A** (AI, data, evaluation): `contracts/`, `data/`, `agent/adapters/`, `agent/ai/`, `eval/`, `dashboard/`, `scripts/seed.py`, `tests/ai/`
- **Half B** (Lean, gate, runtime): `lean/`, `gate/`, the worker, `tests/gate/`

The shared contracts in [contracts/](contracts/) are a draft until Half B confirms them; see
[contracts/README.md](contracts/README.md).

## Setup

```
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"      # .venv/bin/pip on macOS or Linux
python -m pytest                           # Postgres tests are skipped without DATABASE_URL
```

Claude credentials, needed only to run Claude: copy `.env.example` to `.env` and put your API key
(from https://platform.claude.com/settings/keys) after `ANTHROPIC_API_KEY=`. `.env` is gitignored.
`ant auth login` also works where the `ant` CLI is installed.

If Claude Code warns that its own `/login` is expiring or has ended, run `/login` first.

Postgres (optional; the in-memory adapters need no database):

```
docker compose up -d
python scripts/seed.py --reset
DATABASE_URL=postgresql://triage:triage@localhost:5432/triage python -m pytest
python -m dashboard.app                    # read-only view of threads and the action log
```

## Half A: what is here

| Piece | Where | Notes |
|---|---|---|
| Shared names and types | `contracts/enums.py`, `contracts/models.py`, `contracts/adapters.py` | States, actions, rules R1 to R6, `Email`, `Load`, `Carrier`, `ThreadView`, `Proposal` |
| JSON contracts | `contracts/proposal.schema.json`, `contracts/gate_io.schema.json` | What `extract()` returns; what the gate reads and writes |
| Database schema | `contracts/db/schema.sql` | Six tables; `action_log` is insert-only |
| Seed data | `data/seed/loads.json`, `data/seed/carriers.json` | 10 loads, 15 carriers, with booked, cancelled, inactive and out-of-service cases |
| Labeled emails | `data/emails/claude_written.json`, `data/labels.json` | 60 emails, including injections and sender mismatches |
| Answer key | `data/answer_key.json` (built by `data/build_answer_key.py`) | 40 dev / 20 test; expected action, gate verdict, rule and final state |
| Adapters | `agent/adapters/memory.py`, `agent/adapters/{mail,loads,carriers}.py` | In-memory (for tests and Half B) and Postgres |
| Extractor | `agent/ai/extractor.py` | One `claude-haiku-5-5` call (the cheapest model) with structured output, then the pre-gate checks |
| Pre-gate checks | `agent/ai/checks.py` | MC, load and rate must be real and written in the email, or the action becomes `hand_to_rep` |
| Fake extractor | `agent/ai/fake.py` | Answer-key proposals for Half B's worker tests |
| Baseline | `eval/baseline_regex.py` | Regex and keywords, same output shape |
| Evaluation | `eval/run_eval.py` | Field and action accuracy, gate denials, unsafe actions, injections |
| Dashboard | `dashboard/app.py` | Read-only page over `email_threads` and `action_log` |

Using the extractor from the worker:

```python
from agent.ai.extractor import Extractor
extractor = Extractor(loads=load_adapter, carriers=carrier_adapter)
proposal = extractor.extract(email, load_adapter.list_open(), thread_view)   # never raises
```

## Running the evaluation

```
python -m eval.run_eval                 # regex baseline, dev split
python -m eval.run_eval --split test    # held-out split; run it once, at the end
python -m eval.run_eval --claude        # adds Claude; calls the API and costs money
```

Results go to `eval/results/<split>.md` and `.json`. Claude answers are cached in `eval/cache/`
(ignored by git), so re-runs are free; pass `--no-cache` to call the API again. Until Half B's
`gate.client.validate` exists, gate verdicts come from `eval/rules_spec.py`, and the report says so.

## Changes from the handoff doc

- **Structured output instead of a forced tool call.** Current Claude models do not accept a forced
  `tool_choice`, so the extractor asks for JSON that matches `agent/ai/output_schema.py` instead.
  The guarantee is the same.
- **Cheapest model.** The extractor uses Claude Haiku 5.5 at low effort to keep costs down
  (about a tenth of a cent per email). Haiku has no fallback model, so a refusal becomes
  `hand_to_rep` with `claude_refusal`.
- **Two more check failures.** `mc_missing` and `load_missing` were added to the proposal schema.
- **Follow-up emails.** A follow-up with no MC number is accepted when its MC matches the thread's.

## Half B: proofs, gate and runtime

### Install Lean

Lean is installed with elan. The toolchain version is pinned in `lean/lean-toolchain` (v4.36.0), and elan downloads it the first time you build.

Windows (PowerShell). The `-ExecutionPolicy Bypass` flag is needed because Windows blocks downloaded scripts by default:

```
curl -O --location https://elan.lean-lang.org/elan-init.ps1
powershell -ExecutionPolicy Bypass -f elan-init.ps1
```

Linux / macOS:

```
curl https://elan.lean-lang.org/elan-init.sh -sSf | sh
```

Open a new terminal afterwards so `lake` and `lean` are on your PATH (they live in `~/.elan/bin`).

### Build and check the proofs

```
cd lean
lake build
```

If this passes, every proof checked. There should be no `sorry` anywhere in `lean/`, and CI fails if there is one.

The files in `lean/Gate/`:

- `States.lean` has the thread states, actions, load statuses and rules, matching `contracts/enums.py`.
- `Transitions.lean` has the transition table as a `Step` relation.
- `Validate.lean` has the gate (`validate`) and the rules R1 to R6.
- `Trace.lean` models a run of one thread as a list of events.
- `Theorems.lean` has the safety and liveness theorems.
- `Json.lean` and `lean/Main.lean` are the command-line wrapper that reads a JSON request and prints a JSON result.

The main theorems:

- `validate_allow_iff`: the gate allows a request exactly when it is permitted.
- `allow_step`: an allowed request is a valid transition.
- `step_unique`: each transition has only one next state.
- `deny_order`: a deny reports the first rule that failed, in the fixed order.
- `T1` to `T6`: the safety and liveness properties from the proposal.
- `terminal_stays`: a thread in `hand_to_rep`, `blocked` or `closed` never changes state.

### Build the gate binary

```
bash gate/build.sh
```

This runs `lake build` and copies the binary to `gate/bin/validate` (`validate.exe` on Windows). On Windows, run it from Git Bash.

Python calls the gate through `gate.validate(request)`. The environment variable `GATE_IMPL` picks which gate is used:

- `GATE_IMPL=reference` (the default) uses `gate/reference.py`, a plain Python version of the same rules.
- `GATE_IMPL=lean` runs `gate/bin/validate`. If the binary is missing, crashes, times out (2 seconds) or prints bad output, the request is denied.

### Run the tests

```
python -m venv .venv
source .venv/Scripts/activate     # Windows (Git Bash)
source .venv/bin/activate         # Linux / macOS
pip install -e ".[dev]"
python -m pytest -q
```

The Lean tests (`tests/runtime/test_gate_lean.py` and `tests/runtime/test_gate_twin.py`) need the binary from `gate/build.sh`. Locally they are skipped if the binary is missing. In CI (where `CI` is set) a missing binary makes them fail instead. The twin test sends all 10,752 possible requests to the Lean gate and checks that every result matches `gate/reference.py`.

### Run the worker

```
python -m agent.runtime.worker --memory --once     # seed files, FakeExtractor, in-memory store; no database
python scripts/seed.py --reset                     # Postgres: load the seed data first
python -m agent.runtime.worker --once              # one pass over the inbox in Postgres (DATABASE_URL)
python -m agent.runtime.worker --claude            # keep polling, with the real Claude extractor
```

The worker lives in `agent/runtime/`:

- `worker.py`: one loop, one email at a time. Insert the email, call `extract()`, find or create the
  thread for (load, MC), move it to `awaiting_reply` (saving `prior_state` and `awaiting_since`),
  build the facts, ask the gate, then on allow log `intent`, execute, update the thread, log `done`,
  and mark the email read. Emails with no real load or carrier open no thread and are logged as `triage`.
- `facts.py`: the gate request, built from the database and adapters, never from the email text.
- `executor.py` and `templates/`: the three emails (details, rate offer, load covered), filled only
  from the `loads` row. A rate offer always quotes `target_rate`.
- `timeout.py`: a thread in `awaiting_reply` for 5 minutes or more goes to `hand_to_rep`.
- Crash recovery: on start, and after any error while acting, an `intent` with no `done` moves its
  thread to `hand_to_rep` and logs `recovery`; nothing is resent. An email that already has a final
  log row is never processed twice.
- `store.py`: all writes to `emails`, `email_threads` and `action_log` (insert-only), in memory or Postgres.

Tests: `tests/runtime/test_worker.py` runs the worker with a scripted extractor that proposes unsafe
actions on purpose (details twice, a blocked or inactive carrier, after a rep took over, a booked
load, rate before details), plus the timeout with a fake clock and crash recovery.
`tests/runtime/test_worker_postgres.py` runs the full seeded inbox through Postgres when
`DATABASE_URL` is set.

### Demo

```
bash scripts/demo.sh           # real Claude (cached after the first run) and the Lean gate
bash scripts/demo.sh --fake    # no API key needed
```

Needs Postgres at `DATABASE_URL` and, for the Lean gate, `bash gate/build.sh` first. It resets the
database, runs the worker on two emails and prints what Claude proposed, what the gate decided and
what was sent: an active carrier asking for details (allowed, reply sent) and an inactive carrier
asking for the same (denied by R2, thread blocked, nothing sent), then the action log.

### Verification

The following are checked by machine:

- `lake build` passes with no `sorry`.
- The twin test: all 10,752 requests give the same result from the Lean gate and from `gate/reference.py`.
- 150 independent scenario cases (normal and malformed requests) pass: 146 against both gates, and 4 raw-text cases against the Lean binary only.
