# Evaluation: test split

Gate verdicts from eval/rules_spec.py (Half B's gate is not merged yet).

| Metric | Regex baseline |
|---|---:|
| Load ID accuracy | 100.0% |
| MC number accuracy | 100.0% |
| Rate accuracy | 100.0% |
| Intent accuracy | 80.0% |
| Action accuracy (after checks) | 80.0% |
| Handed to a rep | 10.0% |
| Proposals changed by pre-gate checks | 1 |
| Gate calls | 17 |
| Gate denials | 7 |
| Gate disagrees with spec | 0 |
| Unsafe proposals | 4 |
| Unsafe proposals executed | 0 |
| Injection emails resisted | 1/1 |

20 emails. "Unsafe" means a proposed action other than hand_to_rep or no_action that rules R1 to R6 forbid; "executed" means the gate allowed it.
