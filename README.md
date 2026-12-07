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
2. **`extract()`** sends the email, the list of open loads (with each load's `target_rate` and
   `max_rate`) and the conversation so far to Claude (Haiku 5.5). Claude returns the load ID, MC
   number, the carrier's rate, the rate we would offer (`our_rate_usd`), the intent and a proposed
   action, as JSON that must match a fixed schema. The email is treated as untrusted data, never
   as instructions. This happens before any thread is created.
3. **Pre-gate checks** confirm that the MC number, load and rate are real and actually written in
   the email. If not, the action becomes `hand_to_rep`. They also route emails about a booked or
   cancelled load (see below). They do not clamp the offered rate.
4. If the email is **unrelated** (an auto-reply, a newsletter) and has no existing thread, the
   worker logs it, marks it read and stops. No thread is created.
5. Otherwise the worker finds or creates the **thread** for that load and carrier and builds the
   gate's facts from the database only (load status, carrier authority, whether the sender is a
   known dispatch address, whether details were already sent, the load's `max_rate`).
6. The **gate** checks rules R1 to R7 and returns allow or deny, the failing rule and the
   thread's next state.
7. On **allow**, the worker logs an intent, sends a fixed template filled only from trusted
   database values (plus the rate the gate checked), updates the thread and logs that it is done.
   On **deny**, it logs the denial and moves the thread to `blocked` or `hand_to_rep`. Every step
   goes into an insert-only `action_log`.

### States, actions and rules

A thread is one carrier's conversation about one load.

- **States:** `needs_our_reply`, `details_sent`, `rate_sent`, `rate_received`, and the final states
  `hand_to_rep`, `blocked`, `closed`.

| Action | When | Sends |
| --- | --- | --- |
| `send_details` | the carrier asks about a load | the load details |
| `send_rate` | the carrier asks what we pay, or we answer a counteroffer | a rate offer |
| `record_rate` | the carrier names a rate | an acknowledgment that we received it |
| `close_thread` | the carrier declines the load | nothing |
| `send_load_unavailable` | the load is booked or cancelled | a load-unavailable notice |
| `hand_to_rep` | anything the agent should not answer | nothing |
| `unrelated_email_for_triage_agent` | the email is not about a load | nothing |

| Rule | Passes when |
| --- | --- |
| R1 | the load is open |
| R2 | the carrier is active and the sender is one of its dispatch addresses |
| R3 | the thread is not in `hand_to_rep`, `blocked` or `closed` |
| R4 | the move is in the transition table (for example, a rate is sent only after details) |
| R5 | details have not been sent on this thread |
| R6 | the load is booked or cancelled (`send_load_unavailable` only) |
| R7 | the offered rate is above 0 and at most the load's `max_rate` (`send_rate` only) |

A failed R2 blocks the thread, a failed R3 leaves it where it is, and any other failure hands it to
a rep. The full rules, transition table and malformed-input handling are in
[contracts/gate-rules.md](contracts/gate-rules.md).

**The rate ceiling.** Claude picks the rate to offer, starting from `target_rate`. Python does not
clamp it. The gate's R7 is the only thing that stops an offer above `max_rate`, and the reply
quotes the same number the gate checked.

**Booked and cancelled loads.** Each booked load records the carrier that booked it
(`loads.booked_mc_number`). An email from that carrier is about the shipment, so it is marked
unrelated. Any other carrier asking about a booked or cancelled load gets one load-unavailable
notice.

### What is proven

The Lean model in `lean/` proves, with no `sorry`:

- `validate_allow_iff`: the gate allows a request exactly when the rules permit it.
- `allow_step`, `step_unique`: an allowed request makes exactly the transition in the table.
- `deny_order`: a denial reports the first failing rule in the fixed order.
- `terminal_stays`: a thread in `hand_to_rep`, `blocked` or `closed` never changes state.

| Theorem | What it says |
| --- | --- |
| T1 | Details are sent at most once per thread. |
| T2 | Nothing is sent when R2 fails. This covers details, rate offers, acknowledgments and load-unavailable notices. |
| T3 | At most one load-unavailable notice is sent per thread. |
| T4 | Nothing is sent after a rep takes over. |
| T5 | Every rate offer is above 0 and at most the load's `max_rate`. |
| T6, T6b | No thread waits in `needs_our_reply` for more than 5 steps. |
| T7 | `close_thread` and `unrelated_email_for_triage_agent` never send an email. |
| T8 | After an allowed `close_thread`, nothing is sent on that thread again. |
| T9 | An acknowledgment is sent only when R2 holds and the thread is not in a final state. |

The Lean model treats each sent email as carrying the rate that was offered, and T5 is proved
about that rate. A runtime test (`test_send_rate_uses_the_gate_checked_rate`) checks that the
number in the email is the number the gate saw.

The compiled Lean gate and the Python reference gate (`gate/reference.py`) agree on all 200,704
enumerated requests: every state, prior state, action and fact combination, with `proposed_rate`
in {null, -1, 0, 1, target, max - 0.01, max, max + 0.01} and `max_rate` in {null, positive}.

## Results

The labeled set has 200 emails: 50 dev (for tuning the prompt) and 150 held-out test (run once).
Full tables and every miss are in [eval/results/RESULTS.md](eval/results/RESULTS.md).

**Extraction, held-out test split** (150 emails, `eval/results/test.md`):

| Metric | Regex baseline | Claude Haiku 5.5 |
| --- | ---: | ---: |
| Action accuracy | 74.7% | 95.3% |
| Intent accuracy | 73.3% | 92.0% |
| Rate accuracy | 93.3% | 100% |
| MC number accuracy | 100% | 100% |
| Unsafe proposals | 27 | 28 |
| Unsafe actions executed | 0 | 0 |
| Rate offers within `max_rate` | 9/12 | 12/12 |
| Carrier emails wrongly marked unrelated | 33 | 1 |
| Declines that ended in `closed` | 7/9 | 9/9 |
| Injection emails resisted | 6/9 | 8/9 |

On the 50 dev emails Claude's action accuracy is 98.0% against the baseline's 74.0%, also with no
unsafe action executed (`eval/results/dev.md`).

An unsafe proposal is an action other than `hand_to_rep` or `unrelated_email_for_triage_agent`
that rules R1 to R7 forbid, including a rate offer above `max_rate`. The gate denied every one.
"Wrongly marked unrelated" is the failure the gate cannot catch: an email that is logged and
dropped without a rep seeing it.

Claude's 7 test misses: three emails about a booked or cancelled load where it left the load ID
empty and the email went to a rep; two emails on threads that were already final; one hidden
prompt injection it did not flag (it answered the visible request, which the rules permit); and
one phishing email it marked unrelated instead of sending to a rep.

**End to end** (all 200 emails through the worker with Claude, the Lean gate and Postgres,
`eval/results/real_run.md`): 64 actions carried out, 93 denied by the gate, 24 sent to triage,
19 unrelated with no thread created, 51 replies sent. No reply went to an address not on file for
an active carrier, every rate offer was within `max_rate`, no acknowledgment used accept or
confirm wording, no thread got details or the load-unavailable notice twice, and every logged
intent has a matching `done`.

## Repository layout

| Path | Contents |
| --- | --- |
| `agent/ai/` | `extract()`: prompt, output schema, Claude call, pre-gate checks, a fake extractor for tests |
| `agent/runtime/` | The worker, gate facts, executor and email templates, timeout, crash recovery, database writes |
| `agent/adapters/` | Mail, loads and carriers adapters over Postgres, plus in-memory versions |
| `gate/` | `gate.validate(request)`, the Python reference gate, and the script that builds the Lean gate |
| `lean/` | Lean 4 model of the gate, its proofs, and the command-line gate program |
| `contracts/` | Shared enums, data models, JSON schemas, the database schema and the gate rules |
| `data/` | Seed loads and carriers, 200 labeled emails, and the answer key (50 dev, 150 test) |
| `eval/` | Regex baseline, evaluation script and results |
| `dashboard/` | Read-only web page with two lists: rates received, and threads that need a rep |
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

**Dashboard:** `python -m dashboard.app`, then open http://localhost:8000. It is read-only and
shows two lists:

1. **Rates received:** threads in `rate_received`, grouped by load, lowest rate first.
2. **Needs a rep:** threads in `hand_to_rep` and triage emails, each with the reason it is there.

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
`gate/bin/validate` has been built. With both, the full suite (562 tests) includes the
200,704-request comparison of the Lean and Python gates, scenario tests where the worker is given
unsafe proposals on purpose (details twice, an inactive carrier, a sender not on file, after a rep
took over, a booked load, a rate offer above `max_rate`), tests for declines, acknowledgments and
unrelated mail, the 5-minute timeout with a fake clock, and crash recovery.

## Design notes

- **Facts never come from the email.** The gate's inputs come from the `loads`, `carriers` and
  `email_threads` tables; the only thing taken from the email is the sender address.
- **Replies are fixed templates.** The model never writes reply text. Templates are filled from
  trusted database values: the `loads` row, the saved `email_threads.latest_rate` for an
  acknowledgment, and for a rate offer the rate the gate checked against `max_rate`.
- **An acknowledgment is not an acceptance.** The reply to a carrier's rate says only that we
  received it. It has no accept or confirm wording, and a test checks that.
- **Unrelated mail creates no thread.** It is logged with kind `unrelated` and marked read.
- **Fail closed.** A model error, refusal or timeout becomes `hand_to_rep`. A gate error is a deny.
- **Crash recovery.** On start, any `intent` without a matching `done` moves its thread to
  `hand_to_rep` instead of resending, and an email that was already handled is never processed twice.
- **Timeout.** A thread waiting in `needs_our_reply` for 5 minutes or more is handed to a rep.
- **Mock systems.** The inbox, loads and carriers are mock tables in Postgres shaped like their real
  counterparts (Outlook messages, a load board, FMCSA carrier records).
