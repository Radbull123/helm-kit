# Decisions index

Written by the CLI. One row per decision, sorted by prefix (D-T, D-P, D-CTO, D-CEO), then by number. Never edit by hand.

| Id | Date | Modules | Category | Status | Decision in one line |
|---|---|---|---|---|---|
| D-T-9001 | 2026-03-10 | example | product | active | v0 exports CSV only; other formats wait. |
| D-T-9002 | 2026-03-10 | example | domain | superseded | Schedules run in UTC. Superseded by D-T-9010. |
| D-T-9005 | 2026-03-12 | example | data | active | Each run writes a new file; no earlier file is overwritten. |
| D-T-9010 | 2026-03-18 | example | domain | active | A schedule stores its creator's time zone and runs at that local time. |
| D-T-9013 | 2026-03-18 | example | architecture | active | A failed scheduled run is retried once, then its creator is emailed the reason. |
| D-T-9017 | 2026-03-12 | example | data | active | An emailed download link expires after 7 days. |
| D-CTO-9001 | 2026-03-18 | example | data | active | Run history rows are kept for 90 days, longer than the files. |
| D-CTO-9002 | 2026-03-18 | example | data | pending-review | Every export file name includes the report id and the run's UTC time, so two runs never share a name. |
