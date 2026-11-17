# Glossary

A scheduled export is correct when the right report runs at the time its creator expects and the file reaches the right person once. Most traps below come from time: zones, clock changes, and runs that overlap or repeat.

| Term | What it is | The trap |
|---|---|---|
| Report | A saved query with its columns and filters, kept as one JSON definition | A filter such as "last 7 days" is worked out when the report runs, not when it was saved, so two runs of one report differ. |
| Schedule | A report plus a frequency, a time of day and the creator's time zone (D-T-9010) | "09:00" means nothing without the zone. The first rule was UTC (D-T-9002); it is superseded. |
| Run | One execution of a schedule, ending in one file or one failure | A retry belongs to the same run (D-T-9013); it is not a second run and does not move the next one. |
| Next run | `next_run_at`, the UTC instant of the next start, recomputed after every run and every edit (K-9005) | Editing a schedule without recomputing it leaves the old time in force until the next run fires. |
| Export file | The CSV a run writes, named from the report id and the run's UTC time (D-T-9005) | The name uses UTC even though the schedule uses local time, so a file's name and the clock on the creator's wall can differ. |
| Download link | The emailed link to one export file; it expires after 7 days (D-T-9017) | The 7 days count from the run, not from when the email is opened. |

Sources: example knowledge K-9005, K-9007, K-9010 (read in full; observed at `main` `5b7e130ac` and `e26f84d01`) · scheduled-export decisions D-T-9002, D-T-9005, D-T-9010, D-T-9013, D-T-9017 (read in full).
