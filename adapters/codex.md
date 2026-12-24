# Adapter: Codex

| Capability | How | Status |
|---|---|---|
| Shared instructions | `<project>/AGENTS.md` (`<project>` is the project root, the folder that holds `harness/` and `.harness/`), a generated copy of `harness/ENTRY.md` (`harness sync-adapters`) | Configured |
| Discovery limit | Codex reads AGENTS.md from the project root down to the working directory. When the project root is not the git root, inside a sub-repository or a worktree (its own git root) Codex may never see `<project>/AGENTS.md`. A pointer in `~/.codex/AGENTS.md` (global) would cover it; not added, because that changes global Codex config | **Unverified**: open question for the owner |
| Skills | `<project>/.agents/skills/<name>` → symlink into `harness/*/skills/<name>` | Configured; whether Codex scans `<project>/.agents/skills` from a worktree is unverified |
| Records | The same CLI from the shell | Works wherever `<project>/harness` is reachable |
| Data scope | Data the project keeps away from Codex stays with Claude only; the project names that data in its own instructions. Codex is used for broad domain research | Codex does broad domain research only, and no work that touches that data |
| Hooks | Codex has no hooks configured here | See the rows below |
| Before-tool control (guard on CLI-owned paths) | Claude Code uses `memory_guard.py`; Codex background hooks could not block anyway | **Unsupported.** The agent checks STANDARD §3 itself before a direct write |
| After-write check (frontmatter, `roadmap.json`, domain INDEX) | Claude Code uses `memory_frontmatter.py` | **Unsupported.** Run `harness doctor` after direct writes |
| Prose commits and progress-block check | Claude Code uses the Stop hook `memory_stop.py` | **Unsupported.** Commit prose by hand with a why, staging only your own files (STANDARD §3); `harness doctor` reports anything left uncommitted |
| Change notice | Claude Code only | **Unsupported.** Rerun `harness status <m>` before acting on a decision |
| Helm's rules | Claude Code loads `<project>/.claude/rules/helm-kit.md` itself | **Unsupported.** Codex does not load the rules file; `AGENTS.md` tells it to read it before it works |
| Completion gate | `harness feature <m> <id> --status done` and `harness complete <m> <item>`, as in Claude Code | CLI-enforced |

## Loading proof

| Date | Agent version / mode | Check | Result |
|---|---|---|---|
| — | — | Start Codex in `<project>` and in a worktree; ask it to name the harness entry rules without pointing at the file | Not run yet (Codex is not tested) |
