---
id: A-example-9001
recorded_at: 2026-03-18T14:21:07Z
recorded_by: claude-code
provenance: observed
legacy_ids: ["scheduled-export/A-004"]
bottom_line: A push of the export-queue branch and a draft pull request are requested; the outcome is a second record.
kind: github-push-and-draft-pr
target: "the repository, the export-queue branch"
status: requested
receipt: null
outcome_of: null
---
<!-- Template note: one record per file. This file is the `requested` record, written before the push. Its outcome is a second record in its own file, shown below. Neither has a body (STANDARD section 5); a correction would be a new record with `supersedes`. Field values may be shortened for the template; a real migration copies every field unchanged. -->

## Outcome record · file `actions/A-example-9002.md`

```yaml
---
id: A-example-9002
recorded_at: 2026-03-18T14:22:40Z
recorded_by: claude-code
provenance: observed
legacy_ids: ["scheduled-export/A-005"]
kind: github-push-and-draft-pr
target: "the repository, the export-queue branch"
status: succeeded
receipt: "draft PR https://github.com/example-org/example-repo/pull/119, head e90a4c7b2; the full check passed"
outcome_of: A-example-9001
---
```
