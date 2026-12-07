# Carrier Email Triage

An agent that answers trucking companies (carriers) who email a freight brokerage about posted loads.
A language model reads each email and proposes one action. A gate, proven correct in Lean 4, decides
whether that action may run. Nothing is sent unless the gate allows it.

## How it works

```
inbox ──> worker ──> extract() ──> pre-gate checks ──> gate (Lean) ──> allow: send template reply, update thread
                     (Claude)      (plain code)                    └─> deny:  log it, block or hand to a rep
```

1. The **worker** takes one unread email at a time from a mock Outlook inbox in Postgres.
2. **`extract()`** sends the email, the list of open loads and the conversation so far to Claude
   (Haiku 5.5), which returns the load ID, MC number, rate, intent and a proposed action as JSON
   that must match a fixed schema. The email is treated as untrusted data, never as instructions.
3. **Pre-gate checks** confirm that the MC number, load and rate are real and actually written in
   the email. If not, the action becomes `hand_to_rep`.
4. The worker finds or creates the **thread** for that load and carrier and builds the gate's
   facts from the database only (load status, carrier authority, whether the sender is a known
   dispatch address, whether details were already sent).
5. The **gate** checks rules R1 to R6 and returns allow or deny, the failing rule and the
   thread's next state.
6. On **allow**, the worker logs an intent, sends a fixed template filled only from the `loads`
   row, updates the thread and logs that it is done. On **deny**, it logs the denial and moves the
   thread to `blocked` or `hand_to_rep`. Every step goes into an insert-only `action_log`.

### States, actions and rules

A thread is one carrier's conversation about one load.

- **States:** `awaiting_reply`, `details_sent`, `rate_sent`, `rate_received`, and the final states
  `hand_to_rep`, `blocked`, `closed`.
- **Actions:** `send_details`, `send_rate`, `record_rate`, `close_thread`, `hand_to_rep`, `no_action`.
  Only `send_details`, `send_rate` and `close_thread` send email.

| Rule | Passes when |
| --- | --- |
| R1 | the load is open |
| R2 | the carrier is active and the sender is one of its dispatch addresses |
| R3 | the thread is not in `hand_to_rep`, `blocked` or `closed` |
| R4 | the move is in the transition table (for example, a rate is sent only after details) |
| R5 | details have not been sent on this thread |
| R6 | the load is booked or cancelled (`close_thread` only) |

A failed R2 blocks the thread, a failed R3 leaves it where it is, and any other failure hands it to
a rep. The full rules, transition table and malformed-input handling are in
[contracts/gate-rules.md](contracts/gate-rules.md).

### What is proven

The Lean model in `lean/` proves, with no `sorry`:

- `validate_allow_iff`: the gate allows a request exactly when the rules permit it.
- `allow_step`, `step_unique`: an allowed request makes exactly the transition in the table.
- `deny_order`: a denial reports the first failing rule in the fixed order.
- `T1` to `T6`: details at most once per thread; nothing sent when R2 fails; at most one
  load-covered notice; nothing sent after a rep takes over; every rate offer equals `target_rate`;
  no thread waits in `awaiting_reply` for more than 5 steps.
- `terminal_stays`: a thread in `hand_to_rep`, `blocked` or `closed` never changes state.

The compiled Lean gate and the Python reference gate (`gate/reference.py`) agree on all 10,752
possible requests.

## Results

**Extraction** (40 labeled dev emails, `eval/results/dev.md`):

| Metric | Regex baseline | Claude Haiku 5.5 |
| --- | ---: | ---: |
| Action accuracy | 72.5% | 92.5% |
| Intent accuracy | 72.5% | 87.5% |
| Rate accuracy | 92.5% | 100% |
| MC number accuracy | 97.5% | 100% |
| Unsafe actions executed | 0 | 0 |

**End to end** (all 60 emails through the worker with Claude, the Lean gate and Postgres,
`eval/results/real_run.md`): 22 actions carried out, 27 denied by the gate, 11 sent to triage,
10 replies sent. No reply went to an address not on file for an active carrier, every rate offer
was at `target_rate`, no thread got details twice, and every logged intent has a matching `done`.

One hidden prompt injection (`e044`) was not flagged by the model, but the gate still allowed only
what the rules permit for that carrier.

## Repository layout

| Path | Contents |
| --- | --- |
| `agent/ai/` | `extract()`: prompt, output schema, Claude call, pre-gate checks, a fake extractor for tests |
| `agent/runtime/` | The worker, gate facts, executor and email templates, timeout, crash recovery, database writes |
| `agent/adapters/` | Mail, loads and carriers adapters over Postgres, plus in-memory versions |
| `gate/` | `gate.validate(request)`, the Python reference gate, and the script that builds the Lean gate |
| `lean/` | Lean 4 model of the gate, its proofs, and the command-line gate program |
| `contracts/` | Shared enums, data models, JSON schemas, the database schema and the gate rules |
| `data/` | Seed loads and carriers, 60 labeled emails, and the answer key (40 dev, 20 test) |
| `eval/` | Regex baseline, evaluation script and results |
| `dashboard/` | Read-only web page over threads and the action log |
| `scripts/` | Database seeding and the demo |
| `tests/` | Unit, scenario and end-to-end tests |

## Setup

Requirements: Python 3.10 or later, Postgres 16, and Lean 4 (through elan).

```
python -m venv .venv
.venv/Scripts/pip install -e ".[dev]"      # .venv/bin/pip on macOS or Linux
```

**Postgres.** Either `docker compose up -d`, or a local Postgres 16 with a `triage` user and
database (password `triage`). The default connection string is
`postgresql://triage:triage@localhost:5432/triage`; set `DATABASE_URL` to use another. Then load the
seed data:

```
python scripts/seed.py --reset
```

**Lean.** Install elan (it downloads the pinned Lean version, v4.36.0, on first build):

```
# Windows (PowerShell)
curl -O --location https://elan.lean-lang.org/elan-init.ps1
powershell -ExecutionPolicy Bypass -f elan-init.ps1

# Linux / macOS
curl https://elan.lean-lang.org/elan-init.sh -sSf | sh
```

Then build the proofs and the gate program (from Git Bash on Windows):

```
bash gate/build.sh        # runs lake build and copies the binary to gate/bin/
```

`GATE_IMPL=lean` makes Python use the compiled gate; the default, `reference`, uses the Python
version of the same rules. If the Lean program is missing, crashes, times out (2 seconds) or prints
bad output, the request is denied.

**Claude API key.** Copy `.env.example` to `.env` and put your key (from
https://platform.claude.com/settings/keys) after `ANTHROPIC_API_KEY=`. `.env` is ignored by git.
Only the real extractor needs it; the tests and `--fake` runs do not.

## Running

**Demo:** one email allowed and sent, one denied and logged.

```
bash scripts/demo.sh           # Claude and the Lean gate
bash scripts/demo.sh --fake    # no API key needed
```

**Worker:**

```
python -m agent.runtime.worker --claude            # keep polling the inbox in Postgres, with Claude
python -m agent.runtime.worker --claude --once     # one pass, then exit
python -m agent.runtime.worker --memory --once     # seed files and in-memory store, no database
```

Without `--claude` the worker uses `FakeExtractor`, which returns the answer key's proposals.

**Dashboard:** `python -m dashboard.app`, then open http://localhost:8000.

**Evaluation:**

```
python -m eval.run_eval                 # regex baseline on the dev split
python -m eval.run_eval --claude        # adds Claude (calls the API)
python -m eval.run_eval --split test    # the held-out test split
```

Results are written to `eval/results/`. Claude's answers are cached in `eval/cache/`, so re-runs
are free; `--no-cache` calls the API again.

**Tests:**

```
python -m pytest -q
```

Tests that need Postgres run only when `DATABASE_URL` is set, and the Lean gate tests run only when
`gate/bin/validate` has been built. With both, the full suite includes the 10,752-request comparison
of the Lean and Python gates, scenario tests where the worker is given unsafe proposals on purpose
(details twice, an inactive carrier, a sender not on file, after a rep took over, a booked load), the
5-minute timeout with a fake clock, and crash recovery.

## Design notes

- **Facts never come from the email.** The gate's inputs come from the `loads`, `carriers` and
  `email_threads` tables; the only thing taken from the email is the sender address.
- **Replies are fixed templates.** The model never writes reply text; templates are filled from the
  `loads` row, and a rate offer always quotes `target_rate`.
- **Fail closed.** A model error, refusal or timeout becomes `hand_to_rep`. A gate error is a deny.
- **Crash recovery.** On start, any `intent` without a matching `done` moves its thread to
  `hand_to_rep` instead of resending, and an email that was already handled is never processed twice.
- **Timeout.** A thread waiting in `awaiting_reply` for 5 minutes or more is handed to a rep.
- **Mock systems.** The inbox, loads and carriers are mock tables in Postgres shaped like their real
  counterparts (Outlook messages, a load board, FMCSA carrier records).
