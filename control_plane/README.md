# Control plane

The control plane is a small local web page over one project's memory. It shows the board, the questions that wait for the owner and the records behind them. Anyone on the machine can read it. Only the owner can write through it, and only after an unlock: answers to questions, and digest verdicts (ok, no or clarify on a decision listed in a digest). The pane never writes memory itself. Each write runs the project's own `harness owner` command, which commits one record.

The pane listens on `127.0.0.1` only. Its API refuses a request whose `Host` is not `127.0.0.1`, `localhost` or `helm-cp.localhost` with the port the browser opens, the one `harness web` prints. Owner pages work only on `http://helm-cp.localhost:<port>`.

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

The front end is not installed on the host: it runs in a container whose image holds its locked runtime packages, built on the first `harness web` and again when the release changes, so a release needs no Node.js or npm on the machine. The pane needs Docker: Docker Desktop, or Docker Engine 28 or newer, with the Compose plugin.

`harness web` runs the pane's two containers with `docker compose`; a start downloads nothing but what a first build of the images needs. `harness web` itself runs on the host from `<project>/harness/.venv`; if that environment is missing, run the `uv sync` line above yourself in `harness/`.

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

The API container reads `<project>/.env`, which `harness web` mounts read-only into it when the file exists, and never takes the key from a variable. The `harness owner` command that `harness web` runs on the host for each write reads `<project>/.env` too, with a clean environment. `harness web` and `harness web unlock` refuse a key exported in your shell: keep the key in `<project>/.env` and do not export it. Keep `.env` out of git.

## Start

```sh
cd <project>
harness/bin/harness web
```

It runs the Control Plane as two containers, `web` (the front end, Vite) and `api`, both published on 127.0.0.1 only, and prints two lines once every check below has passed:

```text
Control Plane: http://127.0.0.1:<web port>/
Owner: http://helm-cp.localhost:<web port>/ (unlock with harness web unlock)
```

- The ports are `HELM_WEB_PORT` (default 18766) and `HELM_API_PORT` (default 18767), given at launch: `HELM_WEB_PORT=18770 HELM_API_PORT=18771 harness/bin/harness web`.
- `--memory DIR` shows another memory folder, for example a copy. Without it, the Control Plane uses `HARNESS_WEB_MEMORY_ROOT`, else `<project>/<memory>`. The folder must hold a `modules/` folder or the `STANDARD.md` every memory starts with, or the Control Plane does not start.
- `harness web` takes no other options except `--help`.
- Only one `harness web` runs per project and memory folder: a second one refuses with `harness web: another harness web is already starting or serving the Control Plane of this project and memory folder; use that one, or stop it with Ctrl-C in its terminal, then run harness web again`.
- The containers see this project's `harness/` and the memory read-only, the state folder read-only but for its `control-pane/` folder, which is read-write, and `.harness/project.json` and `<project>/.env` (when it exists) read-only, each at its host path. The page is served by Vite inside `web`, which hands `/api` to `api`. The first start builds both images and needs the network.
- `harness web` starts nothing, exits 2 and says the fix in one line each when:
  - `.harness/project.json` is missing: `harness web: <project>/.harness/project.json is missing, so this is not an installed Helm project; install it with helm-kit install, then run harness web`;
  - `docker` is not on PATH: `harness web: docker is not on PATH; install Docker Desktop (https://docs.docker.com/desktop/) or Docker Engine 28 or newer with the compose plugin, then run harness web again`;
  - `docker compose` does not run: `harness web: docker compose is not available (<the first line docker said>); install the Docker Compose plugin: https://docs.docker.com/compose/install/`;
  - the daemon does not answer: `harness web: the docker daemon is not running (<the first line docker said>); start Docker Desktop or the docker service, then run harness web again`, with `docker info gave no readable answer` in place of that line when docker exits 0 and its answer cannot be read or holds no server version;
  - Docker runs rootless or with user-namespace remapping: `harness web: docker runs rootless or with user-namespace remapping (<option>), so the Control Plane's containers cannot act as your user on the memory and state folders; run harness web with a rootful Docker Engine or Docker Desktop`;
  - a Linux Docker Engine is older than 28: `harness web: this Docker Engine (<version>) lets hosts on the local network reach ports published on 127.0.0.1; upgrade to Docker Engine 28 or newer`;
  - a Linux Docker Engine reports a version that is not a number: `harness web: this Docker Engine's version (<version>) is not a number, so it cannot be checked against 28; use a Docker Engine 28 or newer that reports its version, or Docker Desktop` (an empty version is the daemon not answering);
  - a setting is no valid value, such as a memory folder that is none: `harness web: <setting>: <reason>; harness web --help says what each option takes`, the setting named as it was typed;
  - the settings file names `memory_root` or `workspace_root`: `harness web: the settings file <file> names <key>, but it may lie where the Control Plane's api container writes, so it cannot choose a folder; remove <key> from it, and give --memory or HARNESS_WEB_MEMORY_ROOT for the memory, or HARNESS_WEB_WORKSPACE_ROOT for the workspace`, and the same when it is a link or no regular file: `harness web: the settings file <file> is not a regular file (a link, a folder or another kind of file), and it may lie where the Control Plane's api container writes, so it is not followed; replace it with a regular file, or remove it to use the defaults`;
  - the settings file is not JSON: `harness web: the settings file <file> is not JSON (<json's reason>); correct it, or remove it to use the defaults`, or is JSON but not an object: `harness web: the settings file <file> is not a JSON object; correct it, or remove it to use the defaults`;
  - a port variable is no port: `harness web: HELM_WEB_PORT: <reason>; set it to a port from 1 to 65535, or unset it to use 18766` (the same for `HELM_API_PORT` and 18767), or both are one port: `harness web: HELM_WEB_PORT and HELM_API_PORT are both <port>; give them different ports`;
  - a port is taken: `harness web: port <port> on 127.0.0.1 is in use; set HELM_WEB_PORT to a free port` (or `HELM_API_PORT`);
  - an old port setting is given: `harness web: HARNESS_WEB_PORT is no longer read: the Control Plane's ports are HELM_WEB_PORT and HELM_API_PORT, given at launch; unset HARNESS_WEB_PORT`, or `harness web: port in the settings file is no longer read: the Control Plane's ports are HELM_WEB_PORT and HELM_API_PORT, given at launch; remove it from that file`; `--port` is refused as an unknown option;
  - the owner key is exported in the shell: `harness web: HELM_CONTROL_PLANE_ENCRYPTION_KEY is set in this shell, but the Control Plane reads the owner key only from <project>/.env; unset it here`;
  - `HARNESS_WEB_WORKSPACE_ROOT` names another folder: `harness web: HARNESS_WEB_WORKSPACE_ROOT names <folder>, but the Control Plane's containers see only this project; unset it`, or the settings file lies outside the state folder: `harness web: the settings file <file> lies outside the state folder <state>, the only one the containers see; move it there`;
  - the memory is a folder inside another git repository: `harness web: the memory <memory> lies inside the git repository <repository> and is not a repository of its own, and the Control Plane's containers see only the memory folder, without that repository's git folder; make the memory a repository of its own`;
  - the memory keeps its git folder outside itself: `harness web: the memory <memory> keeps its git folder at <folder>, outside the memory folder, and the Control Plane's containers see only the memory folder; make the memory a repository whose git folder lies inside it, such as its main checkout, not a linked worktree or a submodule`;
  - the state folder is the project folder, or is, lies inside or holds `.git`, `harness/` or `.claude/`: `harness web: the state folder <state> is, lies inside or holds <folder>, which the host runs, and the Control Plane's containers may write below the state folder, in its control-pane folder; point state_dir in .harness/project.json at a folder of its own, such as .harness/state`;
  - the state folder and the memory lie one inside the other: `harness web: the state folder <state> is or lies inside the memory <memory>, so its control-pane folder, which the Control Plane's containers may write, would let them write the memory; set state_dir in .harness/project.json to a folder outside the memory`; for a memory inside the state folder, `harness web: the memory <memory> lies inside the state folder <state>, so the memory's read-only mount would sit inside the state folder's mounts, one of which the Control Plane's containers may write; give --memory a folder outside the state folder`;
  - the state folder is, or holds, `<project>/.harness/control-pane-locks`: `harness web: the state folder <state> is or holds <lock folder>, where harness web keeps its locks, and the Control Plane's containers may write below the state folder, in its control-pane folder; point state_dir in .harness/project.json at a folder of its own, such as .harness/state`;
  - a link, a folder or another file that is not a regular one stands at the stack's lock (`<project>/.harness/control-pane-locks/<stack>.lock`) or at its folder, or the lock cannot be opened: `harness web: <folder> cannot be used (<the system's reason, naming the entry>); fix or remove what it names by hand, then run harness web again`; nothing is removed or replaced;
  - an entry in the stack's owner-calls folder cannot be removed at the start, or the folder cannot be made: the same sentence, `<folder>` being `<state>/control-pane/owner-calls/<stack>`.

Open the `Control Plane:` address to read. The Control Plane runs in the foreground until you stop it.

- Neither half runs alone: when a container stops, compose stops the other and `harness web` ends with compose's exit code.
- Owner writes cross to the host: the memory is read-only in every container, and `harness web` runs `harness owner` on the host for each write the page asks for (see "Owner key").
- While it runs, `harness web` carries out the page's owner writes on the host. When the API container makes its owner-calls folder unreadable or leaves something there that cannot be replaced, `harness web` goes on, tries again every turn and says so once on standard error for each run of failing turns: `harness web cannot reach the owner-calls folder <folder> (<the system's reason>); it tries again, and owner writes wait`.
- When it stops, `harness web` empties the owner-calls folder. If it cannot, it says so on standard error and keeps the exit code: `harness web could not empty the owner-calls folder <folder> (<the system's reason>); remove what it names by hand`; the next start refuses until that entry is removed.
- A `harness web` killed outright (SIGKILL) leaves the containers running. The next `harness web` refuses with `harness web: the Control Plane of this project and memory folder is already running at http://127.0.0.1:<port>/; stop it with Ctrl-C in its terminal, or with docker compose -p <stack> down`, and that command stops them.

A record opens at `http://127.0.0.1:<port>/<collection>/<id>`, the collection being `tasks`, `questions`, `decisions`, `escalations`, `evidence` or `actions`. A record opened under another kind's collection moves to its own, with no step left in the browser's history.

The app also draws home at `/`, a module's board at `/modules/<module>/board`, the questions list at `/questions`, the decisions list at `/decisions` and search at `/search?q=<text>`. Each asks the API for lists it filters and sorts on the server, and counts its columns and chips itself. A search whose text is a record's id, as typed, in capitals or with its first two letters in capitals, opens that record. The design book at `/design` draws every shared part from invented samples and asks the API for nothing itself; the frame around it still reads `GET /api/memory`. The server still draws `/board/<module>`, `/r/<id>` and `/waiting`; those addresses are not redirected, and their pages keep their `/r/<id>` and `/board/<module>` links until they are removed.

`harness web check` answers, without starting a server, whether the Control Plane can serve this project. It prints `control plane: can serve` or `control plane: cannot serve: <reason>`, and exits 0 or 1. It asks the API for `GET /api/memory` inside its own process, binds no port, and renders the compose file for this project with `docker compose config`, which needs Docker's CLI and no daemon. With no `docker` on PATH, or a `docker compose` that does not run, the reason is the `harness web` sentence for it (above), not a file that does not render. A file that does not render is `the compose file does not render for this project (<compose's first error line>)`. A settings file that is not a JSON object, or a setting that is no valid value, is named with the `harness web` sentence for it; an answer other than 200 is `GET /api/memory answered <status>; run harness web and open its address to see the API's error in that terminal`. helm-kit asks it on install, upgrade and rollback: an install whose pane cannot serve fails and is undone, and an upgrade or rollback is undone when a pane that served before no longer serves.

## Reading records over the API

The API answers in plain JSON, under `/api`:

- `GET /api/{collection}` lists the records of one kind. The collections are `tasks`, `questions`, `decisions`, `escalations`, `evidence` and `actions`. With no parameter it lists every record of the kind, in the order memory lists them. A collection takes only these parameters:
  - `tasks`: `module`; `status`, repeatable; `iteration`, as the roadmap writes it (a number in its digits); `retired`, `true` or `false`; `sort`: `priority`, `created`, `-created`, `id` or `-id`.
  - `questions`: `module`; `status`, repeatable; `priority`: `P0`, `P1`, `P2`, `P3`, or `none` for any other priority or none; `blocking`, `true` or `false`; `q`, words that must all occur in the title; `sort`: `priority`, `id`, `title`, `status`, `blocking`, `module`, `task` or `created`, each with a leading `-` for descending.
  - `decisions`: `status`, repeatable; `by`: `owner`, `product`, `lead`, `default` or `inferred`; `q`; `sort`: `id`, `title`, `status`, `by`, `question` or `created`, each with a leading `-` for descending; `limit`, at least 1.
  - `escalations`, `evidence` and `actions` take none.

  A text value holds 1 to 200 characters and a repeated parameter at most 10 values. The filters given all apply; then `sort` orders the records, those without the sorted value last either way and ties by natural id; then `limit` keeps the first ones. Without `sort` the order is memory's.
- `GET /api/records` lists every record of every kind, in memory's order (tasks, questions, decisions, escalations, evidence, actions). It takes `id`, repeatable and matched exactly, `q` and `limit`.
- `GET /api/{collection}/{id}` answers one record, whole. A record asked under another kind's collection answers 308 to its own collection. Every record's reply carries `title`, the title it writes or null when it writes none, and `statement`, a decision's whole `Decision` section (null for every other kind); a decision whose heading only repeats its statement, as one made without `--title` does, has `title` null. `q` and `sort=title` do not read the reply's `title`: they read the heading's title, or the id when there is no heading, so a decision with a null `title` is still found by, and sorted under, its heading. A decision with no heading shows its statement, not its id, on the record screen and in lists.
- `GET /api/memory` names the memory folder, its modules and when it was last read. When memory could not be read again since, `reload_failure` gives when and the error's type, and the API keeps answering from the last good read.
- `GET /api/settings` says how PR numbers link: `pr_url_base` (null when unset) and `pr_repo_name`.
- `GET /api/access` says whether owner writes are on: `writes` is `on` or `off`, and `env_file` names the `.env` the key goes in when they are off. It answers on every host the pane answers and holds no login state and no token.

`harness web check` asks `GET /api/memory`, then renders the compose file.

Every error under `/api` is its HTTP status with one body, sent as `application/problem+json` (RFC 9457): `{"type": "about:blank", "title": "<status phrase>", "status": <n>}`. The API answers:

- 404 for an unknown record id or an unknown path under `/api`;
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

`harness web unlock` takes no port: it asks Docker which port the running stack of this project and memory folder published for its front end on 127.0.0.1, and names that address. For a Control Plane started with `--memory DIR`, give unlock the same `--memory DIR`. It finds the project and the key the same way as the Control Plane. It prints a code and the address to type it at:

```text
Unlock code: XXXX-XXXX-XXXX-XXXX
Valid for 5 minutes, once. Type it at http://helm-cp.localhost:<port>/unlock
```

It refuses, exit 2, and prints no code, when that Control Plane is not running (`the Control Plane of this project is not running for <memory>; start it with: harness web (with the same --memory, if you used one), then run unlock again`). A settings file that is not a JSON object is refused the same way, exit 2, with the `harness web` sentence for it. So is a setting that is no valid value, such as a `--memory` that is no memory folder: `harness web unlock: <setting>: <reason>; harness web unlock --help says what each option takes`, the setting named as it was typed. A key exported in the shell, and a `HARNESS_WEB_WORKSPACE_ROOT` that names another folder than the project, are refused the same way, with the `harness web` sentence for each. A Docker that does not answer reads as not running; `harness web` then names what is wrong with it.

Open that address and type the code. Letter case, dashes and spaces do not matter.

- The code works once and for 5 minutes. A code printed before the pane started is refused.
- The first valid code wins. While a login is active, every other code is refused. The page says "A login is already active. Lock it first, or wait until it ends."
- A login lasts 12 hours at most. It ends earlier when you press Lock or when the pane restarts.
- The command opens no browser and puts no code in a URL.
- Without a key it prints `no owner key` with the path of the `.env` file it read, and stops.

Each write is a preview first. You confirm it within 10 minutes, and it runs once. The write goes to the memory folder the pane shows.

## Lock and stop

- **Lock:** press Lock in the line under the top bar, on any screen opened at `http://helm-cp.localhost:<port>`; the Unlock screen then says the login has ended. The Waiting for you page the server still draws (`http://helm-cp.localhost:<port>/waiting`) keeps its own Lock. The login ends; the pane keeps running for reading.
- **Stop:** press Ctrl-C in the terminal that runs `harness web`; a SIGTERM, or closing that terminal, stops it the same way. Compose stops both containers and `harness web` empties its owner-calls folder. A stop ends the login. The next start needs a new code.

## Several panes, one per project and memory folder

Each project runs its own Control Plane from its own `harness/` copy. Each has its own memory, key, log and settings, because it takes them from its own project. Give the second one its own ports at launch, or it refuses with `port 18766 on 127.0.0.1 is in use`.

```sh
# terminal 1: project A
cd ~/work/project-a
harness/bin/harness web

# terminal 2: project B
cd ~/work/project-b
HELM_WEB_PORT=18770 HELM_API_PORT=18771 harness/bin/harness web
```

Each Control Plane runs in the foreground, so each needs its own terminal. Run each unlock from its own project, with the same `--memory` if you gave one; it names that Control Plane's address. A copy of the memory, started with `--memory DIR`, runs beside the project's own.

### The pane's variables

No variable is required. The `HARNESS_WEB_` value settings pass from the environment of `harness web` into the API container by name; the ports are given at launch and the memory and workspace folders are mounted, not passed. The pane does not read them from `.env`; only the owner key comes from there. A JSON settings file can hold the same values, with the names in lower case and without the prefix, for example `{"feature_prefixes": ["ABC", "XY"]}`. The environment wins over the file.

| Variable | Default | What it sets |
|---|---|---|
| `HARNESS_WEB_MEMORY_ROOT` | `<project>/<memory>` | The memory folder the pane shows and writes to. `--memory` sets it. |
| `HARNESS_WEB_WORKSPACE_ROOT` | `<project>` | The folder whose `.env` the pane and `harness web unlock` read. `harness web` and `harness web unlock` refuse any other folder than the project, because the containers see only the project. Leave it unset. |
| `HELM_WEB_PORT` | `18766` | The front end's port, published on 127.0.0.1. Given at launch, never read from `.env` or the settings file. |
| `HELM_API_PORT` | `18767` | The API's port, published on 127.0.0.1. Given at launch. |
| `HARNESS_WEB_HOST` | `127.0.0.1` | The only accepted value. |
| `HARNESS_WEB_REFRESH_SECONDS` | `2` | How often the pane checks memory for changes; `0` reads it on every request. |
| `HARNESS_WEB_FEATURE_PREFIXES` | none | The feature id prefixes the pane links, comma-separated, 2 to 6 capital letters each. With none set, any 2 to 6 capital letters count. |
| `HARNESS_WEB_PR_URL_BASE` | none | Where a PR number links to. It starts with `https://` and ends with `/`. With none set, PR numbers stay plain text. |
| `HARNESS_WEB_PR_REPO_NAME` | `the repository` | The repo name in `<repo>#1234` references. |
| `HARNESS_WEB_GIT_TIMEOUT_SECONDS` | `30` | The limit for each git call the pane makes. |
| `HARNESS_WEB_SETTINGS_FILE` | `<project>/.harness/state/harness-web.json` | The JSON settings file. A missing file is ignored. A relative path is read from the folder `harness web` runs in, and the API container is given that same file as a full path. The folder is the project's state folder; `state_dir` in `.harness/project.json` can name another. The API container can write below that folder, in its `control-pane/`, so the host opens the file through the folder's descriptor without making or replacing any folder on the way, refuses a link or any file that is not a regular one (a link or file where one of its folders belongs too), and refuses a file that names `memory_root` or `workspace_root`: those come only from `--memory`, `HARNESS_WEB_MEMORY_ROOT`, `HARNESS_WEB_WORKSPACE_ROOT` or the project's own folders. |

A session's guard hook refuses agent writes under `.harness/`, so make the settings file yourself in a terminal.

The unlock and write log is `<state>/control-pane/attempts.jsonl`, in the state folder; the API container writes it.

### Limits today, and what to do

**One host name and one cookie for every pane.** Every pane's owner pages live on `helm-cp.localhost`, and the login cookie `cp_owner` is not tied to a port. A browser keeps one such cookie for all panes. When you unlock pane B, the browser drops pane A's cookie, so A's owner pages see no login. Pane A still counts its login as active, so a new code for A is refused until A restarts or 12 hours pass. The page says "A login is already active. Lock it first, or wait until it ends."
*What to do:* use a separate browser profile for each pane. A private window counts as one more profile. If it already happened, restart pane A and unlock it again.

**A code covers only its issue time.** An unlock code carries its issue time and a signature made with the owner key, nothing else. It does not name a port, a project or a memory folder. Two panes that use the same key accept each other's codes.
*What to do:* give each project its own key, in that project's `.env`. `harness web` and `harness web unlock` refuse a key exported in the shell.

**The memory folder must exist.** `harness web` and `harness web unlock` both refuse in one line, exit 2, when the memory folder is missing or holds neither a `modules/` folder nor `STANDARD.md`.
*What to do:* when you start the Control Plane with `--memory DIR`, run unlock with the same `--memory DIR`.

**The pane does not follow `HARNESS_MEMORY_ROOT`.** That variable moves the CLI and the hooks to another memory folder. The pane still shows the project's own memory.
*What to do:* pass `--memory DIR` to the pane.

**`HARNESS_WEB_WORKSPACE_ROOT` moves only half of the key.** `harness web` refuses it unless it names the project: the containers see only the project, and `harness owner` reads `<project>/.env`.
*What to do:* leave the variable unset.

**A broken project file stops the pane.** When `<project>/.harness/project.json` exists but cannot be read, `harness web` and `harness web unlock` stop with an error. They never fall back to the defaults.
*What to do:* repair the file. Any CLI command, for example `harness/bin/harness doctor`, refuses too and prints what is wrong.

**Docker gives the containers' user the same power as yours.** Docker access is root-equivalent on a Linux host. The API container runs as your user with the memory read-only, so nothing in the API can write the memory; only `harness owner` on the host does. A process of your own user can still disturb the hand-off files in `<state>/control-pane/owner-calls/`. It can also run a write's proof directly within its 30 seconds, because `harness owner` keeps no record of the proofs it has run; the page itself cannot replay an owner write.
*What to do:* nothing; this is the same trust as your own user, and the owner's own login is the page's gate.

**Docker Desktop shares the folders; a Linux engine needs 28 or newer.** On Docker Desktop the project, memory and state folders must be ones Docker Desktop shares, or Docker refuses the mounts with its own message. On Linux an engine older than 28 is refused. A first build needs the network.
*What to do:* add the folder in Docker Desktop's Settings > Resources > File Sharing, or in the VM's mount list in Colima or OrbStack.
