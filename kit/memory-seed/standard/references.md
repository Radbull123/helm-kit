# Reference artifacts for STANDARD.md v1.0

STANDARD.md v1.0 copies its formats from the four artifacts below. Each row says what to take. The bullets under the table name the fields, headings and order.

The originals lived in the project that wrote this standard, so none of them ships with Helm and no link would resolve in yours. The column "Look for this in your project" says what to find instead: the same kind of artifact, if your team already keeps one. A project with none of them loses nothing, because the templates under `standard/templates/` carry every format below as a filled example.

| Kind | Reference | Look for this in your project | What the standard takes from it |
|---|---|---|---|
| Roadmap | A roadmap page for one feature stream | A roadmap page or planning doc with an iteration table, a "Done when" line per iteration, and a task table | Iteration table, one block per iteration with a "Done when:" line, dependency `flowchart LR`, task table (Task · What · Parallel with · Needs), questions grouped by deadline tier |
| Q&A | A questions ledger for that stream (one JSON object per line) | A question or decision log, or the open-questions list of a planning doc | Question record: id, kind, priority, blocks, status, recommendation, answer, answered_by, answered_at, source, provenance; append-only revisions |
| Step log | A steps ledger for that stream plus its generated handoff | A task tracker export, or the handoff note one session leaves the next | Step record (id, title, status, needs, note) and the handoff section order that a session's progress block mirrors |
| Domain | A practitioner knowledge base for the topic content, and a second one for the indexed-folder pattern | A wiki or docs folder with one index page and one file per topic | `domain/INDEX.md` (scope, how to read, where we are, index table File · Holds · Open it when, rules) plus one file per topic; fixed topic set and per-topic layout from the first knowledge base |

## 1. Roadmap — what to copy

- Page order: title and sources paragraph · anchor row · a table of findings and their effect on the roadmap · Iterations · one section per iteration · Open questions · "How it works today" explainer.
- Iterations table columns: Version · Goal · What it catches · What it still misses · Comes from. Ids are `v0`, `v1`, `v2`, `v3`. This maps to `iterations[] {id, goal, done_when}` in `roadmap.json`.
- One dependency `flowchart LR` for all iterations, with one `subgraph` per owner or area (for example "Before v0", "This module", "Other owners"). Each iteration section may add its own task flowchart that ends in a rounded "shipped" node.
- Each iteration section opens with a bold **Done when:** line: one sentence, an observable outcome, with question or decision ids in brackets. Then optional bold rule notes ("Simplify first", "Not included"), then the task table.
- Task table columns: Task · What · Parallel with · Needs. Task ids are `T<iteration>.<n>` (T0.0, T1.3). "Needs" holds task or question ids; "—" means none. The reference has no Status column; the team view adds it.
- Open questions: a status legend first (Answered = agreed or settled · Partly · Open) with counts. Then a Mermaid `timeline` of the tiers. Then an "Answered" table (# · Question · Status · Answer · Source). Then one table per tier (# · Question · Status · Source): P0 "answer before v0 code starts", P1 "before v1", P2 "before v2", P3 "v3 and later".

## 2. Q&A — what to copy

- One JSON object per line. A change appends a new line with the same `id` and `rev` + 1; the latest rev wins. Answers live in the same file as a later rev, not in a separate file.
- Fields seen in the reference ledger: `id` (`Q-nn`), `kind`, `question`, `priority`, `status`, `blocks`, `source`, `provenance`, `rev`, `recorded_at`, `recorded_by`. Optional: `recommendation` (on about one line in five), `answer`, `answered_by`, `answered_at` (on answered lines), `why`.
- `kind` values seen: `decision` (choose something), `authorization` (permission to act, for example a push). The standard's `category` replaces this field.
- `priority`: P0–P3, the same tiers as the roadmap's question groups. `blocks`: a list of step ids (`T0.4`).
- `status` values seen: `open`, `partial`, `answered`. The roadmap renders them as Open, Partly, Answered.
- `answered_by`: `human:<name>`. `provenance`: `observed` while open, `user-confirmed` once a person answers.
- Gap for the standard: an answer does not yet link a decision id. The standard requires `Answer → Decision | Escalation`.

## 3. Step log — what a progress block holds

- Step record fields: `id` (`T0.x`, or `v1`–`v3` for a whole iteration), `title`, `status`, `needs` (step or question ids), `note` (short outcome, for example "merged in #41 (sha)"), `why`, `source`, `provenance`, `rev`, `recorded_at`, `recorded_by`. Append-only, like questions.
- Status values seen: `pending`, `in_progress`, `done`. The harness also allows `blocked`.
- `HANDOFF.md` is generated ("do not edit") and has this order:
  1. Header line: generated time, source folder, contract version, artifact revision.
  2. Objective (one paragraph).
  3. Constraints (bullets, each with who said it and when).
  4. Steps table: Step · Status · Title · Needs · Note.
  5. Open questions (count in the heading): Id · Priority · Status · Question · Blocks.
  6. Decisions in force (count in the heading): Id · Decision · By · Source.
  7. Actions not settled: `A-nnn kind → target: status`.
  8. Completion: Passed · Missing evidence (criterion ids) · Failing or inconclusive.
- A session's progress block takes: date and session id, artifact revision (SHA) at start and end, steps moved (id, old → new status, note), questions asked or answered (ids), decisions recorded (ids), actions requested or settled (ids and receipts), evidence written (criterion, result), and the next step. ASSUMPTION: the block lists ids and deltas only; the full tables stay in the generated handoff.

## 4. Domain — what to copy

Folder pattern (the indexed-folder knowledge base):

- One index page plus one Markdown file per topic, numbered `NN-topic.md` (01-timeline … 11-…). Topic files hold tables with id columns, for example decisions (Id · Date · Decision · By · Source) and open questions (Id · Question · Asked · Notes), plus a "Not yet discussed" list.
- Index (`README.md`) order: title and one-line scope · "How to read it" · "Where we are" (current topic, links to the topic files) · Index table File · Holds · Open it when · "Rules for this knowledge base".
- Index rules: add, never rewrite history (a changed decision gets a new row that names the one it replaces); every fact carries a source.
- The index shows "Last updated" once at the top. The standard adds an Updated column per row.

Topic content (the practitioner knowledge base, its first claim; section list and table columns checked by the lead against its full read of the doc):

- Fixed sections, each opening with its answer and ending with its own sources line:
  1. Practitioner's job by cadence: Cadence · What ops does · Why it matters, plus what they open first.
  2. Anatomy: Term · What it is · The trap, plus formulas and formats.
  3. Theory vs practice: Topic · Theory says · Practice shows · What it means for a system.
  4. Pains: Pain · How it shows up · What resolves it (links to must-haves).
  5. Must-haves ranked: Rank · Must-have · Why it earns its place · this project today, plus invariant rules.
  6. What to leave out: Feature · Why it distracts · Where it belongs.
  7. Critique of prior research: right · misleads (with correction) · silent on · how to extend.
  8. Sources, weighted standards > practitioners > consultants > vendors, each with how it was read (in full / search summary / blocked).
- In the module folder these become the fixed topic files the standard names. Free `flow-…` deep dives sit beside them.
