# Install

What you need first, the install with every question, option and refusal, what it writes, and the first checks.

## Before you start

- **Your own terminal.** helm-kit refuses to run inside a Claude Code session (when `CLAUDECODE=1`):
  `helm-kit does not run inside a Claude Code session; its owner runs it in their own terminal`.
- **Tools.** `git` and Python for every command. The repository pins one Python for everything in it, 3.12, in `.python-version` and `pyproject.toml`; make its environment once with `uv sync --group dev` in the clone (a plain `uv sync` leaves out the `dev` group, the test tools, because what it installs is what a project gets; the `media` group, speech-to-text for intake, is needed by no test and stays out), and `./helm-kit` then runs on that environment whichever `python3` starts it, and without it refuses, naming the command that builds it. The `helm-kit` command that `uv tool install` puts on PATH does not use that `.venv/`: uv gives it an environment of its own. Install, upgrade and rollback also check, before they write anything, for `python3` 3.12 or newer, `uv` and `jq` on PATH. Uninstall and status need only `git`.
- **gitleaks** (required, 8.20 or newer: `brew install gitleaks`). Every commit to a memory that install creates runs gitleaks first. An install that creates a memory refuses without gitleaks on PATH: `gitleaks is not on PATH; install gitleaks 8.20 or newer, for example: brew install gitleaks (every commit to the new memory runs it)`. An install onto an existing memory, upgrade and rollback only print `warning: gitleaks is not on PATH; …`. If gitleaks goes missing later, the memory refuses every commit, harness records included: `<memory>: commit refused: gitleaks is not on PATH, so the staged changes cannot be scanned for secrets.`
- **Git identity.** A new memory's first commit needs a git `user.name` and `user.email`, global or by an `includeIf "gitdir:…"` rule of your git config that covers the project. Without one the install stops and is undone; helm-kit never sets one.
- **When a tool is missing.** What each command prints, and what to do, is in ["Assumptions and failure modes"](troubleshooting.md#assumptions-and-failure-modes).
- **Run it from a clone of this repo.** `uv tool install --python 3.12 --editable <clone>` puts two commands on your PATH, `helm-kit` and `harness`, both tied to that clone; "Install into a project" starts with it, and `harness` is described under "The `harness` command". `./helm-kit` in the clone runs the same tool without that install, once the clone's `.venv/` is built (above).

Every command ends with exit code 0 (done), 1 (failed; the command says what it undid or what is left) or 2 (refused before it wrote anything). A refusal prints `refused:` and one line per reason, starting with `- `.

Pressing Ctrl-C stops a command, and Ctrl-D at a question stops it the same way. A cancel exits 1 even when nothing was written. A step that is cut short prints `✗ <label>      cancelled`, and a command that writes then undoes itself on a `↩ undo` line of its own. While the undo runs, its label shows on a terminal, and Ctrl-C does not interrupt it; closing the terminal does. The last line says what is true of what that command left:

| Command | What it prints |
|---|---|
| `install` | `the install was cancelled; the project is as it was before it` |
| `upgrade` | `the upgrade was cancelled; harness/, the settings file and the memory's files are back as they were, but the memory's history may keep the commits the upgrade and its undo made` |
| `rollback` | the same sentence with `rollback` in place of `upgrade` |
| `uninstall` | `the uninstall was cancelled part-way, and uninstall has no undo: what it removed stays removed; run it again, and if it refuses, delete what is left of harness/ and .harness/ by hand` |
| `release` | `the release was cancelled; it writes only the tag, so either no tag was written or all of it was: git tag --points-at HEAD shows which` |
| `status` | `status was cancelled; it writes nothing` |

When the undo of an `install`, `upgrade` or `rollback` could not put something back, the closing lines say what, instead of the command's sentence: `the <command> was cancelled, and its undo could not put everything back:` and one line for each part, as for a failed command.

## Install into a project

Three commands, run in your own terminal, take a project from nothing to Helm: clone this repository, install its two commands from the clone, and install Helm into the project.

```sh
git clone https://github.com/Radbull123/helm-kit ~/helm-kit
uv tool install --python 3.12 --editable ~/helm-kit
helm-kit install --project ~/work/shop --scope local
```

Install takes the newest release tag in the clone; a fresh clone of this repository brings its tags with it. A clone that holds none, such as one made with `--no-tags`, is refused with `the kit <clone> has no release yet; helm-kit release makes one`: fetch the tags with `git -C <clone> fetch --tags`, then install.

The install must be `--editable`: both commands then run the clone's own code, and `helm-kit` reads its releases (the clone's tags) from that clone. A plain `uv tool install` copies the code away from the clone, and every `helm-kit` command but `uninstall` then refuses (see "Which helm-kit repository a command reads"). If uv warns that its tool folder is not on your PATH, run `uv tool update-shell` and open a new terminal. `./helm-kit` in the clone runs the same tool without `uv tool install`, once `uv sync --group dev` has built the clone's `.venv/` (see "Before you start"); the harness command is then `harness/bin/harness`, typed in the project folder. Never run the `helm-kit` inside a project's `harness/`: that folder is the project's copy of a release, not your clone.

### What install does

```mermaid
sequenceDiagram
    actor You
    participant K as helm-kit (your clone)
    participant P as your project
    participant C as Claude Code
    You->>K: git clone, then uv tool install --python 3.12 --editable
    Note over K: helm-kit and harness are now commands
    You->>K: helm-kit install --project … --scope …
    K->>You: asks what no flag answered: memory folder, owner, Claude profile
    K->>K: checks tools and the project — stops here if anything is wrong, nothing written yet
    K->>P: harness/ — a copy of the newest release
    K->>P: the memory folder — decisions and questions live here
    K->>P: .claude/settings — the Helm plugin and the guard hooks
    K->>P: .claude/rules/helm-kit.md — the rules every session follows
    K->>P: harness/.venv — the Python packages
    K->>P: asks the project's own harness: any problems?
    K->>You: a line as each step ends, marked ✓, then "installed" and the tag
    You->>C: cd your project && claude, the line install printed
    C->>P: loads helm: skills and agents, runs the guard hooks
    Note over You,P: later — git pull in the clone, then helm-kit upgrade --project …
```

If any step after the checks fails, everything install wrote is removed and the project is as it was; a memory that existed before is kept. When the undo itself cannot put a part back, the closing lines say so and name that part instead (see "What it prints").

The words the rest of this section uses:

- The **memory folder** is a folder inside the project, `helm-memory/` unless you name another, that holds Helm's decisions, questions and module records. It is a git repository of its own.
- The **owner** is the person who decides for the project, recorded as `human:<name>`.
- A **Claude profile** is the folder Claude Code keeps its configuration in: the one `CLAUDE_CONFIG_DIR` names, else `~/.claude`. Install registers Helm in the profile the project's sessions run under.
- The **control plane** is a local web page, on `127.0.0.1`, where the owner answers questions and gives verdicts.

### The questions

One rule holds for each of the five inputs below. A flag you give is used. One you leave out is asked for when both standard input and standard output are a terminal, showing its default when it has one. With no terminal, an input with a default takes it, and install refuses before writing anything only for the inputs that have none, naming every such flag at once.

| Input | Flag | Asked as | Default |
|---|---|---|---|
| memory folder | `--memory-dir <name>` | a folder name inside the project | `helm-memory` |
| owner | `--owner human:<name>` | a short name, stored as `human:<name>` | none: refused without a terminal |
| Claude profile | `--profile <dir>` | one profile folder | `$CLAUDE_CONFIG_DIR`, else `~/.claude` |
| settings file | `--scope local\|project` | a choice between the two settings files | none: refused without a terminal |
| compaction point | `--compaction-point-tokens <n>` | a whole number of tokens; `640,000`, `640_000` and `640000` are one number | `620,000` |

They are asked in that order. A run given none of the five asks this, here answered with Enter, `anna`, Enter, `1` and Enter:

```text
Helm needs a memory: a folder in this project that keeps decisions and questions.
Memory folder name [helm-memory]: 
Who owns this project? (a short name, e.g. anna): anna
Claude profile folder [~/.claude]: 
Where should helm-kit register the Helm plugin?
  1) .claude/settings.local.json — this machine only; git does not track the file
  2) .claude/settings.json — committed with the project, so everyone who clones it gets Helm
choose 1/2: 1
A session compacts itself when its context reaches this many tokens; the handoff is asked for at 600,000, so the number must be above that and below the 660,000 ceiling.
Compaction point in tokens [620,000]: 
```

Enter takes the default in brackets: here `helm-memory`, and `~/.claude` because `CLAUDE_CONFIG_DIR` was not set, and `620,000` for the compaction point. The owner and the scope have no default, so an empty answer asks them again. `anna` is stored as `human:anna`. The three commands above pass `--scope local`, so they skip the scope question. No email is asked for: the owner is a name, and the memory's commits use your git identity (see "Before you start"). `--module` and `--codex` are flags only and are never asked. Without a terminal, give the two inputs that have no default: `helm-kit install --project ~/work/shop --owner human:anna --scope local`.

An empty value given for any of these five (`--profile ""`, `--owner ""`, `--memory-dir ""`, `--scope ""`, `--compaction-point-tokens ""`) counts as not given: it is asked, else takes its default, else is refused. A profile folder typed at the question is not expanded by a shell, and neither is `CLAUDE_CONFIG_DIR`, so each must be absolute or start with `~/`: a typed answer that is not is asked again with `a profile folder typed here must be absolute or start with ~/, not '<answer>'`, and a `CLAUDE_CONFIG_DIR` that is not is refused, before anything is asked, when it is what would supply the profile (a `--profile` flag means it is not read). So nothing a question or a default names is created in the current folder. A `--profile` flag is the one exception: a relative path given as a flag is still read from the current folder. An owner typed at the question is a short name (`anna`) or the full `human:<name>`; any other answer with a colon is asked again. The owner, typed or given as `--owner`, is stored lowercase, without the spaces around it, and with one dash for each run of spaces inside it: ` Anna   Doe ` is stored as `human:anna-doe`. Every record is signed with that exact spelling, and the harness compares signatures letter for letter. A compaction point typed at the question that is not a whole number of tokens is asked again with `a compaction point typed here is a whole number of tokens, not '<answer>'`; a whole number outside 600,001 to 659,999 is refused after all the answers are in, before anything is written (see ["Auto-compact after handoff"](auto-compact.md)).

### What it prints

After the questions (on a terminal; see above), install prints one line per step: a mark, the step's short label, and the fact that step established. Then it ends with the lines that need your attention:

```text
✓ tools         git, python3 3.12, uv, jq, gitleaks
✓ release       v2026.11.16.1 cloned into harness/
✓ project file  .harness/project.json: owner human:anna, profile ~/.claude
✓ memory        helm-memory/ created
✓ hooks         15 hook group(s), 10 ask rule(s), 2 deny rule(s) and the Helm plugin in .claude/settings.local.json; Helm's rules written to .claude/rules/helm-kit.md
✓ skills        use them as helm:<name>; registered in ~/.claude
✓ packages      control-pane, intake
✓ doctor        0 problem(s)
✓ record        .harness/install.json records v2026.11.16.1
installed v2026.11.16.1 (<commit>) into /Users/you/work/shop
secret scan: every commit to /Users/you/work/shop/helm-memory runs gitleaks (/Users/you/work/shop/helm-memory/.git/hooks/pre-commit)
superpowers@anthropic-plugin-directory is enabled in .claude/settings.local.json, but a settings entry never fetches a plugin; run it once in the project: claude plugin install superpowers@anthropic-plugin-directory --scope local
start Helm under the profile: cd /Users/you/work/shop && claude
the Control Plane has a chat with Claude: open a question, escalation or decision there and press Start in the Chat panel; it uses your Claude plan only between Start and Finish
```

The last line says the Control Plane has a chat; press Start in its Chat panel to open it and Finish to end it.

The numbers and names are this run's. Each fact is what the step found or did, never a fixed text: `tools` lists the tools found on `PATH` (`gitleaks` is missing from the list on a run that does not need it and does not have it), `python3` with its version (the `python3` install checks, which uv may build `harness/.venv` from; the `harness` CLI never runs on it); `release` the tag cloned; `project file` the owner and profiles written; `memory` the folder created (with the modules seeded), or `kept as it was` for a memory that existed; `hooks` the hook groups recorded in the settings file, the ask and deny rules the kit wrote there (a rule you already had is not counted), Helm's rules file when the release ships one and, on the run that first writes the auto-compact unit, its numbers (that line is marked `!`), or `auto-compact is off` on the run that removes it; `skills` the profiles the plugin was registered in (they are used as `helm:<name>`, and the line names no count because the kit does not read Claude Code's manifests); `packages` the groups `uv sync` installed; `codex` (only with `--codex`) the files it wrote; `doctor` its problem count; `record` the tag recorded. The `superpowers@anthropic-plugin-directory` line names the one command to run once per project: three of Helm's agents use that plugin, and a settings entry does not fetch it.

On a terminal, each step's label stands on its line while it runs, replaced by its result, so a long `uv sync` is never silent, and the marks are coloured (green `✓`, red `✗`, yellow `↩`). `NO_COLOR` set to anything but an empty value removes the colour only: the running label stays. A `!` in yellow stands where a fact is true and is not good news, such as the `hooks` line on the run that first writes the auto-compact unit. When the output is piped or redirected, the lines are plain: no colour, no running label, no escape sequence and no carriage return, so a log is one clean line per step.

A failed step prints `✗`, its label and the first line of its reason (the closing lines carry all of it), then one `↩ undo` line saying what the undo did, then the closing lines:

```text
✗ doctor        harness doctor reports 1 problem(s)
↩ undo          everything install wrote is removed
install failed: step 'doctor' failed: harness doctor reports 1 problem(s)
/Users/you/work/shop is as it was before the install
```

`step '<label>' failed` names the step's short label. When part of the undo could not be put back, the `↩ undo` line reads `<n> part(s) could not be put back; they are listed below`, and the second closing line is `the undo could not put everything back:` in place of `<project> is as it was before the install` (for upgrade and rollback, in place of `<project>/harness is back at <tag> (<commit>)`), followed by one line for each part, such as `could not remove the wiring: <reason>`, or, when upgrade applies `.harness/project.json` and fails, `could not put the settings file back: <reason>` and `could not put the install record back: <reason>`.

The `secret scan:` line names the memory's pre-commit hook. Instead of it you may see:

- `kept the memory's own pre-commit hook …`: git copied a pre-commit hook (or link) of yours into the new memory from a template folder. It stays, and the kit's scan does not run.
- `warning: core.hooksPath is <value>, so git does not run <hook>; commits to <memory> are NOT scanned for secrets. Point the memory back at its own hooks with: git -C <memory> config core.hooksPath <memory>/.git/hooks`: your git config sends git to another hooks folder. Run the command it gives.
- For a memory that existed before the install, its hooks stay as they are and the line gives the one command that adds the scan: `cp -i <project>/harness/kit/memory-seed/git-hooks/pre-commit <memory>/.git/hooks/pre-commit` (for a linked worktree, the hooks folder of the main repo).

Upgrade and rollback rewrite the hook only while it is the kit's own: its second line starts `# helm-kit: memory secret scan`. Uninstall leaves it.

If the project is a linked git worktree, a `warning:` line follows: the exclude lines sit in the file all worktrees share.

### Every option

| Option | What it does |
|---|---|
| `--profile <dir>` | The Claude profile folder the project runs under; left out, see "The questions". Give it more than once, or separate folders with a comma, for more profiles; an empty entry among them is ignored. A path inside your home folder is kept as `~/…`; a relative path given as an option is read from the current folder. |
| `--project <path>` | The project folder. It must exist already. Without this option, the current folder. |
| `--memory-dir <name>` | The memory folder inside the project. One folder name; not `harness`, not starting with `.`. Left out, see "The questions". |
| `--owner human:<name>` | The person who owns the project's decisions, as `human:<name>`. Left out, see "The questions". |
| `--module <name>=<PREFIX>` | Seeds an empty module in a new memory, for example `billing=BIL`. Lower-case name, upper-case prefix. Give it once per module, or separate them with commas; an empty entry among them is ignored. |
| `--scope local\|project` | Which settings file registers the Helm plugin: `local` writes `.claude/settings.local.json`, which git does not track; `project` writes `.claude/settings.json`, which the project commits. Left out, see "The questions". |
| `--compaction-point-tokens <n>` | Tokens at which a session compacts itself: above the 600,000 where the handoff is asked for, below the 660,000 ceiling (600,001 to 659,999); `640,000` and `640_000` read as 640000. Left out, see "The questions". |
| `--to <tag>` | Installs that release instead of the newest. |
| `--expect <commit>` | Refuses unless the release's commit is exactly this hash. |
| `--codex` | Also writes the Codex adapter (`AGENTS.md`, `.agents/skills/`). |

Options are written in full, so `--proj` is not `--project`. `helm-kit <command> --help` lists each option with its type and default.

In `--profile` and `--module` a comma separates entries, so a folder whose name holds a comma has to be quoted, in the bracket form, `--profile '["~/a,b"]'`, or as one quoted entry, `--profile '"~/a,b"'`; both keep it as the one profile `~/a,b`, where `--profile '~/a,b'` is two. The parser reads an entry as JSON where it can: `null` is no entry, and `true`, `false`, `{…}` and a nested list are refused, not taken as folder names.

### Which helm-kit repository a command reads

Every command reads releases from the clone it runs from: `./helm-kit` inside a clone, or a `helm-kit` command installed from one with `uv tool install --python 3.12 --editable <clone>`. Nothing names another repository, and a project records none. A copy that is not running from a clone refuses before writing anything:

- `helm-kit runs from <path>, which is not the top of a helm-kit clone, so it has no releases to read; run ./helm-kit inside a clone, or install the command from one with: uv tool install --editable <clone>`: `<path>` is the folder the copy runs from. A folder *inside* a clone is not the top of one either.

Uninstall reads no release, so it runs from any copy: it removes what the install record lists, even when the clone it came from has gone.

### When install refuses

The checks run before anything is written. Name clashes are all listed at once. The common refusals:

- `helm-kit install needs --owner human:<name>: the person who owns the project's decisions` and `helm-kit install needs --scope local|project: …`: without a terminal to ask in, install names in one run every input that has no default and that no flag gave, `--owner` and `--scope`; add each flag the message names: `--scope local` writes `.claude/settings.local.json`, which git does not track, `--scope project` writes `.claude/settings.json`, which the project commits. Left out, `--profile` and `--memory-dir` never refuse: they take `$CLAUDE_CONFIG_DIR` (else `~/.claude`) and `helm-memory`. An empty value (`--owner ""`) counts as not given, as "The questions" says. An empty entry among real ones (`--profile "" --profile ~/p`, `--profile a,,b`) is ignored, and a list of only empty entries (`--profile ","`) counts as not given.
- `CLAUDE_CONFIG_DIR is '<value>', which is neither an absolute path nor one starting with ~/, so it names no profile folder; set it to the folder's full path, or pass --profile <dir>`: no `--profile` was given, so the variable would supply the profile, and a relative value would be read from the current folder. Set it to the full path, start it with `~/`, or pass `--profile`. It is listed with any other missing input, and on a terminal it is refused before the first question.
- `<path> starts with ~ and a user name this machine does not know, so it names no folder; write the path in full, or start it with ~/ for your own home folder`: `--project` began with `~name` for a user this machine has no home for. Write the path in full, or start it with `~/`.
- `<tool> is not on PATH; …` or `python3 on PATH is 3.x; the harness needs 3.12 or newer`: install the tool it names.
- `<project> already has harness/ and .harness/, which install writes itself; …` (or only `harness/`, or only `.harness/`): a path of that name stands in the project. When the project is installed, change it with upgrade or uninstall. When the folder is your own, or a file or a link by that name, move it away first: install cannot tell it from its own.
- `uv refuses release <tag>: …`: the uv on PATH is outside the versions the release accepts, which `[tool.uv] required-version` names in the release's `pyproject.toml` or in a `uv.toml` of yours. Install a uv in that range, or choose another release with `--to`; when the range is in your own `uv.toml`, edit that file. Nothing was written.
- `--scope must be one of local, project, not '<value>'`: pass `--scope local` or `--scope project`.
- `helm-kit install was given a value it cannot use; …`: `--profile` or `--module` was given a JSON object, `true`, `false` or a nested list (`--profile '{}'`, `--profile true`, `--profile '[["a"]]'`) where a folder or a module was needed, or `--compaction-point-tokens` was given something that is not a whole number (`--compaction-point-tokens abc`). A scalar option such as `--owner '{}'` reads that as text, and its own rule judges it. The words `not given`, and a list entry written `null`, are no value at all. Run `helm-kit install --help` to see what each option takes.
- `<file> already has extraKnownMarketplaces.helm, which the kit did not write; …`: the settings file already registers a marketplace or a plugin under the kit's own names. Remove that entry, or uninstall an older install first.
- `<file>: permissions must be an object, and its ask a list` (or `its deny a list`): the settings file's `permissions` is not an object, or its `permissions.ask` or `permissions.deny` is not a list, so the kit cannot add its rules to it. Correct that key. Install, upgrade and rollback refuse before writing; uninstall says `uninstall stopped: <that line>`.
- `<project>/.claude/rules/helm-kit.md does not hold what helm-kit wrote there, …`: the project has its own file by that name, or somebody edited the kit's. Move what you want to keep to another file in `.claude/rules/`, which Claude Code loads as well, delete this one, and run the command again. Install, upgrade and rollback refuse before writing; uninstall leaves a file you changed.
- `<project>/.claude/rules is a link or a file, and helm-kit writes its rules only into a real folder there; …`: make it a folder in the project. To keep sharing rules, put links to them inside it. Claude Code loads a link that leads out of the project only after you approve it in an interactive session. Install, upgrade and rollback refuse before writing.
- `auto_compact needs soft_limit_tokens < compaction_point_tokens < ceiling_tokens, not <a> / <b> / <c>; …`: `--compaction-point-tokens` (or a typed answer) is not above 600,000 or not below 660,000, or an `auto_compact` block of the project file is out of order. Choose a point from 600,001 to 659,999; to widen the numbers, install at the default, edit `auto_compact` in `.harness/project.json` and run `helm-kit upgrade`. A value that is not a whole number is refused with `helm-kit install was given a value it cannot use; …`, or asked again at the question.
- `<file> already has autoCompactWindow, which the kit did not write; …` (or `precomputeCompactionEnabled`): the settings file holds a key the auto-compact unit writes. Remove it, or, when the project is installed, set `"auto_compact": {"enabled": false}` in `.harness/project.json` so the kit writes none of the unit; install says only to remove it, because that file does not exist before install. Install, upgrade and the re-apply at the installed release all refuse before writing.
- `<file> holds autoCompactWindow <found> where the kit wrote <written>; …` (or `precomputeCompactionEnabled`): you changed a value the kit wrote into the settings file while the auto-compact unit is on, and the kit does not write the unit over it. Put the kit's value back, or set `"auto_compact": {"enabled": false}` in `.harness/project.json` and run `helm-kit upgrade`, which removes the gate and the value you did not change and leaves the one you did. Upgrade and rollback to a release that ships the unit, and upgrade at the release the project already stands on, refuse before writing; uninstall never refuses and leaves a value you changed.
- `<file> holds a PreCompact hook group that runs harness/hooks/compaction_gate.py and is not the group the kit wrote, so applying the unit would stand a second gate beside it; …`: while the unit is on, the settings file may hold one gate, the kit's. You edited the gate group (a timeout, the command), or wrote your own, and a release that changes the gate group meets the same refusal if you edited the old one. The kit's group is in the settings entries of `.harness/install.json` and in `harness/kit/wiring.template.json`: put it back as written, or set `"auto_compact": {"enabled": false}` in `.harness/project.json` and run `helm-kit upgrade`, which leaves the group you edited. A group whose gate command is only in a shell comment is not a gate and is not refused, and neither is a gate group you removed altogether: upgrade writes it again. `helm-kit install` over a gate group the kit never recorded (one an earlier uninstall left, say) says `<file> holds a PreCompact hook group that runs harness/hooks/compaction_gate.py, which the kit did not write; remove it`, with no switch to offer. Install, upgrade and rollback to a release that ships the unit, and upgrade at the release the project already stands on, refuse before writing, as for the value above.
- `release <tag> has no <file>`: the release lacks a file this helm-kit uses (`.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`, `kit/wiring.template.json`, `pyproject.toml`, `uv.lock`, or, with `--module`, `kit/memory-seed/STANDARD.md`), so it was cut before this helm-kit or is broken. Choose another release with `--to`.
- `release <tag>: pyproject.toml names no list of groups …`: the release does not say which packages a project gets. Choose another release with `--to`.
- `release <tag>: pyproject.toml declares no [tool.uv.workspace] table, …`: without it a uv workspace in a folder above the project could take `harness/` as its member. An install, upgrade or rollback to a release cut before the table is refused with this line. Choose another release with `--to`.
- `release <tag> carries a uv.toml, which uv reads in place of [tool.uv] in pyproject.toml, …`: uv gives a `uv.toml` beside a `pyproject.toml` precedence, so helm-kit could not tell which uv versions and groups the release accepts. A release keeps its uv settings in `pyproject.toml`. Choose another release with `--to`.
- `release <tag>: kit/memory-seed/STANDARD.md carries no schema_version MAJOR.MINOR in its front matter, …`: `--module` writes a dossier that names the STANDARD version the release's seed carries, read from that file's front matter, and this release's file gives none. Choose another release with `--to`, or install without `--module`. Nothing was written.
- `--module seeds a new memory only; …`: the memory exists. Leave out `--module`.
- `the kit … has no release yet; helm-kit release makes one`: release first.
- `helm-kit runs from <path>, which is not the top of a helm-kit clone, …`: see "Which helm-kit repository a command reads" above.

### What lands where

Everything install writes goes into the project folder but one entry per Claude profile, the last row below, which with the default profile is under your home folder. Install writes nothing else there (`uv` keeps its download cache there, and `uv tool install` its tool folders), and nothing into this repo unless it is the project itself (see ["Developing helm-kit itself"](releasing.md#developing-helm-kit-itself)).

| Path in the project | What it is |
|---|---|
| `harness/` | A git clone of the release. It cannot push. Install adds `harness/.venv/`, its Python environment, which git ignores. |
| `.harness/project.json` | The project's settings: owner, product deciders, memory folder, profiles, and the `auto_compact` block (the compaction point you gave at install). |
| `.harness/install.json` | What the kit wrote. Upgrade and uninstall use it. |
| `<memory dir>/` (`helm-memory/`) | The memory, a git repo of its own. An existing memory is left as it is. |
| `.claude/settings.local.json` **or** `.claude/settings.json` | The one file `--scope` chooses. It gets the kit's hook entries, the two entries that load the Helm plugin and the permission ask and deny rules described below, added to yours; the other file is never touched. |
| `.claude/rules/helm-kit.md` | Helm's rules, a copy of the release's `core/rules/helm-kit.md`. Claude Code loads it by itself into every session started in the project, and into its sub-agents. The built-in Explore, Plan and `web-fetch` agents do not get it, and neither does a session opened inside another git worktree of the project. Your own files in that folder are never touched. |
| `.git/info/exclude` of the host repo | Hides the paths above, so the host repo's `git status` does not change. |
| `<profile>/plugins/known_marketplaces.json` | One entry naming this project's `harness/`, in each Claude profile of the project. Claude Code registers a marketplace only during a session and loads it in the next one, so without this entry the first session after an install would have no Helm and say nothing. Uninstall removes it again. |

The full list, with every rule, is in [kit/README.md](../kit/README.md).

**What Claude Code asks you about.** The settings file also gets ten permission `ask` rules: `Bash(sh)`, `Bash(sh -*)`, the same two for `bash` and `zsh`, `Bash(eval *)`, `Bash(env -S*)`, `Bash(*claude plugin*)` and `Edit(//**/helm-session-id)`. A command that hands a shell its commands as text waits for you, whatever `cd` stands before it. That covers `sh -c '…'`, `bash -lc '…'`, `eval`, `env -S`, and a pipe or a heredoc into `sh`, `bash` or `zsh`. Claude Code asks before any command whose text holds `claude plugin`, because Helm ships no opinion about plugins and the owner decides on each (D-T-0091). `Bash(*claude plugin*)` also asks about a command that only mentions the words, a commit message included. Where nobody can answer, as in `claude -p` or `dontAsk` mode, Claude Code refuses the command. Running a script file (`bash build.sh`) is not asked about; an option before it is (`bash -n build.sh`). An ask rule wins over an allow rule, so "Yes, and don't ask again" does not silence it. A rule you delete comes back when you move to another release, or when `helm-kit upgrade` applies a changed `.harness/project.json`.

The limit is Claude Code's: its docs say a rule matches the command text as written, so by the docs a form such as `/bin/sh -c` is not caught, and you should not count on it. Neither are `find … -exec sh -c`, `dash -c`, `python3 -c`, `… | bash /dev/stdin` and `env -i -S '…'`. Like the guards, the rules stop mistakes, not an adversary.

**What Claude Code refuses.** The settings file also gets two permission `deny` rules: `Bash(*harness*web*unlock*)` and `Bash(*harness_control_plane.owner.mint*)`. The unlock code is the owner's, so in every permission mode Claude Code refuses a command of Claude's or of a sub-agent's that one of these rules matches, such as `harness web unlock` or a call of the program that prints the code. A command that only mentions the words, such as a search or a commit message, can be refused too. Like the ask rules, they stop mistakes, not an adversary. A rule you delete comes back when you move to another release.

**Helm's id file.** Claude Code also asks before a file tool writes a file named `helm-session-id`, which says which session is Helm: Helm writes its own id there, and you approve the prompt. A shell write of this project's file, or of a guarded project's, is refused by the role guard when it can read the command. A target behind a variable (`> "$S/helm-session-id"`) and a program that opens the file itself pass both the guard and the rule. Without the rule, a Write of that file passes unasked in `acceptEdits`, `auto` and `bypassPermissions`; the rule comes back when you move to another release, but `helm-kit upgrade` on the release you are on does not restore it by itself, so add `Edit(//**/helm-session-id)` back to `permissions.ask`.

**Product deciders.** Install writes `"product_deciders": []` and asks for none, so only the owner decides product scope,
and Helm sets the order of work. To let other people decide product priority and scope, edit
`.harness/project.json` yourself (the guard hook refuses an agent's write to it) and list them as person ids:
`"product_deciders": ["human:bea", "human:carl"]`. Their decisions become `D-P` records, category `product` or
`priority` only; a conflict between them, or with an owner decision, goes to the owner as a question. The harness reads
the file on every command, so the list holds from the next one. A list entry that is not a `human:<name>` id, or that
names the owner, makes every `harness` command refuse, and `helm-kit status`, `upgrade`, `rollback` and `uninstall` refuse it too. Once a person has decided, do not remove them from `product_deciders`: their D-P
records stay, and `doctor` would report each one.

### First checks

From any folder of the project:

```sh
harness doctor
harness status shop
```

The last line of the first command must read `0 problem(s)`. In the second, use the name you gave to `--module`.

Install already ran `harness doctor` and stopped on any problem, so this is a check that the project still reads the same.

Then start Helm, the session that coordinates the module leads:

```sh
cd ~/helm-demo && claude --agent helm:helm --name helm
```

If you gave install another Claude profile folder, put `CLAUDE_CONFIG_DIR=<that folder>` before `claude`.

In that session, run `/helm:helm-ritual`. Helm then asks to write its session id into `.harness/state/helm-session-id`; approve it. Until you do, the hooks do not take the session for Helm, and the role guard and the CLI refuse Helm's records. `/clear` gives the session a new id: after it, run `/helm:helm-ritual` and approve again. `--resume` and a compaction keep the id. Where Claude Code refuses the write instead of asking, as in `dontAsk` mode, type this in Helm's session instead, with your `state_dir` if `.harness/project.json` names one: `!mkdir -p ".harness/state" && echo "$CLAUDE_CODE_SESSION_ID" > ".harness/state/helm-session-id"`.

Start a module lead the same way, with `--agent helm:lead`, and name the module in your first message. Each of the two agents pins the model `opus` (`--model` overrides it for one session), keeps every tool, and replaces Claude Code's default system prompt with a short text on its role, which points at its skill. Your `CLAUDE.md` and your MCP servers still load. A plain `claude` session that runs the skill still works, as Helm or as a lead.

Start sessions at the project root. A session opened inside a git worktree of the project has no `harness/` and no Helm rules, because a worktree holds only the files git tracks, so Helm's hooks block every Read, Write, Edit and Bash there. Sub-agents that a session at the root starts do get the rules, also when they work in a worktree.

Start the Control Plane with `harness web`: from anywhere inside the project when the kit's commands are installed (see "The `harness` command"), else `harness/bin/harness web` from the project folder. It needs Docker, runs the Control Plane in Docker compose in the foreground, and prints `Control Plane: http://127.0.0.1:<port>/`. The page's port is `HELM_WEB_PORT` and the API's `HELM_API_PORT`, 18766 and 18767 when they are unset, both published on 127.0.0.1 only. It reads this project's memory and settings from the project itself. Without an owner key in the project's `.env` it is read-only. How to add the key and unlock owner writes (`harness/bin/harness web unlock`, in a second terminal) is in `harness/control_plane/README.md`. `harness/.env.example` lists every environment variable the harness reads.

### The `harness` command

`harness`, installed beside `helm-kit` by `uv tool install --python 3.12 --editable <clone>`, walks up from the current folder to the nearest one holding `.harness/install.json`, the kit's own record, and runs that project's own `harness/bin/harness` with the same arguments. Two projects each run their own copy, nothing is written to a shell profile, and it works inside a Claude Code session. A folder that was reached through a link counts as the folder the link leads to. Outside any installed project it exits 2: `harness: no installed project contains <folder>; install Helm into a project with: helm-kit install --project <project>, or run harness inside an installed project`. When the project's own command cannot be run (it is missing, not executable, empty, or a directory) it exits 2 and never looks for another project: `harness: <project>/harness/bin/harness is missing or cannot be run, although <project> is an installed project; put it back with: git -C <project>/harness checkout -- bin/harness` (the path is quoted for the shell when it needs it). A current folder that was removed, as a terminal sitting in `harness/` is when uninstall runs, exits 2 too: `harness: the current folder no longer exists, so there is no project to look for; change to a folder that exists and run harness again`. A folder whose `.harness/` cannot be searched ends the walk with the first refusal; the project above it does not run in its place.

That `git -C … checkout` line cannot help when `harness/` itself is missing or is no longer a git repository of its own. `status`, `upgrade`, `rollback` and `uninstall` then refuse with `<project>/harness is not a git repository of its own …` and print the `git clone` that puts the installed release back (see ["When they refuse"](upgrade.md#when-they-refuse) under "Upgrade, rollback, uninstall, status"); `install` refuses because `.harness/` exists. To start over instead, move `.harness/` and what is left of `harness/` out of the project, delete `.claude/rules/helm-kit.md`, take the kit's own entries out of the settings file install wrote (`extraKnownMarketplaces.helm`, `enabledPlugins.helm@helm`, `autoCompactWindow`, `precomputeCompactionEnabled`, and the hook commands, which a second install would add again beside the old ones), and run `helm-kit install` again; the memory folder is kept.

If uv's tool folder (`~/.local/bin`, or the folder `UV_TOOL_BIN_DIR` names; `uv tool dir --bin` prints it) already holds another program named `harness`, `uv tool install` stops with ``error: Executable already exists: harness (use `--force` to overwrite)`` and leaves that program as it was. `--force` would replace it, so rename or remove it first. A `harness` in another folder on `PATH` does not stop the install; `PATH`'s order then decides which `harness` runs, and `command -v harness` shows which one.
