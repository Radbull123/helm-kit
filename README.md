# helm-kit

[![release](https://github.com/Radbull123/helm-kit/actions/workflows/release.yml/badge.svg)](https://github.com/Radbull123/helm-kit/actions/workflows/release.yml)

**When several AI coding agents work on one project for weeks, decisions get lost between sessions, and you find out too late what an agent decided for you.**

Helm keeps every decision in a folder on your machine and shows you the ones that wait for your approval. helm-kit is the tool that installs Helm into a project. It works with [Claude Code](https://code.claude.com/docs/en/overview).

<img src="docs/images/control-plane.png" width="720" alt="The Control Plane page showing a decision an agent wrote down, &quot;Keep a shopper's cart for 30 days&quot;, marked pending review, with buttons for a person to agree with the team or answer in their own words.">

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

In Helm's session, type `/helm:helm-ritual`. Helm asks to write a small file with the id of its session. Approve it: Helm's rules use that file to know which session is Helm. ([More about this step](docs/install.md#first-checks).) Then, in a third terminal in the same folder, start `claude --agent helm:lead` and tell it to lead the module `shop` and what to build.

To remove Helm from the demo, run `helm-kit uninstall --project ~/helm-demo`. The records in `helm-memory/` stay.

## See it in use

<img src="docs/images/explain.gif" width="360" alt="A recording: a person selects a hard sentence in a decision, presses Start in the chat beside it, pastes the sentence, asks for two plain sentences, and reads the answer.">

*You do not understand a sentence? Paste it into the chat beside the record and ask. The shop is invented; the answer is the chat's own; waiting time is cut.*

<img src="docs/images/answer.gif" width="360" alt="A recording: a person opens the question &quot;Which countries do we ship to first?&quot; in the list Waiting for you, types an answer in their own words, confirms it, and sees the question marked answered with those words in it.">

*A question waits for you: open it and answer. The shop is invented; waiting time is cut.*

## What it does and what it does not do

It does:

- **Keep decisions.** Each decision is a text file with its author and its status. A new decision can replace an old one, but the old one stays readable.
- **Show who decided.** An agent's decision is marked `pending-review`. The **Decisions** page of the Control Plane shows it under "waiting for approval". Once a day, while Helm runs, it puts the new ones into one list, the digest. After that, on the decision's page, you press Agree with the team, or answer in your own words to reject it or ask to clarify. You can also tell Helm in its chat.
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

## Documentation

| If you want to | Read |
|---|---|
| install Helm, choose the options and make the first checks | [docs/install.md](docs/install.md) |
| move a project to a newer release, go back, remove Helm or see what is installed | [docs/upgrade.md](docs/upgrade.md) |
| find out why something stopped working, by the words of its message | [docs/troubleshooting.md](docs/troubleshooting.md) |
| choose when a long session shortens its own history | [docs/auto-compact.md](docs/auto-compact.md) |
| use the Control Plane: the key, unlock, chat, and its messages | [control_plane/README.md](control_plane/README.md) |
| see the `helm-kit` commands in short | [kit/README.md](kit/README.md) |
| know what Helm puts into a project, and what data it reads and writes | [harness-README.md](harness-README.md), [AUDIT.md](AUDIT.md) |
| cut a release, or work on helm-kit itself | [docs/releasing.md](docs/releasing.md), [CONTRIBUTING.md](CONTRIBUTING.md) |

In an installed project this page is `harness/README.md`, and the links work there too.

## License

Apache License 2.0. The full text is in [LICENSE](LICENSE); `Copyright 2026 Taras Dmyterko`.
