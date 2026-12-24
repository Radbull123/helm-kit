# Control plane

The control plane is a small local web page over one project's memory. It shows the board, the questions that wait for the owner and the records behind them. Anyone on the machine can read it. Only the owner can write through it, and only after an unlock: answers to questions, digest verdicts (ok, no or clarify on a decision listed in a digest), a task's status, changed in place, and a comment on a record. The pane never writes memory itself. Each write runs the project's own `harness owner` command, which commits one record.

The pane runs as two Docker containers, the front end and the API, each published on `127.0.0.1` only. Its API refuses a request whose `Host` is not `127.0.0.1`, `localhost` or `helm-cp.localhost` with the port the browser opens, the one `harness web` prints. Owner screens work only on `http://helm-cp.localhost:<port>`.

Every variable named below is listed, with its default, in `../.env.example`.

In this guide `<project>` is the project folder: the folder that holds `harness/`. `<memory>` is the project's memory folder, `<project>/helm-memory` unless the project's `.harness/project.json` names another folder.

## How the pane finds its project

The pane serves the project it is installed in. It finds that project from its own place on disk: the folder above `harness/`. From there it takes the memory folder, its log and its settings file; the owner key reaches it from `<project>/.env` through compose (see Owner key). You set no variable for this, and the folder you start it from does not matter.

## Install

helm-kit installs the pane's code with the rest of the harness: `helm-kit install` clones the release into `<project>/harness/`. The pane runs in two Docker images that `harness web` builds from that copy: the API's, with Python 3.12, git, gitleaks and the release's locked `control-pane` packages, and the front end's, with Node 22, Vite and the front end's locked runtime packages. The API's code is the mounted `harness/` copy itself; it does not run from `harness/.venv`.

It needs Docker Desktop, or Docker Engine 28 or newer with the compose plugin 2.24 or newer. It needs no Node or npm on the host.

`harness web` needs a project the kit installed. Compose refuses a project with no `.harness/project.json`, because that mount does not create its source, and Docker's message names the path.

In a clone of helm-kit itself, the tests start the same two servers directly, from `uv sync --group dev` at its root and `npm ci --ignore-scripts` in `control_plane/web`.

## Owner key

Unlock and writes need the owner key `HELM_CONTROL_PLANE_ENCRYPTION_KEY`: a random text of at least 32 bytes. Without it, the pane starts read-only and logs `owner writes off: key missing or too short`.

Put the key in `<project>/.env`. Make it with `openssl rand -hex 32`: 64 letters and digits. From the project folder, the first command adds one line to `.env` and creates the file if it does not exist. It leaves every other line as it is; the leading `\n` keeps the new line apart when the file does not end with a newline. The second command lets only your user read the file:

```sh
printf '\nHELM_CONTROL_PLANE_ENCRYPTION_KEY=%s\n' "$(openssl rand -hex 32)" >> .env
chmod 600 .env
```

After you add or change the key, stop `harness web` and start it again: compose reads `.env` into the API's container when it starts.

Never overwrite an existing `.env`; it may hold other secrets. If it already has a key line, change that line instead of adding a second one. Use letters and digits only in the key: no quotes, no `$`, no `\`. Compose reads `.env` with its own quoting and `${...}` rules, so a key with those characters is not the key you wrote.

How the key travels:

- Compose's `env_file` reads `<project>/.env` into the API's container, and into no other. That is the only way the key reaches the API: a key exported in your shell reaches no container. Every line of `.env` goes there, and `docker inspect` shows it.
- `harness web unlock` runs inside that container and reads the same key.
- For each write the pane starts `harness owner` with a small, fresh environment and passes the key on to it.

So keep the key in `<project>/.env` only. Do not export it in your shell: there it does nothing for the pane, and a key in a shell leaks into every program that shell starts. Keep `.env` out of git.

## Start

```sh
cd <project>
harness/bin/harness web
```

The first start builds the two images, which takes a few minutes; later starts reuse what Docker cached. It prints two lines, then compose's own output:

```text
Control Plane: http://127.0.0.1:<port>/
Owner: http://helm-cp.localhost:<port>/ (unlock with harness web unlock)
```

Beside the two containers it starts the chat worker on this machine (see "Chat"). The worker waits, and starts no Claude session until the API hands it a turn; the API does so when you press Start in the chat panel and send a message.

- The port is the front end's, 18766 unless `HELM_WEB_PORT` names another; the API's is 18767 unless `HELM_API_PORT` does: `HELM_WEB_PORT=19000 HELM_API_PORT=19001 harness/bin/harness web`. Both are published on 127.0.0.1 only.
- The page is served by Vite in the front end's container; Vite hands `/api`, and nothing else, to the API's container.
- `harness web` takes no option. Any argument is refused before anything starts or is written, exit 2: `harness web: <args> is not an option; harness web and harness web unlock take none (HELM_WEB_PORT and HELM_API_PORT choose the ports)`.
- A project file that cannot be read stops it, exit 1, with `harness web: <that file's sentence>`.
- No git identity for the memory: compose refuses with `git has no user.name for the memory; set it with: git config --global user.name NAME` (or the same for `user.email`).
- A port that is taken: Docker refuses to start the stack.
- Run bare, `docker compose up` refuses and names `harness/bin/harness web`, which sets every variable the compose file needs.

Open the `Control Plane:` address to read. The Control Plane runs in the foreground until you stop it. Ctrl-C stops both containers. If one container exits, compose stops the other, and the API's last line shows above.

A record opens at `http://127.0.0.1:<port>/<collection>/<id>`, the collection being `tasks`, `questions`, `decisions`, `escalations`, `evidence` or `actions`. A record opened under another kind's collection moves to its own, with no step left in the browser's history.

Under Details, every record's own page and an opened item of Waiting for you show its History: everything that happened to the record, oldest first, as `harness thread show` gives it. Each row has its author's label, `Agent` before it when an agent wrote it, the kind unless it is a comment, and the local time. Neighbouring steps of one agent are one closed row; questions, results and errors never fold. An answer shows the picked option and links the decision it wrote; a verdict links the decision that replaced the old one; ids and PR numbers are links; a chat is its title. Another person, `harness` itself and `a commit by hand` stand without `Agent`. It shows the newest 20; the button above them, `<n> earlier entries`, adds the 20 before. It is read without a login. When it cannot be read the block says `The history could not be read. Reload the page to try again.` and the rest of the page stands. When the server does not answer, the block shows the app's server-down sentence instead, or nothing if the frame already says it.

The state row says whose turn the record is, apart from its status: `waits for you`, `waits for the agent` or `nobody's turn`, as `harness` works it out, and names the record it follows from when that is another one. When that is not certain, the row says why.

On an unlocked page the block ends with a field for the owner's own comment. Post sends it at once, with no preview, and it joins the history as one commit; a comment closes nothing and passes the turn to the agent. It holds at most 2000 characters: a longer one is not sent and not cut, and the page says so. When a comment is refused, the page says why. When its outcome is not known, the page says it may have been written. Either way the words stay in the field, and sending them again unchanged never writes them twice. When the login ends, the words stay too: unlock in another tab to send them. Leaving the page drops the words, whatever the case, and a refusal that comes after you left is not shown.

The app also draws home at `/`, a module's board at `/modules/<module>/board`, the questions list at `/questions`, the decisions list at `/decisions`, Waiting for you at `/waiting` and search at `/search?q=<text>`. Each asks the API for lists it filters and sorts on the server, and counts its columns and chips itself. The board leaves out a feature whose status is `retired`; its Show retired switch adds them in a fifth column, `retired`, after `done`, and offers `retired` among the Status chips only then. Home counts the four columns, so a retired feature is in none of its counts. With owner access unlocked on the owner host, a task's own page shows its status as a control that lists the five statuses; the one chosen is written at once. The board's cards carry the same control, and a card dragged onto another visible column takes that column's status; while the write runs the card already stands there, and a refused or unfinished write leaves it where memory holds it, with one line saying why. The board, the questions and decisions lists and Waiting for you also offer a Label row of the labels and tags their records carry, the most used first; the chosen label stays in the address as `?label=<label>`, and the top bar's links to those four screens keep it. A search whose text is a record's id, as typed, in capitals or with its first two letters in capitals, opens that record. Waiting for you shows what `GET /api/waiting` says waits for the owner, and why, and lists a record only while a ticket it belongs to is in progress, blocked or done, so a record that names no ticket, or only pending or retired ones, is left out, unless an agent asked in its history. What cannot be read stands last, under `Cannot be read`, whatever its ticket, and is counted apart, as in `4 · 3 cannot be read`; the number in the top bar counts both. An item whose turn is not certain says `not certain` in its line. Opened, it offers no reply, and `You cannot answer here until this is put right.` stands in the form's place; a form the owner has already used stays, with the words, until another item is opened. After a Post the item leaves the list and stays open. An item with words not yet sent stays open under any filter or order, until another item is opened. A list that is refused shows no number, in its heading or in the top bar. With owner access unlocked on the owner host, the owner answers inside the opened item, and on the page of any record that waits on the owner (an open question, an escalation, a held default, a lead answer, a decision awaiting a verdict): `Agree with the team` approves the team's recommendation, `Answer in my own words` opens a box for the owner's, and the form shows what will be written before anything is, and then the result, all in place. Above the form, `What you decide · team's pick` shows the options the record was asked with, none of them marked or pressable, then the team's recommendation, or a line that says the team gave none. On a question with an open escalation that part links the escalation, whose text the owner decides on, and does not list the question's own options. Locked, off the owner host or with owner writes off, the item or page says why in one line instead of the form, and a record with nothing to decide shows neither. A record Waiting for you does not list keeps its page, its form and its one-line reason there. A write that ends with no answer, or with a confirmation already used, says so in one line that sends the owner to the item's own page to see its state, not to Waiting for you; after a write with no answer, a record's page still offers the Waiting for you button. The old `/reply/<id>` address opens that record's own page. The design book at `/design` draws every shared part from invented samples and asks the API for nothing itself; the frame around it still reads `GET /api/memory` and, for the Waiting count in the top bar, `GET /api/waiting`. The old `/board/<module>` and `/r/<id>` addresses, and the old owner pages under `/owner/`, open the app's Not found screen; they are not redirected.

The daily digest is at `/digest`, which opens the newest day; `/digest/<day>` opens that day. The days are listed beside the page, or in one select on a window narrower than 900 px, each saying how many of its decisions wait for you. The page's head gives the digest file's name, the day's title, Helm's Summary when the file has one, and four counts: waits for your verdict, decisions, open escalations and PRs merged. Under the head, each decision that still waits for your verdict has a card with its title, its plain line, the question it answers and the precedent it rests on. With owner access unlocked on the owner host, the card has three buttons: `✓ ok`, `✕ no, the answer is…` and `Narrow it…`; the last two open a box for your words. Each goes through the same preview and confirm as the reply form on a record's page; the confirm step shows the decision's whole statement, and once the verdict is written the card goes. Below that is the day's report, which only reads: what you decided, each line with a link to its decision; the tasks moved, in the lanes Done today, Started today and New and retired, where neighbouring ids that made the same move share one row; what each lead does next; a write check, which counts your writes by channel and links the flagged records; and Details, folded shut, with every owner record's channel, words and commit. A section with nothing in it says none.

Pointing at a record id the app links, or reaching it with the keyboard, opens after a short pause one small card with the record's kind, id, title and its whole description, in a card no wider than 360 px and no taller than 24 rem that scrolls its text when it is longer; an acceptance id another task holds links to that task, and its card shows the item and the task. The card stays while the pointer is on the link or on the card, closes when the pointer leaves both or on Esc, and only one is open at a time. Ids inside a card are plain links, and its Open ↗ shows the record's page in a new tab. A card reads only that record's `GET /api/{collection}/{id}` and changes nothing; the design book's ids open none. A requested action that another action settles shows that action's status and `settled by <id>`, on its badge and on its card.

On its record page, wherever that page's record is drawn (Waiting for you included), a record shows its parts in one order: its title, its state, its bottom line in a block labelled Summary, a task's checklist, what you decide, your answer or the one already given, then Details. A part the record does not have is left out. Details is closed when the page opens and holds everything the record says: its own sections, its brief, its PRs, the records it relates to and the ids it names. When a record has no bottom line, or a blank one, a question or an escalation shows its Question in the Summary's place, and a decision its Decision, unless its heading or the part you decide already says it.

A task's or a question's brief shows in a block labelled Brief. On its record page, wherever that page's record is drawn (Waiting for you included), the block is in Details, after the record's own sections and apart from a question's Context section. Its hover card shows it whole, and a task's board card shows its first four lines. A pointer the pane cannot resolve shows, in that block, a note naming the file, the anchor and the fix.

## Reading records over the API

The API answers in plain JSON, under `/api`:

- `GET /api/{collection}` lists the records of one kind. The collections are `tasks`, `questions`, `decisions`, `escalations`, `evidence` and `actions`. With no parameter it lists every record of the kind, in the order memory lists them. A collection takes only these parameters:
  - `tasks`: `module`; `status`, repeatable; `iteration`, as the roadmap writes it (a number in its digits); `retired`, `true` for only the features whose status is `retired`, `false` for every other; `label`, see below; `sort`: `priority`, `created`, `-created`, `id` or `-id`.
  - `questions`: `module`; `status`, repeatable; `priority`: `P0`, `P1`, `P2`, `P3`, or `none` for any other priority or none; `blocking`, `true` or `false`; `q`, words that must all occur in the title; `label`, see below; `sort`: `priority`, `id`, `title`, `status`, `blocking`, `module`, `task` or `created`, each with a leading `-` for descending.
  - `decisions`: `status`, repeatable; `by`: `owner`, `product`, `lead`, `default` or `inferred`; `q`; `label`, see below; `sort`: `id`, `title`, `status`, `by`, `question` or `created`, each with a leading `-` for descending; `limit`, at least 1.
  - `escalations`, `evidence` and `actions` take none.

  `label` is one lower-case word or kebab-case words (`oauth2`, `control-plane`), at most 200 characters; any other value is refused with 422. It keeps only the records that carry it: a task's feature `labels`, any other record's `tags`, a list or comma-separated text, compared in lower case.

  A text value holds 1 to 200 characters and a repeated parameter at most 10 values. The filters given all apply; then `sort` orders the records, those without the sorted value last either way and ties by natural id; then `limit` keeps the first ones. Without `sort` the order is memory's.
- `GET /api/waiting` answers `{items, unread}`. `items` lists each record whose turn is the owner's, as `harness` works it out, once, and after them each record that may be the owner's, because something about it cannot be read. `reason` is the first that holds: `escalation`, `held-default`, `lead-answer`, `owner-question`, `helm-question` or `decision`; else `agent-question`, a question an agent put in the history, `proposed-item`, an item that waits on a task's checklist, or `unreadable`, a record of the second kind. An item carries the `record` whole, as its own address answers it; `turn`, as the thread route answers it; `escalation`, the open escalation it waits under, and `held_answer`, the decision a lead's answer or held default names, each whole or null; `bound` and `bound_section`, the record and the section of it the owner's answer or verdict binds to, both null when no reply would bind and whenever `turn` has a `problem`; `verdict`, whether that reply is a verdict on a decision; and `waits_since`, the created time the wait counts from (the escalation's, for an escalated question), null when there is none, and for `agent-question` and `unreadable`. `unread` names each file that may hold a waiting record and cannot be read, as `{name, problem}`: a roadmap by its path in the memory, or a record whose id is not its file's name. A damaged evidence record or action that has no thread is not named there; `harness doctor` names it. No parameter leaves one out. It takes `reason`, repeatable, at most 10 values; `module`, the record's, 1 to 200 characters; `priority`: `P0`, `P1`, `P2`, `P3`, or `none` for any other priority or none; `label`, as above, the shown record's, never its escalation's; and `sort`: `priority` (the default: P0 to P3, then none, the longest wait first within each), `since` or `-since`. Items with no `waits_since` go last within their priority group in the default order, and last in `since` and `-since`; ties go by natural id. An `unreadable` item comes after every other in any order. A record is listed only while a ticket it belongs to has a status other than `pending` or `retired`, except an `unreadable` one and one where a line in the history gave the owner the turn: those are listed whatever the ticket. A question belongs to the ids in its `feature` field, each a task or an iteration (the features of that iteration in the question's own module); an escalation or a decision belongs to those of the question it names, and a decision also to each feature whose `decision_refs` names it. A record that names no ticket is not listed, and one whose id, question or ticket status memory cannot resolve stays listed. The lists of questions, decisions and escalations still show every record. When harness refuses the list, because git fails or a folder cannot be read, this route answers 503, and `detail` is harness's own reason.
- `GET /api/waiting/decides/{id}` answers `{"decides": true}` when an owner reply would bind to that record, by the rule the reply guard applies and whether or not `GET /api/waiting` lists it, and `{"decides": false}` otherwise, for an id memory does not hold too. It answers on every host the pane answers, like every read, and carries no text and no rec-tag; those stay behind `GET /api/owner/targets/{id}`.
- `GET /api/records` lists every record of every kind, in memory's order (tasks, questions, decisions, escalations, evidence, actions). It takes `id`, repeatable and matched exactly, `q` and `limit`.
- `GET /api/records/{id}/thread` answers a page of one record's history, `{total, entries, older, turn, mentions, acceptance_mentions}`: the newest 20 entries, oldest first, each with `id`, `at`, `author` (`kind`, `owner` or `session`, `label`, and `agent`, whether an agent wrote the words), `entry_kind` and `text`, and, each null where the entry has none, `picked` (`letter` and `text`), `decision`, `verdict`, `before` and `after`. The history holds what happened before the record had a thread too: its answers, notes, verdicts and changes of state (`contract/CONTRACT.md`, "Read a record's history"). `turn` says whose turn the record is: `whose` (`owner`, `agent` or `nobody`), `record`, the record that says so, `entry`, the history line that passed the turn, null when the record's state decides, and `problem`, why it is not certain, null when it is. `mentions` and `acceptance_mentions` are the records and checklist items the page's entries name, as in a record's own reply. `before=<older>` reads the 20 before them; `older` is null when there are none. It needs no login. It answers 404 for an id memory does not hold, and 500 when harness cannot give the history.
- `GET /api/{collection}/{id}` answers one record, whole. A record asked under another kind's collection answers 308 to its own collection. Every record's reply carries `title`, the title it writes or null when it writes none, and `statement`, a decision's whole `Decision` section (null for every other kind); a decision whose heading only repeats its statement, as one made without `--title` does, has `title` null. `q` and `sort=title` do not read the reply's `title`: they read the heading's title, or the id when there is no heading, so a decision with a null `title` is still found by, and sorted under, its heading. A decision with no heading shows its statement, not its id, on the record screen and in lists. A record's reply also carries `acceptance_mentions`: each acceptance id (`AC-…`) its own texts name that another task holds, with `task`, the task that holds it (the first by natural id among the holders in the record's own module, else the first by natural id); an id the record holds itself is left out, as its own id is left out of `mentions`. A task's `fields` carry its feature's `labels`, `severity` and `bottom_line`, each null when the feature has none. A front-matter value in double quotes as a whole is given with its JSON escapes decoded, or as written between its quotes when they stand for no text. Every record's reply also carries `settled_by`. For a `requested` action that another action's `outcome_of` names, it is that action (`{id, kind}`), and the reply's `status` is that action's status. For every other record it is null, and `status` is the record's own. `fields.status` always keeps what the file writes. A task's and a question's `created_at` is the time of the first commit that holds it (`created_source` is `git`), so revising, claiming or answering a question does not move it; a question no commit holds yet has its `recorded_at`, and a task no commit holds yet has the time of its first evidence, if any. A shallow clone of the memory dates older questions to the oldest commit it keeps. A task's and a question's reply also carries `brief`, the brief its own `brief` key points at: `modules/<module>/domain/<file>.md#<its id>`, a roadmap feature's key or a question's front-matter key, where `<module>` is the folder the task's roadmap sits in or the question's `module` field. `brief` is null only when the record has no `brief` key, and for every other kind. Otherwise it is `{state: "shown", file, anchor, text}`, where `text` runs from the domain file's heading line that holds `<a id="<its id>"></a>` to the next heading of the same or a higher level outside a fenced block, scrubbed. Or it is `{state: "unresolved", file, anchor, module, reason}`, where `reason` is `elsewhere` when the value is not a pointer to the record's own module and id (`null` and `""` included), `no-file` when there is no readable file at exactly that path inside the memory (`INDEX.md` does not count and no link is followed), `no-anchor` when no heading line holds the anchor, and `empty` when the brief has no text. The brief is display context: an owner's answer or verdict binds to the bound record's own section, never to its brief.

  A task's own address takes one parameter, `checklist`, and refuses any other with 422. With `checklist=true` (the record page sends it), the reply's `checklist` lists the feature's checklist, worked out by the rule `harness complete` uses: one row per acceptance item that carries an id, in the feature's order. Each row has `id`; `text`, the item as written; `tag`, the mark of that text which a click sends back; `state`, which is `pass`, `fail`, `inconclusive` or `missing` as `harness complete` reports it, else the result its deciding evidence writes; `deciding`, the evidence that decides it, the latest for the item at the feature's `artifact_rev`, null when the item is missing; and `older`, every other evidence record for the item in the feature's module, at any revision, newest first. Each evidence entry has `id`, `kind`, `artifact_rev` and `result`, which is `pass`, `fail` or `inconclusive`, else the result the evidence writes. Items that wait for the owner come last: their `state` and `deciding` are null and `older` is empty. A feature with no such item answers `[]`.

  `checklist` is null without the parameter, including in every list and waiting entry; for every other kind; and when harness cannot work through the feature's records, where `harness complete <module> <id>` shows where it stops. The rows are read from memory as it is when you ask, so while a re-read of memory fails they can be newer than the rest of the reply.
- `GET /api/memory` names the memory folder, its modules and when it was last read. When memory could not be read again since, `reload_failure` gives when and the error's type, and the API keeps answering from the last good read.
- `GET /api/settings` says how PR numbers link: `pr_url_base` (null when unset) and `pr_repo_name`.
- `GET /api/access` says whether owner writes are on: `writes` is `on` or `off`, and `env_file` names the `.env` the key goes in when they are off. It answers on every host the pane answers and holds no login state and no token.
- `GET /api/digests` lists every digest day, newest first, under `items`: `day`, `label` (such as `Mon 21 Dec`) and `waits`, how many of its decisions still wait for the owner's verdict. When harness cannot read them it answers 503, and `detail` names `harness doctor`.
- `GET /api/digests/{day}` answers one day as `harness digest show --date <day> --json` prints it, scrubbed. A `{day}` that has no digest file, is not a date, or is later than today anywhere on earth is 404. When harness cannot read the day it answers 503 and `detail` names `harness digest show --date <day>`. A digest file that is not UTF-8 text closes only its own day; a digest file the API may not open, or a decision record harness cannot read, closes every day.

Every error the API answers is its HTTP status with one body, sent as `application/problem+json` (RFC 9457): `{"type": "about:blank", "title": "<status phrase>", "status": <n>}`. The API answers:

- 404 for an unknown record id or an unknown path, under `/api` or outside it: the API serves nothing outside `/api`;
- 405 for a method the route does not serve, with `Allow` naming the one it does;
- 403 for a request whose `Host` is not one the pane answers, on any path;
- 422 for a parameter the route does not take, or a value outside what it allows;
- 503 when harness cannot read a digest, with `detail` naming the command that shows why, or refuses the waiting list, with `detail` giving its reason;
- 500 when anything fails while answering; nothing of the error reaches the reply, and the API's terminal keeps it.

The owner's routes are under `/api/owner` and answer only on `http://helm-cp.localhost:<port>`: `POST unlock`, `GET session`, `GET targets/{id}`, `POST previews`, `POST writes`, `POST changes` and `POST lock`. Each POST takes an `application/x-www-form-urlencoded` body, the form the API document names, and every POST is checked at the route, in this order: host, origin, `Sec-Fetch-Site`, rate (20 owner POSTs a minute), content type, length (24 576 bytes at most, which holds 2000 characters of any alphabet), then, except on unlock, the login, then the body, the CSRF token (every POST but unlock) and, on a write, the one-time confirmation its preview gave, which is spent before `harness owner` runs. `POST changes` takes no confirmation: it runs `harness owner status` once, which refuses a change whose `from_status` is no longer the task's status, or, for a comment, `harness owner comment` once, which writes one turn id once, or, for a checklist click, `harness owner checklist` once, which refuses an item whose `tag` is no longer that of its text. The two reads check the host, then `Sec-Fetch-Site`, then, for `targets`, the login. A refused call is the problem body with a `reason`, the check's own word, such as `csrf` or `confirm spent`; a refusal of `harness owner` is a 409 with `reason` `cli`, the CLI's own reason in `detail` and its kind in `refusal` (`stale`, `busy`, `other`, or empty when the CLI named none or could not start), and, on `changes`, `current_status`, the task's status as the CLI read it. A CLI that started and gave no answer is a 200 with `status` `stopped`, since its write may have landed. Without a key, `lock`, `previews`, `writes`, `changes` and the chat's `start`, `finish` and `turns` answer 405 and `unlock`, `session` and `targets` 404.

Three replies under `/api` come from Vite, not the API, so none of them is a problem body:

- an empty 403 to another site's request that is not a navigation;
- Vite's own plain-text 403 for a `Host` outside the ones it allows;
- Vite's own plain-text 502 when the API does not answer, because it stopped or is still starting.

## Unlock

In a second terminal, outside Claude Code and outside an IDE that runs its extension:

```sh
cd <project>
harness/bin/harness web unlock
```

`harness web unlock` runs inside the API's container while the stack runs, so it holds the same key and names the port the browser opens. It takes no option. When the stack is down, Docker says that the `api` service is not running. It prints a code and the address to type it at:

```text
Unlock code: XXXX-XXXX-XXXX-XXXX
Valid for 5 minutes, once. Type it at http://helm-cp.localhost:<port>/unlock
```

Open that address and type the code. Letter case, dashes and spaces do not matter.

- The code works once and for 5 minutes. A code printed before the pane started is refused.
- The first valid code wins. While a login is active, every other code is refused. The page says "A login is already active. Lock it first, or wait until it ends."
- A login lasts 12 hours at most. It ends earlier when you press Lock or when the pane restarts.
- The command opens no browser and puts no code in a URL.
- Without a key it prints no code, exit 1: `harness web unlock: no owner key: add HELM_CONTROL_PLANE_ENCRYPTION_KEY (32+ bytes) to <project>/.env, then start harness web again`.

An answer or a Waiting-page verdict is a preview first. You confirm it within 10 minutes, and it runs once. The words written, and the questions settled, are those the preview showed: when they would be others, nothing is written. The confirm step shows what you decide on and what you say; the bound tag, the statement, the source and the file names are under a closed Details. After the write the page says in one sentence what was recorded, links the decision it made or settled, and is read again, so the record on it shows as memory now holds it; the commits are under Details. When `harness owner` refuses, the page gives its reason and is read again too; when the text you answer, or what your reply would record, changed meanwhile, the page says so in its own words, and what you typed stays. When a write stopped before its last step, the page says `Not finished` and which part is recorded: when an answer's decision is written and its question is still open, send the same answer again on the question's own page to finish (another answer is refused; an escalation's page links the question, because the decision closed the escalation); when only the question was marked as taken, nothing you said is recorded, and you can send any reply. When the command gave no readable result, or says that its last step may be written, the page says `Outcome unknown`, and links the decision when that one is known to be saved. A task's status change is written at once, with no preview; it is refused, and nothing is written, when the task's status is no longer the one the page showed. A comment on a record is written the same way. So is a click on a task's checklist. Every item on it is approved, except one marked `waiting for you`, which was proposed to you. On an unlocked page of a task that is neither `done` nor `retired`, Approve and Reject settle a waiting item, Reject takes an approved one off the list, and the field under the list adds one: a single line of at most 2000 characters. A longer text is not sent and not cut, and the page says so. When an item changed or left after the page loaded, the click writes nothing and the page says so. Every write goes to the memory folder the pane shows.

## Lock and stop

- **Lock:** press Lock in the line under the top bar, on any screen opened at `http://helm-cp.localhost:<port>`; the Unlock screen then says the login has ended. The login ends, and an open chat with it; the pane keeps running for reading.
- **Stop:** press Ctrl-C in the terminal that runs `harness web`. Compose stops both containers. A stop ends the login and an open chat. The next start needs a new code.

## Chat

The chat is a Claude session that works like a lightweight lead for the question, escalation or decision you have open. It knows
what Helm knows (`harness/ENTRY.md` and Helm's rules, `harness/core/rules/helm-kit.md`), has no tool of any kind, and writes
nothing itself: each turn, yours and the session's, is written into that record's newest conversation in memory by
`harness owner converse`, one commit per turn.

The panel sits on the right of every screen. Chat opens it and Hide chat folds it; folding it ends nothing. It is bound to the
question, escalation or decision you opened last, a list screen keeps that record, and it shows the record's newest conversation as
memory's HEAD holds it: what each side said, in order, under `You` or `The session`, with the newest message in view. A line typed inside a message that reads exactly as the file's own `**Owner** · <time>` or
`**Session** · <time>` line splits that message in two on the panel only; memory and the session keep it whole.

Start opens the chat on that record. No setting and no restart is needed, and until you press it the chat takes no message. Your first message
starts a new conversation, and its first line becomes the conversation's title. While the chat is open the panel stays on its record,
whatever record you open, and its head says `Open chat: <id>`. One chat is open at a time in a Control Plane.

Finish ends the chat at once and takes no message after it. The conversation stays in the record, and the next Start opens a new one.
Lock and stopping harness web also end a question still being answered: it is kept, and the record says who ended it. When your login
ends by itself, that question still gets its answer. The record's words for a question that was ended are one of these:

- `Finish was pressed before the session answered; this question has no answer`
- `the Control Plane was locked before the session answered; this question has no answer`
- `the chat worker was stopped before the session answered, as it is when harness web stops; this question has no answer`

Send shows your words and The session is answering… until the turn is in memory, then the conversation as memory holds it. The session
takes one turn at a time, so the box and Send are off while a turn runs; Finish is not. A refused turn shows a sentence that names why
and puts your words back in the box; a turn memory did not take also shows the session's reply, marked Not kept. When the API cannot
say whether memory took the turn, the panel shows its sentence telling you to open the record's page before sending again, not a
refusal, and leaves the box empty so one Send cannot write the turn twice. A reply too long for its block is kept cut and marked
`[reply cut]`.

Where the chat cannot be used the panel says why and how, and offers no box to write in. These are its sentences:

- `Talking to the session works only on http://helm-cp.localhost:<port>. Open the page there.`
- `Unlock as the owner to talk about a record: run harness web unlock.` With the owner writes off it says `Read-only. Answering here is off: ...` and names the `.env` file instead, because unlock needs that key.
- `Open a question, escalation or decision to talk about it.`
- `The chat worker is not running; stop the Control Plane and start it again with harness web.`

### Before your first Start

The chat runs on your own claude.ai login and never on an API key, as intake does. Each message you send uses your plan's limit. The
[Agent SDK's page](https://code.claude.com/docs/en/agent-sdk/overview) says:

> Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate limits for their
> products, including agents built on the Claude Agent SDK. Use the API key authentication methods described in the Quickstart instead.

Read it and decide for yourself before your first Start.

A `"chat"` line in `.harness/state/harness-web.json` is from an earlier release and does nothing now. `"off"` no longer turns the chat
off: without Start the chat takes no message. You can delete the line.

### The login

The chat has no login of its own. It uses the login of the project's first Claude profile, the first of `profiles` in
`.harness/project.json`. If you are logged in there, there is nothing to do. When that login is missing or expired, every turn is
written `failed` with the command to run, in any terminal:

    env -u CLAUDE_CONFIG_DIR claude auth login

That is the command for `~/.claude`. For any other profile it names the folder, for example:

    CLAUDE_CONFIG_DIR=~/.claude-work claude auth login

For `~/.claude` the variable is left out, not set to that folder: on macOS Claude Code keeps a login made with the variable set
under another name.

The session takes the login of that profile; no hook, plugin, MCP server, `CLAUDE.md` or memory reaches it, and it can call no tool.
A file you name in your message with `@` and its path is still read, and its text goes to the model; a relative path starts at
`<state>/control-pane/chat`. A profile that holds only an API key counts as not logged in. The `env` map of the profile's
`.claude.json` (`~/.claude.json` for the profile `~/.claude`) still applies, an API address included. If you are logged in and every
turn still fails with the login command, remove the API key, token or cloud account from that `env` map. The session leaves no
transcript. While a turn runs, the profile lists it as a live session, `chat-` and two characters, and it refuses messages from your
other sessions. It runs `claude-sonnet-5-5` at effort `medium`. Endpoint-managed policy still loads; a turn whose session is offered
any tool is written `failed`.

A `.harness/chat-claude/` folder is left from a release that gave the chat its own login. Nothing uses it, and helm-kit never deletes
it, because it holds a login. To remove it, run `CLAUDE_CONFIG_DIR="$(pwd -P)/.harness/chat-claude" claude auth logout` in the project
folder, then delete the folder.

### The chat's API

`GET /api/owner/chat/<id>`, for the unlocked owner on `helm-cp.localhost:<port>`, as the target read is asked, and
`GET /api/owner/chat`, the same read with no record bound, answer
`{"open", "record_id", "worker": "alive" | "missing", "conversation": {"path", "size_bytes", "messages": [{"author": "owner" | "session", "text"}]} | null}`:

- While a chat is open, `open` is true and `record_id` is its record, whatever id was asked. `conversation` is this chat's own, null
  until its first turn is in memory.
- With no chat open, `open` is false and `conversation` is the newest one of the record asked for, as memory's `HEAD` holds it, so a
  file a killed write left uncommitted is never shown. The bare read answers `record_id` and `conversation` null.
- `messages` is what each side said, in order; the file's front matter, title and turn marks are in no reply.
- `worker` is `missing` when the worker's heartbeat is more than 15 seconds older than the API's own probe.
- 404 for an id that is not a question, escalation or decision in memory, unless a chat is open.

A chat is open from Start to Finish, for the login that pressed Start and while the worker that ran then still runs. Only the API's
process holds it, so no restart leaves one open.

`POST /api/owner/chat/<id>/start` and `POST /api/owner/chat/<id>/finish` pass the owner gate as every owner POST does, take the form
field `csrf` alone and answer as the read does. Start changes nothing when a chat is already open, on any record; it gets 503 `chat
worker` when no worker runs. Finish ends the record's open chat and its running turn, and answers once memory holds that turn; with
nothing open it changes nothing. Start answers 404 for a record the chat does not take; so does Finish when no chat is open. Each
leaves one line in `attempts.jsonl` when it changed something: `started` or `finished`.

`POST /api/owner/chat/<id>/turns` passes the owner gate as every owner POST does. It takes the form fields `csrf` and `text` (1 to 2000 characters, not all blank).
It hands the turn to the session (your words, the record and the conversation so far,
each scrubbed, after the chat's role, `harness/ENTRY.md` and `harness/core/rules/helm-kit.md`, scrubbed too). A file or folder your
own words name with `@` is opened by the
session and sent too, not scrubbed. Start its path at `/` or `~/`: a short path is looked up from the chat's own folder, `<state>/control-pane/chat`.
The API then renders one turn block (your words and the session's ending, scrubbed, at most 65 536 bytes), and runs
`harness owner converse` with it. The first turn after Start begins a new conversation; every later one goes on with it, and the
session is given it as "the conversation so far". The pane reads HEAD with git under PATH, HOME and LANG alone, never the owner key.

- 200: `{"turn_id", "status": "answered" | "stopped" | "failed", "reason", "commit", "conversation"}`. `reason` is the session's sentence when it
  stopped or failed the turn. `commit` is null when a retry found the turn already written. A write that is not written is tried again under the same turn id, at most 3 attempts, 1 and 2 seconds apart; the CLI writes a turn id at most once, so a retry of a write that landed reports it written with no new commit. `conversation` is the record's newest conversation as HEAD holds it after the write, the new turn in it. A turn the worker does not answer in 150 seconds (its own 120, 5 to read a stopped session, 20 for the SDK to close it and 5 to hand the reply back) is written stopped, reason the session did not answer within 120 seconds; send again.
- 409 `chat not open`, with `detail`: `the chat is not open; press Start to open one`: no chat is open on this record. Nothing is
  handed on or written.
- 409 conversation full, detail this conversation is full; press Finish, then Start to open a new one: the conversation could pass 262 144 bytes with one more block. Nothing is handed on.
- 409 turn running, detail another turn of this chat is still running; send this one when its answer is in: one turn runs at a time in a pane, from its session to the end of its memory write. Nothing is written for the refused turn.
- 502 `not written`, `detail` `not written: <the CLI's reason>; nothing was kept, send it again`, and `reply`, the session's part, which memory did not keep. Memory is unchanged. When a killed write's leftover is on disk the CLI's reason names harness doctor, which names `harness converse-clear <id>`; run it, then send again. A refusal that says the turn may be written (the memory's head moved while it committed) is not this: it is not reported as not written.
- 502 with no `reason`, `detail` `this turn may have been written: <the CLI's reason>; open this record's page to see what memory holds before you send it again`: an attempt was refused with that sentence, or the CLI was stopped or gave no readable answer, and no later attempt wrote it, so memory may or may not hold the turn. There is no `reply`; the record's page shows what HEAD holds.
- 400 `form` for a form that is not one turn, blank words included. 404 for an id that is not a question, escalation or decision
  in memory.
- Each turn the chat takes (every one but a 404) leaves one line in `attempts.jsonl`, with `kind` `chat` and `id` the record's: `written: <status>` with
  its commits, `not written: <the CLI's reason>`, `may be written: <the CLI's reason>`, or `refused: <reason>`.

### The chat worker

`harness web` starts the chat worker on your machine beside the two containers, and it waits there until harness web stops. It starts
no Claude session until the API hands it a turn. What it does and says:

- `harness web` starts the worker under `env -i` with `PATH`, `HOME`, `LANG` and `USER` (your user name, without which Claude Code
  does not find its login in the macOS Keychain), and with `CLAUDE_CONFIG_DIR` when the first profile is not `~/.claude`, so none of
  intake's credential variables reaches it: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`,
  `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY` and `ANTHROPIC_PROFILE`.
  Started another way with one of them set, the worker refuses itself, exit 2: `the chat worker refuses to start: <VARIABLE> is set; the chat runs on the Claude login only, so unset it
  and start harness web again`.
- An Anthropic profile, exit 2: `the chat worker refuses to start: <home>/.config/anthropic/active_config holds an Anthropic profile,
  which would outrank the chat's Claude login; remove it or log it out with ant auth logout` (or a file under `configs/`).
- Running, it writes `<state>/control-pane/chat/worker.alive`, holding its process id, every 5 seconds. When it finds another worker's
  id there, a newer harness web serves this project, and it stops itself. For those 5 seconds a turn can run in both; it is written
  once, and may be written as stopped.
- The API hands it each turn through `<state>/control-pane/chat/queue/`: `<turn>.turn.json` from the API, `<turn>.reply.json` from
  the worker, both deleted when the turn ends; the worker clears the folder when it starts and drops a file that is not a turn.
  Before each turn the API stamps `<state>/control-pane/chat/probe` and counts the worker alive while `worker.alive` is no more
  than 15 seconds older; otherwise Start or the turn gets 503 `chat worker`, `detail`
  `the chat worker is not running; stop the Control Plane and start it again with harness web`, and nothing is handed on or written.
- A turn's file stays in the queue while its session runs. The API takes it away at Finish and at Lock; the worker then interrupts the
  session and closes it. Closing the page ends nothing: the turn runs on, and its answer is written to the record.
- Ctrl-C in harness web's terminal, closing that terminal, and a normal kill of the worker stop it. It hands a running turn back as
  stopped, then ends its session. `kill -9` gives it no time: a session already running reads its one answer to the end, on your plan,
  and the turn is written stopped, the session did not answer within 120 seconds.
- A turn its session does not finish in 120 seconds is interrupted and written stopped: the session did not answer within 120 seconds; send again.
- A turn whose session ends in an error is written `failed`, with one of these sentences:
  - a missing or expired login: `the Claude login of the profile ~/.claude is missing or expired; in a terminal run env -u CLAUDE_CONFIG_DIR claude auth login, then send again`,
    or, for another profile, `the Claude login of the profile ~/.claude-work is missing or expired; in a terminal run CLAUDE_CONFIG_DIR=~/.claude-work claude auth login, then send again`;
  - a session that cannot start, or that raises any error the others do not name: `the chat session could not run; tell Helm`. The
    worker goes on to the next turn;
  - a session whose `init` message lists any tool, its answer discarded: `the chat session was offered tools it must not have; tell Helm`;
  - any other error result: `the model ended the turn with an error; send again`.
- It logs one JSON line per turn to `<state>/control-pane/chat/worker.log`, the last 1000 kept: `at`, `turn_id`, `status`,
  `offered_tools` (the tools the session's `init` message listed), `model`, `duration_ms`. Never your words or the reply.

## Several panes, one per project

Each project runs its own Control Plane from its own `harness/` copy. Each has its own memory, key, log and settings, because it takes them from its own project. Each runs as a compose project of its own, `helm-cp-<folder>-<checksum>`, so one project's `harness web` never replaces another's containers. A second project must take other ports:

Terminal 1: project A, on 18766 and 18767

```sh
cd ~/work/project-a
harness/bin/harness web
```

Terminal 2: project B

```sh
cd ~/work/project-b
HELM_WEB_PORT=18866 HELM_API_PORT=18867 harness/bin/harness web
```

Each Control Plane runs in the foreground, so each needs its own terminal. Run each unlock from its own project; it names that Control Plane's address.

### The pane's variables

No variable is required. Every line of `<project>/.env` reaches the API's container, and shows in `docker inspect`; a `HARNESS_WEB_*` line there takes effect in the API, except `HARNESS_WEB_PORT`, which compose sets. A variable exported in the shell reaches no container. A JSON settings file can hold the same values, with the names in lower case and without the prefix, for example `{"feature_prefixes": ["ABC", "XY"]}`. The environment wins over the file. There is no `--memory` any more: the pane shows the project's own memory. The unlock and write log goes to `<state>/control-pane/attempts.jsonl`.

| Variable | Default | What it sets |
|---|---|---|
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
*What to do:* give each project its own key, in that project's `.env`.

**The pane does not follow `HARNESS_MEMORY_ROOT`.** That variable moves the CLI and the hooks to another memory folder. The pane shows the project's own memory, and there is no `--memory` any more.
*What to do:* to look at another memory folder, use the CLI with `HARNESS_MEMORY_ROOT`.

**A broken project file stops the pane.** When `<project>/.harness/project.json` exists but cannot be read, `harness web` stops with that file's sentence, exit 1. It never falls back to the defaults.
*What to do:* repair the file. Any CLI command, for example `harness/bin/harness doctor`, refuses too and prints what is wrong.

**A git name or email with `"`, `\` or a new line.** The container's gitconfig holds each inside double quotes. A pair of `"` is dropped without a word: `Mira "M" Example` from your global git config commits as `Mira M Example`. A lone `"`, a `\` before a letter git has no escape for, or a new line makes git refuse the config: previews still work, but every write stops before it changes the memory, and the page says `Outcome unknown`, with `the harness CLI ended without a readable result` under Details. After a `"` that closes the quotes, a new line instead starts lines git reads as config of their own, sections included. `#` and `;` are fine.
*What to do:* use a name without them for the memory, for example through an `includeIf "gitdir:…"` rule.

**`commit.gpgsign` in the memory's own `.git/config`.** The container has no signing key, so every owner write fails with a 409.
*What to do:* turn it off for the memory: `git -C <memory> config commit.gpgsign false`.

**Rootless Docker, or `userns-remap`, on Linux.** Both map the container's uid to another host uid, so files and git ownership no longer match and owner writes fail.
*What to do:* run the Control Plane on a rootful engine without `userns-remap`.

**Docker Engine older than 28 on Linux** can expose ports published on 127.0.0.1 to the local network.
*What to do:* upgrade Docker.

**A port that is taken.** Docker refuses to start the stack.
*What to do:* choose another port with `HELM_WEB_PORT` or `HELM_API_PORT`.

**`harness/control_plane/web/node_modules` after an upgrade.** A release before this one installed the front end on the host; nothing uses that folder now.
*What to do:* delete it, if you like.

**A rollback to a release before this one** leaves this release's stack and images behind.
*What to do:* remove them with `docker compose -p <name> down --rmi local`, `<name>` being the `helm-cp-…` project `docker compose ls -a` lists.

**`helm-kit uninstall`** leaves the project's `helm-cp-…` containers, network and images behind: the kit runs no docker command.
*What to do:* remove them with `docker compose -p <name> down --rmi local`, `<name>` from `docker compose ls -a`. It needs no compose file, so it works after `harness/` is gone.

**No network.** `harness web` builds before it starts, and the build may need the network.
*What to do:* `docker compose -p <name> -f <project>/harness/control_plane/compose.yaml up`, without `--build`, starts the last images, with the `HELM_*` variables `harness web` exports set in the shell; compose names each one that is missing.

**The same record id, twice in one second.** On Docker Desktop, an owner write made in the Control Plane and a host agent's harness write in the same second can take the same next record id, because the harness's file lock is not shared across Docker Desktop's VM. git's own lock files still guard each commit. Accepted by the owner (D-T-0140), and re-ruled for the chat (D-T-0190): one commit per chat turn, appending to a conversation file only the control plane writes; the record is written only when a conversation starts. Reopened if a record or a chat turn is ever found duplicated or lost, if a roadmap write is ever found lost, or if a second person writes the memory.

**A lead's roadmap write at the same moment as a status change or a checklist click.** On Docker Desktop, the owner's change rewrites the module's `roadmap.json` inside the api container, whose file lock is not the host's. The CLI compares the file's bytes just before it replaces it and refuses the change when they changed, and the page says to try again; a lead's write to the same roadmap can still be lost in the moment between that check and the rename. Accepted by the owner (D-T-0216).

## When something fails

What `harness web`, the page and the `harness` commands behind it print, and what to do. The marks, such as *(not reproduced)*, are explained in [Troubleshooting](../docs/troubleshooting.md#assumptions-and-failure-modes).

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
| `harness web unlock` where `CLAUDECODE` is set: in a Claude session, or in the terminal of an IDE that runs the Claude extension | Refused before anything is read, exit 1: `refused: harness web unlock: Only the project's owner runs this, in their own terminal or through the control plane. CLAUDECODE is set here, as in a Claude session and in the terminal of an IDE that runs the Claude extension; open a terminal outside both.` |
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
| `harness thread add <id> --text=…` gets a line it cannot keep | Refused, exit 1, nothing written: `no record <id> in the memory; a history belongs to a question, escalation, decision, feature, evidence record or action`, `<id> cannot be read (<reason>); fix it by hand first`, for a comment on a feature or on an id no record has `modules/<m>/roadmap.json is not valid JSON (<reason>); fix it by hand first` or `modules/<m>/roadmap.json is not a JSON object; fix it by hand first` or `modules/<m>/roadmap.json cannot be read (<reason>); make it readable by the user the harness runs as` (a roadmap that is valid JSON of another shape says `modules/<m>/roadmap.json cannot be read (its features are not a list of objects); fix it by hand first`; the roadmaps are read in module name order until one holds the id, so a broken one of any module that sorts before the feature's stops the comment, and for an id no record has any broken one does), `the comment is empty; give its words in --text`, `the comment is <n> characters; at most 2000: shorten it or split it into two comments`, `the memory's pre-commit check refused the commit: <the hook's last line, its advice>; nothing was written`, `the comment commit failed: <reason>; nothing was written`, `git could not read <id>'s history: <git's reason>; try again once git answers`, `git failed before the comment was written: <git's line>; nothing was written; send it again once git answers`, or, when the thread is not UTF-8 text or the harness may not read it, `conversations/<id>/thread.jsonl cannot be read (<reason>); make it readable, or restore the file from git history`. |
| A record's thread changes while a comment is being written, or git is cut off by its timeout after the comment's commit may have landed | Refused, exit 1. The first writes nothing and keeps the other line: `conversations/<id>/thread.jsonl changed while the comment was being written; try again`. The second puts nothing back over a commit that may stand: `the comment commit failed: <git's reason>; the memory's head moved, so the comment may be written; read the record's history before you send it again`. Two harness commands on one machine never meet here: the memory lock makes them take turns, and both comments are kept. |
| `harness thread show <id>`, or the control plane's read of the same history, cannot give the page | Refused, exit 1. As in `thread add`: the unknown id, the record, the roadmap or the thread that cannot be read, and git that cannot read the history. Its own: `<id>'s history has <n> page(s); --page <p> is not one of them`, `no entry <entry id> in <id>'s history; read it again from its newest page`, and `conversations/<id>/thread.jsonl holds a line that is not an entry; restore the file from git history`. Working out whose turn it is can refuse the page too: a question's page when the escalations folder cannot be read, `the folder escalations cannot be read (<the system's reason>), so nobody can say what waits in it; make it readable by the user the harness runs as`, and any page when git fails at that point, `git could not read the records' histories; try again in a minute, and run harness doctor if it stays`. A record without a history is no refusal: `<id> has no history yet` and whose turn it is, exit 0. Nor is another record that the turn rests on and that cannot be read: the page stands, and its `turn` line ends in `; not certain: <the file and the reason>`. Nor is old history that cannot be read: in its place stands one `error` entry by `harness`, `<file> as commit <sha> left it cannot be shown in full: <reason>`, `the answer of commit <sha> cannot be shown in full: <reason>`, `the verdict of commit <sha> cannot be shown in full: <reason>` or `how it ended cannot be shown in full: <reason>` for an action. `<id> went from <state> to <state>, and no commit says so` is a feature that a commit by hand moved without naming it; the entries around it are right. A feature that no command added, such as one of an imported plan, starts at its first move. An action whose own file cannot be read has no page: `<id> cannot be read (<reason>); fix it by hand first`. |
| A comment reached the disk and its commit never landed (the write was killed) | It is not shown, and it stops no chat. `harness doctor` lists the file with the memory's uncommitted changes. The next `harness thread add` on that record writes what `HEAD` holds plus its own line, so the unfinished one is gone: send it again. |
| The owner comments on a record in the control plane (`harness owner comment <id> --turn-id=<32 hex> --text=… --json`, started only by the pane, with the owner proof) | One commit `<module>: <id> comment — <first words>` carrying `Channel: control-pane` and `Rec-Tag: rec:none`; it prints `Recorded via control plane: comment on <id>`. The same turn id again is reported written with no records and no commits: `Recorded via control plane: this comment on <id> was already written; nothing new was committed`. There is no `--dry-run`. When a module's name is so long that the 72-character subject cuts the word `comment` (the name comes twice, in the prefix and in a question's, evidence record's or action's id), `harness pane-log` flags the commit. |
| `harness owner comment` is refused | One JSON line with `refusal` `busy` or `other`. `busy`: `conversations/<id>/thread.jsonl changed while the comment was being written; try again`, and the other writer's line stays. `other`: every refusal of `harness thread add`, a thread with a damaged line, `--turn-id '<x>' is not 32 lowercase hex characters`, and the proof refusals above. Nothing is written, except that `the comment may be written` when git was cut off after its commit may have landed; the same turn id sent again then says whether it was. |
| `whose_turns`, or `waiting_turns` for the whole memory, of `harness_core` is asked and git fails | Refused as a whole: `git could not read the records' histories; try again in a minute, and run harness doctor if it stays`. The same when a folder of records cannot be listed: `the folder <its path in the memory> cannot be read (<the system's reason>), so nobody can say what waits in it; make it readable by the user the harness runs as`. One file that cannot be read costs only itself: it stays in the answer with a `problem`, a record under the id its file name gives, a roadmap under its path inside the memory. `waiting_turns` does not open an evidence record or an action that has no thread, so it does not name a damaged one; `harness doctor` does. |
| A feature's status cannot get its line: git cannot say what `HEAD` holds, the thread cannot be read, or its folder takes no write | `harness feature … --status` and `harness owner status` are refused, exit 1, and the status does not move: `git could not read <id>'s history: <git's reason>; try again once git answers`, `conversations/<id>/thread.jsonl cannot be read (<reason>); make it readable, or restore the file from git history`, or `<the system's reason>; the write was rolled back and nothing was changed`. A write that adds such a line for a decision or a question is refused the same way, and none of it is recorded: an ok on a decision (`harness verdict` or the pane), `harness ask … --reopen`, and a veto that would open a question again. |
| A commit that carries a status line is refused by the pre-commit check, or git times out on it: a `harness feature … --status`, or an ok on a decision, a reopening or a veto made on the host | A feature's move leaves `roadmap.json` and `conversations/<feature id>/thread.jsonl` on disk, uncommitted, and the next write to that `roadmap.json` is refused as a hand edit that says: `a feature's new status is committed with its line: git add conversations/<feature id>/thread.jsonl and commit both files together`. `harness verdict`, `harness ask … --reopen` and a veto by `harness decide` leave every file they wrote on disk the same way, `conversations/<record id>/thread.jsonl` among them; a verdict given in the pane puts its files back. After such an uncommitted change, commit all its files together, or undo them all, before any other write on that feature or record: a comment on it starts again from `HEAD` and drops the line. A host write and a pane write on one record (an owner's ok, a reopening or a veto as much as a feature's move) do not share a lock across the Docker Desktop VM, so in the same moment they can lose a line, as for `roadmap.json`. |
| The owner moves a feature's status in the control plane (`harness owner status <module> <id> --to=<S> --from=<F>`, started only by the pane, with the owner proof) | One commit `<module>: <id> status — <F> → <S>` carrying `Channel: control-pane`, `Rec-Tag: rec:none` and `Status: <F> → <S>`, from any status to any status, `done` and `retired` included, with no review, evidence or decision. The commit holds `roadmap.json` and the feature's `conversations/<id>/thread.jsonl`, with the line `<F> → <S>`. It prints `Recorded via control plane: <id> <F> → <S>`. Its JSON adds `current_status` (the status after the write; in a preview, the status now) and `refusal` (`""` when written). `--dry-run` writes nothing and previews `<id> <F> → <S>`. |
| `harness owner status` is refused | Nothing is written, except in the head-moved case below, where the commit may stand. With `--json`, every refusal is one JSON line naming the kind in `refusal` (without it, a refusal is `refused: <reason>` on stderr): `stale` with `current_status` the status now and `<id> is <now>, not <F>: it changed after the page showed it; reload and choose again` (the pane sent the same move twice, or someone moved it after the page loaded); otherwise `other`, among them `<id> is already <S>; nothing to change`, `--to '<x>' is not a feature status; use one of pending, in_progress, blocked, done, retired`, `unknown feature <id> in modules/<module>/roadmap.json`, `git failed before the status was written: <git's line>; nothing was written; send it again once git answers`, `modules/<module>/roadmap.json cannot be read: <the system's reason>; make it readable and writable by the user the harness runs as, then send it again`, `modules/<module>/roadmap.json is not valid UTF-8 text (<the decoder's reason>); fix it by hand first`, the hand-edit refusal of every roadmap write, the refusals of a status that cannot get its line, above, `the status commit failed: <reason>; nothing was written`, `the status commit failed: <git's reason>; the memory's head moved, so the status may be written; reload the page to see the status now` (git was cut off by its timeout after the commit may have landed, and the commit stays; its `current_status` is empty, as the status read before the write may be stale), and the proof refusals above. When git could not even report the memory's head after the failed commit, the head counts as moved: if `git -C <memory> log -1` does not show the status commit, the new status is still on disk uncommitted and later roadmap writes are refused as a hand edit, so run `git -C <memory> checkout HEAD -- modules/<module>/roadmap.json` to put the roadmap back (it is staged too, and a plain `checkout --` restores from the index and leaves it), then send the status again; the line left in `conversations/<id>/thread.jsonl` needs nothing: the next write drops it. An argv the parser cannot read (a missing `--to`, an unknown flag) exits 2 with usage text, as for the other owner verbs. |
| `roadmap.json` or the feature's `thread.jsonl` changes while an owner status write is being made (another writer, or a lock not shared across the Docker Desktop VM) | Refused with `refusal` `busy`, nothing written; the other change is kept when it lands before the write is compared, and a hand edit in the instant after the compare and before `git add` can be swept into the owner's commit or overwritten: `modules/<module>/roadmap.json, conversations/<id>/thread.jsonl changed while the status was being written; try again`. |
| A feature the owner set `done` in the control plane has no review or evidence | `harness doctor` reports no problem for it, its iteration counts it done (the iteration's own acceptance still needs `pass` evidence), and `harness complete <module> <id>` prints `status: done` and `done by the owner's status write in the control plane, in place of review and evidence`, exit 0. It counts only while the newest commit that moved the feature's status is that write. Every CLI status change, the owner's and a lead's `harness feature … --status` with or without `--decision`, carries a `Status: <from> → <to>` trailer, and that trailer, not the commit subject, says which commit moved the status last; so a long title, or a long module name and id, that cuts the subject at 72 characters does not hide a status move. The owner's write still needs the word `status` inside its cut subject to count as a pane write: when the module name and the feature id together pass 62 characters it stops counting, and `harness doctor` and `harness pane-log` both flag it. A lead's status move after the owner's write ends it, and so does a newer commit with `Status` and `Record` trailers for the feature that `harness pane-log` flags (one claiming the channel by hand, with no `Rec-Tag: rec:none`). |
| What an answer or a verdict would write, or the questions a verdict settles, changed between the preview and the confirm | Refused, nothing written, `refusal` `stale`: `<id> changed after the page showed it, so what would be written is not what you saw; preview it again`. |
| git is cut off after the commit of an answer or a verdict may have landed | Nothing is put back over the commit: `the <step> commit failed: <git's reason>; the memory's head moved, so it may be written; read the record before you send anything again`. The page says `Outcome unknown`. If only an answer's decision landed, send the same answer again on the question's own page to finish, also when the question was escalated; another answer is refused. A verdict has one step: when it landed, the decision no longer waits, and the same verdict sent again is refused. |
| The Control Plane still runs the release from before an upgrade or a rollback | It shows pages as before. After an upgrade across the release that added `--shown-sha256`, each answer, note and verdict is refused, nothing written: `the Control Plane still runs the release from before the last upgrade or rollback, so nothing was written; stop it with Ctrl-C in its terminal, start it again with harness/bin/harness web, then send your reply again`. After a rollback across it, each ends as `Outcome unknown`, though nothing was written. A stop ends the login, so unlock it again after the start. |
| The owner answers, in the control plane, a question that was answered before and reopened | Refused before anything is written: `<Q-id> was answered before by <D-id>, and only a decision that replaces it can answer it again; give it in Helm's chat`. A note is still taken. |
| A question that proposes checklist items gets a default, or an answer in the control plane | Refused, nothing written. `harness decide` and `harness answer` by any `default:` author: `<Q-id> proposes checklist items, and no default settles those; <owner> or Helm answers it`. The control plane's own answer, in its preview too: `<Q-id> proposes <AC-ids>; approve or reject each on the page of <id>, and the last one answers the question`. A note is still taken. On a done or retired feature, whose page has no buttons, the answer is written and the items leave the list. |
| The owner approves, rejects or adds a checklist item in the control plane (`harness owner checklist <module> <id>` with `--approve=<AC-id> --seen=<tag>`, `--reject=<AC-id> --seen=<tag>` or `--add=<text>`, and `--json`, started only by the pane, with the owner proof) | One commit `<module>: <id> checklist — <AC-id> approved, <D-T>` (or `rejected`, `added`) carrying `Channel: control-pane` and `Rec-Tag: rec:none`. It holds the owner's decision, `decisions/INDEX.md` and `roadmap.json`, and on a question's last item also the answer, `approved: <AC-ids>; rejected: <AC-ids>`, which lists each item by its latest click that still stands. It prints `Recorded via control plane: <AC-id> of <id> approved by <D-T>`. There is no `--dry-run`. The page shows the item and not the question, so a question reworded meanwhile is answered all the same; evidence recorded while an item waited counts once it is approved. |
| `harness owner checklist` is refused | One JSON line with `refusal` `stale`, `busy` or `other`, and nothing written, except where `the change may be written`. `stale`: `<AC-id> changed after the page showed it; reload the page`, with the item's tag now in `current_rec_tag`, or `<AC-id> was settled after the page showed it; reload the page`, with none. `busy`: `modules/<module>/roadmap.json changed while the checklist was being written; try again`. `other`: the done-or-retired, same-text and item-text sentences of the `--propose` row in [Troubleshooting](../docs/troubleshooting.md#the-project-file-and-the-hook-files), `--approve and --reject take an AC-<id>, and --seen the t<8 hex> tag the page showed, not '<id>' and '<tag>'`, `<Q-id> is risk-accepted now, and its decision needs a revisit date, which a click cannot give; answer it in Helm's chat`, `<Q-id> is already answered`, a record or `roadmap.json` that cannot be read, naming the file, `git failed before the checklist was written: <git's line>; nothing was written; send it again once git answers`, `the checklist commit failed: <reason>; nothing was written`, `the checklist commit failed: <reason>; the memory's head moved, so the change may be written; reload the page to see the checklist now`, and the proof refusals above. |
| A checklist click was killed before its commit | Its files stay on disk, and later clicks are refused, `other`: `uncommitted in the memory: <files>, left by a stopped click or a hand edit; commit or undo them together with the rest a click writes, decisions/INDEX.md and an answered question's files (git -C <memory> status lists them), then click again`. Commit them all and the click stands; undo them all and the item waits again. Another session's uncommitted record does not stop a click. |
| The memory folder of the pane is missing, or has neither a `modules/` folder nor a `STANDARD.md` | There is no `--memory` any more: the pane shows the project's own memory. A missing memory folder stops `harness web` before compose runs: `harness web: no memory folder at <memory>; restore the memory there, or set memory_dir in <project>/.harness/project.json to its folder`, exit 1; a folder that is no memory stops the API as it starts, and its last lines name `memory_root` and the reason. |

- A key exported in the shell reaches no container: only `<project>/.env` gives the pane its key.
- No agent session may run `harness owner` or `harness web unlock`. A guard hook refuses both, and so do the commands themselves where the session's variables are set. In Claude Code, the `deny` rules helm-kit writes into the settings also refuse Claude's own `harness web unlock` ([install](../docs/install.md)).
