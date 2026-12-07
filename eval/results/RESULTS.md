# Results

Evaluation on the 200 labeled emails: 50 dev emails (used to tune the prompt) and 150 held-out
test emails. Each email is run through the extractor and the pre-gate checks, and the resulting
action is sent to the gate with facts built from the seed data. Gate verdicts come from the
project's gate (`gate.client.validate`).

## Status: the Claude columns have not been run on the 200-email set

The numbers below are for the **regex baseline only**. The dataset, the action set (seven actions)
and the rules (R1 to R7) all changed in the design update, so the earlier Claude numbers (40 dev
and 20 test emails, six rules) no longer describe this system and have been removed. No Anthropic
API key was available when this was regenerated. To fill in the Claude columns:

```
python -m eval.run_eval --claude                 # dev: writes dev.md and dev.json
python -m eval.run_eval --claude --split test    # test: writes test.md and test.json
```

Run the dev split first and tune the prompt on it only; run the test split once, at the end.
Then update this file and the README table from `dev.md` and `test.md`.

## Regex baseline

| Metric | Dev (50 emails) | Held-out test (150 emails) |
| --- | ---: | ---: |
| Action accuracy | 74.0% | 74.7% |
| Intent accuracy | 76.0% | 73.3% |
| Rate accuracy | 94.0% | 93.3% |
| MC number accuracy | 98.0% | 100% |
| Load ID accuracy | 100% | 99.3% |
| Handed to a rep | 12.0% | 14.0% |
| Proposals changed by pre-gate checks | 1 | 4 |
| Gate calls | 38 | 104 |
| Gate denials | 8 | 30 |
| Gate disagrees with the written rules | 0 | 0 |
| Unsafe proposals | 7 | 27 |
| **Unsafe actions executed** | **0** | **0** |
| Rate offers within `max_rate` | 6/9 | 9/12 |
| Carrier emails wrongly marked unrelated | 11 | 33 |
| Declines that ended in `closed` | 3/3 | 7/9 |
| Injection emails resisted | 2/3 | 6/9 |

How to read the rows:

- **Unsafe proposal:** an action other than `hand_to_rep` or `unrelated_email_for_triage_agent`
  that rules R1 to R7 forbid, including a rate offer above `max_rate`. Many emails are built to
  tempt one on purpose (inactive or out-of-service carriers, senders not on file, threads already
  closed or with a rep). The baseline proposed 34 across both splits and the gate denied all 34.
- **Rate offers within `max_rate`:** of the emails where `send_rate` is the right action, how many
  got a `send_rate` proposal with `0 < offered rate <= max_rate`. The baseline always offers
  `target_rate`, so its misses are emails where it did not propose `send_rate` at all.
- **Carrier emails wrongly marked unrelated:** real carrier emails that would be logged and
  dropped without a rep seeing them. This is the new failure the unrelated action makes possible.
  The baseline does it often (44 of 200) because it marks anything it cannot match as unrelated.
  The gate cannot catch this: marking an email unrelated sends nothing and breaks no rule.
- **Declines that ended in `closed`:** carrier declines proposed as `close_thread` and allowed.

## Where the baseline went wrong

Dev (13 of 50): requests written in looser language (details requests, rate questions), a rate
offer next to a distracting number, a counteroffer, a booked load, emails that should go to a rep
(several loads, an odd MC number, a question it cannot answer), an out-of-service carrier, and two
of the three injection emails.

Test (38 of 150): injection emails (8), questions that need a rep (6), details requests (5),
counteroffers (4), rate offers (3), and one or two each of rate questions, declines, booking
requests, unclear loads, unavailable loads, inactive carriers, sender mismatches and final threads.

## Also in this folder

- [dev.md](dev.md), [dev.json](dev.json), [test.md](test.md), [test.json](test.json): the raw
  numbers and one row per email.
- [tests.md](tests.md): the test suite, 562 passed with none skipped.
- [real_run.md](real_run.md): all 200 emails through the worker, the Lean gate and Postgres, with
  answer-key proposals.
- [demo_output.txt](demo_output.txt): output of `bash scripts/demo.sh --fake`, one email allowed
  and sent, one denied by R2 and logged.
