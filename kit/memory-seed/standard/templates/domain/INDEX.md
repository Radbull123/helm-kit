# example · domain

How a saved report becomes a CSV file that arrives on a schedule: when it runs, what the file is called, who can open it, and what happens when a run fails. Start with the glossary; open a flow file when you touch that flow's code.

## Invariants
- A schedule runs at its creator's local time, whatever the server's zone (D-T-9010).
- Each run writes a new file; no earlier file is overwritten (D-T-9005).
- A failed run is retried once, then its creator is told; it is never dropped silently (D-T-9013).
- A download link stops working 7 days after the run (D-T-9017).

## Files
<!-- Template note: 02–06 are listed to show the index; they are not templates. Only 01-glossary.md and flow-scheduled-export-run.md exist here. -->

| File | Holds | Open it when | Updated |
|---|---|---|---|
| [01-glossary.md](01-glossary.md) | Export terms and the trap in each | You meet a term you are not sure of | 2026-03-19 |
| [02-practitioner-job.md](02-practitioner-job.md) | What report owners do, by cadence | You design a screen for creating or pausing a schedule | 2026-03-19 |
| [03-theory-vs-practice.md](03-theory-vs-practice.md) | Where scheduler practice differs from the cron manual | You trust a cron expression over what a user expects | 2026-03-19 |
| [04-pains-and-must-haves.md](04-pains-and-must-haves.md) | Pains and the ranked must-haves | You rank a feature | 2026-03-19 |
| [05-out-of-scope.md](05-out-of-scope.md) | Features that distract, and where they belong | Someone asks for PDF export or live dashboards | 2026-03-19 |
| [06-invariants.md](06-invariants.md) | Every invariant, with its source | You change the scheduler or the file writer | 2026-03-19 |
| [flow-scheduled-export-run.md](flow-scheduled-export-run.md) | How a scheduled run starts, writes its file and reschedules itself | You touch the scheduler, the worker or the notifier | 2026-03-19 |

## Rules
- Add, never rewrite history. A wrong claim is struck through and links the claim that replaces it.
- Every fact has a source. A code claim pins the `main` SHA it was read at.
- Every file in this folder is listed in the table above.
