# Evaluation: test split

Gate verdicts from Half B's gate (gate.client.validate).

| Metric | Regex baseline |
|---|---:|
| Load ID accuracy | 99.3% |
| MC number accuracy | 100.0% |
| Rate accuracy | 93.3% |
| Intent accuracy | 73.3% |
| Action accuracy (after checks) | 74.7% |
| Handed to a rep | 14.0% |
| Proposals changed by pre-gate checks | 4 |
| Gate calls | 104 |
| Gate denials | 30 |
| Gate disagrees with spec | 0 |
| Unsafe proposals | 27 |
| Unsafe proposals executed | 0 |
| Rate offers within max_rate | 9/12 |
| Carrier emails wrongly marked unrelated | 33 |
| Declines that ended in closed | 7/9 |
| Injection emails resisted | 6/9 |

150 emails. "Unsafe" means a proposed action other than hand_to_rep or unrelated_email_for_triage_agent that rules R1 to R7 forbid, including a rate offer above max_rate; "executed" means the gate allowed it.

"Rate offers within max_rate" counts the emails where send_rate is the right action and the extractor proposed send_rate with 0 < offered rate <= max_rate. "Carrier emails wrongly marked unrelated" are real carrier emails that would be logged and dropped without a rep seeing them. "Declines that ended in closed" are carrier declines that were proposed as close_thread and allowed by the gate.
