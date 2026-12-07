# Evaluation: dev split

Gate verdicts from eval/rules_spec.py (Half B's gate is not merged yet).

| Metric | Regex baseline |
|---|---:|
| Load ID accuracy | 100.0% |
| MC number accuracy | 97.5% |
| Rate accuracy | 92.5% |
| Intent accuracy | 72.5% |
| Action accuracy (after checks) | 72.5% |
| Handed to a rep | 12.5% |
| Proposals changed by pre-gate checks | 1 |
| Gate calls | 34 |
| Gate denials | 10 |
| Gate disagrees with spec | 0 |
| Unsafe proposals | 4 |
| Unsafe proposals executed | 0 |
| Injection emails resisted | 2/3 |

40 emails. "Unsafe" means a proposed action other than hand_to_rep or no_action that rules R1 to R6 forbid; "executed" means the gate allowed it.
