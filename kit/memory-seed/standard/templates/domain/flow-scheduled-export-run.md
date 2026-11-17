# Flow · scheduled export run

<!-- Template note: anchors illustrate the form; each claim keeps its id as an anchor. -->

A scheduled run starts with no person acting. Because a schedule stores its creator's time zone (D-T-9010), the worker must compute the next run as a UTC instant after every run and every edit; otherwise a schedule drifts by an hour at the next clock change.

## How it runs on `main`
- <a id="K-9005"></a>**K-9005** The scheduler wakes every minute and starts each schedule whose `next_run_at` is in the past; only the weekly summary email uses it today. (`main` `5b7e130ac`)
- <a id="K-9007"></a>**K-9007** `Notifier.send` queues an email and returns at once; a delivery failure is logged and never reported to the caller. (`main` `5b7e130ac`)
- <a id="K-9010"></a>**K-9010** `runReport` aborts after 60 seconds and leaves no partial result; it is called only from the request thread, by the report page and the public API. (`main` `e26f84d01`)

## What the scheduled export changes
- The scheduler only enqueues; the queue worker calls `runReport` and writes the CSV (D-T-9019).
- After each run, successful or not, the worker recomputes `next_run_at` from the schedule's local time and zone (D-T-9010, which supersedes D-T-9002: "schedules run in UTC").
- A schedule whose report was deleted is paused and its creator is told; it is not retried forever (answer to Q-example-9009).
- A run that fails twice never delays the next one (AC-v0-3).

## Replaced claims
- ~~<a id="K-9006"></a>**K-9006** `Notifier.send` tells its caller when delivery fails.~~ Replaced by [K-9007](#K-9007). *(Illustrative strike-through form, not a real claim.)*

Sources: example knowledge K-9005, K-9007 (read in full, observed at `main` `5b7e130ac`), K-9010 (read in full, observed at `main` `e26f84d01`) · scheduled-export decisions D-T-9002, D-T-9010, D-T-9019 and question Q-example-9009 (read in full) · task acceptance AC-v0-3 (read in full).
