# Digest · 2026-03-19

<!-- Template note: illustrative, not a real record. Fixture ids (the reserved 9000 range, STANDARD section 4) keep invented verdicts from reading as precedent. -->

Verdicts: `ok` · `no: <correct answer>` · `clarify: <the narrower rule>`. The text of a `no` or `clarify` becomes the new D-T; a question for Helm is not a verdict. Only the CLI writes the Verdict cell (STANDARD 6.7).

## Decisions pending review
| Decision | Module | Question | Helm answer | Precedent | Verdict |
|---|---|---|---|---|---|
| D-CTO-9001 | example | Q-example-9013 | Run history rows are kept for 90 days, longer than the files. | D-T-9017 | ok |
| D-CTO-9002 | example | Q-example-9012 | Every export file name includes the report id and the run's UTC time. | D-T-9005 | clarify: Applies to the "Export now" download too, from v1. |

## Open escalations
| Escalation | Module | Question | Reason | Waiting teams |
|---|---|---|---|---|
| E-9001 | example | Q-example-9005 | forbidden-zone:security | example |

## Open warnings
| Warning | Module | Feature | Level |
|---|---|---|---|
| W-9001 | example | EXM-005 | warn |

## Confirmed unchanged
1 of 2 verdicts today is `ok` (50%). Last 7 days: 1 of 2 (50%).
