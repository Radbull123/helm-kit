# Control plane

The control plane is a small local web page over one project's memory. It shows the board, the questions that wait for the owner and the records behind them. Anyone on the machine can read it. Only the owner can write through it, and only after an unlock: answers to questions, and digest verdicts (ok, no or clarify on a decision listed in a digest). The pane never writes memory itself. Each write runs the project's own `harness owner` command, which commits one record.

The pane listens on `127.0.0.1` only. Its API refuses a request whose `Host` is not `127.0.0.1`, `localhost` or `helm-cp.localhost` with the port the browser opens, the one `harness web` prints. Owner screens work only on `http://helm-cp.localhost:<port>`.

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

Its **front end** step then puts the front end's locked runtime packages in `<project>/harness/control_plane/web/node_modules`, with no dev package, whatever the shell or an `.npmrc` sets that would add one (`include`, or the deprecated `dev`, `also` and `production`), and no install script run:

```sh
npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts --prefer-offline --no-audit --no-fund
```

A release with a front end therefore needs Node.js inside its `engines.node` range, and npm. A release with no lock gets no `node_modules`: the step removes it. Install, upgrade and rollback run the step on every move, and npm downloads only what its cache lacks.

`harness web` starts the pane with `uv run --locked --offline` in that environment and downloads nothing, neither Python packages nor the front end's. If the packages are missing, run the `uv sync` line above yourself in `harness/`; if the front end's are, run the `npm ci` line above in `harness/control_plane/web`.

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
- The `harness owner` command that the pane runs for each write reads `<project>/.env` too. The pane starts it with a small, fresh environment and passes the key on only when the pane's own environment holds one, so a key exported in your shell reaches it too.

So keep the key in `<project>/.env` and do not export it in your shell. A key in the shell wins over the `.env` file for the pane, the unlock command and the write command alike, even when it is empty. Keep `.env` out of git.

## Start

```sh
cd <project>
harness/bin/harness web
```

It prints two lines:

```text
Control Plane: http://127.0.0.1:<port>/
Owner: http://helm-cp.localhost:<port>/ (unlock with harness web unlock)
```

- The port is this project and memory folder's preferred port, one of 18766–18865, the same at every start; when that one is taken, the next free one above it.
- `--port N`, `HARNESS_WEB_PORT` or `port` in the settings file pins the port instead. A pinned Control Plane refuses to start when that port is taken.
- `--memory DIR` shows another memory folder, for example a copy. Without it, the Control Plane uses `HARNESS_WEB_MEMORY_ROOT`, else `<project>/<memory>`. The folder must hold a `modules/` folder or the `STANDARD.md` every memory starts with, or the Control Plane does not start.
- `harness web` takes no other options except `--help`.
- The page is served by Vite from `harness/control_plane/web/node_modules`; nothing is downloaded at start. Vite hands `/api` to the API. Vite and the API both listen on 127.0.0.1 only.
- Only one Control Plane runs per project and memory folder. A second `harness web` for the same pair says where the first one runs, and stops.
- `harness web` starts nothing, exits 2 and says the fix in one line each when:
  - `node` is not on PATH: `harness web: node is not on PATH; install Node.js <range>, for example: brew install node`;
  - `node` is outside the range `control_plane/web/package.json` states: `harness web: node on PATH is <version>; the Control Plane needs node <range> (from control_plane/web/package.json); install Node.js <range>, for example: brew install node`;
  - `node` answers `--version` with no version within 10 s: `harness web: node on PATH reported no version to node --version within 10 s; …`, the same fix;
  - `control_plane/web/package.json` is missing or holds no text at `engines.node`: `harness web: control_plane/web/package.json holds no text at "engines"."node", so harness web cannot tell which Node the front end needs; move the project to another release with: helm-kit upgrade --to <tag>, or helm-kit rollback`, and a range outside the grammar `harness web` reads says `… states its node range as <range>, which harness web cannot read; …` with the same fix;
  - the front end is not installed: `harness web: the Control Plane's front end is not installed in <web>; install it with: cd <web> && npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts --prefer-offline --no-audit --no-fund`;
  - the front end is installed but its `vite.config.ts` does not load, because node exits with an error or does not finish within 10 s: `harness web: the Control Plane's front end does not run: its configuration did not load (<exited N | did not finish in 10 s>); reinstall it with: cd <web> && npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts --prefer-offline --no-audit --no-fund`;
  - the pinned port is taken: `harness web: port <port> is in use; --port pins it: choose another port there, or remove it to take the next free one`, naming `HARNESS_WEB_PORT` or `port in <settings file>` when that pinned it;
  - a setting is no valid value, such as `--port 0`, `HARNESS_WEB_PORT=abc` or a memory folder that is none: `harness web: <setting>: <reason>; harness web --help says what each option takes`, the setting named as it was typed: `--port`, `HARNESS_WEB_PORT`, or the settings file's key;
  - the settings file is not JSON: `harness web: the settings file <file> is not JSON (<json's reason>); correct it, or remove it to use the defaults`, or is JSON but not an object: `harness web: the settings file <file> is not a JSON object; correct it, or remove it to use the defaults`.

Open the `Control Plane:` address to read. The Control Plane runs in the foreground until you stop it.

- Neither half runs alone. When the front end stops, `harness web` notices within a second, stops the API, exits 1 and says `harness web: the front end stopped, so the Control Plane stopped too; start it again with: harness web`. When the API stops, it stops the front end the same way and says `harness web: the API stopped, so the Control Plane stopped too; its last lines are above; start it again with: harness web`.
- A front end left behind by a killed `harness web` (SIGKILL, which nothing can catch) looks its launcher up by pid, finds it gone and ends itself within two seconds. A `node` that is a version manager's shim, running the real node as its child, does not make the front end look orphaned.

A record opens at `http://127.0.0.1:<port>/<collection>/<id>`, the collection being `tasks`, `questions`, `decisions`, `escalations`, `evidence` or `actions`. A record opened under another kind's collection moves to its own, with no step left in the browser's history.

The app also draws home at `/`, a module's board at `/modules/<module>/board`, the questions list at `/questions`, the decisions list at `/decisions`, Waiting for you at `/waiting` and search at `/search?q=<text>`. Each asks the API for lists it filters and sorts on the server, and counts its columns and chips itself. A search whose text is a record's id, as typed, in capitals or with its first two letters in capitals, opens that record. Waiting for you shows what `GET /api/waiting` says waits for the owner, and why; an item's "Your answer ↗" or "Your verdict ↗" opens the Reply screen at `/reply/<id>`, which answers it. The design book at `/design` draws every shared part from invented samples and asks the API for nothing itself; the frame around it still reads `GET /api/memory` and, for the Waiting count in the top bar, `GET /api/waiting`. The old `/board/<module>` and `/r/<id>` addresses, and the old owner pages under `/owner/`, open the app's Not found screen; they are not redirected.

`harness web check` answers, without starting a server, whether the Control Plane can serve this project. It prints `control plane: can serve` or `control plane: cannot serve: <reason>`, and exits 0 or 1. It judges the Control Plane as `harness web` would start it, at the port a start would try first: the pinned port, else the preferred one. It asks the API for `GET /api/memory` inside its own process and binds no port. A settings file that is not a JSON object, or a setting that is no valid value, is named with the `harness web` sentence for it; an answer other than 200 is `GET /api/memory answered <status>; run harness web and open its address to see the API's error in that terminal`. helm-kit asks it on install, upgrade and rollback: an install whose pane cannot serve fails and is undone, and an upgrade or rollback is undone when a pane that served before no longer serves.

## Reading records over the API

The API answers in plain JSON, under `/api`:

- `GET /api/{collection}` lists the records of one kind. The collections are `tasks`, `questions`, `decisions`, `escalations`, `evidence` and `actions`. With no parameter it lists every record of the kind, in the order memory lists them. A collection takes only these parameters:
  - `tasks`: `module`; `status`, repeatable; `iteration`, as the roadmap writes it (a number in its digits); `retired`, `true` or `false`; `sort`: `priority`, `created`, `-created`, `id` or `-id`.
  - `questions`: `module`; `status`, repeatable; `priority`: `P0`, `P1`, `P2`, `P3`, or `none` for any other priority or none; `blocking`, `true` or `false`; `q`, words that must all occur in the title; `sort`: `priority`, `id`, `title`, `status`, `blocking`, `module`, `task` or `created`, each with a leading `-` for descending.
  - `decisions`: `status`, repeatable; `by`: `owner`, `product`, `lead`, `default` or `inferred`; `q`; `sort`: `id`, `title`, `status`, `by`, `question` or `created`, each with a leading `-` for descending; `limit`, at least 1.
  - `escalations`, `evidence` and `actions` take none.

  A text value holds 1 to 200 characters and a repeated parameter at most 10 values. The filters given all apply; then `sort` orders the records, those without the sorted value last either way and ties by natural id; then `limit` keeps the first ones. Without `sort` the order is memory's.
- `GET /api/waiting` lists each record that waits for the owner, once, under `reason`, the first of the waiting rule's six reasons that holds it: `escalation`, `held-default`, `lead-answer`, `owner-question`, `helm-question` or `decision`. An item carries the `record` whole, as its own address answers it; `escalation`, the open escalation it waits under, and `held_answer`, the decision a lead's answer or held default names, each whole or null; `bound` and `bound_section`, the record and the section of it the owner's answer or verdict binds to; `verdict`, whether that reply is a verdict on a decision; and `waits_since`, the created time the wait counts from (the escalation's, for an escalated question), null when there is none. It takes `reason`, repeatable, at most 10 values; `module`, the record's, 1 to 200 characters; `priority`: `P0`, `P1`, `P2`, `P3`, or `none` for any other priority or none; and `sort`: `priority` (the default: P0 to P3, then none, the longest wait first within each), `since` or `-since`. Items with no `waits_since` go last within their priority group in the default order, and last in `since` and `-since`; ties go by natural id.
- `GET /api/records` lists every record of every kind, in memory's order (tasks, questions, decisions, escalations, evidence, actions). It takes `id`, repeatable and matched exactly, `q` and `limit`.
- `GET /api/{collection}/{id}` answers one record, whole. A record asked under another kind's collection answers 308 to its own collection. Every record's reply carries `title`, the title it writes or null when it writes none, and `statement`, a decision's whole `Decision` section (null for every other kind); a decision whose heading only repeats its statement, as one made without `--title` does, has `title` null. `q` and `sort=title` do not read the reply's `title`: they read the heading's title, or the id when there is no heading, so a decision with a null `title` is still found by, and sorted under, its heading. A decision with no heading shows its statement, not its id, on the record screen and in lists.
- `GET /api/memory` names the memory folder, its modules and when it was last read. When memory could not be read again since, `reload_failure` gives when and the error's type, and the API keeps answering from the last good read.
- `GET /api/settings` says how PR numbers link: `pr_url_base` (null when unset) and `pr_repo_name`.
- `GET /api/access` says whether owner writes are on: `writes` is `on` or `off`, and `env_file` names the `.env` the key goes in when they are off. It answers on every host the pane answers and holds no login state and no token.

`harness web check` asks `GET /api/memory`, then judges the front end as `harness web` would start it: node in range, the packages installed, its configuration loaded. It names the reinstall command when the configuration does not load.

Every error the API answers is its HTTP status with one body, sent as `application/problem+json` (RFC 9457): `{"type": "about:blank", "title": "<status phrase>", "status": <n>}`. The API answers:

- 404 for an unknown record id or an unknown path, under `/api` or outside it: the API serves nothing outside `/api`;
- 405 for a method the route does not serve, with `Allow` naming the one it does;
- 403 for a request whose `Host` is not one the pane answers, on any path;
- 422 for a parameter the route does not take, or a value outside what it allows;
- 500 when anything fails while answering; nothing of the error reaches the reply, and the API's terminal keeps it.

The owner's routes are under `/api/owner` and answer only on `http://helm-cp.localhost:<port>`: `POST unlock`, `GET session`, `GET targets/{id}`, `POST previews`, `POST writes` and `POST lock`. Each POST takes an `application/x-www-form-urlencoded` body, the form the API document names, and every POST is checked at the route, in this order: host, origin, `Sec-Fetch-Site`, rate (20 owner POSTs a minute), content type, length (8192 bytes at most), then, except on unlock, the login, then the body, the CSRF token (every POST but unlock) and, on a write, the one-time confirmation its preview gave, which is spent before `harness owner` runs. The two reads check the host, then `Sec-Fetch-Site`, then, for `targets`, the login. A refused call is the problem body with a `reason`, the check's own word, such as `csrf` or `confirm spent`; a refusal of `harness owner` is a 409 with `reason` `cli` and the CLI's own reason in `detail`. Without a key, `lock`, `previews` and `writes` answer 405 and `unlock`, `session` and `targets` 404.

Three replies under `/api` come from Vite, not the API, so none of them is a problem body:

- an empty 403 to another site's request that is not a navigation;
- Vite's own plain-text 403 for a `Host` outside the ones it allows;
- Vite's own plain-text 502 when the API does not answer, because it stopped or is still starting.

## Unlock

In a second terminal:

```sh
cd <project>
harness/bin/harness web unlock
```

`harness web unlock` takes no port: it finds the running Control Plane of this project and memory folder and names its address. For a Control Plane started with `--memory DIR`, give unlock the same `--memory DIR`. It finds the project and the key the same way as the Control Plane. It prints a code and the address to type it at:

```text
Unlock code: XXXX-XXXX-XXXX-XXXX
Valid for 5 minutes, once. Type it at http://helm-cp.localhost:<port>/unlock
```

It refuses, exit 2, and prints no code, when that Control Plane is not running (`the Control Plane of this project is not running for <memory>; start it with: harness web (with the same --memory, if you used one), then run unlock again`) or is still starting (`the Control Plane of this project is starting; run harness web unlock again in a few seconds`). A settings file that is not a JSON object is refused the same way, exit 2, with the `harness web` sentence for it. So is a setting that is no valid value, such as a `--memory` that is no memory folder or `port` 0 in the settings file: `harness web unlock: <setting>: <reason>; harness web unlock --help says what each option takes`, the setting named as it was typed.

Open that address and type the code. Letter case, dashes and spaces do not matter.

- The code works once and for 5 minutes. A code printed before the pane started is refused.
- The first valid code wins. While a login is active, every other code is refused. The page says "A login is already active. Lock it first, or wait until it ends."
- A login lasts 12 hours at most. It ends earlier when you press Lock or when the pane restarts.
- The command opens no browser and puts no code in a URL.
- Without a key it prints `no owner key` with the path of the `.env` file it read, and stops.

Each write is a preview first. You confirm it within 10 minutes, and it runs once. The write goes to the memory folder the pane shows.

## Lock and stop

- **Lock:** press Lock in the line under the top bar, on any screen opened at `http://helm-cp.localhost:<port>`; the Unlock screen then says the login has ended. The login ends; the pane keeps running for reading.
- **Stop:** press Ctrl-C in the terminal that runs `harness web`; a SIGTERM, or closing that terminal, stops it the same way, also while it is still starting or checking `node`. Both servers stop. Once the stop has begun, a second Ctrl-C does not cut it short. A stop ends the login. The next start needs a new code.

## Several panes, one per project and memory folder

Each project runs its own Control Plane from its own `harness/` copy. Each has its own memory, key, log and settings, because it takes them from its own project. There is no port to give: each takes its own preferred port, or the next free one, and prints its own URL.

```sh
# terminal 1: project A
cd ~/work/project-a
harness/bin/harness web

# terminal 2: project B
cd ~/work/project-b
harness/bin/harness web
```

Each Control Plane runs in the foreground, so each needs its own terminal. Run each unlock from its own project, with the same `--memory` if you gave one; it names that Control Plane's address. A copy of the memory, started with `--memory DIR`, runs beside the project's own.

### The pane's variables

No variable is required. All of them come from the environment of `harness web`. The pane does not read them from `.env`; only the owner key comes from there. A JSON settings file can hold the same values, with the names in lower case and without the prefix, for example `{"feature_prefixes": ["ABC", "XY"]}`. The environment wins over the file.

| Variable | Default | What it sets |
|---|---|---|
| `HARNESS_WEB_MEMORY_ROOT` | `<project>/<memory>` | The memory folder the pane shows and writes to. `--memory` sets it. |
| `HARNESS_WEB_WORKSPACE_ROOT` | `<project>` | The folder whose `.env` the pane and `harness web unlock` read; the unlock and write log goes to `<state>/control-pane/attempts.jsonl`. Leave it unset. |
| `HARNESS_WEB_PORT` | unset | Pins the port; unset, the Control Plane takes its preferred port or the next free one. `--port` sets it. |
| `HARNESS_WEB_HOST` | `127.0.0.1` | The only accepted value. |
| `HARNESS_WEB_REFRESH_SECONDS` | `2` | How often the pane checks memory for changes; `0` reads it on every request. |
| `HARNESS_WEB_FEATURE_PREFIXES` | none | The feature id prefixes the pane links, comma-separated, 2 to 6 capital letters each. With none set, any 2 to 6 capital letters count. |
| `HARNESS_WEB_PR_URL_BASE` | none | Where a PR number links to. It starts with `https://` and ends with `/`. With none set, PR numbers stay plain text. |
| `HARNESS_WEB_PR_REPO_NAME` | `the repository` | The repo name in `<repo>#1234` references. |
| `HARNESS_WEB_GIT_TIMEOUT_SECONDS` | `30` | The limit for each git call the pane makes. |
| `HARNESS_WEB_SETTINGS_FILE` | `<project>/.harness/state/harness-web.json` | The JSON settings file. A missing file is ignored. The folder is the project's state folder; `state_dir` in `.harness/project.json` can name another. |

A session's guard hook refuses agent writes under `.harness/`, so make the settings file yourself in a terminal.

### Limits today, and what to do

**One host name and one cookie for every pane.** Every pane's owner screens live on `helm-cp.localhost`, and the login cookie `cp_owner` is not tied to a port. A browser keeps one such cookie for all panes. When you unlock pane B, the browser drops pane A's cookie, so A's owner screens see no login. Pane A still counts its login as active, so a new code for A is refused until A restarts or 12 hours pass. The page says "A login is already active. Lock it first, or wait until it ends."
*What to do:* use a separate browser profile for each pane. A private window counts as one more profile. If it already happened, restart pane A and unlock it again.

**A code covers only its issue time.** An unlock code carries its issue time and a signature made with the owner key, nothing else. It does not name a port, a project or a memory folder. Two panes that use the same key accept each other's codes.
*What to do:* give each project its own key, in that project's `.env`. Never export the key in your shell: a shell key wins over every project's `.env`.

**The memory folder must exist.** `harness web` and `harness web unlock` both refuse in one line, exit 2, when the memory folder is missing or holds neither a `modules/` folder nor `STANDARD.md`.
*What to do:* when you start the Control Plane with `--memory DIR`, run unlock with the same `--memory DIR`.

**The pane does not follow `HARNESS_MEMORY_ROOT`.** That variable moves the CLI and the hooks to another memory folder. The pane still shows the project's own memory.
*What to do:* pass `--memory DIR` to the pane.

**`HARNESS_WEB_WORKSPACE_ROOT` moves only half of the key.** With it set, the pane and the unlock command read the key from that folder's `.env`. The `harness owner` command still reads `<project>/.env`. With two different keys the pane unlocks, but every write is refused.
*What to do:* leave the variable unset.

**A broken project file stops the pane.** When `<project>/.harness/project.json` exists but cannot be read, `harness web` and `harness web unlock` stop with an error. They never fall back to the defaults.
*What to do:* repair the file. Any CLI command, for example `harness/bin/harness doctor`, refuses too and prints what is wrong.
