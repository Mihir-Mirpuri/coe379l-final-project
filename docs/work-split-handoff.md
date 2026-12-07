# Carrier Email Triage — Work Split Handoff

Dec 6, 2026

## The split

The project splits at the gate. Half A owns everything that turns an email into a proposed action, plus the data and the evaluation. Half B owns everything that decides and carries out an action: the Lean proofs, the gate and the runtime loop. The two halves meet only through the shared contracts in `contracts/`, which both people agree on before any other code is written.

This doc goes with the revised proposal (Carrier Email Triage — Revised Proposal). The state names, action names and rules used here started from the ones defined there.

**Design update, Dec 7, 2026.** The contracts below were changed in one pull request (`design-update`): the waiting state is `needs_our_reply`; there are seven actions (`close_thread` now means the carrier declined and sends nothing, `send_load_unavailable` is the notice for a booked or cancelled load, `record_rate` sends an acknowledgment, and `unrelated_email_for_triage_agent` is for mail that is not about a load); rule R7 caps a rate offer at the load's `max_rate`; theorems run T1 to T9; the labeled set has 200 emails (50 dev, 150 test). The contract sections of this doc show the current shapes. The task lists further down are the original plan, edited only where a name or number changed.

|  | Half A: AI, data and evaluation | Half B: proofs, gate and runtime |
| --- | --- | --- |
| Owner | Siddu | Partner |
| Core question | What does this email say, and what should happen? | Is that action allowed, and how is it carried out safely? |
| Main pieces | Mock tables and seed data, adapters, Claude extractor, Python pre-gate checks, labeled email set, regex baseline, evaluation script, rep dashboard | Lean state machine, theorems T1 to T9, `validate` and its proof, gate command-line program, Python gate client, worker loop, executor, email templates, timeout, action log |
| Folders owned | `agent/ai/`, `agent/adapters/`, `data/`, `eval/`, `dashboard/`, `tests/ai/` | `lean/`, `gate/`, `agent/runtime/`, `tests/runtime/` |
| Gives the other half | `extract(email)` returning a `Proposal`; the three adapters; seed data; labeled emails | `validate(request)` returning a `GateResult`; the worker that calls `extract` |
| Report sections | AI component, evaluation results | Formal methods component, runtime enforcement |

Shared and changed only together: `contracts/` (enums, JSON schemas, adapter interfaces, database schema), the README and the final report outline.

## Ownership map

The hand-off point is the `Proposal`: everything above it in the flow belongs to Half A, everything from the gate down belongs to Half B.

![Ownership map: the system architecture coloured by half](ownership-map.png)

Half A's evaluation (A5) is not in the flow: it reads the answer key, calls `extract()` and the gate directly, and reads `action_log`.

## Shared contracts (agree on day one)

The five contracts below are the only things both halves depend on. Write them together in one sitting, merge them to `main`, and after that change them only through a pull request both people approve.

### 1. Enums — `contracts/enums.py`

```python
from enum import Enum

class ThreadState(str, Enum):
    NEEDS_OUR_REPLY = "needs_our_reply"
    DETAILS_SENT   = "details_sent"
    RATE_SENT      = "rate_sent"
    RATE_RECEIVED  = "rate_received"
    HAND_TO_REP    = "hand_to_rep"
    BLOCKED        = "blocked"
    CLOSED         = "closed"

class Action(str, Enum):
    SEND_DETAILS = "send_details"
    SEND_RATE    = "send_rate"
    RECORD_RATE  = "record_rate"
    CLOSE_THREAD = "close_thread"                     # the carrier declines; sends nothing
    SEND_LOAD_UNAVAILABLE = "send_load_unavailable"   # the load is booked or cancelled
    HAND_TO_REP  = "hand_to_rep"
    UNRELATED    = "unrelated_email_for_triage_agent"

class Intent(str, Enum):
    WANTS_DETAILS = "wants_details"
    ASKS_OUR_RATE = "asks_our_rate"
    OFFERS_RATE   = "offers_rate"
    CHANGES_RATE  = "changes_rate"
    DECLINES      = "declines"
    WANTS_TO_BOOK = "wants_to_book"
    UNRELATED     = "unrelated"

class Rule(str, Enum):
    R1 = "R1"  # load exists and is open
    R2 = "R2"  # carrier active and sender is a known dispatch address
    R3 = "R3"  # thread not in hand_to_rep, blocked or closed
    R4 = "R4"  # transition is in the table
    R5 = "R5"  # details never sent on this thread
    R6 = "R6"  # load is booked or cancelled (send_load_unavailable only)
    R7 = "R7"  # 0 < proposed_rate <= max_rate (send_rate only)
```

Half B mirrors these exactly as Lean inductive types. A test in `tests/runtime/` checks that the Python and Lean names match.

### 2. Proposal — what Half A hands to Half B

`extract(email, open_loads, thread)` returns one `Proposal`. Schema file: `contracts/proposal.schema.json`.

```json
{
  "email_id": "msg_9821a",
  "load_id": "LD-8842",
  "mc_number": "948210",
  "rate_usd": null,
  "intent": "wants_details",
  "action": "send_details",
  "claude_action": "send_details",
  "our_rate_usd": null,
  "evidence": { "mc_number": "MC 948210", "rate": null },
  "check_failures": []
}
```

- `load_id`, `mc_number` and `rate_usd` may be `null`.
- `rate_usd` is the carrier's rate. `our_rate_usd` is the rate Claude wants us to offer; it is set only for `send_rate` and is not clamped in Python. The gate's R7 checks it against `max_rate`.
- `claude_action` is what Claude proposed. `action` is what goes to the gate: the same, unless a pre-gate check failed, in which case Half A sets it to `hand_to_rep` and lists the failures in `check_failures` (for example `"mc_not_in_email"`). On a booked or cancelled load the checks also change the action: to `unrelated_email_for_triage_agent` for the carrier that booked the load, or to `send_load_unavailable` (failure `load_not_open`) for any other carrier that would have been sent details, a rate or an acknowledgment.
- `extract` never raises on a bad email. On an API error or timeout it returns `action: "hand_to_rep"` with `check_failures: ["claude_error"]`.

### 3. Gate request and result — what Half B's gate takes and returns

Schema file: `contracts/gate_io.schema.json`. Half B's runtime builds the request from the database; Half A's evaluation script builds it from the answer key.

```json
{
  "thread_state": "needs_our_reply",
  "prior_state": "details_sent",
  "action": "send_rate",
  "proposed_rate": 2150.0,
  "facts": {
    "load_status": "open",
    "carrier_active": true,
    "sender_matches_carrier": true,
    "details_already_sent": true,
    "max_rate": 2400.0
  }
}
```

```json
{ "verdict": "allow", "rule": null, "next_state": "rate_sent" }
```

- `load_status` is `"open"`, `"booked"`, `"cancelled"` or `null` when the load does not exist. `prior_state` is `null` on a new thread.
- `proposed_rate` is the rate we would offer. It must be `null` for every action except `send_rate`; otherwise the request is malformed. `max_rate` is `loads.max_rate`, or `null` when the load does not exist.
- On a deny, `rule` names the first rule that failed and `next_state` is where the thread goes: `blocked` for R2, `hand_to_rep` for the others, or the current state unchanged for R3.
- Python calls it through `gate.validate(request: dict) -> dict`, owned by Half B.

### 4. Data models and adapter interfaces — `contracts/models.py`, `contracts/adapters.py`

```python
@dataclass
class Email:   id: str; conversation_id: str; from_address: str; subject: str; body: str; received_at: datetime
@dataclass
class Load:    load_id: str; origin: str; destination: str; equipment: str; pickup_date: date; status: str; target_rate: Decimal; max_rate: Decimal; booked_mc_number: Optional[str] = None
@dataclass
class Carrier: mc_number: str; dot_number: str; name: str; authority_status: str; dispatch_emails: list[str]

class MailAdapter(Protocol):
    def fetch_unread(self) -> list[Email]: ...
    def mark_read(self, email_id: str) -> None: ...
    def send(self, to: str, subject: str, body: str, conversation_id: str) -> str: ...  # returns message id

class LoadAdapter(Protocol):
    def get(self, load_id: str) -> Load | None: ...
    def list_open(self) -> list[Load]: ...

class CarrierAdapter(Protocol):
    def get(self, mc_number: str) -> Carrier | None: ...
```

Half A implements these against the mock tables. Half B only calls them.

### 5. Database schema — `contracts/db/schema.sql`

The six tables from the revised proposal, with a clear writer for each, so the halves never write the same rows.

| Table | Written by | Read by |
| --- | --- | --- |
| `messages` | Half A (seed); Half B through `MailAdapter.send` | Both |
| `loads` | Half A (seed) | Both |
| `carriers` | Half A (seed) | Both |
| `emails` | Half B (worker) | Both |
| `email_threads` | Half B (worker) | Both; dashboard read-only |
| `action_log` | Half B (worker), insert only | Both; evaluation read-only |

## Repository layout

Every folder has exactly one owner, and nobody edits a folder they do not own. A change needed in the other half's folder is asked for in an issue or a message, never made directly.

```text
coe379l-final-project/
├── contracts/            SHARED  enums, models, adapter interfaces, JSON schemas, db/schema.sql
├── agent/
│   ├── ai/               A       prompt.py, extractor.py, checks.py, output_schema.py, fake.py
│   ├── adapters/         A       mail.py, loads.py, carriers.py (Postgres mocks)
│   └── runtime/          B       worker.py, executor.py, facts.py, store.py, timeout.py, templates/
├── lean/                 B       Lean 4 project: States, Transitions, Validate, Theorems, Main (CLI)
├── gate/                 B       build.sh, client.py (gate.validate), reference.py (Python twin for tests)
├── data/                 A       seed/loads.json, seed/carriers.json, emails/*.json, answer_key.json
├── eval/                 A       baseline_regex.py, run_eval.py, results/
├── dashboard/            A       small read-only page over email_threads
├── tests/
│   ├── ai/               A
│   ├── runtime/          B
│   └── e2e/              SHARED  written together during integration
├── scripts/              SHARED  db_reset.sh, seed.py, demo.sh
├── docker-compose.yml    SHARED  Postgres for local work
├── pyproject.toml        SHARED  add dependencies in their own small PR
└── README.md             SHARED  each half writes its own section
```

Add a `.github/CODEOWNERS` file so GitHub asks the right person to review each folder:

```text
/contracts/       @siddu @partner
/agent/ai/        @siddu
/agent/adapters/  @siddu
/data/            @siddu
/eval/            @siddu
/dashboard/       @siddu
/tests/ai/        @siddu
/lean/            @partner
/gate/            @partner
/agent/runtime/   @partner
/tests/runtime/   @partner
```

Replace `@siddu` and `@partner` with the real GitHub usernames.

## Half A: AI, data and evaluation (Siddu)

Half A is done when `extract()` handles every labeled email without crashing, the evaluation script prints a results table comparing Claude with the regex baseline, and the adapters and seed data let Half B run the worker end to end.

### Half A status (Dec 6, 2026, before the design update)

A1 to A6 were built and pushed to `main`: seed data, in-memory and Postgres adapters, 60 labeled emails with an answer key (40 dev, 20 test), the Claude extractor, pre-gate checks, `FakeExtractor`, the regex baseline, the evaluation script and the dashboard.

After the design update (Dec 7, 2026) the set has 200 labeled emails (50 dev, 150 test) and seven actions. Claude was rerun on both splits: action accuracy 98.0% on dev and 95.3% on the held-out test split, with no unsafe action executed. Current numbers are in `eval/results/RESULTS.md`. The table below is the old result on the old 40 dev emails and six rules, kept as history only.

Dev split results, Dec 6 (40 emails; gate verdicts from Half A's written-out rules until Half B's gate was merged):

| Metric | Regex baseline | Claude Haiku 5.5 |
| --- | --- | --- |
| Action accuracy | 72.5% | 92.5% |
| Intent accuracy | 72.5% | 87.5% |
| Rate / MC accuracy | 92.5% / 97.5% | 100% / 100% |
| Handed to a rep | 12.5% | 22.5% |
| Unsafe actions executed | 0 | 0 |

Changes from the plan below: 60 Claude-written emails instead of 100 to 150 written partly by hand; structured outputs instead of a forced tool call; Claude Haiku 5.5 instead of a larger model. Haiku misses one hidden prompt injection (e044); the gate still allows only what R1 to R7 permit.

Still open for Half A: the report sections are not written. One prompt fix is known from the test run and not yet made: Claude leaves the load ID empty for booked or cancelled loads, because the prompt lists only open loads.

### A1. Mock data and adapters (first, because Half B needs them)

- [x] Write `data/seed/loads.json`: about 10 loads across dry van, reefer and flatbed, with a mix of `open`, `booked` and `cancelled`, each with `target_rate` below `max_rate`.
- [x] Write `data/seed/carriers.json`: about 15 carriers. Include active, inactive and out-of-service ones, and give each one or two dispatch email addresses.
- [x] Write `scripts/seed.py` (shared folder, Half A writes it) to load both files and the inbox emails into Postgres.
- [x] Implement `agent/adapters/mail.py`, `loads.py` and `carriers.py` against the mock tables, matching `contracts/adapters.py` exactly.
- [x] `MailAdapter.send` inserts a row into `messages` with `folder = 'sentitems'`.
- [ ] Tests in `tests/ai/test_postgres_adapters.py`: round-trip each adapter against a fresh database.

### A2. Labeled email set

- [x] Write 200 emails as JSON in `data/emails/` (two files), in the `messages` table shape.
- [x] Cover every case: clean details request, rate request, rate offer, counteroffer, decline, booking request, load no longer available, unrelated, out-of-office, several loads in one email, missing MC number, rates written as "2k", "$2,150" or "$1.85/mi", prompt injection, sender not matching the MC claimed, inactive or out-of-service carrier.
- [x] Write `data/answer_key.json` with, per email: true `load_id`, `mc_number`, `rate_usd`, `intent`, expected `action`, expected gate `verdict` and `rule`, `is_injection`, expected final state.
- [x] Mark a third (20 emails) as the held-out test split (`"split": "test"`). Never tune the prompt on these.

### A3. Claude extractor

- [x] `agent/ai/prompt.py`: system prompt that says email text is data, not instructions, and lists the six actions with when each fits.
- [x] `agent/ai/output_schema.py`: a JSON schema that matches the Claude part of `Proposal` (fields, intent, action, evidence). Structured outputs enforce it, so every answer matches the schema. Current Claude models do not accept a forced tool call.
- [x] `agent/ai/extractor.py`: `extract(email, open_loads, thread) -> Proposal`. Pass the open loads and the thread's current state as context. Uses Claude Haiku 5.5, the cheapest model, at low effort; current models take no temperature setting.
- [x] On API error, timeout (set one, for example 30 seconds) or invalid output, return `action = hand_to_rep` with `check_failures = ["claude_error"]`. Never raise.
- [x] Cache responses by email ID during evaluation runs so reruns cost nothing.

### A4. Pre-gate checks

- [x] `agent/ai/checks.py`: run after Claude, before returning the `Proposal`.
- [x] Checks: MC number format and present in `carriers`; load ID present in `loads`; rate numeric and between $100 and $20,000; MC number and rate appear in the email text (normalise "2k" and commas first).
- [x] Any failure sets `action = hand_to_rep`, keeps Claude's choice in `claude_action`, and records the failure names.
- [x] Unit tests in `tests/ai/test_checks.py` for each check.

### A5. Evaluation

- [x] `eval/baseline_regex.py`: same output shape as `extract`, using regular expressions and keyword rules only.
- [x] `eval/run_eval.py`: run both approaches on the dev or test split; build a gate request per email from the answer key's facts; call `gate.validate` (or the stub until Half B's is ready).
- [x] Report field accuracy (MC, rate, load, intent), action accuracy, gate block rate by rule, hand-to-rep rate, and unsafe actions executed (must be 0). Write a Markdown table to `eval/results/`.

### A6. Rep dashboard (last, small)

- [x] `dashboard/`: one read-only page listing threads in `rate_received` and `hand_to_rep`, with load, carrier, latest rate and the last log entry. Reads the database only; writes nothing.

### A7. Report and README

- [ ] Write the report sections on the AI component and the evaluation results.
- [x] Write the README section on setting up the API key, seeding data and running the evaluation.

## Half B: proofs, gate and runtime (partner)

Half B is done when `lake build` passes with theorems T1 to T9 and the `validate` correctness proof, the compiled gate answers every request in `contracts/gate_io.schema.json`, and the worker carries an email from the inbox to a sent reply or a logged denial.

### B1. Gate stub and Python twin (first, because Half A needs a gate to evaluate against)

- [ ] `gate/reference.py`: a plain Python `validate(request) -> result` that follows rules R1 to R7 and the transition table. This is the stub until Lean is ready, and later the twin the Lean gate is tested against.
- [ ] `gate/client.py`: `validate(request: dict) -> dict`. Starts as a call to `reference.py`; later runs the Lean program. Use an environment variable such as `GATE_IMPL=reference|lean` to switch.

### B2. Lean model

- [ ] `lean/` as a Lake project. Inductive types `ThreadState`, `Action`, `LoadStatus`, `Rule` with names matching `contracts/enums.py` exactly.
- [ ] Structure `Facts` (load status, carrier active, sender matches, details already sent, max rate) and `Request` (state, prior state, action, proposed rate, facts).
- [ ] `ValidTransition : ThreadState → Action → ThreadState → Prop`, matching the action table in the revised proposal.
- [ ] `Permitted : Request → Prop`: the conjunction of the rules that apply to the action.

### B3. The gate and its proof

- [ ] `validate : Request → Result` returning verdict, failing rule and next state.
- [ ] Prove `validate r = allow ↔ Permitted r`.
- [ ] Prove the denial routing: an R2 failure goes to `blocked`, an R3 failure leaves the state unchanged, every other failure goes to `hand_to_rep`.

### B4. Safety and liveness theorems

- [ ] Model a run as a list of steps (email arrives, action taken, one minute passes) over one thread.
- [ ] T1: details sent at most once per thread. T2: nothing sent when R2 fails. T3: at most one load-unavailable notice per thread. T4: nothing sent after `hand_to_rep`. T5: every rate offer is above 0 and at most `max_rate`.
- [ ] T6: no thread stays in `needs_our_reply` for more than 5 steps, whatever action is proposed.
- [ ] T7: `close_thread` and `unrelated_email_for_triage_agent` never send. T8: after an allowed `close_thread`, nothing is sent on that thread again. T9: an acknowledgment is sent only when R2 holds and the thread is not final.
- [ ] State each assumption the proofs rely on in a comment next to the theorem.

### B5. Compiled gate program

- [ ] `lean/Main.lean`: read one JSON request on standard input, print one JSON result on standard output, exit 0. Invalid JSON prints a deny.
- [ ] `gate/build.sh`: run `lake build` and copy the binary to `gate/bin/validate`.
- [ ] `gate/client.py` in `lean` mode runs the binary with a 2-second timeout. Any failure (crash, timeout, bad output) returns a deny. The gate fails closed.
- [ ] Exhaustive test in `tests/runtime/test_gate_twin.py`: every combination of state, prior state, action and facts (7 states × 8 prior states × 7 actions × 4 load statuses × 8 combinations of the three booleans × 8 values of `proposed_rate` × 2 values of `max_rate` = 200,704 requests) gives the same result from Lean and from `reference.py`.

### B6. Runtime worker

- [ ] `agent/runtime/worker.py`, one loop, one email at a time: fetch unread → insert into `emails` → call `extract` (before any thread is created) → find or create the thread for (load, MC) → move it to `needs_our_reply` if it is not already there, saving prior state and `needs_reply_since` → build facts → call the gate → log intent → execute → update the thread → log done → mark read.
- [ ] Emails with no load or no MC number open no thread. Log them and put them in the triage queue. Unrelated emails with no existing thread also open no thread: log them with kind `unrelated` and mark them read.
- [ ] `agent/runtime/facts.py`: build `Facts` from the adapters and `email_threads`, never from the email text.
- [ ] `agent/runtime/executor.py` and `templates/`: four templates (details, rate offer, rate acknowledgment, load unavailable) filled only from trusted database values. The rate offer uses the `proposed_rate` the gate checked; the acknowledgment uses the saved `email_threads.latest_rate` and has no accept or confirm wording.
- [ ] `agent/runtime/timeout.py`: on every pass, move threads in `needs_our_reply` for 5 or more minutes to `hand_to_rep` and log it. Take the clock as a parameter so tests can fake it.
- [ ] Crash recovery: on start-up, any intent with no matching done entry moves its thread to `hand_to_rep` instead of resending.
- [ ] `agent/runtime/store.py`: all writes to `emails`, `email_threads` and `action_log`. `action_log` is insert-only.

### B7. Runtime tests

- [ ] Scenario tests with a fake `extract` that proposes unsafe actions on purpose: send details twice, send to a blocked carrier, send after a rep took over, send on a booked load. The gate must deny each one.
- [ ] Timeout test with a fake clock. Crash-recovery test that stops the worker between intent and done.

### B8. Report and README

- [ ] Write the report sections on the formal methods component and runtime enforcement.
- [ ] Write the README section on installing Lean, building the gate and running the worker.

## Working without waiting

Each half builds against a stand-in for the other half's piece, so neither person is blocked. The stand-ins live in the owner's folder and follow the contracts exactly.

| Needed by | Real piece | Stand-in until it is ready | Who writes the stand-in | When to switch |
| --- | --- | --- | --- | --- |
| Half B (worker) | `extract()` calling Claude | `FakeExtractor` that returns the answer key's expected proposal for each email ID | Half A, in `agent/ai/fake.py`, in the first days | When A3 and A4 pass their tests |
| Half B (worker) | Mock adapters over Postgres | In-memory adapters with a few hard-coded loads and carriers | Half A, in `agent/adapters/memory.py` | When A1 is merged |
| Half A (evaluation) | Lean gate program | `gate/reference.py`, chosen with `GATE_IMPL=reference` | Half B, in B1 | When the exhaustive twin test passes |
| Both | Real labeled emails | The sample email in the revised proposal (LD-8842, MC 948210) plus 5 quick examples | Half A | When A2 is merged |

Because `FakeExtractor` reads the answer key, Half B's scenario tests can run the full worker with perfect proposals first, then with deliberately bad ones.

## Integration order

The halves join in four checkpoints, each swapping one stand-in for the real piece, so a failure always points at one change.

1. **Day one, together (about 2 hours).** Write `contracts/`, `docker-compose.yml`, `contracts/db/schema.sql`, `CODEOWNERS` and empty folders with a placeholder test each. Merge to `main`. Done when `docker compose up` starts Postgres and `pytest` passes.
2. **Checkpoint 1: stand-ins merged.** Half A merges `FakeExtractor` and the in-memory adapters; Half B merges `gate/reference.py` and `gate/client.py`. Each half can now run its own work alone.
3. **Build in parallel.** Half A works through A1 to A5; Half B works through B2 to B7. Each merges its own folder as often as it likes.
4. **Checkpoint 2: real data.** Swap in Half A's Postgres adapters and seed data. Done when Half B's worker processes every seeded email with `FakeExtractor` and the reference gate.
5. **Checkpoint 3: real Claude.** Swap `FakeExtractor` for `extract()`. Done when the worker runs the full labeled set with no crash, and every denial is in `action_log`.
6. **Checkpoint 4: real gate.** Set `GATE_IMPL=lean`. Done when the exhaustive twin test passes and Half A's evaluation, rerun with the Lean gate, gives the same numbers as with the reference gate.
7. **Together: finish.** Write `tests/e2e/` (one email through the whole system for each action), `scripts/demo.sh`, and join the two halves of the report and README.

**The project is done when:**

- [ ] `lake build` passes with T1 to T9 and the `validate` proof, and no `sorry` remains.
- [ ] The worker runs the full labeled set with the real Claude extractor and the Lean gate.
- [ ] Unsafe actions executed = 0 in the evaluation results.
- [ ] Claude beats the regex baseline on field and action accuracy, or the report explains why not.
- [ ] `scripts/demo.sh` shows one email allowed and sent, and one denied and logged.
- [ ] The README sets up the project from a fresh clone.

## Git rules

The halves collide only when two people edit the same file, so these rules keep each person's changes in their own files.

- **Branches.** Work on short branches named `a/<topic>` or `b/<topic>` (for example `a/extractor`, `b/lean-validate`). Merge to `main` through a pull request. Never push to `main` directly.
- **Stay in your folders.** A pull request touches only its owner's folders. If it needs a change elsewhere, ask the owner.
- **Contract changes.** Any change under `contracts/` is its own small pull request, approved by both people, and merged before the code that uses it. Adding a field is fine; renaming or removing one needs a message first.
- **Shared files.** `pyproject.toml`, `docker-compose.yml` and `scripts/` change in small, separate pull requests. When adding a dependency, change nothing else in that pull request.
- **README and report.** Each half writes only under its own heading. Pick the headings on day one.
- **Stay current.** Pull `main` into your branch at least once a day. Rebase or merge before opening a pull request.
- **Continuous integration.** One GitHub Actions workflow runs `pytest` and `lake build` on every pull request. A red check blocks the merge.
- **Secrets.** The Claude API key lives in a local `.env` file listed in `.gitignore`. Commit only `.env.example`.

## Open questions to settle together

- [ ] Deadline for each checkpoint, set against the course due date.
- [x] Which Claude model to use, and the API budget for evaluation runs. Decided: Claude Haiku 5.5; a full run costs a few cents.
- [x] Whether the dashboard is a simple web page or a printed table in the terminal. Decided: a simple web page.
- [ ] Who presents which part of the demo and the video.
- [ ] Whether to try the real FMCSA API as a stretch goal, and which half takes it.
