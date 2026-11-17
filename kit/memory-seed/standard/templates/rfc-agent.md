---
id: RFC-A-9001
recorded_at: 2026-10-23T10:30:00Z
recorded_by: claude-code
provenance: hypothesis
why: An outcome record once pointed at a succeeded record instead of the requested one; the skill should catch that before the write.
source: modules/example/actions/A-example-9008.md
legacy_ids: []
target: harness/core/skills/harness-log/SKILL.md
from_version: "1.0"
to_version: "1.1"
type: skill
evidence: [A-example-9006, A-example-9008]
status: evaluating
---
# RFC-A-9001 · harness-log checks `outcome_of` before an outcome write

<!-- Template note: illustrative, not a real record. All three cases are invented; their ids are fixtures (the reserved 9000 range, STANDARD section 4). As a draft this file was `rfc/draft-harness-log-outcome-check.md` with `status: draft` and `target`; the `target` made the CLI assign `RFC-A-9001` at `proposed`. -->

## Problem
1. A-example-9006 names `outcome_of: A-example-9004`, a `succeeded` record; the real outcome of A-example-9005 is A-example-9007. A-example-9008 had to correct it by hand.
2. A-helm-9001 names `outcome_of: A-example-9003`: the outcome sits in the helm module, the request in example.
3. A-example-9010 and A-example-9011 both name `outcome_of: A-example-9009`: one request, two outcomes.

## Change
Before the skill writes an outcome, it reads the record named in `outcome_of`. It refuses the write when that record is not `requested`, belongs to another module, or already has an outcome.

## Evals
Replay every action record of the example module. The changed skill must flag A-example-9006 and nothing else. Two synthetic cases cover problems 2 and 3.

## Result
_Pending: written when the evals run._

## Risks
A slow read on a large actions folder. A legitimate correction record (one with `supersedes`) must stay allowed.
