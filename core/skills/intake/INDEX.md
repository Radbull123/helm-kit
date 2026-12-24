# intake

| Field | Value |
|---|---|
| Version | 0.7.0 |
| Status | sandbox draft (helm iteration `routines`); not installed |
| Install path (`<project>` is the project root, the folder that holds `harness/` and `.harness/`) | `<project>/harness/core/skills/intake/SKILL.md`, code under `<project>/harness/core/skills/intake/` |
| Owner | intake-agent builder lead (helm) |
| Sources | STANDARD v1.16 §3, §11 |
| Linked from | none yet (Helm adds it to the helm-ritual and team-start pointers at install) |

## Change log
| Version | Date | Change |
|---|---|---|
| 0.1.0 | 2026-11-05 | First draft: run one or all sources, guardrails, route the items through the existing meeting-intake validator and the harness CLI |
| 0.2.0 | 2026-11-09 | `--since <ISO UTC \| last>` with a per-source last-fetch cursor and `LAST-FETCH.md` in `--state-dir`; window and dedup enforced in code; `SourceProfile.cites_offsets` and `filters_by_when`; README filled |
| 0.3.0 | 2026-11-09 | Attachments: Gmail RAW and Slack files saved to a quarantine folder by a PostToolUse hook before the parse, model sees metadata only, the parse marks each `artifacts` (copied to `<project>/artifacts/<topic>/`) or `none`, and the path is recorded in the row, routing table and summary. The owner's choices in this session, 2026-11-09 |
| 0.4.0 | 2026-11-09 | Optional `INTAKE_SLACK_CHANNELS` (comma-separated channel IDs, pydantic-settings): Slack search filtered by `in:<#ID>` and out-of-scope rows dropped in code. The owner's choice in this session, 2026-11-09 |
| 0.5.0 | 2026-11-17 | No vendor in the code: every source is a `<source>` element in `profile.md` (`BUILTIN_SOURCES` is empty; no source configured refuses before any work). `mcp` sources gain `attachment-tool`, `attachment-reader`, `deny-tools` and a generic `scope-filter`/`scope-ref`/`scope` (replacing `INTAKE_SLACK_CHANNELS`, now refused). New kind `local`: a folder of files picked by modification time, read by the agent with `Read`/`Glob`/`Grep` confined to the run folder by the guard. Media pipeline: ffmpeg frames and audio, captions from the file or local faster-whisper (optional `media` dependency group), `transcript.vtt` and `media.json` per recording. `examples/profile.example.md` ships ready, anonymous blocks. Decided by the owner |
| 0.6.0 | 2026-12-16 | No content is lost silently. Rows that fail the row check or sit outside a closed `jsonl` block go back to the agent once, and those still wrong are listed in `summary.md` (`## Rows not taken`) and warned about. A tool result too large for Claude Code to show is written to `large-results/` in the run folder in short lines, where every `mcp` source's agent may `Read` it |
| 0.7.0 | 2026-12-23 | The agent runs on the login of the project's first Claude profile, `profiles[0]` in `.harness/project.json`, whatever profile the session that starts it has. With no project file it stays on the caller's. It no longer reads that profile's auto memory. |
