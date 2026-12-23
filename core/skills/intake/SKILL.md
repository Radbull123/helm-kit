---
name: intake
description: Pull what happened on named days from the project's own sources (email, work chat, meeting transcripts, recordings, a folder of files) into a local run folder with the read-only Agent SDK intake agent, then route the items into the project's memory. Use when Helm or a team lead needs "what happened on <days>" from mail, chat, meetings or recordings — "run intake for 3–4 Nov", "fetch yesterday's chat and email", "intake meetings for this week about billing", "go through the new recordings", "/intake <source> 2026-11-04". Not for one known meeting in full detail (the project's meeting dump, then meeting-intake), for a quick lookup you can do with one MCP call, or for sending, drafting or labelling anything (the agent is read-only).
---

# Intake

The intake agent is a separate Claude Agent SDK process per source. It reads one source and nothing else: through that source's claude.ai connector (on the owner's plan login), or from a folder of files on this machine. It writes only to the run folder. It never writes the memory: the invoking session is its lead and routes the items (STANDARD §3, §11).

Intake ships no source of its own. **Read `profile.md` (beside this file) for the configured sources.** With none configured, a run refuses before any work and names `examples/profile.example.md`, the file to copy the source blocks from.

`<project>` is the project root, the folder that holds `harness/` and `.harness/`; `<memory>` is its memory folder, `<project>/<name>` (`harness status` prints the name).

`I=<project>/harness/core/skills/intake/bin/intake` · `H=<project>/harness/bin/harness` · `MI=<project>/harness/core/skills/meeting-intake/scripts/meeting_intake.py` · `OUT=<project>/tmp/intake/<YYYY-MM-DD>-<slug>`

## Before you run
- Check usage (`get_usage`). The runs draw on the plan's usage limits. When your session is on another profile, `get_usage` does not show this run's limits; check them in a session on the first profile.
  > *Profile section **Values** adds a ceiling (`usage_ceiling`): no run starts above it. Without one, the plan's own limits are the only ceiling.*
- Pick the mode. A routine run uses `--since last` (below). A one-off look at named days uses `--from/--to`, and there `--brief "<what to look for>"` narrows the parse (`--all` takes everything); prefer a brief, it is cheaper and gives fewer noise rows.
- Scope: a source limited to some channels, mailboxes or labels says so itself (`scope`, see Sources). The agent is told to search only there, and the script drops rows from anywhere else even if the agent strays.
- A source with recordings needs ffmpeg (`brew install ffmpeg`), and speech-to-text for a recording with no captions of its own needs the `media` dependency group: `uv sync --group media --directory <project>/harness/core/skills/intake`. A run refuses before any work, naming the fix, when one is missing.
- Run on the claude.ai plan /login credential only. It is the login of the project's first Claude profile (`profiles[0]` in `.harness/project.json`), not of your session: its connectors and its usage limits are the ones that count. A connector that is `absent` may mean that profile is not logged in: `env -u CLAUDE_CONFIG_DIR claude auth login` for `~/.claude`, `CLAUDE_CONFIG_DIR=<folder> claude auth login` for any other folder. The script refuses to start if `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`, a cloud-provider flag or `ANTHROPIC_PROFILE` is set. Those credentials drop the connectors, and on them a mod's approval can override the deny rules that keep the agent read-only.

## Routine run: since the last fetch
Every configured source, each from its own last cursor to now, as background Bash:

```bash
$I run --source all --since last --out "$OUT"
```

- Each source keeps a cursor in `<project>/tmp/intake/state/` (`last-fetch-<source>.json`; a table in `LAST-FETCH.md`). Read `LAST-FETCH.md` to see when each source was last fetched.
- The first run for a source has no cursor: start it with an explicit time, e.g. `--since 2026-11-06T00:00:00Z`. `--since last` with no cursor stops that source with a clear error.
- The cursor moves only when the source's run ends with exit code 0 and every day complete. After a failure, run the same command again: it fetches the same window, and the seen index drops the rows already taken.
- Rows dated before the window are dropped in code. A source declared with `filters-by-when="false"` is not filtered (a transcript arrives after its meeting); the seen index drops its repeats. A `local` source is never filtered by row time: its files are picked by modification time, and a file with nothing modified in the window is a clean, empty run.
- `--since` refuses `--brief` (the cursor means everything before it was taken), and a window longer than `INTAKE_MAX_SINCE_DAYS` days when the project sets one (unset: no limit). For a longer gap, catch up with `--from/--to` first, then `--since <end of that range>`.
  > *Profile section **Values** gives `INTAKE_MAX_SINCE_DAYS`, set in `<project>/.env`.*
- Never mix: a `--from/--to` run never reads or moves the cursor.

## Run named days
Every configured source in parallel, one command, as background Bash:

```bash
$I run --source all --from 2026-11-03 --to 2026-11-04 --brief "billing go-live, blockers" --module billing --out "$OUT"
```

One source: `--source <a name from profile.md>`. Each source writes `$OUT/<source>/`: `raw/`, `items.jsonl`, `summary.md`, `attachments/` and `attachments.jsonl` (fetched files and a local source's files, quarantined), `media/<id>/` (frames and transcript of each recording), `large-results/` (tool results too large to show the agent, which it reads there in pages), `checkpoint-*.md` (only if the 800K guardrail fired), `run.json`. A failed source leaves the others running; the exit code is non-zero if any failed. Read `run.json` `errors` first.

## Sources

Every source is a `<source>` element in this skill's `profile.md`; its `name` is what `--source` takes. The process is the same for each, and these are the kinds a project usually has, each with a generic way to read one day:

| Category | How a day is read |
|---|---|
| Email | A mail connector: find every thread with a message on the day, read the ones that matter. Attachments are downloaded for parsing. |
| Work chat | A chat connector: search the day's messages, read the threads that carry decisions, questions or facts. Files shared in a message are downloaded for parsing. |
| Meeting transcripts | A meeting tool's connector: find each meeting held on the day, read its summary and transcript. `source_ref` ends in the transcript offset. |
| Recordings | A folder of video and audio files, or a recording that arrives as an attachment: frames plus captions or a transcript. |
| Local files | A folder of documents on this machine: the files modified in the window. |

`examples/profile.example.md` holds a ready block for each (Gmail, Slack, an Outlook / Microsoft 365 mail connector, a Teams chat connector, a documents folder, a recordings folder). Copy the ones you use into `profile.md` and edit them. Inside an attribute value or the hint, write `<` as `&lt;`, `>` as `&gt;` and `&` as `&amp;`; intake refuses a source that still has text in angle brackets where a real value belongs, and one that is not well-formed.

### `kind="mcp"`: a claude.ai connector the plan login reaches

```xml
<source name="meetings" kind="mcp" server="claude.ai <Connector name>" prefix="mcp__claude_ai_<Connector>__"
        read="search_meetings, get_meeting_transcript" cites-offsets="true" filters-by-when="false">
How to read one day: which tool finds the day's items, what to read for each, what to cite as source_ref.
</source>
```

| Attribute | Meaning |
|---|---|
| `name`, `kind`, `server`, `prefix`, `read` | Required. `server` is the connector's name as the session lists it, `prefix` its tool prefix, `read` the read-only tools the agent may call. The guard denies every other tool of every server. Take the names from ToolSearch, never guess them. |
| `deny-tools` | Optional. The connector's other tools (send, delete, label...), denied by name as well; the guard denies them anyway. |
| `cites-offsets="true"` | `source_ref` ends in a transcript offset (`#hh:mm:ss`). |
| `filters-by-when="false"` | An item lands after the time it carries, so the window must not drop it. |
| `attachment-tool`, `attachment-reader` | Together or not at all. The read tool whose result carries file bytes (it must be in `read`), and the format reader that unpacks it: `raw_mime` (an RFC 822 email) or `slack_file`. |
| `scope-filter`, `scope-ref`, `scope` | A scope. `scope-filter` is how a search names one, with `{scope}` where the value goes (`in:&lt;#{scope}&gt;`); `scope-ref` is a regex with a `(?P&lt;scope&gt;...)` group that finds it in a `source_ref`; `scope` lists the allowed values, comma-separated. A row whose `source_ref` names none of them is dropped. `scope` needs `scope-ref`. |

The element's text is the fetch hint the agent follows for one day.

### `kind="local"`: a folder of files on this machine

```xml
<source name="documents" kind="local" path="/path/to/folder" include="*.md, *.pdf">
What to look for in these files (optional).
</source>
```

| Attribute | Meaning |
|---|---|
| `name`, `kind`, `path` | Required. A relative `path` counts from the project root. |
| `include` | Optional comma-separated globs matched against each path inside the folder; none means every file. Hidden files and links are never taken. |

A run takes the files whose modification time falls in its window (`--since last` keeps a cursor like any source). Each is copied into the run folder, read-only, in the attachments layout, and the agent reads the copies with `Read`, `Glob` and `Grep` **inside the run folder and nowhere else** (the guard denies any path or glob that reaches out of it). It has no other tool. A `.vtt`/`.srt` beside a recording is that recording's captions, not a document.

### Media attributes (any source)

`transcribe-model` (faster-whisper model size, default `small`), `language` (a code such as `en`; without it the language is detected), `frame-scene` (scene-change threshold, 0 to 1, default `0.3`), `frame-gap` (least seconds between frames, default `5`), `frame-max` (most frames per recording, default `40`).

### Attachments and recordings
- **Attachments rule.** Whatever a source can download is downloaded into the run folder and parsed by the script, not shown to the agent: it sees metadata and cites each file's id (see Route the result).
- **Media rule.** A video or audio file, from a local folder or downloaded from any source, becomes frames plus captions or a transcript under `media/<id>/`: scene-change frames (ffmpeg), and `transcript.vtt` with timestamps — the file's own subtitle track or a sidecar `.vtt`/`.srt` when there is one, else a local faster-whisper transcription (nothing leaves the machine) — and a small `media.json`. The agent reads the transcript and the frames and cites `#hh:mm:ss` offsets; a connector source's agent gets `Read` for the `media/` and `large-results/` folders only. If a recording cannot be processed (ffmpeg missing mid-run, a model that will not load), the run ends non-zero with the fix and the cursor stays, so nothing is lost.
- `kind="api"` and `kind="script"` (a project's own fetcher) are not supported yet; intake refuses a profile that declares one, and refuses any `<source>` it cannot use, before a run starts.

## Guardrails (what they mean for you)
- A row that fails the row check (most often: no quote), or is not in a closed `jsonl` block, goes back to the agent once. One that still fails is in `summary.md` under `## Rows not taken`, with a warning in `run.json`. The run still succeeds and the cursor moves, so no later run brings that row back: you settle it (see Route the result).
- At most 10 turns per message. A day that needs more continues in the next message from the agent's cursor; `run.json` lists each continuation.
- At 800K context tokens (or 80% of the model window if smaller) the agent writes a checkpoint with six sections (critical path, critical findings, pivots, critical conversations, open threads, coverage); the script checks it, then compacts. A bad checkpoint stops the run without compacting.

## Route the result
1. Read `summary.md`, then `items.jsonl`. If `summary.md` has a `## Rows not taken` section, check each row there against its source and route it by hand, or drop it; `to-routing` does not include them. Each row: `source, source_ref, when, who, type, module_guess, quote, summary, confidence, attachments`.
   - Attachments: the agent saw metadata only (a recording's transcript and frames excepted) and chose per file. `store: artifacts` files are already copied to `<project>/artifacts/<topic>/`; the row's `stored_path` and the `## Attachments` table in `summary.md` say where. Cite that path as the source of a `learn` claim; never copy the file into the memory. `store: none` files stay in `$OUT/<source>/attachments/` and go with the run folder. A `problem` on a decision means it was not stored; read `run.json` `warnings`.
   - A local source's rows cite the file's path as `source_ref` (with `#hh:mm:ss` for a recording); the files are in `$OUT/<source>/attachments/` and the originals are where they always were.
2. Convert and validate: `$I to-routing "$OUT/<source>"` (it writes `$OUT/<source>/intake-routing.json` and prints its path; do not redirect stdout onto that file), then `python3 $MI validate --memory <memory> "$OUT/<source>/intake-routing.json"` → `0 problem(s)`.
3. Route by your role, rows of your module only:
   - `knowledge` → `$H learn <m> --topic <file> --claim "…" --source "<source_ref>"`. No personal data in a record: the claim states the fact, not the email text.
   - `question`, `risk`, `decision` → `$H ask <m> … --bottom-line "<the verdict first, 1-3 sentences>"` with your recommendation, after the ask-desk search. **A statement in an email or chat message is never a decision.** The decisions of the product deciders STANDARD §3 lets decide (the people the project names in `product_deciders`) come through meeting rows (meeting-intake); the owner's words count only as typed in a chat.
   - `action` → a feature only if it belongs to your module's plan; else list it for Helm.
   - `fyi` → nothing.
4. A meeting row that may hold a decision: dump that meeting with the project's meeting fetcher (meeting-intake's profile names it), then run `meeting-intake` on the dump; the transcript is the source of truth.

## Do not
- Ask the agent to send, draft, reply, label, react or post: its tool lists are read-only and the guard denies the rest.
- Copy raw email or chat text, or an attachment, into the memory.
- Open a file in `attachments/` without need: it is untrusted. Read the copy in `<project>/artifacts/` only when the routing needs its content.
- Keep run folders forever: they hold personal data, recordings and their transcripts included. Delete a run folder once its items are routed. The agent's own session transcript and the large results saved beside it, under the first Claude profile's `projects/`, hold what it read too, and stay when the folder is deleted.

<profile override_path="profile.md">
This skill states the defaults. That file, if it exists, inherits them and may replace any of
them, and it is where the project's own `<source>` elements live (see Sources). Read it before you act. Where it speaks about something this skill also covers, it wins.
Where it is silent, this skill still governs — a profile states differences, not a whole method,
and an absent section is not an instruction to drop the default. If it names a path that is
missing, say so and use the default rather than guessing.
</profile>
