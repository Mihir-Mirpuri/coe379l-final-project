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
