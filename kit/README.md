# helm-kit

helm-kit tags releases of the harness in this repository and installs them into projects. Each project gets its own git clone of one release, its own settings and its own memory. Install it from a clone with `uv tool install --python 3.12 --editable <clone>`, which puts `helm-kit` and `harness` on PATH, both tied to that clone, or run `./helm-kit` in the clone. Run it in your own terminal: it refuses to run inside a Claude Code session.

It needs `git`, `python3` 3.12 or newer, `uv` and `jq` on PATH, and `gitleaks` 8.20 or newer for an install that creates a memory (install onto an existing memory, upgrade and rollback only warn without it). The tool's own dependencies are pydantic and pydantic-settings, declared in the root `pyproject.toml` with every other Python dependency of the repository. This repo pins one Python for everything in it, 3.12, in `.python-version` and `pyproject.toml`: `uv sync --group dev` makes the `.venv/` that `./helm-kit` re-executes into, and refuses to start without, and that the tests run on.

## Commands

| Command | What it does |
|---|---|
| `helm-kit release` | Puts the next annotated tag `vYYYY.MM.DD.N` on the commit this clone stands at, and prints `released <tag>`, `commit <hash>` and `the release command runs no tests, so nothing in this command checked the release`. It copies no file, writes no commit and runs no test. A commit that already carries a release tag is left as it is (exit 0, naming the tag). It refuses (exit 2) when the clone is shallow, when the tree has uncommitted changes, when the commit does not contain the newest release, when the next tag's name would sort before the newest release, or when git has no identity to write the tag with, and fails (exit 1) when git cannot write the tag, usually because a signing key cannot be used; no tag is left behind. |
| `helm-kit install [--profile <dir>] [--owner human:<name>] [--scope local\|project] [--compaction-point-tokens <n>] [--project <path>] [--memory-dir <name>] [--module <name>=<PREFIX>]… [--to <tag>] [--expect <commit>] [--codex]` | Installs the newest release (or `--to`) into the project; the project is the current folder unless `--project` names it. `--scope` says which settings file registers the Helm plugin: `local` writes `.claude/settings.local.json`, which git does not track, `project` writes `.claude/settings.json`, which the project commits. With a terminal install asks for every input no flag gave (`--memory-dir`, `--owner`, `--profile`, `--scope`, `--compaction-point-tokens`), showing its default; without one, `--profile` takes `$CLAUDE_CONFIG_DIR` else `~/.claude`, `--memory-dir` takes `helm-memory`, `--compaction-point-tokens` takes 620,000, and without `--owner` or `--scope` it refuses before writing anything, naming each that is missing. It prints one line per step, each with the fact that step established (on a terminal the running step's label shows and the marks are coloured, and `NO_COLOR` set to something removes the colour only; plain lines when piped), and its closing lines say how to start Helm under the profile and, last, that the Control Plane has a chat. Upgrade and rollback print their steps the same way. |
| `helm-kit upgrade --project <path> [--to <tag>] [--expect <commit>]` | Moves the project to the newest release (or `--to`). An older release is refused. |
| `helm-kit rollback --project <path>` | Returns the project to the release it had before its last upgrade. |
| `helm-kit uninstall --project <path>` | Removes what install wrote. The memory stays. |
| `helm-kit status --project <path>` | Shows the installed and the newest release, edited and untracked files in `harness/`, the settings file the plugin is registered in, whether the project loads Helm, and the profile. It writes nothing. |
| `harness [arguments]` | Runs the harness command of the installed project the current folder is in, with the same arguments. The project is the nearest folder at or above the current one holding `.harness/install.json`. Outside any, when the current folder was removed, or when that project's `harness/bin/harness` cannot be run (missing, not executable, empty), it exits 2 and names the fix; for the last it is `git -C <project>/harness checkout -- bin/harness`. It starts with no library and runs inside a Claude Code session too. `uv tool install --python 3.12 --editable <clone>` puts it on PATH beside `helm-kit`. |

Before `helm-kit upgrade` to a release that runs the Control Plane in Docker or that wires ask or deny rules, update the kit clone first (`git -C <kit clone> pull`). An older helm-kit requires `control_plane/src/harness_control_plane/serve_check.py` in every release, so it refuses a Docker release with `release <tag> has no …serve_check.py`; and one cut before the ask or the deny rules does not know them, so it refuses a release that wires them with `release <tag>: kit/wiring.template.json must be one object with "hooks"…`. Neither line says to pull. On a project no newer helm-kit has touched, an older one upgrades without writing the rules file and does not say so; pull, then run `helm-kit upgrade` again. Once a newer one has written the record, an older one refuses upgrade, rollback, uninstall and status with `… was not written by this helm-kit …`; pull there too.

`--project` is required for upgrade, rollback, uninstall and status; it is never taken from the current folder. `--expect <commit>` refuses unless the release's commit is exactly that hash.

Options are written in full, so `--proj` is not `--project`. `--profile` and `--module` take several values separated by commas, as well as once per value; an empty entry among them is ignored.

Every command reads releases from the clone it runs from, which is what `./helm-kit` gives it and what `uv tool install --python 3.12 --editable <clone>` gives an installed `helm-kit`; a copy that is not running from a clone refuses before writing anything, naming that install. Uninstall reads no release, so it runs from any copy.

## What install writes, and where

Everything is under the project root but one line in each Claude profile the project names, below, which with the default profile is under the home folder. Nothing is written to this repo unless it is the project.

| Path in the project | What it is |
|---|---|
| `harness/` | A git clone of the release tag, with its own `.git`. It cannot push. |
| `.harness/project.json` | The project's settings: owner, product deciders (an empty list; install asks for none), memory folder, profile folders, the `auto_compact` block (the compaction point given at install), and `"codex": true` only with `--codex`. |
| `.harness/install.json` | The kit's record of what it wrote. Uninstall and upgrade remove only what this file lists. |
| `<memory dir>/` (default `helm-memory/`) | The project's memory, a git repo of its own on branch `main`. Commit 1 holds `STANDARD.md`, `standard/`, `.gitignore`, the layout marker `archive/.migrated` and the secret scan rules `.gitleaks.toml` (from `kit/memory-seed/`). After the kit's own commits, install adds the pre-commit hook `kit/memory-seed/git-hooks/pre-commit`, which runs gitleaks on every commit and refuses the commit when gitleaks finds a secret or is not on PATH; a pre-commit hook or link git copied in from your template folder is kept, and with `core.hooksPath` pointing elsewhere install warns that commits are not scanned. Commit 2, only with `--module`, holds the empty module skeletons. The repo refuses every push. A memory that already exists is left as it is. |
| `.claude/settings.local.json` or `.claude/settings.json` | The one file `--scope` chooses; the other is never touched. `extraKnownMarketplaces.helm` points at `harness/` by a relative path, so the project can move; `enabledPlugins` turns on `helm@helm` and `superpowers@anthropic-plugin-directory`; the kit's hook entries and its permission `ask` and `deny` rules are appended after yours. Your own keys stay and the file keeps its mode. It is replaced through a temporary file beside it, `<file>.helm-kit-new`; a link standing at that name is removed, never written through. An entry of yours under the kit's own names refuses the install. |
| `.claude/rules/helm-kit.md` | Helm's rules, a copy of the release's `core/rules/helm-kit.md`. Claude Code loads it by itself into every session started in the project, and into its sub-agents. The built-in Explore, Plan and `web-fetch` agents do not get it, and neither does a session opened inside another git worktree of the project. Your own files in that folder are never touched. |
| `<profile>/plugins/known_marketplaces.json` | The one thing written outside the project: this project's marketplace, in each Claude profile of the project (`--profile`, the question, `$CLAUDE_CONFIG_DIR` or `~/.claude`). Claude Code registers a marketplace only *during* a session and loads it in the next one, so without this the first session after an install would have no Helm and say nothing. Uninstall takes the entry out again while it still points at this project. |
| `.git/info/exclude` of the host repo | One marked block per project hides the paths above, so the host repo's `git status` does not change. |
| `AGENTS.md`, `.agents/skills/` | Only with `--codex`. An `AGENTS.md` of your own refuses the install. |

The new memory needs a git identity for its first commit. helm-kit asks git inside the new memory repo, so a global `user.name` and `user.email` count, and so does an `includeIf "gitdir:…"` rule of your git config that covers the project folder. With no identity the install stops at that step and is undone. helm-kit never sets one.

## A failed command

- **Install.** If a step fails after the clone, everything the install wrote is removed. A memory that existed before the install is kept.
- **Upgrade and rollback.** If a step fails, or if `harness doctor` reports more problems than before, `harness/` returns to the old commit and the settings entries follow it.

The closing lines say the project is as it was (install) or `harness/` is back at the old release (upgrade, rollback) only when the undo put everything back; otherwise they read `the undo could not put everything back:` and name each part it could not.

## Recovering a changed `harness/`

Upgrade, rollback and uninstall refuse when `harness/` differs from its release. `helm-kit status --project <path>` lists the differences.

- **Edited or deleted tracked files** (also after a killed checkout): bring them back with `git -C <project>/harness checkout -f <installed tag>`. The refusal prints this command with the right tag.
- **Untracked files:** they are not the kit's. Move them out of `harness/` or delete them.
- **`harness/` missing, or no longer a repository of its own** (its `.git` deleted): git run there would act on the repository around it, so status, upgrade, rollback and uninstall refuse before any git command in it, and print `git clone --branch <installed tag> <clone> <project>/harness`. Move what is left of `harness/` out of the project, run that line, then the command again.

## What a release holds

A release is the tree of the commit its tag names, and a project receives it as a git clone of the tag. `kit/wiring.template.json` holds the hook entries and the permission `ask` and `deny` rules a project gets; it changes with a normal commit, like every other file of the bundle.

## Tests

- `uv run pytest -m "not live"`: everything free.
- `uv run pytest`: adds more than thirty paid model calls.

The kit's tests run real git in temporary repositories and real uv on a release folder that needs no network, through the kit's `ToolRunner` with an environment the test builds, or give the code a scripted `Runner` for what only a script can produce, never a patched `subprocess`; they enter by `cli.main` where a command can reach the case, and otherwise by the object under test.
