# STANDARD v1.0 — review log and lead rulings

Helm's first review of the standard. A clean-context reviewer sub-agent reviewed STANDARD.md and `standard/templates/`, and the lead (Helm session) ruled on each finding. The ids below, `R-n`, `N-n` and `L-n`, are this file's own. Owner decisions are not made here. Anything that needs the owner is raised as a question.

## Reviews

| Review | Verdict | Blockers · majors · minors |
|---|---|---|
| 1 | ready after fixes | 4 · 10 · 5 |
| 2 | ready for owner | 0 · 3 · 7 |

## Review 1 rulings (applied before review 2)

| Id | Sev | Finding | Ruling |
|---|---|---|---|
| R-1 | blocker | "Sub-agents write code only" contradicts the design's own rule that agents work under a lead, and its least-privilege table | Sub-agents work inside their lead's module: code, prose in the module folder, and the evidence and action records their task needs. Never decisions, questions to Helm, outbox files, or anything outside the module |
| R-2 | blocker | `Decision: none` was allowed for "facts"; each answer must link a D-… | Only migrated pre-standard answers carry `Decision: none (pre-standard)` |
| R-3 | blocker | Agents could edit roadmap.json fields directly, `passes_review` included | Agents add features, iterations and `summary` directly. `status`, `priority`, `passes_review` and `artifact_rev` change only through the CLI. Any other field changes only with a decision |
| R-4 | blocker | Outbox keyed by question id cannot hold several messages | `outbox/<team>/<record-id>.<kind>.md`. A waiting question stays in `processing/`. A partial question goes back to `inbox/helm/`. Warnings reach the outbox |
| R-5 | major | Migrated envelope rule undefined; templates invented `why` | Migration copies envelope fields unchanged. Only `legacy_ids` and the commit message name the migration |
| R-6 | major | Digest verdict writer and `clarify` meaning | The CLI writes the verdict cell. `clarify:` holds the narrower rule, which becomes the new D-T |
| R-7 | major | Invented verdicts on real D-CTO ids | Placeholder ids |
| R-8 | major | Warning template said the team rejects | the owner rejects; Helm records the `risk-accepted` D-T |
| R-9 | major | No correction field outside decisions | Envelope `supersedes` |
| R-10 | major | Forbidden-zone check not mechanical | Slugs `security`, `irreversible-data`; touch rule via `category` or `zone:<slug>` tags; reason `forbidden-zone:<slug>` |
| R-11 | major | `artifact_rev` undefined; iteration done rule missing | SHA of the repo the item changes, set by the CLI with evidence. An iteration is done when all its features are done and its own ACs have pass evidence. AC ids are unique per module; features repeat their ACs verbatim |
| R-12 | major | RFC drafts would pick numbers by hand | `rfc/draft-<name>.md`; the CLI numbers and renames it at `proposed` |
| R-13 | major | Writer of each record not named | A "who invokes the write" table. Corrected by N-1: qa.md is written by the team, not Helm |
| R-14 | major | Safety rules not restated | No secrets or personal data in records, pointers instead; the project's memory repository is never pushed |
| R-15 | minor | Prefix and desk mapping; uniqueness claim | The CLI lock makes ids unique; the prefix names the desk; before Phase 3 every agent decision is D-CTO |
| R-16 | minor | Undefined shapes (title line, extensions, digest columns, INDEX order, escalation `blocking`, `forwarded_to`, action `kind`, RFC-A fields, bare task `legacy_ids`) | Each shape stated in STANDARD |
| R-17 | minor | Template cross-references | Fixed in the templates |
| R-18 | minor | Progress block entries | `Moved:`; every line present, `none` when empty; `; ` separator |
| R-19 | minor | Personal names in templates | Neutral wording, except migrated field values |
| L-1 | — | Template author: `criteria` shape | A map of the four §8 booleans |
| L-2 | — | Template author: wrong-claim form | Strike-through plus "Replaced by" link |
| L-3 | — | Template author: evidence over several features | `feature` is one id or a list |
| L-4 | — | Template author: evidence and action body | No body needed |

## Review 2 rulings (applied after review 2)

| Id | Sev | Finding | Ruling |
|---|---|---|---|
| N-1 | major | qa.md showed revoked answers. R-13 had made Helm the writer, against the rule that the module team writes it | The module team appends the qa.md block when it reads an `answered` or `corrected` outbox file. A corrected block names the decision it revokes. Search only `active` decisions before citing |
| N-2 | major | `clarify` sends no notice; `corrected` keyed by Q-id breaks for decisions without a question | `<old-D-id>.corrected.md`, written on digest `no` or `clarify` and on any `active → superseded/revoked` |
| N-3 | major | Lead rulings not recorded in memory | This file |
| N-4 | minor | Sub-agents could write progress | Sub-agents write module prose except `progress.md` |
| N-5 | minor | Title line for records without an id | Evidence, action and outbox files need no title; a draft RFC uses `# draft-<name> · …` |
| N-6 | minor | Gaps in the who-writes table | Add rows for features, iterations, `summary`, RFC drafts and principles. Digest prose comes from the retro skill or bots. Outbox covers answers, corrections, warnings and delegations. Team start reads every outbox kind |
| N-7 | minor | Iteration `artifact_rev` optional but needed | Evidence sets `artifact_rev` on every item whose `acceptance` holds the criterion. An iteration with `acceptance` has an `artifact_rev` |
| N-8 | minor | Migrated template values were reworded | Template note: values shortened for the template; migration copies every field unchanged |
| N-9 | minor | Forwarding to a product adviser that does not exist before Phase 3 | Before Phase 3, Helm answers a product question as D-CTO or escalates it; it does not forward |
| N-10 | minor | Draft RFC frontmatter and RFC-A detection | A draft carries `status: draft` and, for an agent RFC, `target`. A draft with `target` becomes `RFC-A-nnnn` |
