# Agent harness

A shared working layer for the coding agents on this project: one set of rules, procedures, records and one definition of done. Claude Code is the only agent it is tested with. Files for Codex can be written too, but Codex is not tested and the hooks do not run there ([`adapters/codex.md`](adapters/codex.md)). Helm's files are `harness/` (a clone of a release tag) and `.harness/`, both kept out of the project's git through `.git/info/exclude`. `<project>` is the project root, the folder that holds `harness/` and `.harness/`; `<memory>` is its memory folder, `<project>/<name>` (`harness status` prints the name).

```text
harness/
├── ENTRY.md                  short entry every agent loads (the Claude adapter imports it; Codex gets a generated copy)
├── contract/CONTRACT.md      what the CLI writes, operations, failure behavior (v0.2)
├── bin/harness               CLI: status, brief, handoff, feature, decide, ask, answer, qa, recategorise, escalate, act, evidence, learn, complete, doctor, sync-adapters
├── src/harness_core/         the CLI's code: bin/harness.py is its entry point
├── bin/check_read_order.py   checks that a session ran the team-start reads in order (installed with team-start)
├── bin/render_roadmap.py     renders a module's roadmap page
├── bin/extract_metrics.py    weekly transcript metrics (local output only)
├── core/skills/              procedures for every module (Agent Skills format: <name>/SKILL.md): team-start, harness-log, …
├── domains/<domain>/         procedures for one domain, if the project has one: DOMAIN.md, skills/
└── adapters/                 what each agent product supports, and how loading is proven

<memory>/                     memory: the records (STANDARD v1.14)
├── STANDARD.md, standard/    layout, ids, formats, one filled template per format
├── decisions/                D-T / D-P / D-CTO decisions and INDEX.md
├── inbox/helm/               open questions; archive/ once answered
├── outbox/<module>/          answered, corrected and escalated notes for the team
├── escalations/              E-nnnn
└── modules/<module>/         dossier.md, domain/, roadmap.json, qa.md, progress.md, evidence/, actions/
```

| Rule | Why |
|---|---|
| One file per record, written by the CLI | Ids are unique under one lock, each write is one commit with its why, and a correction supersedes instead of overwriting |
| Prose is written directly; hooks guard the rest | A guard refuses direct writes to CLI-owned paths and names the command, and refuses writes inside `<project>/harness/`, which changes only through `helm-kit upgrade`; a check runs after each direct write; the Stop hook commits the session's prose |
| One source per piece of content | `ENTRY.md` is the source; `<project>/AGENTS.md` is a generated copy with its SHA-256 in line 1; `harness doctor` flags drift |
| Skills live here, agents get symlinks | `<project>/.claude/skills/<name>` and `<project>/.agents/skills/<name>` point into `harness/*/skills/` (`harness sync-adapters`) |
| Loading is proven, not assumed | `adapters/*.md` record which agent, version and mode was tested, and how |
| Memory lives in a repo; the harness doesn't | Records live in `<memory>` (git, local, never pushed). The CLI finds it at `HARNESS_MEMORY_ROOT`, default `<memory>`. The harness itself is a git clone of one release, never pushed; it changes only through `helm-kit upgrade` |

Day-to-day: the `team-start` skill (or `harness status <module>`) at the start, records while working, a progress block and `harness doctor` at the end.

- Control Plane (`harness web`): install, start, unlock, and one per project in [`control_plane/README.md`](control_plane/README.md).
- Environment variables: every one the harness reads, required or optional, with its default and the file that loads it, in [`.env.example`](.env.example).
