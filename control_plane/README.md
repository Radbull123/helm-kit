# Control plane

The control plane is a small local web page over one project's memory. It shows the board, the questions that wait for the owner and the records behind them. Anyone on the machine can read it. Only the owner can write through it, and only after an unlock: answers to questions, and digest verdicts (ok, no or clarify on a decision listed in a digest). The pane never writes memory itself. Each write runs the project's own `harness owner` command, which commits one record.

The Control Plane listens on `127.0.0.1` only. It refuses a request whose `Host` is not `127.0.0.1`, `localhost` or `helm-cp.localhost` with the port you open. Owner pages work only on `http://helm-cp.localhost:<port>`, at that same port.

Every variable named below is listed, with its default, in `../.env.example`.

In this guide `<project>` is the project folder: the folder that holds `harness/`. `<memory>` is the project's memory folder, `<project>/helm-memory` unless the project's `.harness/project.json` names another folder.

## How the pane finds its project

The pane serves the project it is installed in. It finds that project from its own place on disk: the folder above `harness/`. From there it takes the memory folder, the `.env` file with the owner key, its log and its settings file. You set no variable for this, and the folder you start it from does not matter.

## Install

helm-kit installs the pane with the rest of the harness. `helm-kit install` clones the release into `<project>/harness/` and then runs this in `<project>/harness/`:

```sh
uv sync --locked
```

That makes `<project>/harness/.venv` with exactly the packages in `uv.lock`, for the groups the release's `pyproject.toml` lists in `[tool.uv] default-groups`: the pane's among them, the test tools never. `helm-kit upgrade` and `helm-kit rollback` run it again on every move. When nothing changed it changes nothing and needs no network; a move to a release whose `pyproject.toml` differs rebuilds the editable install and needs pypi.org, for hatchling, once uv's cached answer is about ten minutes old. The pane needs Python 3.12 or newer and uv 0.13.3 or newer, below 0.14.

Its **front end** step then makes `<project>/harness/control_plane/web/node_modules` equal to the release's `package-lock.json`, with no install script run:

```sh
npm ci --omit=dev --ignore-scripts --prefer-offline --no-audit --no-fund
```

`--omit=dev` leaves the test and type tools out, as `default-groups` does for Python. A release with no lock gets no `node_modules`: the step removes it. Upgrade and rollback run the step on every move, and npm downloads only what its cache lacks.

`harness web` starts the pane with `uv run --locked --offline` in that environment, so it never downloads packages. If the packages are missing, run the `uv sync` line above yourself in `harness/`; if the front end's are, run `npm ci --omit=dev --ignore-scripts` in `harness/control_plane/web`.

In a clone of helm-kit itself, `uv sync --all-groups` at its root makes the same environment with the test tools added.

## Owner key

Unlock and writes need the owner key `HELM_CONTROL_PLANE_ENCRYPTION_KEY`: a random text of at least 32 bytes. Without it, the pane starts read-only and logs `owner writes off: key missing or too short`.

Put the key in `<project>/.env`. Make it with `openssl rand -hex 32`: 64 letters and digits. From the project folder, the first command adds one line to `.env` and creates the file if it does not exist. It leaves every other line as it is; the leading `\n` keeps the new line apart when the file does not end with a newline. The second command lets only your user read the file:

```sh
printf '\nHELM_CONTROL_PLANE_ENCRYPTION_KEY=%s\n' "$(openssl rand -hex 32)" >> .env
chmod 600 .env
```

After you add or change the key, restart the pane. It reads the key once, when it starts.

Never overwrite an existing `.env`; it may hold other secrets. If it already has a key line, change that line instead of adding a second one. Use letters and digits only in the key: no quotes, no `$`, no `\`. The two programs below read `.env` in different ways. The pane expands `${...}` and the escapes inside double quotes; `harness owner` reads the text as written. A key with those characters becomes two different keys: the pane unlocks, but every write is refused.

Two programs read this file, and both must find the same key:

- The pane and `harness web unlock` read `<project>/.env`.
- The `harness owner` command that the pane runs for each write reads `<project>/.env` too. The pane starts it with a clean environment, so a key exported in your shell never reaches it.

So keep the key in `<project>/.env` and do not export it in your shell. A key in the shell wins over the `.env` file for the pane and the unlock command, even when it is empty, but the write command still reads the file. Keep `.env` out of git.

## Start

```sh
cd <project>
harness/bin/harness web --port 8766
```

`helm-kit install` and `helm-kit upgrade` end by printing this line for the project, with a port that was free at that moment.

- `--port N` sets the port. Without it, the pane uses `HARNESS_WEB_PORT`, else 8765.
- `--memory DIR` shows another memory folder, for example a copy. Without it, the pane uses `HARNESS_WEB_MEMORY_ROOT`, else `<project>/<memory>`. The folder must hold a `modules/` folder or the `STANDARD.md` every memory starts with, or the pane does not start.
- `harness web` takes no other options except `--help`.

Open `http://127.0.0.1:8766/` to read. The pane runs in the foreground until you stop it.

`harness web check` answers, without starting a server, whether the pane can serve this project. It prints `control plane: can serve` or `control plane: cannot serve: <reason>`, and exits 0 or 1. It judges the pane as `harness web` would start it, with the port from `HARNESS_WEB_PORT`, else 8765. helm-kit asks it on install, upgrade and rollback: an install whose pane cannot serve fails and is undone, and an upgrade or rollback is undone when a pane that served before no longer serves.

## Unlock

In a second terminal, with the same port:

```sh
cd <project>
harness/bin/harness web unlock --port 8766
```

`harness web unlock` takes only `--port`. It finds the project and the key the same way as the pane. It prints a code and the address to type it at:

```text
Unlock code: XXXX-XXXX-XXXX-XXXX
Valid for 5 minutes, once. Type it at http://helm-cp.localhost:8766/owner/unlock
```

Open that address and type the code. Letter case, dashes and spaces do not matter.

- The code works once and for 5 minutes. A code printed before the pane started is refused.
- The first valid code wins. While a login is active, every other code is refused. The page says "A login is already active. Lock it first, or wait until it ends."
- A login lasts 12 hours at most. It ends earlier when you press Lock or when the pane restarts.
- The command opens no browser and puts no code in a URL.
- Without a key it prints `no owner key` with the path of the `.env` file it read, and stops.

Each write is a preview first. You confirm it within 10 minutes, and it runs once. The write goes to the memory folder the pane shows.

## Lock and stop

- **Lock:** press Lock at the top of the Waiting for you page (`http://helm-cp.localhost:<port>/waiting`). Only that page shows it. The login ends; the pane keeps running for reading.
- **Stop:** press Ctrl-C in the terminal that runs `harness web`. A stop ends the login. The next start needs a new code.

## Several panes, one per project

Each project runs its own pane from its own `harness/` copy. Each pane has its own memory, key, log and settings, because it takes them from its own project. Give each pane its own port.

```sh
# terminal 1: project A
cd ~/work/project-a
harness/bin/harness web --port 8766

# terminal 2: project B
cd ~/work/project-b
harness/bin/harness web --port 8767
```

Each pane runs in the foreground, so each needs its own terminal. Run each unlock from its own project, with that pane's port.

Every pane's owner pages live on `helm-cp.localhost`, and each login cookie is named for the port you open (`cp_owner_<port>`). So unlocking one pane neither reads nor ends another's login in the same browser.

### The pane's variables

No variable is required. All of them come from the environment of `harness web`. The pane does not read them from `.env`; only the owner key comes from there. A JSON settings file can hold the same values, with the names in lower case and without the prefix, for example `{"feature_prefixes": ["ABC", "XY"]}`. The environment wins over the file.

| Variable | Default | What it sets |
|---|---|---|
| `HARNESS_WEB_MEMORY_ROOT` | `<project>/<memory>` | The memory folder the pane shows and writes to. `--memory` sets it. |
| `HARNESS_WEB_WORKSPACE_ROOT` | `<project>` | The folder whose `.env` the pane and `harness web unlock` read; the unlock and write log goes to `.claude/state/control-pane/attempts.jsonl` below it. Leave it unset. |
| `HARNESS_WEB_PORT` | `8765` | The port. `--port` sets it. |
| `HARNESS_WEB_HOST` | `127.0.0.1` | The only accepted value. |
| `HARNESS_WEB_REFRESH_SECONDS` | `2` | How often the pane checks memory for changes; `0` reads it on every request. |
| `HARNESS_WEB_FEATURE_PREFIXES` | none | The feature id prefixes the pane links, comma-separated, 2 to 6 capital letters each. With none set, any 2 to 6 capital letters count. |
| `HARNESS_WEB_PR_URL_BASE` | none | Where a PR number links to. It starts with `https://` and ends with `/`. With none set, PR numbers stay plain text. |
| `HARNESS_WEB_PR_REPO_NAME` | `the repository` | The repo name in `<repo>#1234` references. |
| `HARNESS_WEB_GIT_TIMEOUT_SECONDS` | `30` | The limit for each git call the pane makes. |
| `HARNESS_WEB_SETTINGS_FILE` | `<project>/.harness/state/harness-web.json` | The JSON settings file. A missing file is ignored. The folder is the project's state folder; `state_dir` in `.harness/project.json` can name another. |

A session's guard hook refuses agent writes under `.harness/`, so make the settings file yourself in a terminal.

### Limits today, and what to do

**A code covers only its issue time.** An unlock code carries its issue time and a signature made with the owner key, nothing else. It does not name a port, a project or a memory folder. Two panes that use the same key accept each other's codes.
*What to do:* give each project its own key, in that project's `.env`. Never export the key in your shell: a shell key wins over every project's `.env`.

**The memory folder must exist.** `harness web` and `harness web unlock` both stop with a ValidationError when the memory folder is missing or holds neither a `modules/` folder nor `STANDARD.md`. Unlock checks it too and has no `--memory` option.
*What to do:* when the project's own memory folder does not exist and you start the pane with `--memory DIR`, run unlock with `HARNESS_WEB_MEMORY_ROOT=DIR`.

**The pane does not follow `HARNESS_MEMORY_ROOT`.** That variable moves the CLI and the hooks to another memory folder. The pane still shows the project's own memory.
*What to do:* pass `--memory DIR` to the pane.

**`HARNESS_WEB_WORKSPACE_ROOT` moves only half of the key.** With it set, the pane and the unlock command read the key from that folder's `.env`. The `harness owner` command still reads `<project>/.env`. With two different keys the pane unlocks, but every write is refused.
*What to do:* leave the variable unset.

**A broken project file stops the pane.** When `<project>/.harness/project.json` exists but cannot be read, `harness web` and `harness web unlock` stop with an error. They never fall back to the defaults.
*What to do:* repair the file. Any CLI command, for example `harness/bin/harness doctor`, refuses too and prints what is wrong.
