# Changes from the initial proposal

Dec 7, 2026

This lists where the built project differs from
[COE Final Project Initial Proposal.pdf](COE%20Final%20Project%20Initial%20Proposal.pdf). The
proposal PDF is kept as submitted. The current design is described in the
[README](../README.md) and [contracts/gate-rules.md](../contracts/gate-rules.md).

The core idea is unchanged: Claude reads each carrier email and proposes one action, and a gate
proven correct in Lean 4 decides whether that action may run.

## Summary

| Area | Proposal | What was built |
| --- | --- | --- |
| Outlook, Salesforce, FMCSA | Real APIs on our own accounts | Mock tables in Postgres with the same shape, behind adapter interfaces |
| Thread states | new, details sent, rate received, rep handling, booked, blocked, closed | `needs_our_reply`, `details_sent`, `rate_sent`, `rate_received`, `hand_to_rep`, `blocked`, `closed` |
| Actions | Not listed | Seven, each with its own rules |
| Rules proved | Four safety rules and one liveness rule | Nine theorems (T1 to T9) plus the gate's correctness proof |
| Rate offers | Not in scope | The agent offers a rate, and the gate caps it at the load's `max_rate` |
| Labeled emails | Size not stated | 200 emails: 50 dev, 150 held-out test |
| Partner brokerage | Stretch goal | Not done |

## Data sources and technologies

- **Microsoft Graph, Salesforce and FMCSA are mocked.** The inbox, loads and carriers are tables
  in Postgres shaped like their real counterparts (Outlook messages, load records, FMCSA carrier
  records). The agent reaches them only through `MailAdapter`, `LoadAdapter` and
  `CarrierAdapter`, so a real API could replace a mock without changing the agent.
- **Claude is real.** The extractor calls the Anthropic API with Claude Haiku 5.5 and structured
  outputs, so every answer matches a fixed JSON schema.
- **Postgres** holds six tables: `messages`, `loads`, `carriers`, `emails`, `email_threads` and
  `action_log`. The proposal mentioned rate history; the build keeps the latest rate per thread
  (`email_threads.latest_rate`) and the full sequence of actions in the insert-only `action_log`.
- **The partner brokerage stretch goal was not attempted.**

## What the agent does

The five steps in the proposal are all present, with these changes:

- **Vetting** (step 3) reads the carrier's authority status from the mock `carriers` table. It
  also checks that the sender's address is one of that carrier's dispatch addresses, which the
  proposal did not mention.
- **Ranking** (steps 4 and 5) is the dashboard's "Rates received" list: threads grouped by load,
  lowest rate first. A second list, "Needs a rep", shows every thread handed to a rep with the
  reason.
- **New: the agent answers rate questions.** Claude picks a rate to offer, starting from the
  load's `target_rate`. Python does not clamp it. Rule R7 in the gate is the only thing that stops
  an offer above `max_rate`.
- **New: the agent acknowledges a carrier's rate.** The reply says only that the rate was
  received. It has no accept or confirm wording.
- **New: declines and unrelated mail.** A carrier that declines has its thread closed and gets no
  reply. Mail that is not about a load (auto-replies, newsletters) creates no thread and is only
  logged.
- **New: booked and cancelled loads.** Each booked load records which carrier booked it. That
  carrier's later emails are treated as unrelated to triage. Any other carrier gets one
  load-unavailable notice.
- **Replies are fixed templates.** Claude never writes reply text. The proposal implied this; the
  build enforces it.

## AI component

- **Intents.** The proposal listed four: wants details, offers a rate, changes a rate, passes. The
  build has seven: `wants_details`, `asks_our_rate`, `offers_rate`, `changes_rate`, `declines`,
  `wants_to_book` and `unrelated`.
- **Actions.** `send_details`, `send_rate`, `record_rate`, `close_thread`,
  `send_load_unavailable`, `hand_to_rep` and `unrelated_email_for_triage_agent`.
- **Pre-gate checks were added.** Plain code confirms that the MC number, load and rate Claude
  reports are real and actually written in the email. If not, the email goes to a rep.
- **Evaluation.** As proposed, a regex baseline and Claude are scored on the same labeled set.
  On the 150 held-out test emails, action accuracy is 74.7% for the baseline and 95.3% for
  Claude. Across both splits Claude proposed 36 unsafe actions and the gate denied all of them.
  Two metrics were added that the proposal did not have: rate offers within `max_rate`, and
  carrier emails wrongly marked unrelated. Full results are in
  [eval/results/RESULTS.md](../eval/results/RESULTS.md).

## Formal methods component

- **State machine.** There is no `booked` thread state. Whether a load is booked is a fact about
  the load, which the gate reads as `load_status`. `needs_our_reply` replaces `new` and is also
  where a thread waits whenever a carrier writes again. `rate_sent` was added.
- **The gate returns more than yes or no.** `validate` returns allow or deny, the first rule that
  failed, and the thread's next state. The proved statement is `validate_allow_iff`: the gate
  allows a request exactly when the rules permit it. Also proved: an allowed request makes
  exactly the transition in the table, and a denial reports the first failing rule.
- **Seven rules, R1 to R7**, instead of an unnamed set. R7 is the rate ceiling.

How each rule in the proposal ended up:

| Proposal | Built |
| --- | --- |
| Details are sent at most once per load and carrier | T1, unchanged |
| Details are never sent to a carrier that failed vetting | T2, widened: nothing at all is sent when the carrier check fails |
| Once a load is booked or cancelled, no more messages go out | Changed. One load-unavailable notice may be sent per thread (T3), and nothing else, because details, rate offers and acknowledgments all require an open load (R1) |
| Once a rep replies in a thread, the agent sends nothing more | T4: nothing is sent once a thread is handed to a rep. The trigger is the hand-off, not a rep's reply, because the mock inbox has no rep replies |
| Every reply eventually ends in a recorded outcome | T6 and T6b: no thread waits in `needs_our_reply` for more than 5 steps. At runtime this is a 5-minute timeout that hands the thread to a rep |

Theorems the proposal did not have:

- **T5:** every rate offer is above 0 and at most the load's `max_rate`.
- **T7:** closing a thread and marking mail unrelated never send an email.
- **T8:** after a carrier declines and the thread is closed, nothing is sent on it again.
- **T9:** an acknowledgment is sent only when the carrier check passes and the thread is not final.
- **`terminal_stays`:** a thread in `hand_to_rep`, `blocked` or `closed` never changes state. This
  covers the proposal's "nothing leaves booked or closed" and "a blocked carrier can never reach
  details sent".

The compiled Lean gate is also compared with a Python version of the same rules on 200,704
enumerated requests, and they agree on every one. The proposal did not include this check.

## Deliverables

| Proposed | Status |
| --- | --- |
| Python agent with adapters for Graph, Salesforce, FMCSA and Claude | Built, with mock adapters for the first three |
| Lean project with theorems and the `validate` proof | Built, no `sorry` |
| Python to Lean bridge | Built. The gate fails closed if the Lean program is missing, crashes or times out |
| Postgres schema with an append-only action log | Built. A trigger rejects every update and delete on `action_log` |
| Labeled email set, evaluation script, results | Built: 200 emails |
| Unit tests and scenario tests where the model misbehaves | Built: 562 tests |
| Race tests for duplicate sends | Not built. The worker handles one email at a time, so there are no concurrent sends. Crash recovery is tested instead: an interrupted send is handed to a rep and never resent |
| README with setup steps | Built |
| Documentation of where AI-generated code was used | Not yet in the README |
| Live demo with a real email arriving | The demo uses the seeded mock inbox, not a live mailbox |
| Rep dashboard | Built. It was not in the proposal |
| Final report and video | Not in this repository |
| Partner brokerage connection (stretch) | Not done |

## Roles

The proposal listed four roles. In practice the work was organized as two halves that meet at the
gate, described in [work-split-handoff.md](work-split-handoff.md): one half owns the AI, data and
evaluation, the other owns the proofs, gate and runtime. Shared contracts in `contracts/` are
changed only by agreement between both.

## Note on the ownership diagram

[ownership-map.png](ownership-map.png) was drawn before rule R7 was added. Its label
"facts for R1 to R6" should read R1 to R7, and the gate's facts now include the load's `max_rate`.
The rest of the diagram is still correct.
