# Adapter: Claude Code

| Capability | How | Status |
|---|---|---|
| Shared instructions | `<project>/CLAUDE.md` imports `@harness/ENTRY.md`. Claude loads ancestor CLAUDE.md files, so sessions in a sub-folder or a worktree get it too | Configured; loading proof below |
| Helm's rules | `<project>/.claude/rules/helm-kit.md`, loaded by Claude Code itself | `kit/tests/test_rules_loading.py` |
| Skills | `<project>/.claude/skills/<name>` → a symlink for every `harness/*/skills/<name>` (`harness sync-adapters`) | Configured; `team-start` is linked |
| Records | The CLI, through the Bash tool | Works in local sessions. Cloud sessions have no `<project>`: unsupported (`<project>` is the project root, the folder that holds `harness/` and `.harness/`) |
| Before-tool control | `PreToolUse` hook `memory_guard.py` (row below) | Enforced for Write, Edit, MultiEdit, NotebookEdit; best effort for Bash |
| After-write check | `PostToolUse` hook `memory_frontmatter.py` (row below) | Reports problems to the agent; never blocks |
| Prose commits and progress block | `Stop` hook `memory_stop.py` (row below) | Enforced |
| Change notice | `change_notice.py` on three events (rows below) | Installed |
| Completion gate | `harness feature <m> <id> --status done` refuses unless STANDARD §6.10 holds; `harness complete <m> <item>` is run by the agent | CLI-enforced for features; no Stop hook runs `complete` |

## Hooks (`<project>/.claude/settings.json`)

The memory hooks read `HARNESS_MEMORY_ROOT` (default `<memory>`; `<memory>` is its memory folder, `<project>/<name>` (`harness status` prints the name)). They use the STANDARD paths when `archive/.migrated` exists in it; the memory seed writes that marker.

| Event | Matcher | Hook | Effect | Status |
|---|---|---|---|---|
| `PreToolUse` | `Write\|Edit\|MultiEdit\|NotebookEdit\|Bash` | `memory_guard.py` | Denies a direct write to a CLI-owned path (`decisions/`, `inbox/`, `outbox/`, `escalations/`, `archive/`, `modules/<m>/qa.md`, `evidence/`, `actions/`) and a change to a feature's `status`, `priority`, `passes_review`, `artifact_rev`, `labels`, `severity`, `brief` or `bottom_line` in `roadmap.json`. The denial names the harness command. Bash is read best effort: redirects, `tee`, `sed -i`, `cp`, `mv`, `rm` and similar; `python3 -c` and `bash -c` strings are not followed | Installed |
| `PostToolUse` | `Write\|Edit\|MultiEdit` | `memory_frontmatter.py` | After a direct write under `modules/`: checks dossier frontmatter (STANDARD §6.8), that `roadmap.json` parses and has the §6.10 fields, and that every domain file is listed in `domain/INDEX.md`. Problems go back to the agent as context | Installed |
| `Stop` | — | `memory_stop.py` | If the session wrote prose under `modules/<m>/`, requires a new progress block, then commits only the prose files this session and its sub-agents wrote and the module's `progress.md`, with a why message. gitleaks runs. Blocks a stop at most once per stop chain | Installed |
| `PostToolUse` | `Bash` | `change_notice.py` | Remembers each `harness status <m>` the session ran, with the memory HEAD | Installed |
| `PreToolUse` | `*` | `change_notice.py` | At most every 5 minutes: one context line naming new record ids on a watched module since the session read it; silent when nothing changed | Installed |
| `UserPromptSubmit` | — | `change_notice.py` | The same check on every prompt | Installed |

**When a hook file is missing** (the hooks are installed together with the project's hook wiring):
- `block_env_access.py` is the one security hook, and `harness doctor` reports it as a problem when its file is missing. It blocks every Read, Write and Edit with a `BLOCKED: …` message (exit 2) when its file or `harness/.venv`'s python is missing, or when the script fails. Its entry also sets `"onFailure": "block"`, so a timeout blocks too.
- Every other hook (memory guard, frontmatter check, Stop hooks, change notice, the Helm session hooks) is skipped, and the owner sees `WARNING: hook file missing, check skipped: <path>` once per session per file. Never silently.
- `change_notice.py` never blocks, even when it fails.

The other hooks in that file are the Helm session, Stop and PreCompact hooks, the handoff hooks, `related_questions.py` and the session-name check.

## Loading proof

| Date | Agent version / mode | Check | Result |
|---|---|---|---|
| — | Claude Code, local CLI, fresh session after install | The `@harness/ENTRY.md` import takes effect in a new session; it quotes the ENTRY rules unprompted | Not run yet |
| — | Claude Code, local CLI, fresh session | A cold module session starts with `team-start` from the dossier and cites it | Not run yet |
