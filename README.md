# helm-kit

[![release](https://github.com/Radbull123/helm-kit/actions/workflows/release.yml/badge.svg)](https://github.com/Radbull123/helm-kit/actions/workflows/release.yml)

**When several AI coding agents work on one project for weeks, decisions get lost between sessions, and you find out too late what an agent decided for you.**

Helm keeps every decision in a folder on your machine and shows you the ones that wait for your approval. helm-kit is the tool that installs Helm into a project. It works with [Claude Code](https://code.claude.com/docs/en/overview).

<img src="docs/images/control-plane.png" width="720" alt="The Control Plane page showing a decision an agent wrote down, &quot;Keep a shopper's cart for 30 days&quot;, marked pending review, with buttons for a person to confirm it, reject it or ask to clarify.">

*The Control Plane, Helm's local web page. The shop and its data are invented.*

## Quick start

These steps are for macOS and make a small demo project. Use your own terminal: helm-kit refuses to run inside a Claude Code session.

**1. Install the tools.** You need [Homebrew](https://brew.sh) and [Claude Code](https://code.claude.com/docs/en/setup), with a Claude account that includes it.

```sh
brew install git python jq gitleaks uv
```

uv is a Python package tool. If yours is older than 0.13.3, install in step 3 stops before it writes anything and names the versions it accepts.

Git must know your name and email. If `git config --global user.name` or `git config --global user.email` prints nothing, run it again with your value in quotes after it.

On Linux, take git, Python 3.12 or newer, [jq](https://jqlang.org/download/), [gitleaks](https://github.com/gitleaks/gitleaks#installing) 8.20 or newer and [uv](https://docs.astral.sh/uv/getting-started/installation/) from your package manager or their own pages. Read [the limits](#current-limits) first.

**2. Install helm-kit.** Keep the `~/helm-kit` folder: the two new commands, `helm-kit` and `harness`, run from it.

```sh
git clone https://github.com/Radbull123/helm-kit ~/helm-kit
uv tool install --python 3.12 --editable ~/helm-kit
uv tool update-shell
```

The last line makes your shell find the two commands. Open a new terminal before you go on.

**3. Put Helm into a project.** For a project of your own, leave out the first line, and give your folder and your module's name in the second.

```sh
git init -b main ~/helm-demo
helm-kit install --project ~/helm-demo --scope local --module shop=SHOP
```

A module is a part of the project that one agent session leads. Here it is `shop`, and its tasks will be numbered `SHOP-001`, `SHOP-002` and so on. Install asks four questions:

| It asks for | Answer |
|---|---|
| Memory folder name | Press Enter. Helm keeps its records in `helm-memory/` inside the project. |
| Who owns this project? | Your first name. You are the person who approves decisions. |
| Claude profile folder | Press Enter. It is the folder where Claude Code keeps its settings. |
| Compaction point in tokens | Press Enter. It is the size at which a long session shortens its own history. |

It then prints one line per step. It worked when these two lines are among the last ones, with a newer version number:

```text
✓ doctor        0 problem(s)
installed v2026.12.22.18 (…) into …/helm-demo
```

A line marked `!` is a note, not an error. Install also prints the next commands; step 5 has them in full. After a line marked `✗`, install removes what it wrote and says why it stopped.

**4. Open the Control Plane.** This page needs [Docker Desktop](https://docs.docker.com/get-started/get-docker/), running. The first start takes a few minutes.

```sh
cd ~/helm-demo
harness web
```

Open <http://127.0.0.1:18766/>. The page has no decisions yet; they appear as agents write them. It is read-only until you [add a key](control_plane/README.md#owner-key) and [unlock it](control_plane/README.md#unlock). Ctrl-C in the terminal stops it.

**5. Start working.** In a second terminal, install a plugin that some of Helm's agents use, then start Helm, the session that coordinates the others:

```sh
cd ~/helm-demo
claude plugin install superpowers@anthropic-plugin-directory --scope local
claude --agent helm:helm --name helm
```

In Helm's session, type `/helm:helm-ritual`. Helm asks to write a small file with the id of its session. Approve it: Helm's rules use that file to know which session is Helm. ([More about this step](#first-checks).) Then, in a third terminal in the same folder, start `claude --agent helm:lead` and tell it to lead the module `shop` and what to build.

To remove Helm from the demo, run `helm-kit uninstall --project ~/helm-demo`. The records in `helm-memory/` stay.

## What it does and what it does not do

It does:

- **Keep decisions.** Each decision is a text file with its author and its status. A new decision can replace an old one, but the old one stays readable.
- **Show who decided.** An agent's decision is marked `pending-review`. The **Decisions** page of the Control Plane shows it under "waiting for approval". Once a day, while Helm runs, it puts the new ones into one list, the digest. After that you choose Confirm, Reject or Ask to clarify on the decision's page, or tell Helm in its chat.
- **Divide the work.** Each module has a lead session. A lead decides inside its own task. When it cannot, it asks Helm, and Helm answers from your earlier decisions or brings the question to you.
- **Leave the big choices to you.** The agents' rules say that new tasks, security, money and actions that cannot be undone are yours to decide.
- **Ask for proof.** An agent can mark a task done only after a review passed and each point of its checklist has a recorded check.
- **Survive a new session.** A session starts from the records, not from an old chat.
- **Bring in outside information, if you set it up.** A skill called intake can read a day's mail, chat and meeting notes that you connect, so a session can file them under the right module.

It does not:

- **Write code by itself.** Your Claude Code sessions write the code. Helm gives them rules, records and a way to ask.
- **Run in a cloud.** There is no helm-kit server or account. As in any Claude Code session, what an agent reads goes to its model.
- **Have anything to do with Kubernetes.** The Kubernetes package manager called Helm is another project.

## Current limits

- **One machine.** The records are local, and their git repository refuses every push. You cannot share them with a team yet, and there is no backup unless you make one.
- **One agent.** Claude Code is the only agent Helm is tested with. `--codex` writes files for Codex, but nobody has tested them, and Helm's automatic checks do not run there.
- **Modules are chosen at install.** No command adds a module later.
- **It uses your Claude plan.** Several sessions run at once, and Helm and the leads use the Opus model unless you pass `--model`.
- **It is young.** New releases come often, and the format of the records still changes.

| System | What is tested |
|---|---|
| macOS | By hand: the tests, the install and daily use. No automatic run. |
| Linux | Automatically, on GitHub's `ubuntu-latest`, after each change to `main`: the free tests, with a browser, and the build of the Control Plane's two Docker images. Not covered: starting the Control Plane in Docker, the tests that call a real model, and an install that downloads its packages. |
| Windows | Nothing. Helm uses shell scripts and file locks that Windows does not have. |

## Decisions and trade-offs

**Why the memory, the folder with the records, is a git repository of its own.** Every record is a commit with its reason, so you can see what changed, when and why. The records stay out of your project's history, and pushing your code does not publish them. The price is the first limit above: no sharing and no backup.

**Why an agent's decision waits for you.** Later sessions trust what is written down, so one wrong decision can spread. Until you confirm an agent's decision, Helm may not use it as the reason for another answer. The agent does not stop: it goes on inside its task, and you can still reject the decision. The price is a list that you must read.

**What did not work:**

- **Tests that checked words.** An early version had almost 1,500 tests that ran for 17 minutes. One small change to the text of a message made 178 of them fail, and nothing was broken. We deleted them all, wrote down which tests are worth having, and started again.
- **Asking the owner about almost everything.** Agents had to bring even small points of a checklist to the owner. Now each level decides what it has the facts and the right to decide, and the owner sees it afterwards.
- **Solving the general case first.** To remove old tasks, we built a way to retire and restore any kind of record. It grew to about 2,800 lines. We threw it away and built two small options instead.

Something here is wrong, or could be simpler? [Tell us](CONTRIBUTING.md).

**The full reference follows:** every option, message and refusal. In an installed project this same page is `harness/README.md`; a shorter list of the commands is in [kit/README.md](kit/README.md).

## Before you start

- **Your own terminal.** helm-kit refuses to run inside a Claude Code session (when `CLAUDECODE=1`):
  `helm-kit does not run inside a Claude Code session; its owner runs it in their own terminal`.
- **Tools.** `git` and Python for every command. The repository pins one Python for everything in it, 3.12, in `.python-version` and `pyproject.toml`; make its environment once with `uv sync --group dev` in this folder (a plain `uv sync` leaves out the `dev` group, the test tools, because what it installs is what a project gets; the `media` group, speech-to-text for intake, is needed by no test and stays out), and `./helm-kit` then runs on that environment whichever `python3` starts it, and without it refuses, naming the command that builds it. The `helm-kit` command that `uv tool install` puts on PATH does not use that `.venv/`: uv gives it an environment of its own. Install, upgrade and rollback also check, before they write anything, for `python3` 3.12 or newer, `uv` and `jq` on PATH. Uninstall and status need only `git`.
- **gitleaks** (required, 8.20 or newer: `brew install gitleaks`). Every commit to a memory that install creates runs gitleaks first. An install that creates a memory refuses without gitleaks on PATH: `gitleaks is not on PATH; install gitleaks 8.20 or newer, for example: brew install gitleaks (every commit to the new memory runs it)`. An install onto an existing memory, upgrade and rollback only print `warning: gitleaks is not on PATH; …`. If gitleaks goes missing later, the memory refuses every commit, harness records included: `<memory>: commit refused: gitleaks is not on PATH, so the staged changes cannot be scanned for secrets.`
- **Git identity.** A new memory's first commit needs a git `user.name` and `user.email`, global or by an `includeIf "gitdir:…"` rule of your git config that covers the project. Without one the install stops and is undone; helm-kit never sets one.
- **When a tool is missing.** What each command prints, and what to do, is in "Assumptions and failure modes" below.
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

## Release

`./helm-kit release` in a clean clone of this repository puts the next annotated tag `vYYYY.MM.DD.N` on the commit the clone stands at. A project installs by cloning that tag, so the commit is all it receives. A release copies no file, writes no commit and runs no test.

```sh
cd ~/helm-kit
./helm-kit release
```

When it is done it prints:

```text
released v2026.11.11.2
commit <40-character commit hash>
the release command runs no tests, so nothing in this command checked the release
```

The last line is there on purpose: the command runs no tests, so nothing in it validates the release, and it does not look as if something did.

On a commit that already carries a release tag it does nothing and exits 0:

```text
commit <40-character commit hash> is already released as v2026.11.11.2; nothing was tagged
```

Releases are cut by merging to `main`. `.github/workflows/release.yml` runs two jobs. `checks` syncs the default dependency groups and `dev`, builds the Control Plane's two images and runs `uv run pytest -m "not live and not docker"`, and a newer push to `main` cancels it. `release` runs only after `checks` passed, one at a time, and is never cancelled once it starts. It first compares its commit with `main`'s newest. When they differ it publishes nothing and ends green with a notice that the newer commit's run decides its release. Otherwise it runs `./helm-kit release` and, when that made a tag, pushes the tag and creates the GitHub Release. Live tests never run there. A commit that is already released ends the run green with nothing published. A re-run of an older commit's run ends green with the same notice and publishes nothing, when that run was made with this workflow file. A run cancelled by a newer push shows as cancelled, and its commit ships in the newer one's release. If an older commit's run arrives after the newest one's, which GitHub's ordering allows, the newest can end with nothing released; re-run its run.

Started by hand, `./helm-kit release` still works, and it is how releases are cut in a copy of this repository that has no remote. Where the workflow runs, as it does here, do not cut them by hand: CI numbers the next tag from the tags it can see, which are only the pushed ones, so an unpushed local tag can take a name that CI then gives to another commit, and whichever of the two is pushed second is refused. When a run pushed its tag but did not create the Release, a re-run ends green without one; create it with `gh release create <tag> --verify-tag --generate-notes`.

When you add a remote to such a copy, push every release tag cut by hand before `main`: `git push origin refs/tags/<tag>` for each, then `git push -u origin main`. CI creates no GitHub Release for a hand-cut tag, so create one for each with `gh release create <tag> --verify-tag --generate-notes`; when the newest of them is on `main`'s tip, that first run finds the commit already released and publishes nothing. If `main` went first and CI has already given a hand-cut tag's name to its own release, pushing your tag is refused with `already exists` and `git fetch --tags` with `would clobber existing tag`. Your hand tag was never published, so drop it and take CI's with `git tag -d <tag> && git fetch --tags`.

### When release refuses (exit 2)

Nothing is written.

| It prints | What to do |
|---|---|
| `the kit repo <path> is a shallow clone, so release cannot see every release or the history between them; fetch all of it with: git -C <path> fetch --unshallow --tags, then release again` | A shallow clone sees neither the older releases nor the history between them, so it would number from `.1` and skip the rule two rows down. Run the line it gives, then release again. In CI, the checkout's `fetch-depth: 0` is what keeps the clone whole. |
| `the kit tree <path> has uncommitted changes; commit or discard them first:` followed by git's status lines | Commit or discard those changes, then release again. Untracked files count. |
| `commit <hash> does not contain the newest release <tag>, so a tag on it would give older code a newer name; check out a commit that contains <tag>, or merge <tag> into this branch, then release again` | A release is cut only from a commit that contains the newest release, because install takes the newest name and upgrade never goes back. Release from `main`'s tip, or merge the release in first. |
| `the next tag <next> would sort before the newest release <tag>, so install would keep taking older code; check this machine's clock, or release again on or after the day <tag> names` | The newest release is dated after today: usually one cut on a clock ahead of this one, such as a hand release just after midnight east of UTC, before UTC's own midnight, followed by a CI run on UTC's date. Install takes the newest name, so newer code under a lower name would never be installed. Release again on or after that day, or correct the clock that is wrong. |
| `git has no identity to write the release tag with in <path> (…); set one with: git config --global user.name "<name>" and git config --global user.email "<email>"` | Set the identity it names, then release again. An annotated tag is written under it. |

### When release fails (exit 1)

| It prints | What to do |
|---|---|
| `the tag <tag> could not be written on commit <hash>: …` and `nothing was released; fix that, then run helm-kit release again` | Read the reason and fix it, usually a tag-signing key that cannot be used (a locked SSH agent, a missing GPG key). No tag was left behind; release again. |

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
    K->>P: harness/.venv — the Python packages
    K->>P: asks the project's own harness: any problems?
    K->>You: a line as each step ends, marked ✓, then "installed" and the tag
    You->>C: cd your project && CLAUDE_CONFIG_DIR=… claude, the line install printed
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

An empty value given for any of these five (`--profile ""`, `--owner ""`, `--memory-dir ""`, `--scope ""`, `--compaction-point-tokens ""`) counts as not given: it is asked, else takes its default, else is refused. A profile folder typed at the question is not expanded by a shell, and neither is `CLAUDE_CONFIG_DIR`, so each must be absolute or start with `~/`: a typed answer that is not is asked again with `a profile folder typed here must be absolute or start with ~/, not '<answer>'`, and a `CLAUDE_CONFIG_DIR` that is not is refused, before anything is asked, when it is what would supply the profile (a `--profile` flag means it is not read). So nothing a question or a default names is created in the current folder. A `--profile` flag is the one exception: a relative path given as a flag is still read from the current folder. An owner typed at the question is a short name (`anna`) or the full `human:<name>`; any other answer with a colon is asked again. The owner, typed or given as `--owner`, is stored lowercase, without the spaces around it, and with one dash for each run of spaces inside it: ` Anna   Doe ` is stored as `human:anna-doe`. Every record is signed with that exact spelling, and the harness compares signatures letter for letter. A compaction point typed at the question that is not a whole number of tokens is asked again with `a compaction point typed here is a whole number of tokens, not '<answer>'`; a whole number outside 600,001 to 659,999 is refused after all the answers are in, before anything is written (see "Auto-compact after handoff").

### What it prints

After the questions (on a terminal; see above), install prints one line per step: a mark, the step's short label, and the fact that step established. Then it ends with the lines that need your attention:

```text
✓ tools         git, python3 3.12, uv, jq, gitleaks
✓ release       v2026.11.16.1 cloned into harness/
✓ project file  .harness/project.json: owner human:anna, profile ~/.claude
✓ memory        helm-memory/ created
✓ hooks         15 hook group(s), 10 ask rule(s) and the Helm plugin in .claude/settings.local.json
✓ skills        use them as helm:<name>; registered in ~/.claude
✓ packages      control-pane, intake
✓ doctor        0 problem(s)
✓ record        .harness/install.json records v2026.11.16.1
installed v2026.11.16.1 (<commit>) into /Users/you/work/shop
secret scan: every commit to /Users/you/work/shop/helm-memory runs gitleaks (/Users/you/work/shop/helm-memory/.git/hooks/pre-commit)
superpowers@anthropic-plugin-directory is enabled in .claude/settings.local.json, but a settings entry never fetches a plugin; run it once in the project: claude plugin install superpowers@anthropic-plugin-directory --scope local
start Helm under the profile: cd /Users/you/work/shop && CLAUDE_CONFIG_DIR=~/.claude claude
```

The numbers and names are this run's. Each fact is what the step found or did, never a fixed text: `tools` lists the tools found on `PATH` (`gitleaks` is missing from the list on a run that does not need it and does not have it), `python3` with its version (the `python3` install checks, which uv may build `harness/.venv` from; the `harness` CLI never runs on it); `release` the tag cloned; `project file` the owner and profiles written; `memory` the folder created (with the modules seeded), or `kept as it was` for a memory that existed; `hooks` the hook groups recorded in the settings file, the ask rules the kit wrote there (a rule you already had is not counted) and, on the run that first writes the auto-compact unit, its numbers (that line is marked `!`), or `auto-compact is off` on the run that removes it; `skills` the profiles the plugin was registered in (they are used as `helm:<name>`, and the line names no count because the kit does not read Claude Code's manifests); `packages` the groups `uv sync` installed; `codex` (only with `--codex`) the files it wrote; `doctor` its problem count; `record` the tag recorded. The `superpowers@anthropic-plugin-directory` line names the one command to run once per project: three of Helm's agents use that plugin, and a settings entry does not fetch it.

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
- `<file>: permissions must be an object, and its ask a list`: the settings file's `permissions` is not an object, or its `permissions.ask` is not a list, so the kit cannot add its ask rules to it. Correct that key. Install, upgrade and rollback refuse before writing; uninstall says `uninstall stopped: <that line>`.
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

Everything install writes goes into the project folder but one entry per Claude profile, the last row below, which with the default profile is under your home folder. Install writes nothing else there (`uv` keeps its download cache there, and `uv tool install` its tool folders), and nothing into this repo unless it is the project itself (see "Developing helm-kit itself").

| Path in the project | What it is |
|---|---|
| `harness/` | A git clone of the release. It cannot push. Install adds `harness/.venv/`, its Python environment, which git ignores. |
| `.harness/project.json` | The project's settings: owner, product deciders, memory folder, profiles, and the `auto_compact` block (the compaction point you gave at install). |
| `.harness/install.json` | What the kit wrote. Upgrade and uninstall use it. |
| `<memory dir>/` (`helm-memory/`) | The memory, a git repo of its own. An existing memory is left as it is. |
| `.claude/settings.local.json` **or** `.claude/settings.json` | The one file `--scope` chooses. It gets the kit's hook entries, the two entries that load the Helm plugin and the permission ask rules described below, added to yours; the other file is never touched. |
| `.git/info/exclude` of the host repo | Hides the paths above, so the host repo's `git status` does not change. |
| `<profile>/plugins/known_marketplaces.json` | One entry naming this project's `harness/`, in each Claude profile of the project. Claude Code registers a marketplace only during a session and loads it in the next one, so without this entry the first session after an install would have no Helm and say nothing. Uninstall removes it again. |

The full list, with every rule, is in [kit/README.md](kit/README.md).

**What Claude Code asks you about.** The settings file also gets ten permission `ask` rules: `Bash(sh)`, `Bash(sh -*)`, the same two for `bash` and `zsh`, `Bash(eval *)`, `Bash(env -S*)`, `Bash(*claude plugin*)` and `Edit(//**/helm-session-id)`. A command that hands a shell its commands as text waits for you, whatever `cd` stands before it. That covers `sh -c '…'`, `bash -lc '…'`, `eval`, `env -S`, and a pipe or a heredoc into `sh`, `bash` or `zsh`. Claude Code asks before any command whose text holds `claude plugin`, because Helm ships no opinion about plugins and the owner decides on each (D-T-0091). `Bash(*claude plugin*)` also asks about a command that only mentions the words, a commit message included. Where nobody can answer, as in `claude -p` or `dontAsk` mode, Claude Code refuses the command. Running a script file (`bash build.sh`) is not asked about; an option before it is (`bash -n build.sh`). An ask rule wins over an allow rule, so "Yes, and don't ask again" does not silence it. A rule you delete comes back when you move to another release, or when `helm-kit upgrade` applies a changed `.harness/project.json`.

The limit is Claude Code's: its docs say a rule matches the command text as written, so by the docs a form such as `/bin/sh -c` is not caught, and you should not count on it. Neither are `find … -exec sh -c`, `dash -c`, `python3 -c`, `… | bash /dev/stdin` and `env -i -S '…'`. Like the guards, the rules stop mistakes, not an adversary.

**Helm's id file.** Claude Code also asks before a file tool writes a file named `helm-session-id`, which says which session is Helm: Helm writes its own id there, and you approve the prompt. A shell write of this project's file, or of a guarded project's, is refused by the role guard when it can read the command. A target behind a variable (`> "$S/helm-session-id"`) and a program that opens the file itself pass both the guard and the rule. Without the rule, a Write of that file passes unasked in `acceptEdits`, `auto` and `bypassPermissions`; the rule comes back when you move to another release, but `helm-kit upgrade` on the release you are on does not restore it by itself, so add `Edit(//**/helm-session-id)` back to `permissions.ask`.

**Product deciders.** Install writes `"product_deciders": []` and asks for none, so the owner decides everything,
product priority and scope included. To let other people decide product priority and scope, edit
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

Start a module lead the same way, with `--agent helm:lead`, and name the module in your first message. Each of the two agents pins the model `opus` (`--model` overrides it for one session), withholds `CronCreate`, `CronDelete`, `CronList` and `NotebookEdit`, and replaces Claude Code's default system prompt with a short text on its role, which points at its skill. Your `CLAUDE.md` and your MCP servers still load. A plain `claude` session that runs the skill still works, as Helm or as a lead.

Start the Control Plane with `harness web`: from anywhere inside the project when the kit's commands are installed (see "The `harness` command"), else `harness/bin/harness web` from the project folder. It needs Docker, runs the Control Plane in Docker compose in the foreground, and prints `Control Plane: http://127.0.0.1:<port>/`. The page's port is `HELM_WEB_PORT` and the API's `HELM_API_PORT`, 18766 and 18767 when they are unset, both published on 127.0.0.1 only. It reads this project's memory and settings from the project itself. Without an owner key in the project's `.env` it is read-only. How to add the key and unlock owner writes (`harness/bin/harness web unlock`, in a second terminal) is in `harness/control_plane/README.md`. `harness/.env.example` lists every environment variable the harness reads.

### The `harness` command

`harness`, installed beside `helm-kit` by `uv tool install --python 3.12 --editable <clone>`, walks up from the current folder to the nearest one holding `.harness/install.json`, the kit's own record, and runs that project's own `harness/bin/harness` with the same arguments. Two projects each run their own copy, nothing is written to a shell profile, and it works inside a Claude Code session. A folder that was reached through a link counts as the folder the link leads to. Outside any installed project it exits 2: `harness: no installed project contains <folder>; install Helm into a project with: helm-kit install --project <project>, or run harness inside an installed project`. When the project's own command cannot be run (it is missing, not executable, empty, or a directory) it exits 2 and never looks for another project: `harness: <project>/harness/bin/harness is missing or cannot be run, although <project> is an installed project; put it back with: git -C <project>/harness checkout -- bin/harness` (the path is quoted for the shell when it needs it). A current folder that was removed, as a terminal sitting in `harness/` is when uninstall runs, exits 2 too: `harness: the current folder no longer exists, so there is no project to look for; change to a folder that exists and run harness again`. A folder whose `.harness/` cannot be searched ends the walk with the first refusal; the project above it does not run in its place.

That `git -C … checkout` line cannot help when `harness/` itself is missing or is no longer a git repository of its own. `status`, `upgrade`, `rollback` and `uninstall` then refuse with `<project>/harness is not a git repository of its own …` and print the `git clone` that puts the installed release back (see "When they refuse" under "Upgrade, rollback, uninstall, status"); `install` refuses because `.harness/` exists. To start over instead, move `.harness/` and what is left of `harness/` out of the project, take the kit's own entries out of the settings file install wrote (`extraKnownMarketplaces.helm`, `enabledPlugins.helm@helm`, and the hook commands, which a second install would add again beside the old ones), and run `helm-kit install` again; the memory folder is kept.

If uv's tool folder (`~/.local/bin`, or the folder `UV_TOOL_BIN_DIR` names; `uv tool dir --bin` prints it) already holds another program named `harness`, `uv tool install` stops with ``error: Executable already exists: harness (use `--force` to overwrite)`` and leaves that program as it was. `--force` would replace it, so rename or remove it first. A `harness` in another folder on `PATH` does not stop the install; `PATH`'s order then decides which `harness` runs, and `command -v harness` shows which one.

### Developing helm-kit itself

The same three commands, with your clone as the project: `helm-kit install --project ~/helm-kit --scope local`. The committed `.claude/settings.json` and `.mcp.json` carry what everyone who develops helm-kit shares (the context7 plugin, the GitHub MCP server); Helm arrives through install, in `.claude/settings.local.json`, which this repository's `.gitignore` leaves out of git.

## Upgrade, rollback, uninstall, status

Each of these needs `--project <path>`. It is never taken from the current folder. An empty `--project ""` is refused the same way. `./helm-kit` in the clone runs each of them the same way. To bring a project a newer release, run `git pull` in the clone, then `helm-kit upgrade --project <path>`. Before `helm-kit upgrade` to a release that runs the Control Plane in Docker or that wires ask rules, update the kit clone first (`git -C <kit clone> pull`). An older helm-kit requires `control_plane/src/harness_control_plane/serve_check.py` in every release, so it refuses a Docker release with "release <tag> has no …serve_check.py"; and it does not know the ask rules, so it refuses a release that wires them with `release <tag>: kit/wiring.template.json must be one object with "hooks"…`. Neither line says to pull.

| Command | Use it when |
|---|---|
| `helm-kit upgrade --project <path> [--to <tag>] [--expect <commit>]` | A newer release exists and the project should get it. |
| `helm-kit rollback --project <path>` | The last upgrade went wrong. It swaps the installed and the previous release, so it returns to the release before that upgrade; a second rollback goes forward again. |
| `helm-kit uninstall --project <path>` | The project should no longer use the kit. It removes `harness/`, `.harness/`, the kit's hook entries, plugin entries and ask rules from the settings file, the marketplace entry in each Claude profile, and the exclude lines. The memory stays. When it cannot remove a folder, it stops with exit 1: `uninstall stopped: [Errno 13] Permission denied: '<folder>'` and `fix that file, then run helm-kit uninstall again`. By then the settings and profile entries are out and part of `harness/` may be gone, its `.git` included; if the second run is refused because `harness/` is not a git repository of its own, delete what is left of `harness/` and `.harness/` by hand. |
| `helm-kit status --project <path>` | You want to see the installed and the newest release, the previous release, the profile, the memory, edited and untracked files in `harness/`, which settings file the plugin is registered in, and whether the project loads Helm. It writes nothing and needs only `git`. |

Upgrade and rollback print the steps that apply to a project that is already installed, in this order: `tools`, `release` (`<tag> checked out in harness/`), `hooks`, `skills`, `memory` (`STANDARD files as in <tag>`), `packages`, `codex` when the project has the Codex adapter, and `doctor` (`<after> problem(s), <before> before`). Then upgrade prints `upgrade done: <old tag> → <new tag>` and `<project>/harness is at <commit>`; rollback prints the same two with `rollback done`.

Upgrade and rollback run `harness doctor` before and after. If the step fails or doctor finds more problems than before, `harness/` returns to the old commit and the settings entries follow it: `upgrade undone: …`, then `<project>/harness is back at <tag> (<commit>)`, or, when the undo could not put everything back, `the undo could not put everything back:` and one line for each part it could not. Before those lines, a `✗` line for the failed step with the reason and a `↩ undo          harness/ is back at <tag>` line are printed. The memory's STANDARD files are put back by a commit of their own, so when the release changed the STANDARD files and the command stopped after its `memory` step, the memory's history may keep the upgrade's commit and the undo's; when the release did not change them, neither commit is made.

### When they refuse

- `helm-kit <command> needs --project <path>; …`: add `--project`.
- `<path> starts with ~ and a user name this machine does not know, so it names no folder; write the path in full, or start it with ~/ for your own home folder`: `--project` began with `~name` for a user this machine has no home for. Write the path in full, or start it with `~/`.
- `<project> has no install record (.harness/install.json); helm-kit install creates one`: the folder is not installed.
- `<project>/.harness/install.json was not written by this helm-kit (it reads schema_version 1); use the helm-kit that wrote it`: the record has another schema version, a key this helm-kit does not write, or a value of the wrong type, such as a number where a tag belongs. Run the helm-kit that wrote it.
- `<project>/.harness/install.json names '<file>' as its settings file, which is not one the kit writes (.claude/settings.local.json, .claude/settings.json); the kit removes nothing through this record until that entry is corrected`: correct that entry of `.harness/install.json`, then run the command again.
- `<project>/.harness/install.json lists '<key>' under settings_values, which is not a settings key the kit writes (autoCompactWindow, precomputeCompactionEnabled); the kit removes nothing through this record until that entry is corrected`: the record asks the kit to take a key out of the settings file that the kit never wrote there, so uninstall would delete the owner's own setting. Correct that entry of `.harness/install.json`, then run the command again.
- `<project>/.harness/install.json lists '<file>' under <list>, whose folder resolves through a link to <folder>, outside the project; the kit removes nothing through this record until that entry or that link is corrected`: a folder on the way to that entry is a link out of the project. A record that names no settings file is checked for `.claude/settings.local.json`, the one the kit then uses. Correct that entry of `.harness/install.json`, or remove the link, then run the command again.
- `<project>/.harness/project.json names no owner; add "owner": "human:<name>" to it`: write the project's owner into that file.
- `<project>/harness has edited files: … Bring them back to the release with: git -C <project>/harness checkout -f <tag>`: run that line. Upgrade, rollback and uninstall refuse while `harness/` differs from its release.
- `<project>/harness is not a git repository of its own (…), so helm-kit runs no git command in it; move what is left of it out of the project, then put the installed release back with: git clone --branch <tag> <clone> <project>/harness`: `harness/` is missing, or lost its `.git`, so git run there would act on the repository around it, your project's own. Inside the brackets is `git there answers for <folder>` or git's own `fatal:` line. Status, upgrade, rollback and uninstall refuse it before any other git command; the paths are quoted for the shell when they need it. Move what is left of `harness/` out of the project, run the printed `git clone`, then run the command again. `harness/.venv` comes back with the next upgrade or rollback, or at once with `cd <project>/harness && uv sync --locked`.
- `<project>/harness has untracked files: …`: they are not the kit's. Move them out of `harness/` or delete them. Files the release's own `.gitignore` ignores are not counted, because git leaves them out of its status, so a `.DS_Store` the Finder left in `harness/` refuses nothing.
- `<tag> is older than the installed <tag>; helm-kit rollback is the way back` (upgrade): an upgrade never goes back.
- `<project> has no earlier release recorded; rollback follows an upgrade` (rollback).
- `harness doctor does not run in <project>, so there is no baseline: …` (upgrade, rollback): fix the project until `harness/bin/harness doctor` runs.
- `uv refuses release <tag>: …` (upgrade, rollback): the uv on PATH is outside the versions the release it would move to accepts (for a rollback, the earlier release). Install a uv in that range, or, for an upgrade, choose another release with `--to`; when the range is in your own `uv.toml`, edit that file. A rollback takes no `--to`. Nothing was changed.

`<project> is already at <tag>` is not a refusal: there was nothing to do. When `.harness/project.json` asks for another auto-compact switch or point than the project has, upgrade at the installed release applies it instead and says `<project> is already at <tag> (<commit>); .harness/project.json applied: auto-compact on` (or `off`); a step that fails is undone and exit 1 says so (`the settings file and the install record are as they were`). When `harness/.venv/bin/python` is missing or cannot start, upgrade at the installed release removes `harness/.venv` and runs `uv sync --locked` again (the `packages` line), and closes with `<project> is already at <tag> (<commit>); harness/.venv was unusable and is rebuilt`, after the auto-compact fact when both applied; an upgrade to another release and a rollback do the same first, at the installed release, when `harness doctor` cannot give its baseline. When uv fails, exit 1 says `harness/.venv is still unusable`, and the install record, the settings file and the release are as they were; when the rebuild succeeds and `harness doctor` still gives no baseline, exit 1 (not the refusal's 2, because `harness/.venv` was written) says `harness/.venv was rebuilt at the installed release; nothing else was written`; a `harness/.venv` that is a link is not removed.

## Auto-compact after handoff

Long sessions (Helm and every module lead) get past a full context without anyone typing `/compact`. The cycle, step by step:

- At **600,000** tokens the Stop hook asks the session for its handoff, as before.
- The session compacts itself at the **compaction point**, **620,000** by default. Claude Code compacts 33,000 tokens below the window it is given, so the kit writes `autoCompactWindow` = point + 33,000 (**653,000**) into the settings file it manages, with the gate's hook group, as one unit, and records all three in `.harness/install.json`. Beside it goes `precomputeCompactionEnabled: false`, an undocumented Claude Code setting (read in its code, not in its documentation): it keeps a summary that Claude Code prepares early from carrying a compaction past the gate. It has not been seen to do anything yet, and is written as a safeguard.
- A PreCompact hook (matcher `auto`, `harness/hooks/compaction_gate.py`) blocks an automatic compaction, exit 2, until a handoff of this session exists that was written after the context passed 600,000: a Write or Edit of `<project>/tmp/<ticket|slug>/HANDOFF-<slug>-<YYYY-MM-DD>.md` whose first line holds the session's full id. It tells the session so on stderr. A manual `/compact` and a sub-agent's compaction are never blocked, and the hook fails open: any fault lets the compaction through, so no session is stuck behind it.
- At **660,000** tokens the compaction goes through without a handoff and is logged in `<state>/compaction/forced.jsonl`. So is a compaction that went through within 33,000 tokens under the soft limit (a sign that Claude Code now compacts earlier than the kit expects), idle compactions excepted.
- A second automatic attempt that finds no new usage point since the last block (after a 0.3 s re-read of the transcript) goes through too, and is logged, so a session is never left retrying for ever.
- Every compaction the gate lets through prints instructions for the summary: the handoff path (or that there is none, and why), the loop or skill in progress and whether this session's loop is stopped and by whom, for Helm the leads that stopped their loops and what each waits on, the open pull requests, the sub-agents still running and the next step. They never hold the handoff's own text.
- If a compaction was blocked, the Stop hook repeats the reason at the end of the turn until a handoff counts, for up to 30 minutes after the block, because the reason of a blocked automatic compaction may never reach the model.
- After the compaction, the SessionStart hook (source `compact`) tells the session, once and within 30 minutes, to read its handoff in full and continue its loop without asking you, and, if it was in a loop, to keep that loop self-paced by scheduling its next wakeup unless the loop was stopped before the compaction. Helm is sent to the `compaction` segment of its ritual first, any other main thread to the `team-start` skill in resume mode. A main thread that is not Helm is also reminded of its role when its context was reopened or cut without those lines: on `--resume`, after `/clear`, and after a compaction with no resume lines (a manual `/compact`, or auto-compact turned off). It reads `If you lead a module, you still do: before any other work, run the helm:team-start skill for that module, then the helm:ask-desk skill.`

Set the compaction point at install: `helm-kit install --compaction-point-tokens 640000`, or answer the question (`Compaction point in tokens [620,000]:`). It must be above 600,000 and below 660,000 (600,001 to 659,999); anything else is refused before anything is written. It is stored as `"auto_compact": {"compaction_point_tokens": 640000}` in `.harness/project.json`. To widen the numbers, install at the default, edit the block (`soft_limit_tokens`, `compaction_point_tokens`, `ceiling_tokens`; `0 < soft < point < ceiling`, and the point plus 33,000 at least 100,000) and run `helm-kit upgrade`. `upgrade` and `rollback` never ask.

Turn it off per project with `"auto_compact": {"enabled": false}` in `.harness/project.json`, then run `helm-kit upgrade`: it removes the gate group, `autoCompactWindow` and `precomputeCompactionEnabled` together, so a project never has the window without its gate. Until that run, `harness doctor` says the switch is pending. Turning it on again, or changing the numbers, is the same edit and run. `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, `--autocompact` and managed settings override the window; doctor warns when the variable is set.

`harness doctor` says one `NOTE auto-compact on: handoff asked at <soft>, compaction at <point> (window <window>), ceiling <ceiling> tokens, precomputed summaries off (…)` or `NOTE auto-compact off`. It warns when the project file and the wired settings disagree: `the project file says auto-compact is <on|off>, but the wired settings file <lacks|still holds> the unit; run helm-kit upgrade, which applies .harness/project.json at the installed release`, or `the wired settings file sets autoCompactWindow <found>, but the project file's compaction point <point> asks for <window>; run helm-kit upgrade, …`. It reports a missing gate file as a problem (the compaction would go through with no gate) and `auto-compact state folder cannot be written: <folder> is not writable|is not a folder, so the gate lets every compaction through without waiting for a handoff; <fix>` as another. It warns `CLAUDE_CODE_AUTO_COMPACT_WINDOW is set, so it overrides the window for sessions started from this shell; unset it where your shell sets it`. And it warns once for every compaction of the last 7 days that went through without a handoff or inside 33,000 tokens of the soft limit: `auto-compact: session <id> at <time> compacted without a handoff at <tokens> tokens, the <ceiling> ceiling` (or `…, after a second attempt found no new usage point`, or `compacted at <tokens> tokens, within 33,000 below the soft limit, so Claude Code may compact earlier than the kit expects`); a log it cannot read is `auto-compact: the forced-compaction log could not be read: <error>`, and a line with an id or a number that is not one is skipped. The hooks keep one record per session in `<state>/compaction/` and an append-only `forced.jsonl` there; AUDIT.md lists them.

## Assumptions and failure modes

The kit and the harness assume the tools below. For each one, this section says who needs it, what fails without it, and what you see. `helm-kit` checks most of them before it writes. A tool can also go missing later, so the second column of each table says what a project shows then.

In the messages, `<project>` is the project folder, `<memory>` is its memory folder and `<file>` is a path. A line marked *(not reproduced)* comes from the code. A line marked *(seen in the change's own proof run)* or *(seen in the change's review probes)* was seen in a test memory of the secret-scan change. A line marked *(probed with uv alone)* has uv's own words in it, seen by running uv by itself in a scratch folder; the sentences the kit adds to them come from the code. The other lines were seen in a test project.

### Operating system and shell tools

The harness was built on macOS. What is tested on which system is in "Current limits" at the top of this page.

| Assumption | Where it shows |
|---|---|
| `/bin/sh` | `harness/bin/harness` and `harness/bin/harness-web` are `sh` scripts. Each hook entry in the project's settings file is one `sh` command. |
| `/bin/zsh` | The intake launcher `harness/core/skills/intake/bin/intake` is a `zsh` script. |
| `grep`, `tr`, `mkdir`, `printf`, `dirname` | The hook entries and the two launchers call them. |
| `sed`, `cksum`, `cut`, `id`, `git` and `docker` | `harness/bin/harness-web` calls them as well, and reads the project file on `harness/.venv`'s Python. |
| File locks of the `fcntl` kind | The CLI and the Stop hook lock `<memory>/.lock` with `flock` from Python's `fcntl` module. |
| `git` in `/usr/bin`, `/bin` or `/opt/homebrew/bin` | The control plane starts the CLI with that fixed `PATH`. A `git` in another folder is not found for a control-plane write. The CLI then acts as in "git is not on PATH" below. |

| Case | What you see |
|---|---|
| `harness web` or `harness web unlock`, and `docker` is not on PATH | `<project>/harness/bin/harness-web: line <n>: docker: command not found`, exit 127; `harness web` prints its two address lines and makes the state folder first. Install Docker Desktop or Docker Engine with its compose plugin. |
| A control-plane write, and `git` is in none of `/usr/bin`, `/bin` and `/opt/homebrew/bin` | The CLI that the pane starts prints `harness: warning: record <id> written but not committed: git is not installed or not on PATH`, exit 0. The record file is on disk. It is not committed. *(not reproduced through the pane)* |

### Python

| Who | Needs |
|---|---|
| This repository | Python 3.12, pinned in `.python-version` and `pyproject.toml`; `uv sync --group dev` makes the `.venv/` that `./helm-kit` and the tests run on |
| `helm-kit` itself | Python 3.12 or newer |
| The `harness` CLI | `harness/.venv`, the project's one environment, which `uv sync --locked` builds; no `python3` on PATH is started |
| The hooks | `harness/.venv`, as the CLI |
| The control plane | Python 3.12 in its API image, which `harness web` builds; it does not run from `harness/.venv` |
| Intake | Python 3.12 or newer, in `harness/.venv`, the one environment install makes |

| Case | What you see |
|---|---|
| `./helm-kit`, and this folder's `.venv/` is built for a Python older than 3.12 | `helm-kit needs Python 3.12 or newer; this is <version>`, as its `pyvenv.cfg` writes the version; exit 1 *(reproduced with a `.venv/` made by Python 3.9's `python -m venv`, which prints `this is 3.9.6`)* |
| `./helm-kit`, with no `.venv/`, one whose `pyvenv.cfg` names no version, or one that lacks the tool's libraries or holds them without a name the tool imports | Refused, exit 2: `helm-kit runs on this clone's own Python environment, <clone>/.venv, <problem>; build it with: uv sync --group dev --project <clone>`, where `<problem>` is `which is missing or has no bin/python that can be started`, `whose pyvenv.cfg names no Python version` or `which cannot import <library>` |
| `HELM_KIT_RELAUNCHED` is set in your shell | Refused, exit 2: `helm-kit is not running on this clone's own Python environment, <clone>/.venv, although HELM_KIT_RELAUNCHED says it already restarted there (this run's python is <python>); unset HELM_KIT_RELAUNCHED if your shell sets it, or else rebuild the environment with: uv sync --group dev --project <clone>`. Fix: unset it. The launcher sets the marker itself when it restarts into the environment, and removes it from the environment of what it runs, so it restarts at most once. |
| Install, upgrade or rollback: no `python3` on PATH | Refused, exit 2: `python3 is not on PATH; install Python 3.12 or newer, for example: brew install python` *(not reproduced)* |
| Install, upgrade or rollback: `python3` is older than 3.12 | Refused, exit 2: `python3 on PATH is 3.x; the harness needs 3.12 or newer; …` *(not reproduced)* |
| Later: `harness/.venv/bin/python` is missing, a dangling link or a folder, any `harness` command | `refused: <project>/harness/.venv/bin/python is missing or cannot be started, so no harness command can run; run helm-kit upgrade in a terminal, which rebuilds harness/.venv`, exit 1, nothing written. `harness web` stops the same way before Docker compose starts: `harness web: <project>/harness/.venv/bin/python is missing or cannot be started, so the project file cannot be read; run helm-kit upgrade in a terminal, which rebuilds harness/.venv`, exit 1. |
| Later: `harness/.venv/bin/python` is missing, a dangling link or a folder, an agent reads or edits a file | Every Read, Write and Edit is blocked: `BLOCKED: the harness environment cannot start, so the security hook cannot run: <project>/harness/.venv/bin/python; run helm-kit upgrade in a terminal, which rebuilds it. Read, Write and Edit stay blocked until it is fixed.` A hook that starts and then fails blocks the same way, with `BLOCKED: security hook failed with exit <n>: <file>; if its python cannot start, run helm-kit upgrade in a terminal, which rebuilds harness/.venv.` |
| Later: `harness/.venv/bin/python` is missing, a dangling link or a folder, session start | A warning that starts `SESSION START FAILED: the harness environment cannot start: <project>/harness/.venv/bin/python; run helm-kit upgrade in a terminal, which rebuilds it.` The session starts without Helm's start context: no session id, principles, open questions or helm-ritual reminder. |
| Later: `harness/.venv/bin/python` is missing, a dangling link or a folder, the memory guard | Every Write, Edit and Bash call is blocked: `BLOCKED: the harness environment cannot start, so the memory guard cannot run: <project>/harness/.venv/bin/python; run helm-kit upgrade in a terminal, which rebuilds it. Write, Edit and Bash stay blocked until it is fixed.`, exit 2. A guard that starts and then exits with an error blocks the same way, naming the exit code. |
| Later: `harness/.venv/bin/python` is missing, a dangling link or a folder, any other hook | Once per session for each hook: `WARNING: the harness environment cannot start, check skipped: <file>. Run helm-kit upgrade in a terminal, which rebuilds <project>/harness/.venv/bin/python.` The check does not run, and the Stop hook does not commit the session's prose. |

No row leaves the write guard off: with no usable `harness/.venv`, the guard and the env-file blocker block the call, and `helm-kit upgrade` rebuilds the environment.

### uv

`uv` makes and runs the harness's one Python environment, `harness/.venv`, from the release's `pyproject.toml` and `uv.lock`. That `pyproject.toml` asks for `uv` 0.13.3 or newer, below 0.15.

| Case | What you see |
|---|---|
| Install, upgrade or rollback: no `uv` on PATH | Refused, exit 2: `uv is not on PATH; install uv: https://docs.astral.sh/uv/getting-started/installation/` *(not reproduced)* |
| Install: `uv sync --locked` fails in `harness/` | `install failed: step 'packages' failed: uv sync --locked failed in <project>/harness, installing the groups control-pane, intake: error: <uv's error line>`, then `<project> is as it was before the install`. With no network and nothing cached, uv's line names the package, for example ``error: Failed to download `claude-agent-sdk==0.2.182` ``, and one line starting `- ` follows it: `uv could not download a package the release needs: <uv's cause>; run the command again once that download can succeed`, where `<uv's cause>` is uv's last `cause:` line as uv printed it, for example `Connection refused (os error 61)` *(probed with uv alone)* |
| Upgrade or rollback: `uv sync --locked` fails | `upgrade undone: step 'packages' failed: …` (or `rollback undone: …`), then `<project>/harness is back at <tag> (<commit>)`. If the undo's own sync fails too, `the undo could not put everything back:` stands in place of the `is back at` line, and this line follows it: `uv could not rebuild the Python environment of <project>/harness for <tag> while undoing (…); the harness command, the hooks and intake run on that environment, which still holds what it held before the undo, and the Control Plane does not use it; rebuild it once the cause above is fixed: cd <project>/harness && uv sync --locked` (the folder is quoted for the shell when it needs it) *(not reproduced)* |
| Upgrade or rollback with no network, to a release whose `pyproject.toml` differs from the installed one | Every move syncs, and this one rebuilds the editable install: uv asks pypi.org for hatchling, the build backend, once its cached answer is about ten minutes old. The move fails with ``… error: Failed to build `helm-kit @ file://<project>/harness` ``, then one line starting `- `: `uv could not download a package the release needs: <uv's cause>; run the command again once that download can succeed`. It is undone, usually with the undo line of the row above, because going back rewrites `pyproject.toml` too. The environment is left as it was and still imports. Run the command again with the network on. *(probed with uv alone)* |
| Install, upgrade or rollback: `uv` is outside the versions the release accepts | Refused before anything is written, exit 2: ``uv refuses release <tag>: Required uv version `>=0.13.3, <0.15` does not match the running version `<yours>`; [tool.uv] required-version, in the release's pyproject.toml or in a uv.toml of yours, names the uv versions it accepts, so install a uv in that range, or, where the command takes --to, choose another release, then run the command again; uv self update helps only when this uv is too old``. helm-kit asks uv itself, in a temporary folder that holds only the release's `pyproject.toml` (for a rollback, the earlier release's), and refuses only when uv's answer carries `Required uv version`. Any other failure of that question (a `uv.toml` that is not TOML, `UV_FROZEN=1`, a dynamic version) is left to the sync, which reports it as before. *(probed with uv alone, and through a test that runs the real uv)* |
| Install, upgrade or rollback: uv refuses the lock (``… but `--locked` was provided``) | ``… error: The lockfile at `uv.lock` needs to be updated, but `--locked` was provided``, then three lines starting `- `: `uv found no lock that matches: this release's uv.lock is missing or disagrees with its pyproject.toml, or a uv workspace in a folder above harness/ claims it as a member`, `do not run uv lock in harness/, whatever uv suggests, because the lock belongs to the release, and under a claiming workspace it would install the harness into that workspace's environment` and `add exclude = ["harness"] to that workspace's [tool.uv.workspace], or choose another release`. Do not follow uv's hint to run `uv lock`: the lock belongs to the release. Choose another release, or see the next row. *(probed with uv alone)* |
| Install, upgrade or rollback: the project is itself a uv workspace whose `members` match `harness` (for example `members = ["*"]` in its `pyproject.toml`) | Install, upgrade and rollback go on: the release's `pyproject.toml` declares its own `[tool.uv.workspace]`, so uv installs into `harness/.venv` and your workspace cannot take it. Your own `uv lock`, `uv sync` or `uv run` in the project then stops, and what it prints depends on `members`. With `members = ["harness"]` it is ``error: Nested workspaces are not supported, but workspace member has a `tool.uv.workspace` table: <project>/harness``: add `exclude = ["harness"]` to the `[tool.uv.workspace]` table of your `pyproject.toml`. With a glob that also matches the memory folder (such as `["*"]` or `["h*"]`), it is ``error: Workspace member `<project>/helm-memory` is missing a `pyproject.toml` (matches: `<your glob>`)``, because the memory folder is not a member either, and `exclude = ["harness"]` alone leaves that same error: exclude both, `exclude = ["harness", "helm-memory"]`, naming the memory folder (`helm-memory` unless you chose another name). `harness/` is helm-kit's copy of a release and never a member of your workspace. *(probed with uv alone)* |
| Install, upgrade or rollback: the release's `pyproject.toml` has no list in `[tool.uv] default-groups`, or cannot be read | Install, upgrade and rollback refuse it before writing anything (exit 2), with `release <tag>: pyproject.toml names no list of groups in [tool.uv] default-groups (it holds …), so helm-kit cannot tell which packages a project gets; the release must list them there by name`, or `… cannot be read, so this release declares no Python environment: …`. Choose another release. |
| Later: no `uv` on PATH and none at `~/.local/bin/uv`, an intake run | `intake: uv not found on PATH or at ~/.local/bin/uv`, exit 127 |

- `harness web` does not use `uv`: the Control Plane runs in Docker.
- Install makes `harness/.venv` with the groups the release's `pyproject.toml` lists in `[tool.uv] default-groups` (`control-pane` and `intake`). The harness command, the hooks and intake run from it; the control plane runs from its API image instead. The `dev` group, the test tools, never reaches a project.
- Without `uv`, the CLI, the hooks, the records and the Control Plane still work. Only intake stops.

### jq

The hook entries read their input with `jq`. The hook programs themselves do not need it.

| Case | What you see |
|---|---|
| Install, upgrade or rollback: no `jq` on PATH | Refused, exit 2: `jq is not on PATH; install jq, for example: brew install jq (the hook commands read their input with it)` *(not reproduced)* |
| Later: no `jq`, a hook file is missing | The warning `WARNING: hook file missing, check skipped: <file>. …` comes on every tool call, not once per session. |
| Later: no `jq`, two live sessions share a name | The session-start warning about the shared name is not shown *(not reproduced)* |

### git

| Who | Needs |
|---|---|
| Every `helm-kit` command | `git` on PATH |
| The `harness` CLI and the Stop hook | `git` 2.36 or newer, a memory repo on branch `main`, and `user.name` and `user.email` for that repo |

| Case | What you see |
|---|---|
| A `helm-kit` command: no `git` on PATH | Refused, exit 2: `git is not on PATH; install the Xcode command line tools (xcode-select --install) or git from https://git-scm.com` *(not reproduced)* |
| Install: git has no identity for the new memory | The install stops and is undone. The reason starts `git has no user.name and no user.email for the new memory repo <memory>.` *(not reproduced)* |
| Later: `git` is not on PATH, `harness doctor` | `PROBLEM memory not committed: git is not installed or not on PATH`, exit 1 |
| Later: `git` is not on PATH, a write command | `harness: warning: record <id> written but not committed: git is not installed or not on PATH`, exit 0. The record file is on disk. It is not committed. |
| Later: the memory repo is not on `main`, a write command | `harness: warning: record <id> written but not committed: <memory> is on <branch>, not main`, exit 0 |
| Later: the memory repo has no `user.name` or `user.email`, a write command | `harness: error: record <id> is written at <file> but NOT committed: git refused the commit: <git's reason>. Do not rerun this command (that makes a second record); fix the cause and commit the file, or ask the lead.`, exit 3 |
| The same, `harness doctor` | `PROBLEM memory repo <memory>: user.name is not set, so commits will fail`, the same line for `user.email`, and `PROBLEM memory repo <memory> has uncommitted changes: …` |
| Later: a git call takes more than 30 seconds | The commit counts as failed: `git <command> timed out after 30s` in the warning. `HARNESS_GIT_TIMEOUT_SECONDS` changes the limit. *(not reproduced)* |
| Later: `git` is older than 2.36 | The CLI uses `git hook run` to find out why a commit failed. An older `git` does not have that command. The CLI then reports each failed commit as a refusal by the pre-commit hook and says the record may hold a secret, whatever the real cause. *(not reproduced)* |
| The memory folder is missing | `PROBLEM memory repo <folder> not found (set HARNESS_MEMORY_ROOT to use another)`, exit 1 |
| A digest file is not UTF-8 or cannot be opened, or a `features` list in `roadmap.json` holds an item that is not an object, `harness doctor` | `PROBLEM digest/<day>.md: <reason>`, or `PROBLEM module <m>: modules/<m>/roadmap.json has an item in features that is not a JSON object; fix it by hand first`, exit 1. Doctor goes on with its other checks. |
| After an upgrade, `harness doctor` while `decisions/INDEX.md` still holds each decision's whole Decision section | `WARNING decisions/INDEX.md shows an older wording of its last column; the next decide, recategorise or verdict rewrites it`. It is not a problem: the `<n> problem(s)` line does not count it, so the upgrade's `doctor` step passes. The next `harness decide`, `recategorise` or `verdict` that writes the index rewrites every row with the decision's title, cut to 350 characters. A row whose id, date, modules, category or status disagrees with the decision files is still `PROBLEM decisions/INDEX.md is out of step with the decision files (run any decide, or fix by hand)` |
| A `harness` command that writes a new record (`ask`, `decide`, `recategorise`, `escalate`, `act`, `evidence`, `feature … --add`, `verdict … no:` or `clarify:`), run without `--bottom-line`, or with one that does not fit | `refused: --bottom-line is missing, and this command writes a new record; give 1 to 3 sentences of at most 300 characters …`, exit 1, nothing written. A text that does not fit is named the same way, on these commands and on a question's or a feature's update: `is empty`, `has no words`, `is <n> characters` or `has <n> sentences`. `verdict … ok` writes no new decision and refuses the flag: `` `ok` writes no new decision, so it takes no --bottom-line; drop it `` |
| After an upgrade, `harness doctor` while open records have no bottom line | `WARNING module <m>: open questions with no bottom line: <ids>; give each one with harness ask <m> <Q-id> --question "<its text>" --bottom-line "…"`, and lines of the same form for held questions, features neither done nor retired, and open escalations. It is not a problem: the `<n> problem(s)` line does not count it, so the upgrade's `doctor` step passes. A lead clears it for open questions and features by giving each its bottom line once; held questions and open escalations clear when the owner settles them; closed records are left as they are. |
| `helm-kit rollback` to a release before this one, after a `decide`, `recategorise` or `verdict` wrote `decisions/INDEX.md` with this one | Exit 1: `rollback undone: step 'doctor' failed: harness doctor reports <n+1> problem(s), <n> before`, then `<project>/harness is back at <tag> (<commit>)`. The earlier release's doctor reads the short titles as an index out of step, so the project stays on this release. The way back *(not reproduced)*: 1. `git -C <project>/harness checkout -f <earlier tag>`; 2. run the `decide`, `recategorise` or `verdict` you need next, which rewrites the index in that release's form; 3. `git -C <project>/harness checkout -f <this tag>`; 4. `helm-kit rollback`. Step 2 runs the earlier release's code on a `harness/.venv` synced for this release, and it needs a real decision write |

In each "later" case the record is not lost. Fix the cause, then commit the file that the message names. Do not run the write command again: that makes a second record.

### Commit signing

Who needs it: only a user whose git config turns signing on. Helm has no signing check of its own: where your key lives (an SSH agent, a password manager's vault, a GPG key or a key file) is git's business, and git reports a signing failure itself.

The harness passes no signing option to git. Git signs a commit when your git config says so (`commit.gpgSign`, `gpg.format`, `user.signingKey`).

| Case | What you see |
|---|---|
| Signing is on in the git config and the key cannot be used, a write command | The same `harness: error: … NOT committed: git refused the commit: …` line as above, exit 3. With a missing SSH key file, git's reason was `fatal: failed to write commit object` (git 2.56.0). |
| The same, when a session stops | The Stop hook blocks the stop once. Its message says `the commit was refused, most likely by the pre-commit (gitleaks) hook`, then git's own lines. The first part is a guess by the hook; read git's lines for the real cause. *(not reproduced)* |

- The Stop hook's message expects the secret scan that "gitleaks" below describes. A memory that existed before the install has that scan only if someone added it.

### gitleaks

Every commit to a memory that `helm-kit install` creates runs `gitleaks` first, through the memory's pre-commit hook `<memory>/.git/hooks/pre-commit`. The rules are in `<memory>/.gitleaks.toml`: gitleaks' own default rules, a rule for AWS S3 pre-signed URLs and a rule for a password written next to its key. The hook needs gitleaks 8.20 or newer and git 2.31 or newer. It was checked with gitleaks 8.30.1 and git 2.56.0.

| Who | Needs |
|---|---|
| `helm-kit install` that creates a memory | `gitleaks` on PATH, checked before anything is written *(not reproduced)* |
| `helm-kit install` onto an existing memory, upgrade, rollback | Nothing. Without `gitleaks` they print a warning. *(not reproduced)* |
| Every commit to `<memory>`: the `harness` CLI, the Stop hook, a person | `gitleaks` 8.20 or newer on PATH, and git 2.31 or newer. Without `gitleaks`, a commit is refused *(seen in the change's own proof run)*; the two minimum versions are the change's own *(not reproduced)*. |

In a hook message, `<memory>` is the name of the memory folder. In a `helm-kit` line, it is the full path.

| Case | What you see |
|---|---|
| Install that creates a memory, no `gitleaks` on PATH | Refused, exit 2: `gitleaks is not on PATH; install gitleaks 8.20 or newer, for example: brew install gitleaks (every commit to the new memory runs it)` *(not reproduced)* |
| Install onto an existing memory, upgrade or rollback, no `gitleaks` on PATH | The command goes on and prints `warning: gitleaks is not on PATH; a memory with the kit's secret scan refuses every commit until it is installed, for example: brew install gitleaks` *(not reproduced)* |
| Install creates the memory | `secret scan: every commit to <memory> runs gitleaks (<memory>/.git/hooks/pre-commit)`. The hook is written after the kit's own first commits. *(not reproduced)* |
| Install creates the memory, and git copied a pre-commit hook or link of yours into it from your template folder | Yours stays as it is: `kept the memory's own pre-commit hook <file>; the kit's secret scan does not run` *(not reproduced)* |
| Your git config sets `core.hooksPath` to another folder | Git never runs the memory's hook. Instead of the `secret scan:` line, install prints `warning: core.hooksPath is <value>, so git does not run <memory>/.git/hooks/pre-commit; commits to <memory> are NOT scanned for secrets. Point the memory back at its own hooks with: git -C <memory> config core.hooksPath <memory>/.git/hooks`. After that command, a commit with a secret is refused. *(seen in the change's own proof run)* |
| Install into a project whose memory already exists | Its hooks stay as they are: `the memory <memory> existed, so helm-kit left its git hooks as they are; add the secret scan with: cp -i <project>/harness/kit/memory-seed/git-hooks/pre-commit <memory>/.git/hooks/pre-commit`. For a linked worktree, the target is the hooks folder of the main repo. The `core.hooksPath` warning follows when it applies. *(not reproduced)* |
| Install of a release that has no secret scan | `this release ships no memory secret scan; commits to <memory> are not scanned` *(not reproduced)* |
| Later: no `gitleaks` on PATH, any commit to `<memory>` | Refused, exit 1: `<memory>: commit refused: gitleaks is not on PATH, so the staged changes cannot be scanned for secrets.` then `Install gitleaks 8.20 or newer (macOS: brew install gitleaks; other systems: https://github.com/gitleaks/gitleaks#installing), then commit again.` *(seen in the change's own proof run)* |
| Later: the staged changes hold a secret | gitleaks prints each finding with the secret shown as `REDACTED`, its rule, file and line, then `leaks found: <n>`. Then, exit 1: `<memory>: commit refused: gitleaks found a secret in the staged changes, or could not scan them (its report is above; the scan needs gitleaks 8.20 or newer).` then `Take the secret out, stage the file again and commit; write where the secret lives (an environment variable, a vault path) instead.` *(seen in the change's own proof run)* |
| Later: the secret's line carries a `gitleaks:allow` comment | Refused in the same way as a secret. The hook ignores such comments. *(seen in the change's own proof run)* |
| Later: colour for the diff forced from the command line: `git -c color.diff=always`, `color.diff` in `GIT_CONFIG_PARAMETERS`, or a git alias that does so | Refused, exit 1: `<memory>: commit refused: git still colours its diff output (color.diff or color.ui "always" from git -c, or a git older than 2.31), so gitleaks cannot read the staged changes.` then `Commit again without that git -c option, or with git 2.31 or newer.` The message also names `color.ui`, but `git -c color.ui=always` is not refused: that commit is scanned as usual. *(seen in the change's own proof run and review probes)* |
| Later: git older than 2.31, and your git config sets `color.diff` or `color.ui` to `always` | The same refusal as the row above *(not reproduced)* |
| Later: gitleaks is older than 8.20 | gitleaks prints its own error. Then every commit is refused with the message `… commit refused: gitleaks found a secret in the staged changes, or could not scan them …` *(not reproduced)* |
| Later: the hook refuses a commit that the `harness` CLI makes | `harness: error: record <id> is written at <file> but NOT committed: the pre-commit hook refused the commit…`, with `the record may contain a secret: <file>` and the advice `remove the flagged text from the file and commit it, or ask the lead.`, exit 3. The record stays on disk. The CLI says the record may contain a secret also when `gitleaks` is only missing: it cannot tell the two causes apart. *(not reproduced)* |
| Upgrade or rollback | The hook is rewritten from the release only while its line 2 starts with `# helm-kit: memory secret scan`. A hook or a link without that line 2 is yours and stays. Uninstall leaves the hook and `.gitleaks.toml`. *(not reproduced)* |

- A `color.ui` or `color.diff` setting of `always` in the repo, global or system git config, and `git -c color.ui=always`, do not weaken the scan. The hook turns colour off for the git calls of gitleaks, and the commit is scanned as usual. *(seen in the change's review probes)*
- Without `<memory>/.gitleaks.toml`, the hook runs gitleaks' default rules, or the file that `GITLEAKS_CONFIG` names. *(not reproduced)*
- The kit's own memory commits (the first commits, the module skeletons, the STANDARD update on upgrade) skip the hook, so an upgrade does not depend on gitleaks. *(not reproduced)*
- With `gitleaks` missing, no record is committed until it is installed. `harness doctor` then reports the uncommitted changes. *(not reproduced)*

Known limits. The scan stops a secret written by accident, not one written on purpose:

- `git commit --no-verify`, an edit of `.gitleaks.toml` that allows everything, or a fake `gitleaks` on PATH that exits 0 lets a secret through. *(seen in the change's review probes)*
- A `.gitleaksignore` in the memory can let a secret through as well. *(not reproduced)*
- A merge with no conflict runs git's `pre-merge-commit` hook, not `pre-commit`, so it is not scanned. *(seen in the change's review probes)* The memory has one branch and makes no merges.
- gitleaks does not scan binary files. It also does not scan a file that git's attributes hide from diffs: a `-diff` rule, or a textconv driver, in `.gitattributes`, in `.git/info/attributes`, or in the file that `core.attributesFile` names. *(seen in the change's review probes)*
- `core.hooksPath` set after install turns the scan off. Only install warns about `core.hooksPath`; upgrade and rollback do not check it again. *(not reproduced)*
- The rules find no signed GCS or Azure SAS URLs, and no database URL with a password in it. *(not reproduced)*

### The connectors that intake needs

Intake runs on the interactive Claude login of the profile. It reads the sources the project declares in the intake skill's `profile.md` (`core/skills/intake/examples/profile.example.md` holds blocks to copy); none is built in, and a run with no source configured exits 2 before any work. A source of kind `mcp` reads through one connector of that login, and the `server` attribute of its `<source>` element must name that connector exactly, as the login lists it, for example `claude.ai Gmail`. A source of kind `local` reads a folder and needs no connector.

| Case | What you see |
|---|---|
| `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY` or `ANTHROPIC_PROFILE` is set | `intake refuses to start: <names> set. Runs use the claude.ai /login credential only; unset these and retry.`, exit 3. No run folder is made. |
| The login does not have the source's connector, or the connector does not connect in 90 seconds | The run ends with exit 1 and `intake <source>: IntakeRunError: <connector name> never connected (last status <status>)`. The status is `absent` when the login has no such connector. `run.json` in the run folder holds the same error. `--connect-timeout` changes the 90 seconds. *(not reproduced)* |
| The run folder already holds `run.json` | Exit 1: `<folder> already holds a run; pick a new --out` *(not reproduced)* |
| `INTAKE_SLACK_CHANNELS` is set | The variable is retired: the run exits 2 and names the `scope` attribute of the source to use instead |

- Intake allows only the read tools that a source's `read` attribute lists, and it denies every other tool.
- With `--source all`, one source that fails does not stop the others. The command then ends with exit 1, and `fanout.json` holds the exit code of each source.

### Starting the Control Plane

`harness web` runs one Control Plane per project, in Docker compose. It prints `Control Plane: http://127.0.0.1:<port>/` and then starts the two containers.

| Case | What you see |
|---|---|
| `harness web` or `harness web unlock` with an argument | Refused before anything starts or is written, exit 2: `harness web: <args> is not an option; harness web and harness web unlock take none (HELM_WEB_PORT and HELM_API_PORT choose the ports)` |
| `<project>/.harness/project.json` cannot be read | Exit 1, before compose runs: `harness web: <the file's sentence>`, the sentence naming the file, as in `ProjectSettingsError: <file>: not valid JSON (…)` |
| git has no identity for the memory | Compose refuses: `git has no user.name for the memory; set it with: git config --global user.name NAME`, or the same for `user.email` |
| A `"`, a `\` or a new line in git's `user.name` or `user.email`, or in the memory's path | The api container's git config holds each inside double quotes, where git drops a `"` and reads a `\` as an escape: `Mira "M" Example` from the global git config commits as `Mira M Example` without a word (a name in the memory's own `.git/config` keeps its quotes: the memory is mounted, so its local config wins), and a `\` before a letter git knows no escape for makes it refuse the config, so every owner write fails. A new line makes git refuse it too, unless a `"` before it closes the quotes: then the lines after it are read as git config of their own, new sections included. *(seen in the change's review probes)* |
| The memory's `.git` is a file, as in a git worktree or a submodule | Only the memory folder is mounted, not the git folder that file names, so git in the api container stops with `fatal: not a git repository`: every owner write fails, and the pane shows no date git would give a feature. |
| A project the kit did not install, with no `.harness/project.json` | Docker refuses to mount it and names `.harness/project.json` |
| A port is taken | Docker refuses to start the stack; choose another with `HELM_WEB_PORT` or `HELM_API_PORT` |
| One container exits while the Control Plane runs | Compose stops the other; the API's last line shows above |
| `harness web unlock` while the stack is down | Docker's `service "api" is not running` |
| `harness web unlock`, and the settings file is not JSON, is JSON but not an object, or holds a value the Control Plane refuses | No code, exit 1: `harness web unlock: the settings file <file> is not JSON (<json's reason>); correct it, or remove it to use the defaults`, or `… is not a JSON object; …`, or `harness web unlock: ` followed by pydantic's list of the refused settings |
| The front end started without its settings, outside `harness web` | `<NAME> is not set; start the Control Plane with harness/bin/harness web` |
| The page's read of memory or of a record gets no answer, or an answer with no problem body (a 5xx from the proxy, for example) | The page keeps what it last read and says `The Control Plane's server is not answering. Showing what was last read.` |
| The record read answers 404, for example at `/decisions/D-T-9999`, or no screen draws the path | The page says `Not found` inside the frame |
| The memory read answers 404 | The page says `The Control Plane has nothing at this address.` |
| The memory read or the record read answers a problem body with another status | The page says `The Control Plane refused this request (<status>).`, with that status |

### The control-plane key

The owner writes in the control plane only with the key `HELM_CONTROL_PLANE_ENCRYPTION_KEY`. It must be at least 32 bytes. Compose's `env_file` reads it from `<project>/.env` into the Control Plane's api container, and into no other; the pane passes it on to `harness owner`.

| Case | What you see |
|---|---|
| No key, or a key under 32 bytes, `harness web` | The pane starts and is read-only. The server log has the line `owner writes off: key missing or too short`. The pages show a line that starts `Read-only. Answering here is off`. *(not reproduced)* |
| No key, `harness web unlock` | `harness web unlock: no owner key: add HELM_CONTROL_PLANE_ENCRYPTION_KEY (32+ bytes) to <project>/.env, then start harness web again`, exit 1 |
| `harness owner` is run by hand, with no proof | Refused: `owner proof missing: HARNESS_OWNER_PROOF is not set; only the control plane, holding the key, runs harness owner` *(not reproduced)* |
| The owner answers with one letter alone, and the question (or the escalation it is bound to) has no option with that letter | Refused before anything is written: `the letter D names no option of E-9201 / Q-billing-9204; it offers A, B: answer with one of those letters, or in words`, or, when no option has a letter, `…; it offers no lettered option: answer in words`. A letter it does offer is written with that option's full text after it, in the decision's title and its Decision section, and the decision's bottom line is made from that choice. |
| A chat turn reaches `harness owner converse` with an input it cannot keep | Refused before anything is written, naming the fix: `the turn on stdin does not match --body-sha256; the pane sends the block it signed`, `--turn-id '<x>' is not 32 lowercase hex characters`, `--title is 121 characters; at most 120`, `no record <id> in the memory; open it in the pane again`, and the like. |
| A chat turn continues a conversation the record does not have, or one that would pass 262 144 bytes | Refused, nothing written: `<id> has no conversation yet; start one with --new`, or `conversations/<id>/<file> would pass 262144 bytes; start a new conversation with --new`. |
| A chat turn is retried and its turn id is already in `HEAD`, in any conversation of the record | Reported written with no records and no commits, nothing new on disk: `Recorded via control plane: this turn on <id> was already written; nothing new was committed`. |
| A chat turn would start a conversation while another writer's change to the record is not committed, or the record changes while the turn is written | Refused, and the other change stays on disk: `<id> has uncommitted changes from another harness write; wait for it to commit, then send the turn again`, or `<id> changed while the turn was being written; send it again`. A turn that continues a conversation is written, and leaves the record alone. |
| The memory's pre-commit check (gitleaks) refuses a chat turn's commit, or the memory is not on `main` | Refused, every file put back: `the memory's pre-commit check refused the commit: <the hook's last line, its advice>; nothing was written`, or `the converse commit failed: <reason>; nothing was written`, where the reason for another branch is `<memory folder> is on <branch>, not main` (the folder's name, not its path). |
| git's index lock is held when a chat turn starts, and does not clear within the git timeout | The turn waits for it (up to `HARNESS_GIT_TIMEOUT_SECONDS`, 30 by default), then refuses, nothing touched: `the memory's git index is locked by another write; send the turn again in a minute`. |
| A chat turn's write is killed after it reached the disk | Every later turn on that record is refused before anything is written: `conversations/<id> holds an unfinished write; run harness doctor and the command it names, then send the turn again`. `harness doctor` lists each leftover with `harness converse-clear <id>`, which takes the bytes out of the working tree and commits nothing. |
| git's commit of a chat turn is cut off by the git timeout after it may have landed (the memory's `HEAD` moved) | Refused, and nothing is put back over the commit: `the converse commit failed: <git's reason>; the memory's head moved, so the turn may be written; send the turn again, and it is reported written with no new commit if it was`. Sending the same turn again finds its turn id in `HEAD` and reports it written, with no records and no commits. |
| A chat turn's commit could end after the time the pane gave the write | Refused before the commit starts, every file put back: `the write ran out of time before its commit; nothing was written; send the turn again`. |
| `harness converse-clear <id>` finds another writer's uncommitted change in the record, or nothing to clear | Refused, nothing touched: `<id> has uncommitted changes from another harness write; wait for it to commit, then run harness converse-clear <id> again`; or `<id> changed while its leftovers were being cleared; run harness converse-clear <id> again`, when the record changes after the command read it, the other change kept; or `no record <id> in the memory; use the id harness doctor names`; or `nothing to clear for <id>`, exit 0. When git's index lock is held it waits for it (up to `HARNESS_GIT_TIMEOUT_SECONDS`, 30 by default), then refuses, nothing touched: `the memory's git index is locked by another write; run harness converse-clear <id> again in a minute`. It never commits. |
| `harness doctor` finds a `Conversations` line in `HEAD` whose file `HEAD` does not hold | A warning, not a problem: `<id>'s Conversations line names <file>, which is not in the memory; it is not repaired in slice 1, and a turn found lost reopens D-T-0190`. It never blocks a turn. A conversation folder whose record is not in the memory, and each leftover of a killed write (with `run harness converse-clear <id>`), are problems. |
| `harness doctor` cannot ask git about one record's conversations (a git call fails or times out) | A problem naming that record, and doctor goes on to the next one: `git could not read the conversations of <id>: <git's reason>; run harness doctor again once git answers, so a leftover is not missed`. A git call that times out is the same problem, with git's timeout as the reason. |
| `harness thread add <id> --text=…` gets a comment it cannot keep | Refused, exit 1, nothing written: `no record <id> in the memory; a history belongs to a question, escalation, decision, feature, evidence record or action`, `<id> cannot be read (<reason>); fix it by hand first`, for a comment on a feature or on an id no record has `modules/<m>/roadmap.json is not valid JSON (<reason>); fix it by hand first` or `modules/<m>/roadmap.json is not a JSON object; fix it by hand first` or `modules/<m>/roadmap.json cannot be read (<reason>); make it readable by the user the harness runs as` (the roadmaps are read in module name order until one holds the id, so a broken one of any module that sorts before the feature's stops the comment, and for an id no record has any broken one does), `the comment is empty; give its words in --text`, `the comment is <n> characters; at most 2000: shorten it or split it into two comments`, `the memory's pre-commit check refused the commit: <the hook's last line, its advice>; nothing was written`, `the comment commit failed: <reason>; nothing was written`, `git could not read <id>'s history: <git's reason>; try again once git answers`, `git failed before the comment was written: <git's line>; nothing was written; send it again once git answers`, or, when the thread is not UTF-8 text or the harness may not read it, `conversations/<id>/thread.jsonl cannot be read (<reason>); make it readable, or restore the file from git history`. |
| A record's thread changes while a comment is being written, or git is cut off by its timeout after the comment's commit may have landed | Refused, exit 1. The first writes nothing and keeps the other line: `conversations/<id>/thread.jsonl changed while the comment was being written; try again`. The second puts nothing back over a commit that may stand: `the comment commit failed: <git's reason>; the memory's head moved, so the comment may be written; read the record's history before you send it again`. Two harness commands on one machine never meet here: the memory lock makes them take turns, and both comments are kept. |
| `harness thread show <id>`, or the control plane's read of the same history, cannot give the page | Refused, exit 1. As in `thread add`: the unknown id, the record, the roadmap or the thread that cannot be read, and git that cannot read the history. Its own: `<id>'s history has <n> page(s); --page <p> is not one of them`, `no entry <entry id> in <id>'s history; read it again from its newest page`, and `conversations/<id>/thread.jsonl holds a line that is not an entry; restore the file from git history`. A record without a history is no refusal: `<id> has no history yet`, exit 0. |
| A comment reached the disk and its commit never landed (the write was killed) | It is not shown, and it stops no chat. `harness doctor` lists the file with the memory's uncommitted changes. The next `harness thread add` on that record writes what `HEAD` holds plus its own line, so the unfinished one is gone: send it again. |
| The owner comments on a record in the control plane (`harness owner comment <id> --turn-id=<32 hex> --text=… --json`, started only by the pane, with the owner proof) | One commit `<module>: <id> comment — <first words>` carrying `Channel: control-pane` and `Rec-Tag: rec:none`; it prints `Recorded via control plane: comment on <id>`. The same turn id again is reported written with no records and no commits: `Recorded via control plane: this comment on <id> was already written; nothing new was committed`. There is no `--dry-run`. When a module's name is so long that the 72-character subject cuts the word `comment` (the name comes twice, in the prefix and in a question's, evidence record's or action's id), `harness pane-log` flags the commit. |
| `harness owner comment` is refused | One JSON line with `refusal` `busy` or `other`. `busy`: `conversations/<id>/thread.jsonl changed while the comment was being written; try again`, and the other writer's line stays. `other`: every refusal of `harness thread add`, a thread with a damaged line, `--turn-id '<x>' is not 32 lowercase hex characters`, and the proof refusals above. Nothing is written, except that `the comment may be written` when git was cut off after its commit may have landed; the same turn id sent again then says whether it was. |
| A feature's status cannot get its line: git cannot say what `HEAD` holds, the thread cannot be read, or its folder takes no write | `harness feature … --status` and `harness owner status` are refused, exit 1, and the status does not move: `git could not read <id>'s history: <git's reason>; try again once git answers`, `conversations/<id>/thread.jsonl cannot be read (<reason>); make it readable, or restore the file from git history`, or `<the system's reason>; the write was rolled back and nothing was changed`. |
| A `harness feature … --status` commit is refused by the pre-commit check, or git times out on it | `roadmap.json` and `conversations/<feature id>/thread.jsonl` stay on disk, uncommitted, and the next write to that `roadmap.json` is refused as a hand edit that says: `a feature's new status is committed with its line: git add conversations/<feature id>/thread.jsonl and commit both files together`. After an uncommitted status change, commit both files together, or undo both, before any other write on that feature: a comment on it starts again from `HEAD` and drops the line. A host write and a pane write on one record do not share a lock across the Docker Desktop VM, so in the same moment they can lose a line, as for `roadmap.json`. |
| The owner moves a feature's status in the control plane (`harness owner status <module> <id> --to=<S> --from=<F>`, started only by the pane, with the owner proof) | One commit `<module>: <id> status — <F> → <S>` carrying `Channel: control-pane`, `Rec-Tag: rec:none` and `Status: <F> → <S>`, from any status to any status, `done` and `retired` included, with no review, evidence or decision. The commit holds `roadmap.json` and the feature's `conversations/<id>/thread.jsonl`, with the line `<F> → <S>`. It prints `Recorded via control plane: <id> <F> → <S>`. Its JSON adds `current_status` (the status after the write; in a preview, the status now) and `refusal` (`""` when written). `--dry-run` writes nothing and previews `<id> <F> → <S>`. |
| `harness owner status` is refused | Nothing is written, except in the head-moved case below, where the commit may stand. With `--json`, every refusal is one JSON line naming the kind in `refusal` (without it, a refusal is `refused: <reason>` on stderr): `stale` with `current_status` the status now and `<id> is <now>, not <F>: it changed after the page showed it; reload and choose again` (the pane sent the same move twice, or someone moved it after the page loaded); otherwise `other`, among them `<id> is already <S>; nothing to change`, `--to '<x>' is not a feature status; use one of pending, in_progress, blocked, done, retired`, `unknown feature <id> in modules/<module>/roadmap.json`, `git failed before the status was written: <git's line>; nothing was written; send it again once git answers`, `modules/<module>/roadmap.json cannot be read: <the system's reason>; make it readable and writable by the user the harness runs as, then send it again`, `modules/<module>/roadmap.json is not valid UTF-8 text (<the decoder's reason>); fix it by hand first`, the hand-edit refusal of every roadmap write, the refusals of a status that cannot get its line, above, `the status commit failed: <reason>; nothing was written`, `the status commit failed: <git's reason>; the memory's head moved, so the status may be written; reload the page to see the status now` (git was cut off by its timeout after the commit may have landed, and the commit stays; its `current_status` is empty, as the status read before the write may be stale), and the proof refusals above. When git could not even report the memory's head after the failed commit, the head counts as moved: if `git -C <memory> log -1` does not show the status commit, the new status is still on disk uncommitted and later roadmap writes are refused as a hand edit, so run `git -C <memory> checkout HEAD -- modules/<module>/roadmap.json` to put the roadmap back (it is staged too, and a plain `checkout --` restores from the index and leaves it), then send the status again; the line left in `conversations/<id>/thread.jsonl` needs nothing: the next write drops it. An argv the parser cannot read (a missing `--to`, an unknown flag) exits 2 with usage text, as for the other owner verbs. |
| `roadmap.json` or the feature's `thread.jsonl` changes while an owner status write is being made (another writer, or a lock not shared across the Docker Desktop VM) | Refused with `refusal` `busy`, nothing written; the other change is kept when it lands before the write is compared, and a hand edit in the instant after the compare and before `git add` can be swept into the owner's commit or overwritten: `modules/<module>/roadmap.json, conversations/<id>/thread.jsonl changed while the status was being written; try again`. |
| A feature the owner set `done` in the control plane has no review or evidence | `harness doctor` reports no problem for it, its iteration counts it done (the iteration's own acceptance still needs `pass` evidence), and `harness complete <module> <id>` prints `status: done` and `done by the owner's status write in the control plane, in place of review and evidence`, exit 0. It counts only while the newest commit that moved the feature's status is that write. Every CLI status change, the owner's and a lead's `harness feature … --status` with or without `--decision`, carries a `Status: <from> → <to>` trailer, and that trailer, not the commit subject, says which commit moved the status last; so a long title, or a long module name and id, that cuts the subject at 72 characters does not hide a status move. The owner's write still needs the word `status` inside its cut subject to count as a pane write: when the module name and the feature id together pass 62 characters it stops counting, and `harness doctor` and `harness pane-log` both flag it. A lead's status move after the owner's write ends it, and so does a newer commit with `Status` and `Record` trailers for the feature that `harness pane-log` flags (one claiming the channel by hand, with no `Rec-Tag: rec:none`). |
| `harness ask <m> … --feature <id> --propose="<text>"` cannot put its items on the feature | Refused, exit 1, nothing written: `--propose goes with a new question; ask a new one for these items`, `--propose needs --feature with one feature id: the feature whose checklist the items would join`, `a risk-accepted or authorization question takes no --propose: a click on an item cannot settle it; ask it without --propose`, `<id> is done, so its checklist takes no change` (or `is retired`), `<id> already holds this text as <AC-id>`, `an item's text is one line of 1 to 2000 characters, with no tab or control character and no space in front; this one has <n>`, or `modules/<m>/roadmap.json has no feature_prefix; add it by hand first (STANDARD §6.10)`. When it is written, it prints the question's id and then each item on a line of its own, with the id the CLI gave it. |
| `harness answer` on a question that proposes checklist items does not say what it approves, or may not approve it | Refused, exit 1, nothing written: `<Q-id> proposes <AC-ids> for <id>'s checklist; say which the answer approves: --approve-items=<ids>, all or none (the rest leave the list)`, `--approve-items names <AC-ids>, which <Q-id> does not propose; it proposes <AC-ids>`, `<Q-id> proposes no checklist items; drop --approve-items`, `a --partial note settles nothing, so it takes no --approve-items`, or the done-or-retired sentence of the row above, where `none` is taken. A lead's own decision neither approves nor drops them, `none` included: `<D-id> is <lead>'s decision, not Helm's or <owner name>'s: a lead's own decision neither approves nor drops proposed items; to withdraw a proposal, ask Helm`. An approval needs a decision that names the feature and each approved id, the owner's too, and that may add an item: otherwise the reason, then `: to approve <AC-ids>, ` and what may. |
| A question that proposes checklist items gets a default, or an answer in the control plane | Refused, nothing written. `harness decide` and `harness answer` by any `default:` author: `<Q-id> proposes checklist items, and no default settles those; <owner> or Helm answers it`. The control plane's own answer, in its preview too: `<Q-id> proposes <AC-ids>; approve or reject each on the page of <id>, and the last one answers the question`. A note is still taken. On a done or retired feature, whose page has no buttons, the answer is written and the items leave the list. |
| Helm's decision changes a checklist item that the owner settled on a security, money or irreversible-data question | Refused, nothing written: `<D-T>, <owner>'s decision on security, names <AC-id>`, then what may change it. Every active decision of the owner's in such a zone counts, also one the feature's `decision_refs` does not hold. The zone is read from the decision, so one recorded without its question's category and `zone:` tags keeps nothing. |
| The owner approves, rejects or adds a checklist item in the control plane (`harness owner checklist <module> <id>` with `--approve=<AC-id> --seen=<tag>`, `--reject=<AC-id> --seen=<tag>` or `--add=<text>`, and `--json`, started only by the pane, with the owner proof) | One commit `<module>: <id> checklist — <AC-id> approved, <D-T>` (or `rejected`, `added`) carrying `Channel: control-pane` and `Rec-Tag: rec:none`. It holds the owner's decision, `decisions/INDEX.md` and `roadmap.json`, and on a question's last item also the answer, `approved: <AC-ids>; rejected: <AC-ids>`, which lists each item by its latest click that still stands. It prints `Recorded via control plane: <AC-id> of <id> approved by <D-T>`. There is no `--dry-run`. The page shows the item and not the question, so a question reworded meanwhile is answered all the same; evidence recorded while an item waited counts once it is approved. |
| `harness owner checklist` is refused | One JSON line with `refusal` `stale`, `busy` or `other`, and nothing written, except where `the change may be written`. `stale`: `<AC-id> changed after the page showed it; reload the page`, with the item's tag now in `current_rec_tag`, or `<AC-id> was settled after the page showed it; reload the page`, with none. `busy`: `modules/<module>/roadmap.json changed while the checklist was being written; try again`. `other`: the done-or-retired, same-text and item-text sentences of the `--propose` row above, `--approve and --reject take an AC-<id>, and --seen the t<8 hex> tag the page showed, not '<id>' and '<tag>'`, `<Q-id> is risk-accepted now, and its decision needs a revisit date, which a click cannot give; answer it in Helm's chat`, `<Q-id> is already answered`, a record or `roadmap.json` that cannot be read, naming the file, `git failed before the checklist was written: <git's line>; nothing was written; send it again once git answers`, `the checklist commit failed: <reason>; nothing was written`, `the checklist commit failed: <reason>; the memory's head moved, so the change may be written; reload the page to see the checklist now`, and the proof refusals above. |
| A checklist click was killed before its commit | Its files stay on disk, and later clicks are refused, `other`: `uncommitted in the memory: <files>, left by a stopped click or a hand edit; commit or undo them together with the rest a click writes, decisions/INDEX.md and an answered question's files (git -C <memory> status lists them), then click again`. Commit them all and the click stands; undo them all and the item waits again. Another session's uncommitted record does not stop a click. |
| The decision of a checklist click is given for another checklist change, a feature's status, or as the owner's agreement in a checklist decision's `precedents` | Refused, nothing written: `<D-T> is <owner>'s click on one checklist item and settles that item only`, then the command's own rule; in a checklist decision's `precedents` it is not listed among the decisions by which the owner agreed the feature. It may still stand behind a feature's links or title. |
| The memory folder of the pane is missing, or has neither a `modules/` folder nor a `STANDARD.md` | There is no `--memory` any more: the pane shows the project's own memory. A missing memory folder stops `harness web` before compose runs: `harness web: no memory folder at <memory>; restore the memory there, or set memory_dir in <project>/.harness/project.json to its folder`, exit 1; a folder that is no memory stops the API as it starts, and its last lines name `memory_root` and the reason. |

- A key exported in the shell reaches no container: only `<project>/.env` gives the pane its key.
- No agent session may run `harness owner` or `harness web unlock`. A guard hook refuses both.

### The project file and the hook files

| Case | What you see |
|---|---|
| `<project>/.harness/project.json` cannot be read, any `harness` command | `refused: this project's helm-kit settings cannot be read: ProjectSettingsError: <file>: <reason>`, exit 1 |
| The same, session start | A warning that starts `PROJECT SETTINGS BROKEN: <file>: <reason>.` The session starts without the principles and open-question summaries, and without the helm-ritual reminder. |
| `auto_compact` in `<project>/.harness/project.json` is broken | Session start shows `PROJECT SETTINGS BROKEN: <file>: auto_compact …` naming the field: `auto_compact must be an object holding …`, `auto_compact needs soft_limit_tokens < compaction_point_tokens < ceiling_tokens, not <a> / <b> / <c>; …`, `auto_compact holds <key>, which it does not read; …`, or `auto_compact.<key> must be …`. The guard hooks fail closed, as for any broken project file. `helm-kit upgrade`, `rollback`, `uninstall` and `status` refuse with the kit's own sentence naming the field (exit 2) before writing anything. A value of the wrong type (`"enabled": "yes"`) gets the project-file sentence, which now ends `…auto_compact an object with only enabled (true or false) and the whole numbers soft_limit_tokens, compaction_point_tokens and ceiling_tokens`. |
| `<project>/harness/hooks/compaction_gate.py` is missing | Every automatic compaction goes through with no gate (Claude Code discards a PreCompact hook's warning, so none is shown). `harness doctor` reports `auto-compact gate missing: <file> is not a file, …; restore it with: git -C <project>/harness checkout -f <installed tag>`, a problem. A gate file that exists but cannot be read gets the same result: the three PreCompact commands (the gate, `helm_precompact.py`, `handoff_snapshot.py`) test that their file is readable, not only that it exists, so the hook never exits 2 on it, which Claude Code reads as a block; the owner sees `WARNING: hook file missing, check skipped: <file>. …` once per session. |
| `<project>/harness/hooks/compaction_state.py` is missing | `compaction_gate.py`, `helm_session_start.py` and `handoff_stop.py` import it, so each fails to start, with auto-compact off as well. `harness doctor` reports `auto-compact state module missing: <file> is not a file, …; restore it with: git -C <project>/harness checkout -f <installed tag>`, a problem. |
| `<project>/harness/hooks/block_env_access.py` is missing | Every Read, Write and Edit is blocked: `BLOCKED: security hook file missing: <file>. Read, Write and Edit stay blocked until it is fixed.` `harness doctor` also reports it as a problem. |
| `<project>/harness/hooks/helm_session_start.py` is missing | On every session start: `SESSION START FAILED: hook file missing: <file>. This session has no Helm start context (session id, principles, open questions, the helm-ritual reminder). Fix the cause, then start the session again.` |
| `<project>/harness/core/skills/how-we-work/SKILL.md` is missing or unreadable | Session start shows `HOW WE WORK MISSING: <file> cannot be read; restore it with: git -C <project>/harness checkout -f`. The rest of the start context still arrives. |
| `claude --agent helm:lead` or `--agent helm:helm` while the project's release ships no such agent | Claude Code exits 1: `--agent 'helm:lead' not found. Available agents: …`. Fix: `helm-kit upgrade`, or start plain `claude`, which works as before. |
| Another hook file is missing: `memory_guard.py`, `change_notice.py`, `memory_frontmatter.py`, `related_questions.py`, `memory_stop.py`, `helm_stop.py`, `handoff_stop.py`, `helm_precompact.py` or `handoff_snapshot.py` | Once per session for each file: `WARNING: hook file missing, check skipped: <file>. Restore it, or remove its entry from .claude/settings.local.json or .claude/settings.json.` That check does not run. |
| `<project>/harness/.venv/bin/python` is missing, a dangling link or a folder | See the `Later:` rows of the Python table above: the guard and the env-file blocker block, session start says so, and every other hook warns once per session that its check was skipped. `helm-kit upgrade` rebuilds `harness/.venv`. |
| An agent session writes inside `<project>/harness/`, the installed release, with a file tool or a write form of Bash that the guard parses | Denied: `memory_guard: <file> is inside <project>/harness, a project's installed Helm release; only helm-kit writes it, outside sessions. Change it in the helm-kit repository and bring it here with helm-kit upgrade.` A project under your home folder is shown with `~`, as in `~/work/app/harness`. |
| An agent session writes under `<memory>/conversations/` with a file tool or a write form of Bash that the guard parses | Denied: `memory_guard: conversations/<id>/<stamp>.md: a direct write is refused; the harness CLI owns this path (STANDARD §3). Use harness thread add <id> --text=… for a comment, or harness owner converse … (the control plane writes every conversation; harness converse-clear <id> clears a killed write). A correction is a new record that names the one it replaces.` for every file tool, and `a shell write is refused` in the same sentence for Bash. A folder merely named `conversations` deeper in a module is not refused. |
| An agent session writes under `<state>/control-pane/chat/queue/` of this project or of a project it guards, with a file tool or a write form of Bash that the guard parses | Denied: `memory_guard: <file> is inside the chat's queue, <queue>; only the control plane and its chat worker write there, outside sessions. Answer in the chat turn itself: a reply forged here would reach the memory as the session's answer.` A file beside the queue is not refused. |
| An agent session writes Helm's role file, `<state>/helm-session-id`, of this project or of a project it guards, with a shell command the guard can read | Denied: `memory_guard: <file> names Helm's session, and the guard refuses a shell write of it: the rule that asks the owner sees only the file tools. Use the Write tool; the owner approves the prompt.` Fix: Helm writes its id with the Write tool and you approve the prompt. A target behind a variable and a program that opens the file itself are not refused. |
| An agent session's Bash command, or the path of a file tool (Write, Edit, MultiEdit, NotebookEdit), holds a NUL byte or an unpaired surrogate | Denied before any rule reads it: `memory_guard: the command or path holds a NUL byte or an unpaired surrogate, which no file path can hold, so it is refused before any path is read; remove that character and try again.` |
| A team lead's session runs `harness decide` for what is not its own to record, a sub-agent runs it, or a Bash command sets which session it is | The CLI prints `refused: …`, exits 1 and writes nothing: `a lead records decisions of one module only (scope module); send Helm a choice that touches another lead`; `<owner name>'s decision is not recorded: <reason>. What this command cannot record goes to Helm, with this session's transcript path and the line; if this is Helm's session, its id is not the one in <state>/helm-session-id`, where `<reason>` is the relay check's, `line <n> has fewer than 6 words of its own`, or `drop <options>: a lead gives only <owner name>'s whole typed text (--statement) and --category`; `a lead records under its own name, not '<author>': write --decided-by "<session> (lead)"; if this is Helm's session, its id is not the one in <state>/helm-session-id`; `only Helm answers a question, so a lead's decide takes no --question; send Helm the answer to <Q-id>`; `a decision on <zone or money> is <owner name>'s, not a lead's (STANDARD §9, §11); ask Helm: harness ask …`; `<D-id> is <author>'s decision, <status>; a lead replaces only its own that still waits in the digest. Ask Helm: harness ask …`. The role guard denies a sub-agent's `decide` (`only a lead's or Helm's main session runs harness decide (STANDARD §11). Report the decision to your lead, with what it rests on; the lead records it.`) and a command that sets `HARNESS_ROLE`, `CLAUDE_CODE_SESSION_ID` or `CLAUDECODE` (`a Bash command may not set <name>; who a session is, is fixed where it starts.`) |
| A module name that the memory does not have | `refused: unknown module '<name>' (no modules/<name>/ in <memory>); modules: <names>`, exit 1 |
| `harness feature <m> <id> --status retired`, or a retired feature's `--status <other>`, without `--decision` | `refused: a feature enters or leaves retired only under the owner's decision: add --decision <D-T> --why … and name an active D-T decided by <owner> whose title or Decision section holds <id> (STANDARD §6.10)`, exit 1, nothing written |
| `--status` with `--decision <D-id>`, and the decision is not the owner's, not active, not of module `<m>`, or does not name the feature | `refused: <D-id> is not <owner name>'s decision` (or `<D-id> is <status>`, `<D-id> is not a decision of module <m>`) `: to change <id>'s status under --decision, name an active D-T decided by <owner> whose title or Decision section holds <id> (STANDARD §6.10)`, exit 1, nothing written. A superseded or revoked decision, or one that does not name the feature, gets the sentences every decided change already gets |
| `--title`, `--iteration`, `--acceptance` or `--remove-acceptance` under a lead's own decision | `refused: <D-id> is <name>'s decision, not Helm's or <owner name>'s: a lead's decision changes only the links of <id>; ask Helm for its title, iteration or checklist (STANDARD §6.10)`, exit 1, nothing written |
| `--acceptance` or `--remove-acceptance` on an existing feature, under a decision that may not change its checklist | `refused: <problem>: to change <id>'s checklist, name an active D-T decided by <owner> whose title or Decision section holds <id>, <AC-ids> (STANDARD §6.10), or, on a feature <owner name> has agreed, a live decision by Helm that holds the same ids and cites <owner name>'s decision in --precedents`, exit 1, nothing written. `<problem>` says which rule failed: Helm's decision cites no decision by which the owner agreed the feature; an item its iteration holds is reworded; the decision or an item touches security, money or irreversible data; an owner's decision on one of those names the item; or the decision is not of module `<m>`, or does not name each id (the refusal lists the missing ones; the owner's decision need not name an added one) |
| `harness complete <m> <id>` on a retired feature | `refused: <id> is retired, so it counts toward nothing and has nothing to complete; bring it back with harness feature <m> <id> --status <status> --decision <D-T> --why …`, exit 1 |
| `harness feature <m> <id> --remove-acceptance <AC-id>` without `--decision` | `refused: removing <AC-id> from <id>'s acceptance needs a decision: add --decision <D-id> and name an active D-T decided by <owner> whose title or Decision section holds <id>, <AC-id> (STANDARD §6.10), or, on a feature <owner name> has agreed, a live decision by Helm that holds the same ids and cites <owner name>'s decision in --precedents`, exit 1, nothing written |
| `--remove-acceptance` names an id the feature does not hold, for example one only its iteration holds | `refused: <id> does not hold <AC-id>; an item of its iteration leaves with harness iteration <m> <iteration> --remove-acceptance (STANDARD §6.10)`, exit 1, nothing written |
| A session wrote prose under a module and there is no new progress block of its own | The Stop hook refuses the stop once: `memory_stop: this session wrote prose under <memory>/modules/ but added no progress block for it. Append one block per module, in the STANDARD §6.11 form, with your session id in the heading ('## YYYY-MM-DD · <session name> · <agent> (session <id>)' and its nine lines), then stop again; the Stop hook then commits the prose. Nothing was committed.` A block whose heading holds this session's full id counts whatever tool wrote it, a shell included; one without the id counts when a Write or Edit call of the session holds it. The block's `progress.md` is committed with the prose. |
| `harness pane-log --advance-cursor <commit> <UTC time>` with a value that cannot be a cursor | `refused: unknown revision '<commit>' in the memory repo`, or `refused: '<time>' is not a UTC time like 2026-01-31T08:30:00Z; pass the time noted before the log was read`, exit 1; the old cursor stays |
| `harness digest show --date <day>` (Helm's command; a team session is refused it) cannot show the day | `refused: there is no digest of <day> (digest/<day>.md); build it with harness digest build --date <day>`, or `refused: the digest of <day> cannot be shown (<reason>); try again, and run harness doctor if it stays`, where the reason is `digest/<day>.md is not UTF-8 text` or what git said (`<memory> is not in a git repository`, `git <command> timed out after <n>s`), exit 1, nothing written. Another day's file that is not UTF-8 does not stop this day; a date that is not one, or is after today, gets the sentences `digest build` gives |
| `harness digest build --bottom-line <text>` breaks the bottom-line rule | `refused: --bottom-line has 4 sentences (a sentence ends at . ! or ? before a space); give 1 to 3 sentences of at most 300 characters …` (or `is empty`, `has no words`, `is <n> characters`), exit 1, nothing written. Without the flag a rebuild keeps the `## Summary` the file holds, and so does a verdict. A Summary that is itself a section heading, such as `## Open escalations`, is read as that section |

`harness/bin/harness doctor` finds most of the cases on this page that are about the memory repo and the `.env` blocker. Its last line must read `0 problem(s)`. It does not check for `jq`, `uv`, `gitleaks`, the connectors or the control-plane key.

## More

- [kit/README.md](kit/README.md): the reference. Every command, what install writes, failures, recovery of a changed `harness/`, what a release holds, and the tests.
- [harness-README.md](harness-README.md): the harness itself, as shipped in this release.
- [AUDIT.md](AUDIT.md): what data the harness touches, which identities it uses, what logs it leaves.

## License

Apache License 2.0. The full text is in [LICENSE](LICENSE); `Copyright 2026 Taras Dmyterko`.
