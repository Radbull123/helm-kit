# Audit guide

This page answers three questions a reviewer asks about a project that runs the harness:

1. What data does the harness touch?
2. Which identities does it act under?
3. What logs does it leave?

The page describes one release of the harness as `helm-kit install` puts it into a project. Paths are given for each item.

## Terms

| Term | Meaning |
|---|---|
| `<project>` | The project root. It holds `harness/` and `.harness/`. |
| `<memory>` | The memory folder, `<project>/<name>`. The name is `memory_dir` in `<project>/.harness/project.json`. The default is `helm-memory`. It is a git repo of its own. |
| `<state>` | The state folder. It is `state_dir` in `<project>/.harness/project.json`. The default is `<project>/.harness/state`. |
| `<profile>` | A Claude profile folder that the project's sessions run under. The list is `profiles` in `<project>/.harness/project.json`. |
| Owner | The person named in `owner` in `<project>/.harness/project.json`. |
| Control plane | The local web page that `harness web` serves. |
| Intake | The read-only agent that fetches mail, meeting and chat data into a run folder. Its launcher is `harness/core/skills/intake/bin/intake`. |

The CLI and intake find `<project>` from the place of their own files. No environment variable changes it. The control plane does the same, inside its api container, which mounts the project's own memory and state folder at their host paths; its key comes from `<project>/.env` through compose. A `HARNESS_WEB_MEMORY_ROOT` or `HARNESS_WEB_WORKSPACE_ROOT` line in that `.env` reaches the API too: the first stops it as it starts unless it names a memory the container mounts, the second unless it names a folder that exists in the container. When the API does start, the `HARNESS_WEB_WORKSPACE_ROOT` line also changes which `.env` the read-only page names, and which file the owner key is read from when no `HELM_CONTROL_PLANE_ENCRYPTION_KEY` variable is set; a `HARNESS_WEB_SETTINGS_FILE` line naming a file it does not mount is read as no settings file. A hook serves the nearest `.harness/project.json` at or above `CLAUDE_PROJECT_DIR`, which Claude Code sets. With no such file, a hook serves the project that its own files sit in. The memory guard and the role guard also guard the project that their own files sit in, whatever project the session is in. `HARNESS_MEMORY_ROOT` points the CLI and the hooks at another memory folder, for example a copy for a dry run.

## 1. What data the harness touches

### 1.1 Memory records

| Data | Path | Who writes it |
|---|---|---|
| Decisions and their index | `<memory>/decisions/` | The `harness` CLI |
| Questions | `<memory>/inbox/helm/`, `processing/`, `archive/` | The CLI |
| Answers and corrections for a team | `<memory>/outbox/<module>/` | The CLI |
| Escalations | `<memory>/escalations/` | The CLI |
| Daily digests and their verdicts | `<memory>/digest/` | The CLI |
| Conversations of the owner's chat, one file each, and `thread.jsonl`, the record's comments | `<memory>/conversations/<record-id>/` | The CLI: a chat for the control plane, through `harness owner converse`; a comment for any session, through `harness thread add`, or for the owner, through `harness owner comment`; a status line with each status change. A guard refuses an agent's direct write. |
| Module plan | `<memory>/modules/<module>/roadmap.json` | The CLI. The owner's Approve, Reject and Add on a feature's checklist come from the control plane, through `harness owner checklist`. A guard refuses a direct write to the fields that the CLI owns. `harness/core/skills/dossier-init/scripts/apply_dossier.py` sets its summary and `done_when`. |
| Evidence records | `<memory>/modules/<module>/evidence/EV-<module>-nnnn.md` | The CLI |
| Action records | `<memory>/modules/<module>/actions/A-<module>-nnnn.md` | The CLI |
| Answered-question log | `<memory>/modules/<module>/qa.md` | The CLI |
| Prose: dossier, domain topics, progress blocks | `<memory>/modules/<module>/dossier.md`, `domain/`, `progress.md` | An agent session, directly, or `harness/core/skills/dossier-init/scripts/apply_dossier.py` |
| The standard | `<memory>/STANDARD.md`, `<memory>/standard/` | `helm-kit install` and `helm-kit upgrade` |
| Secret-scan rules | `<memory>/.gitleaks.toml` | `helm-kit install`, in the first commit of a memory it creates |
| Lock file | `<memory>/.lock`, and `.lock` in a module folder | The CLI and the Stop hook. It is empty. Git ignores it in a memory that the kit made. |

- Records are Markdown files with YAML frontmatter. They are plain text. Nothing encrypts them.
- A record holds what a session or the owner wrote into it. That can include names, quotes from meetings and business facts. Treat `<memory>` as confidential.
- The CLI commits each write to the local branch `main` of `<memory>`. It never pushes. The Stop hook and `apply_dossier.py --commit` also commit in `<memory>` (section 3).
- A memory that `helm-kit install` makes gets two git hooks. The `pre-push` hook refuses every push. The `pre-commit` hook, `<memory>/.git/hooks/pre-commit`, runs `gitleaks` on the staged changes and refuses a commit that holds a secret, or any commit when `gitleaks` is not on PATH. A memory that existed before the install is left as it is, so it has those hooks only if someone added them.
- A guard hook refuses a direct write by an agent to a path that the CLI owns. It also refuses an agent's write inside `<project>/harness/`, the installed release, which changes only through `helm-kit upgrade`. The guard reads Bash commands on a best-effort basis. It is a guardrail against agent mistakes. It is not a security boundary.
- No hook refuses installing, updating or enabling a Claude Code plugin, or adding a plugin marketplace: Helm's rules, `.claude/rules/helm-kit.md`, make such an install the owner's decision, and Claude Code's own permission prompt is what stands in the way.
- The memory guard refuses every Bash command and file write when the settings of the session's project or of the project its own files sit in cannot be read, or when that second project's `.harness/` folder has no `project.json` and holds anything but a `state/` folder.

### 1.2 Project files

`helm-kit install` writes the paths below inside `<project>`. It also runs `uv sync --locked` in `<project>/harness`. That `uv` call writes outside `<project>`:

- `uv` keeps its package cache in `~/.cache/uv`. `UV_CACHE_DIR` or `XDG_CACHE_HOME` changes that folder.
- The harness's `pyproject.toml` asks for Python 3.12. When `uv` finds no Python 3.12, it can download one into `~/.local/share/uv/python`.

An upgrade or a rollback runs the same `uv sync` on every move, and again while undoing one; with nothing to install it writes nothing and needs no network.

`uv` makes one Python environment inside `<project>`: `<project>/harness/.venv`, at install. The harness command, the hooks and intake run from it; the control plane runs from its API image instead. The release's `.gitignore` hides it from git, so `helm-kit status` does not list it as untracked files. Uninstall removes it with `harness/`.

The paths inside `<project>`:

| Path | What it holds |
|---|---|
| `<project>/harness/` | A git clone of one release. Its push address is a fixed address that no transport serves. |
| `<project>/.harness/project.json` | Owner, memory folder, profile folders, and the `auto_compact` block: the switch and the soft limit, compaction point and ceiling of the automatic compaction. |
| `<project>/.harness/install.json` | The list of what the kit wrote. Upgrade and uninstall use it. |
| `<project>/.claude/settings.local.json` or `.claude/settings.json` | The one file `--scope` chose: the Helm plugin's marketplace and `enabledPlugins` entries, the guard hooks as commands naming `harness/hooks/*.py`, and the permission rules in `permissions.ask` and `permissions.deny`. A release that ships the auto-compact unit also writes two top-level keys, `autoCompactWindow` and `precomputeCompactionEnabled`, and the PreCompact gate hook; the kit never writes through a value it did not write. |
| `<project>/.claude/settings.local.json` | The kit's hook entries, added to the entries that were there. |
| `<project>/.claude/rules/helm-kit.md` | Helm's rules, a copy of the release's `core/rules/helm-kit.md`. Claude Code loads it by itself into every session started in the project, and into its sub-agents. The built-in Explore, Plan and `web-fetch` agents do not get it, and neither does a session opened inside another git worktree of the project. Your own files in that folder are never touched. |
| `.git/info/exclude` of the host repo | One marked block that hides the paths above. |
| `<project>/AGENTS.md`, `<project>/.agents/skills/` | Only with `--codex`. |

The hooks run inside each Claude Code session of the project. They read this data:

| Data | Read by | Purpose |
|---|---|---|
| The tool call of the session: the tool name, the file path, the Bash command text | The guard hooks before a tool runs | To refuse a write to a CLI-owned path, a read or write of a `.env` file, or a command that only the owner may run |
| `<project>/.harness/project.json` | Every hook and the CLI | To find the owner, the memory and the state folder |
| Files under `<memory>/modules/` that a session wrote | The check after a write, and the Stop hook | To check the format, and to commit the prose |
| The first line of a handoff file the session wrote (at most 4 KB, never echoed) | The SessionStart hook after an automatic compaction | To name the handoff only while its first line holds the session id |

- The `.env` blocker refuses Read, Write and Edit of a file named `.env` or `.env.<name>` by an agent. Template files such as `.env.example` pass.
- `<project>/.env` is read in two ways: compose's `env_file` reads it into the Control Plane's api container, whose pane passes the control-plane key on to `harness owner`, and intake reads its `INTAKE_` settings from it. No hook and no other CLI command reads it.

### 1.3 Session transcripts

Claude Code keeps a transcript file for each session under `<profile>/projects/`. Of the agents the harness starts from code, the classifier's calls and the chat's turns leave none (`--no-session-persistence`). An intake run's sessions leave theirs in the project's first profile, and the large results saved beside them: these hold what the agent read from the source, and deleting the run folder does not delete them. These parts of the harness read transcripts:

| Reader | When | What it takes from the transcript | What it writes |
|---|---|---|---|
| `harness/hooks/memory_stop.py` | When a session stops | The files that the session and its sub-agents wrote | A commit in `<memory>` of those prose files |
| `harness/hooks/handoff_stop.py` | When a session stops | The context size, the handoff writes, each handoff's modification time and first line (at most 4 KB, never echoed); it reads the session's `<state>/compaction/<session id>.json` separately | Nothing |
| `harness/hooks/compaction_gate.py` | Before an automatic compaction | The last usage point, the Write/Edit targets of handoff files, and each such file's modification time and first line (at most 4 KB, never echoed) | `<state>/compaction/<session id>.json`, and one line of `<state>/compaction/forced.jsonl` when a compaction goes through without a handoff or near the soft limit |
| `harness/hooks/handoff_snapshot.py` | Before a compaction and at session end | The record ids in the last 200 entries and the last 10 write targets | `<state>/handoff-snapshots/<session id>.md` |
| `harness/hooks/helm_stop.py` | When the lead session (Helm) stops | The decision ids that the session's CLI calls printed | Nothing |
| `harness/hooks/helm_precompact.py` | Before a compaction of the lead session | The question ids that the lead session showed the owner, with their times | `<state>/helm-processing.json` |
| `harness/bin/check_relay_quote.py` | When the lead session (Helm) runs it, and when a team lead runs `harness decide` for the owner | One session's whole transcript: the file Helm names, or the team lead's own. It uses the text the owner typed on one line | Nothing |
| `harness/bin/check_read_order.py` | When a person or a session runs it | The order of the tool calls | Nothing |
| `harness/bin/extract_metrics.py` | When a person runs it | Timing of sessions | Week files `<state>/metrics/<week>.json` (the default of `--out`). They hold ids, counts and timestamps only. |

Two scripts also read the session registry, `<profile>/sessions/*.json`, to find live sessions and their names: `harness/bin/session_names_check.py` and `harness/bin/lead_address.py`. They read only the `.json` files in that folder.

### 1.4 Intake run folders

Intake fetches data from the sources the project declares in the intake skill's `profile.md`: connectors of the Claude login (mail, work chat, meeting tools), a folder of local files, recordings. No source is built in. It writes files only. It never writes `<memory>`. The session that started it reads the rows and writes the records.

| Data | Path | Notes |
|---|---|---|
| Run folder | The folder given with `--out`. The intake skill uses `<project>/tmp/intake/<date>-<name>/`. | One sub-folder per source |
| Raw tool results | `<out>/<source>/raw/<day>/NNNNN-<tool>.json` | The full answer of each connector call. This is personal data. |
| Item rows | `<out>/<source>/items.jsonl` | One row per finding |
| Summary | `<out>/<source>/summary.md` | Written at the end of the run |
| Run log | `<out>/<source>/run.json` | See section 3 |
| Attachments | `<out>/<source>/attachments/AT-nnnn-<name>`, listed in `attachments.jsonl` | Saved read-only (mode 0400). The model sees only the name, type and size. A file over 25 MB is listed but not saved. |
| Kept attachments | `<project>/artifacts/<topic>/` | Only the files that a row marks to keep |
| Fetch state | `<project>/tmp/intake/state/` | Times, counts and SHA-256 keys of rows. No item text. |
| Checkpoints | `<out>/<source>/checkpoint-N.md`, and `checkpoint-N.rejected.md` when a checkpoint lacks a part | The model's summary of the run before a compaction: findings, conversations with short quotes, open threads. This is personal data. |
| Failed replies | `<out>/<source>/failed-reply-N.md` | The text of a model reply that ended the run in an unexpected way |
| Compaction snapshots | `<out>/<source>/precompact-snapshot-N.json` | The cursor, the counts and the list of fetched parts at a compaction |
| Routing table | `<out>/<source>/intake-routing.json` | The item rows as a routing table. `intake to-routing <out>/<source>` writes it. |
| Child logs | `<out>/<source>-child.log` | The output of each source's run, for a run with `--source all` |

- A run folder holds personal data, attachments included. The intake guide tells the operator to delete each run folder after its rows are routed.
- A source's `scope` attribute in `profile.md` limits a connector source to named values, for example chat channels. Without a `scope`, intake can read everything that the login can read through that connector. The old `INTAKE_SLACK_CHANNELS` variable is gone: intake refuses a run while it is set.

### 1.5 Control-plane state

| Data | Path | Notes |
|---|---|---|
| The pages | Served on `127.0.0.1` only. A request with another Host header is refused. | The pane reads `<memory>` and runs `git log` in it. |
| Key | `HELM_CONTROL_PLANE_ENCRYPTION_KEY`, from the process environment, else from `<project>/.env` | At least 32 bytes. A shorter key counts as no key. |
| Login | `harness web unlock` prints a one-time code. The owner types it into the pane. The login then lives in the memory of the server process only. | One login per server start, 12 hours at most. A restart ends it. |
| Cookie | `cp_owner` in the owner's browser | HttpOnly, SameSite=Strict, path `/` |
| Settings | `<state>/harness-web.json` (optional) and the `HARNESS_WEB_*` variables | No secret is read from the settings file. A `"chat"` line in it, from an earlier release, does nothing. |
| Chat queue | `<state>/control-pane/chat/`: `queue/` (one `<turn>.turn.json` from the API and one `<turn>.reply.json` from the worker per turn, both deleted when the turn ends; taking the turn's file away ends its session), `worker.alive` (the worker's heartbeat), `probe` (the API's), `worker.log` | The chat worker runs whenever `harness web` runs, and it answers any turn it finds in `queue/`. Start is checked by the API, not by the worker. So two kinds of writer can have it run a turn on the owner's login with no Start, or forge the reply to a pending turn, which the API would then write to memory as the session's. One is any process running as the owner's uid, which can use that login and write the memory directly anyway. The other is the Control Plane's own API container: it runs with the owner's uid and mounts this folder, but has neither the login nor the owner's other files. Through it that container could use the login, and could have a file the owner can read opened, sent to Anthropic and read back in the answer. An agent session's write there is refused by the guard hook. |
| The chat's Claude login | The project's first Claude profile | The login the owner already has there. The chat's CLI also writes Claude Code's own bookkeeping in that profile (`.claude.json`, `backups/`, `plugins/store/`, `sessions/` while a turn runs, a `telemetry/` file when its upload fails, and its start-up migrations of `settings.json` when its version and the installed one differ on them; for example, a pinned older model can become its short name), and no transcript. The `env` map of that `.claude.json` (`~/.claude.json` for the profile `~/.claude`) still applies to the chat, an API address included. No container mounts it. An older release made `<project>/.harness/chat-claude/`; nothing uses it now, and `helm-kit uninstall` leaves it. |
| The front end's Vite dev server | The web container, built from `harness/control_plane/web` and published on `127.0.0.1` only; inside it Vite binds 0.0.0.0. Its cache stays in the container. | It answers an IP Host, `localhost` and any `*.localhost` name, `helm-cp.localhost` among them; any other Host gets Vite's 403. It serves only the app's sources in its folder: Vite's own deny list and the folder's configuration files are refused. CORS is off. `/__open-in-editor`, which Vite mounts to open a file in the owner's editor, answers 404. It hands `/api`, and nothing else, on to the API with `Host`, `Origin` and `Sec-Fetch-Site` unchanged. Its container gets three settings from the compose file and never the owner key. |
| Requests from another site | The Vite dev server, before its own routes and its proxy | Another site's page, or a page on another port on this machine, may navigate to a page. It may not fetch, embed or script Vite's paths or `/api`: the browser's `Sec-Fetch-Site` header gives such a request away, and it gets an empty 403. A request without that header, from a tool rather than a browser, passes. |
| The HMR socket | The Vite dev server's WebSocket, which reloads the page when a source changes | It opens only from a page on `http://127.0.0.1:P`, `http://localhost:P` or `http://helm-cp.localhost:P`, where `P` is the front end's port. A socket from any other origin is closed before Vite answers. With an Origin, Vite also requires the token it writes into its client. A client that sends no Origin, which no browser page can do, is not checked for the token: Vite's Host check alone decides. |
| Attempts log | `<state>/control-pane/attempts.jsonl` | See section 3. |

- Before a page shows text from `<memory>`, the pane replaces e-mail addresses, tokens, IBANs, phone numbers and long digit runs with a label such as `[email]`. This changes what the page shows.
- The pane never writes `<memory>` itself. For each owner write it starts `harness owner` with a small, fresh environment: a fixed PATH and LANG, its own HOME, the memory folder and the job name, the key when its environment holds it, and a proof made with the key; nothing else of its environment. `harness owner` checks the proof with the key, then takes both out of its environment before it parses its arguments or reads any record. A chat turn is written the same way, by harness owner converse, with the turn block on its stdin and the block's sha256 and the runner's kill time among the signed arguments.
- The owner's login and writes have one door: the API's `/api/owner/…` routes, which the Vue screens call. They go through one gate, with one login per server start, and every check runs at the route on every call; `/api/owner` answers only on `helm-cp.localhost:<port>`. `GET /api/access` answers on every host the pane answers and says only whether owner writes are on, and `GET /api/waiting/decides/<id>` does too and says only whether an owner reply would bind to that record, never its text or its tag. A task's status change, `POST /api/owner/changes`, passes the same gate and is written at once, with no preview and no confirmation; `harness owner status` refuses it, writing nothing, when the status the page showed is no longer the task's. A comment on a record passes the same route and gate; the page gives it an id, and `harness owner comment` writes one id once. A click on a task's checklist passes them too; `harness owner checklist` refuses it, writing nothing, when the item's text is no longer the one the page showed.

### 1.6 What leaves the machine

- `<memory>` and `<project>/harness/` are local git repos. The kit sets each one to refuse a push.
- Both Control Plane containers are published on `127.0.0.1` only; inside them the servers bind 0.0.0.0. On Linux, a process on the same machine can also reach both servers at their containers' own addresses on Docker's bridge network, without the published ports.
- Four host paths reach a container, all in the api one, each at its own host path: `harness/` and `.harness/project.json` read-only, the memory and the state folder read-write. The api container runs as the owner's uid and gid and can change the memory. Every line of `<project>/.env`, the owner key among them, is in that container's environment, where `docker inspect` shows it (D-T-0133). The web container mounts nothing.
- On Docker Desktop, an owner write made in the Control Plane and a host agent's harness write in the same second can take the same next record id, because the harness's file lock is not shared across Docker Desktop's VM. git's own lock files still guard each commit. Accepted by the owner (D-T-0140), and re-ruled for the chat (D-T-0190): one commit per chat turn, appending to a conversation file only the control plane writes; the record is written only when a conversation starts. The container also rewrites a module's `roadmap.json` when the owner changes a task's status; `harness owner status` compares the file's bytes just before it replaces it and refuses when they changed, so a lead's write to the same roadmap can be lost only in the moment between that check and the rename. The owner extended D-T-0140 to these rewrites (D-T-0216). Reopened if a record or a chat turn is ever found duplicated or lost, if a roadmap write is ever found lost, or if a second person writes the memory.
- Intake sends requests to the connectors the profile declares and to the model, through the Claude login. The model in that session sees what the connectors return, except the bytes of attachments. Neither intake nor the classifier sends the model the auto memory of the Claude profile it runs on. Intake gives Claude Code its prompts as plain text, exactly as written; only its own compact command runs as a command.
- The classifier sends the model the text of the work it is asked to size. Claude Code opens a file that text names with `@` and sends what it reads as well. It may also search the project read-only, and what it reads is sent too.
- Start sends nothing to Anthropic. Between Start and Finish, each turn sends to Anthropic, through the project owner's own claude.ai login: the chat's role text, harness/ENTRY.md, Helm's rules (harness/core/rules/helm-kit.md), the open chat's record, that chat's conversation so far as memory's HEAD holds it, and the owner's words. The pane and the worker scrub all six first, so an e-mail address in ENTRY.md reaches the model as `[email]`. When the owner's own message names a file or a folder with `@`, Claude Code opens it and sends what it reads as well, and that text does not pass the scrubber. Each request also carries what Claude Code adds itself, and nothing scrubs it: the account's e-mail address, an environment block (the absolute path of the chat's working folder, `<state>/control-pane/chat`, the platform, the shell, the system's version and the date) and, in its metadata, a device id, the account's id and a session id.
- The chat worker waits on the host all the time `harness web` runs, and Start is checked by the API, not by the worker. So whoever breaks into the Control Plane's API server can reach the worker without Start being pressed, spend the owner's Claude plan, and have a file the owner can read opened, sent to Anthropic and read back in the answer. Accepted by the owner on 2026-12-23 (D-T-0311, D-T-0314). Reopened if the Control Plane can be reached from another machine, or if the chat's session gets tools or the right to write. Section 1.5 describes the queue.
- `harness progress` and the pace-estimate skill call `gh`, which talks to GitHub.
- Install downloads Python packages through `uv` when they are not in its cache. An upgrade or a rollback does the same for any package its release adds, and asks pypi.org for hatchling, the build backend, when its release's `pyproject.toml` differs from the installed one. Because `default-groups` includes intake, install also downloads intake's Claude Agent SDK, nearly all of the environment's 370 MB, where before only intake's first run did; intake then runs from that environment and downloads only a package missing from it. `harness web` builds its two images on its first start, which downloads their base images and the packages they lock; later starts reuse Docker's cache.
- An agent session sends what it reads to the model. This is a general fact about Claude Code sessions, not a property of the harness. The `.env` blocker and the intake rules above are the harness's own limits on it.

## 2. Which identities it acts under

| Identity | Where it is used | What it can do |
|---|---|---|
| The operating-system user | Every process: the CLI, the hooks, the control plane, intake, `helm-kit` | Read and write every file that the user can. The control plane runs as the owner's uid inside its api container, which sees only `harness/` and `.harness/project.json`, both read-only, the memory and the state folder. The harness has no user of its own, and none of its programs calls `sudo`. |
| The Claude login of the profile | Every agent session | What that login can do in Claude Code |
| The Claude login, for intake | Each intake run | Intake refuses to start when one of `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY` or `ANTHROPIC_PROFILE` is set. It then runs on the interactive login only: the one of the project's first profile, `profiles[0]`, whatever profile the caller has. With no project file, it is the caller's own. |
| The owner's claude.ai login, for the chat | Each chat turn, which the API takes only between the owner's Start and Finish, in the chat worker `harness web` starts on the host as the owner, under `env -i` with `PATH`, `HOME`, `LANG` and `USER`, without which Claude Code does not find the login in the macOS Keychain, and with `CLAUDE_CONFIG_DIR` when the first profile is not `~/.claude` | A Claude Code session that can call no tool, with no MCP server, no settings and no memory of that profile, on `claude-sonnet-5-5`, in `<state>/control-pane/chat/`. A profile that holds only an API key counts as not logged in. The worker refuses to start when one of intake's credential variables is set or `~/.config/anthropic/` holds a profile. Until a turn comes it starts no session. Finish, Lock, and the end of `harness web` by Ctrl-C, a closed terminal or a normal kill of the worker end a running session at once. The exception is `kill -9` of the worker: a session already running then reads its one answer to the end, on the owner's plan. A worker that finds another worker's id in `worker.alive` stops itself. The worker holds no owner key and never touches memory. Endpoint-managed policy still loads; a turn whose session is offered any tool is written failed. |
| The owner's accounts behind the connectors (MCP) | Intake, `intake run --source <name>` or `all`: the connectors of that login that the profile's `mcp` sources name | Intake allows only the read tools that the profile lists for one source per run. A guard denies every other tool, and a deny pattern covers every other connector. The connector itself may offer write tools; intake does not allow them. |
| The owner's accounts behind the connectors, in an agent session | Any agent session of the project | No hook entry of the kit blocks a connector tool. `harness/ENTRY.md` tells the session to write an action record before and after an external action (section 3). |
| The git identity of the memory repo (`user.name`, `user.email`) | Every commit in `<memory>`, as committer | The kit never sets it. It comes from the user's git config. |
| The agent git author | Every commit that the CLI, the Stop hook or `harness/core/skills/dossier-init/scripts/apply_dossier.py --commit` makes in `<memory>`, as author | The default is `Helm agents <helm-agents@noreply.invalid>`. `HARNESS_GIT_AUTHOR_NAME` and `HARNESS_GIT_AUTHOR_EMAIL` change it. A value that equals the repo's own identity is ignored with a warning. |
| The user's git identity, as tagger, author and committer | A release tag cut by hand in the kit repo, and the first commits of a new memory | The user's own identity |
| `github-actions[bot]`, as tagger | A release tag the release workflow cuts on a push to main | Tags the commit it checked out; pushes that tag and creates its GitHub Release with the workflow's own token (`contents: write`) |
| The commit and tag signing key | Any commit, and the release tag that `helm-kit release` writes, when the user's git config turns signing on (`commit.gpgSign` for a commit, `tag.gpgSign` for the annotated tag, with `gpg.format` and `user.signingKey`) | The harness and the kit pass no signing option. Git signs or does not sign as the config says. A tag that cannot be signed is not written, and `release` fails with nothing left behind. See the note below. |
| The `gh` login | `harness progress` (`gh pr view`) and the pace-estimate skill (`gh pr list`, `gh api`) | These calls only read. |
| The owner, in the control plane | An owner answer, a digest verdict, a task's status change, a comment on a record or a click on a task's checklist | Proved by the key: an unlock code made with the key, then a proof for each write. The record names the owner as the decider and `control-pane` as the recorder. |
| The lead session (Helm) | The record commands that only Helm may run: `answer`, `claim`, `escalate`, `recategorise`, `verdict`, `digest` | Its session id is in `<state>/helm-session-id`. A hook refuses those commands in every other session, and the CLI refuses every form of them where the session's variables are set. Both are guardrails, not a security boundary. |

Note on signing. Helm has no signing check of its own. Git signs a commit when the user's git config says so, with the key wherever the user keeps it, and reports a signing failure itself.

Note on roles. `HARNESS_AGENT` sets the name in the `By` line of a commit and in `recorded_by` of a record. The default is `claude-code`. It is a label that the environment of the session sets.

## 3. What logs it leaves

| Log | Path | What one entry holds | Who writes it |
|---|---|---|---|
| Git history of the memory | `git -C <memory> log` | One commit per CLI write. Subject: `<module>: <record> — <summary>`. Body: the reason (`--why`). Trailers: `Record`, `Module`, `By`, `Source`, `Job`, and others by record type. Author: the agent author. Committer: the repo identity. | The CLI |
| Stop-hook commits | The same history | One commit of the prose that a session wrote, with trailers `Files`, `Session`, `By`, `Job` | `harness/hooks/memory_stop.py` |
| Action records | `<memory>/modules/<module>/actions/A-<module>-nnnn.md` | `kind`, `target`, `status` (`requested`, `succeeded`, `failed`, `uncertain`), `receipt`, and `outcome_of` on the record that closes an earlier one | A session, through `harness act`, before and after an external action |
| Evidence records | `<memory>/modules/<module>/evidence/EV-<module>-nnnn.md` | `criterion`, `feature`, `checker`, `artifact_rev` (the revision that was checked), `result` (`pass`, `fail`, `inconclusive`), `ref`, `checked_at` | A session, through `harness evidence` |
| Record envelope | The frontmatter of every record | `recorded_at`, `recorded_by`, `provenance`, `why`, `source` | The CLI |
| Dossier commits | The same history | One commit of a module's dossier, domain topics and roadmap summary, with trailers `Module` and `Job` | `harness/core/skills/dossier-init/scripts/apply_dossier.py --commit` |
| Control-plane commits | The same history; `harness pane-log --since <revision>` lists them | The trailers `Channel: control-pane` and `Rec-Tag` | `harness owner`, started by the pane; one commit per chat turn, from harness owner converse |
| Control-plane attempts | `<state>/control-pane/attempts.jsonl` | One JSON line per unlock or write attempt, and per owner read refused for host, fetch site or session: `at`, `route`, `result`, `kind`, `id`, `rec_tag`, `to` (the status a change asked for), `item` (the checklist item approved or rejected), `commits`. It never holds the key, a code, the cookie, a token, the proof or the owner's words. A comment's line, and that of an item added to a checklist, names the record alone, and when it is refused, the refusal's kind and not its reason, `may be written` when the CLI says its commit may have landed, or `not started` when the CLI could not start. A chat turn's line has kind chat and the record's id, and result `started`, `finished`, `written: <answered\|stopped\|failed>` with its commits, `not written: <the CLI's reason>`, `may be written: <the CLI's reason>`, `refused: <reason>`, or `stopped` when the API was stopped by force before the turn ended. | The pane |
| Chat worker log | `<state>/control-pane/chat/worker.log` | One JSON line per turn, a turn that Finish, Lock or a stop ended included, the last 1000 kept: `at`, `turn_id`, `status`, `offered_tools`, `model`, `duration_ms`. Never the owner's words or the reply. Start leaves no line here; it leaves one in the attempts file. | The chat worker |
| Handoff snapshots | `<state>/handoff-snapshots/<session id>.md` | The newest progress block that names the session, the open features of that module, record ids, the last 10 write targets, the transcript path. A new snapshot of the same session replaces the old one. | `harness/hooks/handoff_snapshot.py` |
| Lead-session state | `<state>/helm-processing.json` | The claimed questions, and the ids shown to the owner with their times | `harness/hooks/helm_precompact.py` |
| Compaction state | `<state>/compaction/<session id>.json` and `<state>/compaction/forced.jsonl` | Per session: when a compaction was blocked or let through, the outcome, the handoff path, the token counts. The log: time, session id, tokens, ceiling and reason, one line per compaction `harness doctor` lists. No transcript text, no handoff text. Written with mode 0600; a link standing where the log goes is refused when a line is appended, and one standing where a record goes reads as no record and is replaced, not followed, when the next record is written. | `harness/hooks/compaction_gate.py` writes the records and the log; `harness/hooks/helm_session_start.py` rewrites a record to mark it resumed; read by `harness/hooks/handoff_stop.py` and `harness doctor` |
| Pane cursor | `<state>/helm-pane-cursor` | A commit of the memory and the UTC time Helm noted before it read the pane's writes | `harness pane-log --advance-cursor`, which Helm runs after the echo |
| Change-notice state | `<state>/change-notice.json` | Per session: what it watches, its jobs, the time of the last check | `harness/hooks/change_notice.py` |
| Lead-session id | `<state>/helm-session-id` | The full id of the lead session | The hooks and the CLI only read it, and a team lead's decision stores that lead's own session id in `source`. A file tool's write waits for the owner; a guard refuses the shell writes it can read. |
| Missing-hook markers | `$CLAUDE_PROJECT_DIR/.claude/state/missing-hooks/<hook file>.<session id>/`. This path does not follow `<state>`. | An empty folder. It means: this session was told once that the hook file is missing. | The kit's hook commands in `.claude/settings.local.json` |
| Missing-helper markers | `<state>/missing-hooks/change_notice_core.py.<session id>/`, or beside the file that `CHANGE_NOTICE_STATE` names | An empty folder. It means: this session was told once that the change-notice helper is missing or broken. | `harness/hooks/change_notice.py` |
| Intake run log | `<out>/<source>/run.json` | The parameters, start and end time, the status of the source connector, the other connectors that were denied, counts, warnings, errors, the exit code | Intake |
| Intake fan-out log | `<out>/fanout.json` | The exit code of each source, for a run with `--source all` | Intake |
| Intake fetch state | `<project>/tmp/intake/state/last-fetch-<source>.json`, `seen-<source>.json`, `LAST-FETCH.md` | The last fetch time, the window, the run folder, the item count, the exit code; SHA-256 keys of rows seen in the last 7 days | Intake |
| Install record | `<project>/.harness/install.json` | The installed and the previous release (commit and tag), the hook entries, the ask and deny rules and the exclude lines that the kit wrote | `helm-kit` |
| Release history | `git -C <kit repo> log` and the tags `vYYYY.MM.DD.N` | One annotated tag per release, on a commit of the kit repo | `helm-kit release`, by hand or in the release workflow |

How to use the logs:

- **Who wrote this record?** Read `recorded_by` and `source` in the record, then `git -C <memory> log -- <file>`. The `By` and `Job` trailers name the agent and the job. `Job` is `unspecified` when the session did not set `HARNESS_JOB`.
- **Which external actions ran?** List `<memory>/modules/<module>/actions/`. An action with status `requested` and no later record with `outcome_of` did not get a final status. An external action that a session did not record is not in this list.
- **What did the owner do in the control plane?** Run `harness pane-log --since <revision>`. Compare it with `attempts.jsonl`, which also holds the refused attempts.
- **Is everything committed?** Run `harness doctor`. It reports uncommitted files in `<memory>`, a stale git lock and a missing `user.name` or `user.email`.

## 4. Limits of this page

- The control plane does not keep an access log of page views. It starts its web server with the access log off.
- A hook reports through its output. Claude Code shows a hook error as a notice in the session; the full error text needs Claude Code's debug log.
- The handoff snapshot, the lead-session state and the change-notice state are working files, not audit logs. A new snapshot replaces the old one of the same session.
- The guard hooks protect Claude Code sessions only. A Codex session has no hooks, so nothing guards its direct writes and nothing commits its prose.
- Nothing in Helm's code stops a session from installing, updating or enabling a Claude Code plugin, or from adding a plugin marketplace; the owner decides such an install (Helm's rules, `.claude/rules/helm-kit.md`), and only Claude Code's own permission prompt stands in its way.
- A git commit takes each file's whole content. If two sessions wrote the same prose file, the commit of the first session to stop also holds the other session's lines.
