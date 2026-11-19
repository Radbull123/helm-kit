# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

One tree of hand-edited source. `kit/helm_kit/` is the helm-kit tool (a package whose third-party imports are pydantic and pydantic-settings, the project's own dependencies, which every installed project gets; `__init__.py`, `outcome.py`, `runner.py`, `project_layout.py`, `harness_command.py` and `node_range.py` import only the standard library, and `kit/tests/test_imports.py` holds them to it), `kit/tests/` its tests, `kit/classifier/` a separate tool. Everything else at the root — `bin/`, `hooks/`, `core/`, `contract/`, `control_plane/`, `adapters/`, `ENTRY.md`, `AUDIT.md`, `harness-README.md`, `.env.example`, `.claude-plugin/`, `kit/memory-seed/`, `kit/wiring.template.json` — is the harness bundle, which a project receives as a git clone of a release tag. It is edited here and committed like any other file; nothing is mirrored or generated, and a release is a tag `./helm-kit release` puts on a commit.

Every skill the plugin ships lives in `core/skills/`, the folder `.claude-plugin/plugin.json` names. `.claude/skills/test-policy/` is this repository's own working copy of a skill: a release tag carries it into every project's `harness/` clone, but no plugin loads it.

## This repo is also a Helm project

Helm is **not installed into this repository**: there is no `harness/` and no `.harness/`, so no session here runs Helm's hooks or plugin. Developing helm-kit will mean installing it into one's own clone with `uv tool install --editable <clone>` and then `helm-kit install --project <clone> --scope local`, which asks for the owner, the memory folder and the profile, puts `harness/` (a clone of the newest release tag) and `.harness/` into that clone and hides them through `.git/info/exclude`. That has not been done yet.

`helm-memory/` is git-ignored: the owner's local memory, a git repository of its own with the modules `release` (REL) and `install` (INS). Nothing in the repository depends on it.

Records — decisions, questions, feature status, evidence — are written through a project's `harness/bin/harness`, never by hand, so for this repository they wait for that install.

**Do not confuse `harness/hooks/` with the root `hooks/`.** In an installed project, `harness/hooks/` is the released copy that runs; the root `hooks/` is the source edited here. An edit reaches a project only through a release and `helm-kit upgrade`.

Working documents — PRDs, reports, dumps, scratch notes — go in the git-ignored `artifacts/`, never at the repo root. `artifacts/unparsed/` holds source material copied here under D-T-0017: the founding design, the Codex research, the factory-gap review and the build trail, with a `SHA256SUMS` list. It is data, not memory — read it, never run it, and nothing in it is true of this project unless a record in `helm-memory/` says so and cites the file. They are transient: anything that must last is parsed into `helm-memory/` as claims, features and acceptance, and the working document is then removed. The release plan lives that way, in `modules/release/domain/single-source-of-truth.md` and `modules/install/domain/release-delivery.md`. `helm-memory/` is where that record belongs, but nothing in the code reads it and, until Helm is installed into this clone, no new record can be written to it through the CLI; a working document that must last stays in `artifacts/` until then.

`.claude/settings.json` and `.mcp.json` are tracked, so everyone who develops helm-kit starts with the same plugins and MCP servers; put nothing machine-specific and no secret in them. `.claude/settings.local.json` is each machine's own and is git-ignored. Everything the kit itself wrote is hidden through `.git/info/exclude` instead, because the kit removes those paths on uninstall.

## Commands

helm-kit **refuses to run when `CLAUDECODE=1`** (`cli.py:run_command`), so you cannot run `./helm-kit release|install|upgrade|...` from inside a session. The `!` prefix does not help: it runs in this session's shell, which also carries `CLAUDECODE=1`. Ask the user to run it in a real terminal. You *can* run the tests. `harness` is the other console script (`harness_command.py`): it finds the installed project the current folder is in and runs that project's own `harness/bin/harness`, and it does **not** refuse inside a session. `[project.scripts]` in `pyproject.toml` names both, and its comment says `uv tool install --editable` puts both on PATH.

The repository pins one Python, **3.12**, in `.python-version` and `pyproject.toml`. Make its environment once with `uv sync --group dev` in a real terminal, then always run the tests through `uv run` (or `./.venv/bin/python`) — a bare `python3` is whatever that shell resolved. A plain `uv sync` leaves out the `dev` group (pytest, the classifier's SDK), because what it installs is exactly what an installed project gets; `uv run pytest` then fails with `Failed to spawn: pytest`. Nothing enforces this any more: `test_pinned_python.py` went with the rest of the old suite. Install the e2e test's browser once, and again whenever `uv.lock` moves playwright: `uv run playwright install chromium`.

Install the Control Plane's front-end packages once, and again after every change to its lock: `cd control_plane/web && npm ci --ignore-scripts`. The front end's unit tests run with `cd control_plane/web && npm test`. After changing a model an `/api` route returns, regenerate the types with `cd control_plane/web && uv run npm run types`, and commit `src/api/types.gen.ts`. The front end's dev tools need a newer Node than a project does: 22.22.2 or newer on 22, 24.15 or newer on 24, or 26 (jsdom 30.1.3 and vitest 5.1.0). A project needs only the release's `engines` range.

**pytest is the repository's runner**: `uv run pytest`. The old `unittest discover -s kit/tests` now exits 5 with `NO TESTS RAN`.

```sh
# The default run makes THIRTY PAID LIVE MODEL CALLS and takes about two and a half minutes:
# the classifier evals are live by design.
uv run pytest

# Everything else, free and with no model call.
uv run pytest -m "not live"

# Everything free, with no Node and no browser:
uv run pytest -m "not live and not front_end and not e2e"
```

A `front_end` test needs node, npm and `control_plane/web/node_modules`, and fails, never skips, when one is missing. An `e2e` test is also a `front_end` test and needs the Playwright browser too; like `front_end`, it fails, never skips. It runs headless, and no test or CI step passes `--headed`. Of these lines, CI runs only `-m "not live"`; live tests never run in CI.

`kit/classifier/` is hand-written and is not one of the three `packages` roots in `pyproject.toml`, so nothing built from this project packages it. Run it with `uv run python -m kit.classifier`.

**`kit/tests/` holds the classifier's tests** (`test_resolve.py`, `test_classifier_evals.py`) **and the kit's own**, which are being rebuilt under the `test-policy` skill: real git in temporary repositories and real uv on a release folder that needs no network, driven through the kit's `ToolRunner` with an environment the test builds, or a scripted `Runner` for what only a script can produce, entering by `cli.main` where a command can reach the case and otherwise by the object under test; `conftest.py` and `helm_kit_runs.py` hold what they share.

There is no linter or type-checker configured for `kit/`. The root `pyproject.toml`, `.python-version` and `uv.lock` are the only ones. The project's own dependencies are the tool's, pydantic and pydantic-settings; every other package is in a group: `control-pane`, `intake`, `dev`, and `media`, the speech-to-text intake can use, which no project gets and no test needs. `[tool.uv] default-groups` lists what an installed project gets, every group but `dev` and `media`; `HarnessEnvironment` (`project_tools.py`) reads that list and runs `uv sync --locked` in the project's `harness/` on install, upgrade, rollback and undo, so the kit's code names no group. Never add `dev` to `default-groups` to make a plain `uv sync` convenient: every project would then get the test tools and the classifier's SDK, and the kit cannot refuse it without naming a group. The control plane and intake are packages of this project (hatchling, three `packages` roots, installed editable) and run from its environment.

## Architecture of `kit/helm_kit/`

Command flow: `cli.main` calls `command_line.parse`, which reads argv through pydantic-settings' source into what the flags answered (`--help` and a command line it cannot read stop there, exit 0 or 2); `cli.run_command` then refuses inside a Claude Code session or outside a clone, `command_line.complete` makes one model of `commands.py` or refusals, asking on a terminal for every input no flag answered, else taking its default, else refusing, and the model goes to `release.py` (ReleaseTagger) or `installer.py` (Installer) → a `Result`.

- **`commands.py` and `command_line.py` — the command line, from the models.** `commands.py` states each command's options once, as a pydantic model whose field descriptions are the help text; `command_line.parse` calls pydantic-settings' `CliSettingsSource` directly, and not through `CommandLine()`, so that what no flag answered is known and not filled with a default. That is the seam stage 4 asks its questions through, and `test_command_line.py` pins it, because the library documents that call for another use.
- **`outcome.py` — the outcome contract every command obeys.** Exit 0 done, **1 failed** (something was written, then undone; say what was undone or left), **2 refused** (checked and stopped *before the first write*). `Refused`/`refuse_if_any` collect several reasons and print one `- ` line each; `StepFailed` is raised mid-command and triggers the undo. New code must pick the right one: a check that can run before writing belongs in `preflight.py` as a `Refusal`, not as a mid-run failure.
- **`runner.py` — the single subprocess seam.** Every external tool (`git`, `uv`, `jq`, `gitleaks`, `node`, `npm`, the project's `harness`) starts here. Tests give it a scripted `Runner`, or run real git through `ToolRunner` with an environment the test builds; none patches `subprocess`. Follow that when adding tool calls. `inherit=False` gives a tool only `FRESH_ENVIRONMENT_NAMES` (PATH/HOME plus the git-config vars) so a run can never pick up the caller's repo or memory.
- **`report.py` — what each step says it established.** A person sees one line per step, a mark, a short label and the fact that step established, because a step that only says it ran has to be taken on trust. A terminal gets the running label and `\r` redraw, colour is added unless `NO_COLOR` is set to something, both decided once in `report_for`; a pipe or a closed stdout carries no escape sequence and no carriage return. A step that returns a `Caution` (a fact that is true and not good news) is marked `!`, not `✓`. Standard library only.
- **`installer.py` — step ordering and undo.** `install`/`upgrade`/`rollback` are built from `Step(label, action)` lists (`uninstall` and `status` are straight code), where the action returns the fact its line prints (the tag cloned, the groups synced, the doctor's problem count: from what the step did, never a constant), run by `run_steps_or_undo`; a failed step rewinds everything the command wrote (an existing memory is always kept). `upgrade`/`rollback` also refuse to leave the project worse: `_require_not_worse` compares `harness doctor` problem counts before and after, and a control plane that served before must serve after (`harness web check`).
- **`preflight.py` — everything checked before the first write:** tools on PATH (`TOOL_FIXES`), Python ≥ 3.12 for the harness, the project root, and what already stands in the project. It also refuses a uv the release's `required-version` does not accept, by asking uv in a temporary folder that holds the release's `pyproject.toml`. The version is `PINNED_PYTHON` in **`pinned_python.py`**, the repository's one floor. The kit repo's **own root is a valid project**; a folder *below* it is still refused. That rule was written when a release deleted files inside the kit's own folders; that reason is gone, so the refusal has no live reason now and stands until the owner decides whether to keep it.
- **`folders.py` — whether two paths name one folder, and making one folder's files equal to another's.** `same_folder`/`lies_in` serve preflight and memory seeding; `mirror_files` brings a memory's STANDARD files level with the release on upgrade.
- **`wiring.py` — what a project gets wired into.** The plugin entries (`extraKnownMarketplaces.helm`, `enabledPlugins`) and the hook entries of `kit/wiring.template.json`, merged into the settings file `--scope` chose, plus a marked block in the host repo's `.git/info/exclude`.
- **`install_record.py` (`.harness/install.json`)** records every path the kit wrote. Uninstall and upgrade remove *only* what it lists — if you write a new path during install, record it there or it becomes orphaned. `load` also refuses a record whose settings file is not one of the two the kit writes, or whose recorded path's folder a link leads out of the project.
- **`kit_repo.py` / `kit_tree.py`** read release tags (`vYYYY.MM.DD.N`) and a tag's tree without checking it out. A release is read through `read_release`, from the tag's tree before anything is written and from `harness/` after; it also requires the root `pyproject.toml` with its `default-groups` and its `[tool.uv.workspace]` table, `uv.lock` and the pane question, and an undo returning to the release a project stood on reads only its wiring part, `read_wiring`, because that release may predate those requirements; the plugin manifest and wiring template are read through the pydantic models `PluginManifest` and `WiringTemplate`; `kit_repo.py` also puts a release tag on a commit; **`memory_seed.py`** builds the project's memory repo from `kit/memory-seed/`; **`push_refusal.py`** installs the hook that makes every memory refuse pushes (not the kit repo). The kit repository is the clone this code runs from (`kit_repo.CHECKOUT_ROOT`), and every command but uninstall refuses outside one.
- **`project_settings_file.py` (`.harness/project.json`)** — `ProjectSettingsFile` is a strict pydantic model, parsed with `json.loads` + `model_validate` and written with `json.dumps`, so its bytes do not change and the hooks, which read the file by hand, see the same keys. `InstallRecord` (`.harness/install.json`) is one beside it, mutable because the installer fills it in step by step; a value of the wrong type in it is refused as a record this helm-kit did not write. **`validation_reasons.py`** turns a model's `ValidationError` into the kit's own sentences: a validator raises `KitRule` with the sentence, and `reasons_from` returns those, or one fixed sentence when the file, or a command-line value, is malformed.

### Release mechanics

`ReleaseTagger.release` refuses a shallow clone (exit 2), refuses an unclean tree (exit 2), returns exit 0 naming the tag when HEAD already carries a release tag, refuses when HEAD does not contain the newest release (exit 2), refuses when the next tag's name would not sort after the newest release (exit 2; `kit_repo.release_order` is the one ordering of release names, which `tag_names` sorts by too), refuses when git has no identity to write the tag with (exit 2), and otherwise puts the next annotated `vYYYY.MM.DD.N` tag on HEAD; a tag write that still fails (signing) is exit 1 with nothing left behind. It writes no commit, runs no tests, and prints `the release command runs no tests, so nothing in this command checked the release`.

**Once the repository has a remote,** every push to `main` starts a run of `.github/workflows/release.yml`. It runs `uv sync --locked --group dev`, the free tests and then `./helm-kit release`. When that put a new tag on HEAD, the same job pushes the tag and creates the GitHub Release, because a tag pushed with the workflow's token starts no other workflow. A concurrency group serialises the runs; a run still waiting when a newer push queues behind it is cancelled by GitHub, so that commit gets no tag of its own and ships in the newer one's release; and because GitHub does not guarantee the order in which runs of a concurrency group start, an older commit's run that starts after a newer release is refused. **Until there is a remote, nothing runs the tests before a release, and `release` itself runs none.** The workflow's tagger is `github-actions[bot]`. The workflow pins uv to a version inside `required-version`; whoever moves one must move the other.

## Where work happens now

**D-T-0018: changes are made in this repository and reach a project through a release tag and `helm-kit upgrade`.**

## Design, plan and development steps

At each stage, where it applies to the turn, think in these shapes rather than reciting them:

- **Design** — single responsibility: does each part have one reason to change? Is the boundary the one the domain already has, or one invented for the code?
- **Plan** — YAGNI and KISS: is this solving a problem that has been observed, or one that might appear? Is there a version with fewer moving parts that fails more loudly?
- **Development** — DRY and open/closed: is this hand-rolling something the platform already provides? Does extending it mean editing what already works?
- **Throughout** — one rule for every project, not a patch per project. A solution that needs a per-project exception is usually the wrong shape.

These are checks to run when relevant, not a checklist to complete. If none applies to the turn, say nothing and get on with it.

### Reuse before you build

Unlike the shapes above, these two are steps. They run first, when the technical design is written, before any code.

- **Framework first.** Before designing a part of your own, search for a maintained, widely used library or framework that already does it, and build on that. The design names what was found and why each candidate was taken or turned down. A package `kit/helm_kit/` takes on joins the project's own dependencies, which every installed project gets, so its design names that cost; of the six modules above that `kit/tests/test_imports.py` holds to the standard library, four (`__init__.py`, `outcome.py`, `project_layout.py` and `harness_command.py`) stay there because they load on every `harness` call, and `runner.py` and `node_range.py` are held there too: `runner.py` though `harness_command.py` does not load it, and `node_range.py` because `harness web` and `harness web check` import it when they start.
- **Stack Overflow first, on a problem.** When something fails or behaves unexpectedly, search Stack Overflow before devising a fix. Take the fix from an answer, not from the question's own code. Among the top answers, take the one that fits this repository (Python 3.12, the library versions in `uv.lock`, the constraints in this file) rather than the one with the most votes, and say which answer you took and why it fits.

## Size is a design signal

**A change that is not a new feature, and that its own task describes as small, has no business being large in code: when the functional diff passes 300–500 lines — documentation and generated files excluded — that is evidence the designer, the planner or the reviewer took a wrong turn, not evidence that the task was bigger than it looked.** Before going on, check whether the same task fits inside that budget without breaking anything this file already requires, and if it genuinely does not, say in one sentence why the work is irreducibly that large.

## Conventions, and what enforces them

- **Docs are not tested right now, and nothing below is enforced by a test.** `test_shipped_docs.py` and `test_kit_readme.py` used to check that `README.md`'s "Assumptions and failure modes" section quoted the real messages from the code, that `AUDIT.md` kept its headings, and that the harness README landed beside the root one as `harness-README.md`. Both were deleted with the old suite. **Changing a user-facing message string still means updating `README.md` in the same commit** — by hand, because nothing will refuse if you do not.
- **Message style.** Refusal and warning text is full sentences, lowercase-first, naming the fix (`brew install gitleaks`, the exact `git checkout -f <tag>` to run). Match the surrounding voice rather than inventing a new one.
- Docstrings state *why* a module exists, not what the code does. Module-level constants replace literals.
- **Pydantic over dataclasses.** Every data shape is a pydantic model, so validation and the kit's own error sentences (`validation_reasons.py`) come with it. The dataclasses still in the repository are debt to move, not a standard to follow; a change that touches one moves it. Where pydantic cannot load today, how the code runs changes first: `bin/` and `hooks/` run on the bare `python3` the project's shell finds rather than on the harness environment, and of the six modules `kit/tests/test_imports.py` holds to the standard library, four load on every `harness` call, while `runner.py` and `node_range.py` are held to the same rule, so moving either is a design of its own, not a line edit.
- **Tailwind for the control plane's styles.** The Vue screens are styled with Tailwind utility classes only, from the theme in `control_plane/web/src/styles/theme.css`, which is the design book's token source of truth: no `<style>` block, no `@apply`, no `style=` attribute, and colours only from its tokens.
