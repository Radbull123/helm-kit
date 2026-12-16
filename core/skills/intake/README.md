# intake

A read-only intake agent for the sources a project declares in the skill's `profile.md`: email, work chat and meeting tools through claude.ai connectors, a folder of local files, recordings. No vendor is built in. A scripted Claude Agent SDK session, one child process per source, reads one source and writes item rows to a local run folder. It never writes the memory: the session that runs it routes the rows (see `SKILL.md`).

Sources are data, not classes: each one is a `SourceProfile` in `src/intake/config.py`, built from a `<source>` element of `profile.md`. `BUILTIN_SOURCES` is empty. A profile source has a kind (`mcp` or `local`), its read tools or its folder, a fetch hint, a continuation cap, two behaviour flags (`cites_offsets`, `filters_by_when`), an attachment tool and reader, a scope, and the media settings. `examples/profile.example.md` holds ready blocks to copy. With no source configured, `intake run` exits 2 before any work and names that file.

## Run modes

| Mode | Command | Window | State |
|---|---|---|---|
| Named days | `intake run --source <s> --from YYYY-MM-DD --to YYYY-MM-DD --out <dir>` | Whole UTC days | Never read or written |
| Since a time | `intake run --source <s> --since 2026-11-09T06:00:00Z --out <dir>` | That time → run start | Written on a clean run |
| Since the last fetch | `intake run --source <s> --since last --out <dir>` | The source's last cursor → run start | Read, then written on a clean run |

- `<s>` is a source the profile declares, or `all`. `all` starts one child per source and waits for each. A failed child does not stop the others.
- `--since` needs a time zone (`Z` or an offset). It replaces `--from/--to`, and it refuses `--brief`: the cursor means everything up to it was taken, so a narrowed run would lose the rest. A brief run uses `--from/--to`.
- `INTAKE_MAX_SINCE_DAYS=<n>` (environment or `<project>/.env`, read with pydantic-settings, prefix `INTAKE_`: the process environment first) refuses a `--since` window longer than `n` days, to keep a run inside the project's usage budget. Unset means no limit. Use `--from/--to` in pieces for a longer backfill.
- `--since last` fails with a clear message if the source has no cursor yet. Run once with an explicit time first.
- With `--source all --since last`, each child resolves its own source's cursor.
- `intake to-routing <out>/<source>` turns `items.jsonl` into a meeting-intake routing table.

## How the since-window is enforced

The window is enforced in code, not only in the prompt:

1. The days fetched are the window start's UTC date through the run start's UTC date.
2. For a source with `filters_by_when` (the default for `mcp`), the chunk prompt names the window, and the script drops every row whose `when` is before the window start. A source with `filters-by-when="false"` does not filter: a transcript arrives after the meeting, and its rows carry the meeting's time. A `local` source never filters: its files are picked by modification time already.
3. Then the seen index drops rows already taken by an earlier since-run, and repeats inside the run.

`run.json` logs `params.since`, `params.window_start`, `params.window_end`, `rows_before_window` and `rows_already_seen`.

## Sources: the `<source>` element

One `<source>` element per source in `profile.md`, found by regex and parsed as XML (write `<`, `>` and `&` in an attribute or the hint as `&lt;`, `&gt;`, `&amp;`). `config.py` refuses, before any run and with the fix in the message, an element that is not well-formed, names an unknown kind, carries an attribute its kind does not use, lacks a required one, still holds `<placeholder>` text, or breaks a rule below. A source name seen twice: the later wins.

| Kind | Required | Optional |
|---|---|---|
| `mcp` | `name`, `kind`, `server`, `prefix`, `read`, a hint (the element's text) | `deny-tools`, `cites-offsets`, `filters-by-when`, `attachment-tool` + `attachment-reader`, `scope-filter`, `scope-ref`, `scope`, media attributes |
| `local` | `name`, `kind`, `path` | `include`, the hint, media attributes |
| `api`, `script` | refused: `source <name> has kind 'api'; only mcp, local sources are supported.` | |

Media attributes, on any source: `transcribe-model` (default `small`), `language` (default: detect), `frame-scene` (0.01 to 1, default 0.3), `frame-gap` (seconds, default 5), `frame-max` (1 to 500, default 40).

- **Readers.** Formats stay in code because they are formats, not vendors: `raw_mime` (an RFC 822 email, base64 or plain, in a `get_message`-style result) and `slack_file` (a file object with its content). `attachment-reader` names one and must come with `attachment-tool`, which must be one of the `read` tools. A new format is a function in `attachments.py` plus its name in `config.ATTACHMENT_READER_NAMES`; an import-time assertion fails if the two lists differ.
- **Scope.** `scope` lists the allowed values, comma-separated. `scope-filter` (with `{scope}`) is how the system prompt tells the agent to narrow every search, and `scope-ref` (a regex with a `scope` group) is how the script finds the value in a row's `source_ref`. The script drops every row whose `source_ref` names none of them (a row with no match too). A `scope` needs a `scope-ref`. `run.json` logs `params.scope` and `rows_out_of_scope`.
- **`INTAKE_SLACK_CHANNELS` is retired.** Its job is the generic per-source `scope`. The variable is still read, to refuse it: a run with it set exits 2 and names the `scope` attribute to use, so an old limit is never dropped silently.
- **Deny lists.** The guard allows only `read` tools. `deny-tools` adds the connector's other tools to the by-name deny list, as a third wall behind the allowlist and the guard; every other connected server is denied by glob.

## Local sources

`kind="local"` reads a folder on this machine. `plan_local_run` (`src/intake/local_source.py`) runs before the run folder exists, so a refusal writes nothing:

1. The folder must exist (a relative `path` counts from the project root), else exit 2.
2. The files picked are the regular, non-hidden, non-link files under it that match `include` (globs against the path inside the folder, any depth) and whose modification time falls in the window: the `--since` window, or the named days. A `.vtt`/`.srt` named like a picked recording (`talk.vtt`, `talk.en.vtt`) is its captions, not a document.
3. Recordings among them: ffmpeg must be on PATH, and faster-whisper importable if any recording has no captions of its own (see Media), else exit 2 with the fix.
4. No file picked: a clean, empty run; the cursor still moves.

Each file is then copied (streamed, not read into memory) into `<out>/<source>/attachments/AT-nnnn-<name>`, read-only, with a line in `attachments.jsonl` (origin tool `local`, origin the path inside the folder, modification time). Documents over 25 MB and recordings over 2 GiB are listed but not copied. One chunk per UTC day that has files; each chunk prompt lists that day's files with their ids, their paths and where a recording's output is. `source_ref` is the file's path, plus `#hh:mm:ss` for a recording. A local source is `cites_offsets` and not `filters_by_when`.

**The agent's tools for a local source are `Read`, `Glob` and `Grep`, and no other** (no `ToolSearch`: it has no connector). The run folder is its working directory; see Guardrails for how the guard confines it there.

## Media

A video or audio file (by extension or MIME type), from a local folder or downloaded as an attachment by any source, is processed by `src/intake/media.py` into `<out>/<source>/media/<id>/`:

- `frames/frame-nnnn-hh-mm-ss.jpg`: ffmpeg's `select` on scene change (`frame-scene`), at least `frame-gap` seconds apart, at most `frame-max`, scaled to 1280 px wide at most. The first frame is always taken. An audio file has none.
- `transcript.vtt`: timed cues. From the file's own captions when it has them, in this order: a sidecar `.vtt` or `.srt` beside the original (local files only), else the first text subtitle track (an image-based track counts as none). Otherwise: audio extracted as 16 kHz mono WAV, transcribed locally with faster-whisper (model `transcribe-model`, language `language` or detected, CPU, `int8`, VAD on), and the WAV deleted. A file with captions never loads the model.
- `media.json`: source file, kind, duration, where the captions came from (`sidecar`, `embedded`, `transcribed` or `none`), language, the frames with their offsets, and the settings used.

**Tools.**

| Missing | When | What happens |
|---|---|---|
| ffmpeg or ffprobe | A local run has a recording | Exit 2 before any work: `... install it with brew install ffmpeg ...` |
| faster-whisper | A local run has a recording with no captions | Exit 2 before any work: the `uv sync --group media` command to run |
| Either | A recording arrives as an attachment mid-run | Only known then, so the file is saved unprocessed, the agent is told it has no transcript, and the fix goes into `run.json` `errors`: the run ends non-zero and the cursor does not move |

**Dependency.** faster-whisper is the optional dependency group `media` in `pyproject.toml`, so a project with no recordings does not install it (or its model, which downloads on first use into the Hugging Face cache, so the first transcription needs the network). Install it once:

```bash
uv sync --group media --directory <project>/harness/core/skills/intake
```

`bin/intake` runs `uv run --frozen`, which does not remove a group installed this way. `av` is pinned below 16 in the group because faster-whisper passes `av.open` an argument later versions dropped.

For a connector source, the `PostToolUse` capture hook runs the pipeline (in a thread, with a long hook timeout) and adds a `recording` entry to the metadata the agent sees: folder, captions, transcript path, frame count, duration. For a local source the chunk prompt lists the same.

## Rejected rows

The script checks every row of a reply (`row_problem` in `src/intake/items.py`): a known type and confidence, a source reference, an ISO time, and the person's exact words for anything but an `fyi` row. Rows that fail, and rows the agent wrote outside a closed ```` ```jsonl ```` block, are sent back to the agent once, in the same session, numbered and each with its reason. The agent may read the source again to find a missing quote, and it is told never to invent one. A corrected row is taken like any other.

A row that does not come back right is not lost silently:

- `summary.md` gets a script-written `## Rows not taken` section with the whole row and the reason, and `run.json` keeps the same in `bad_lines`.
- `run.json` `warnings` says how many of the rejected rows were not corrected.
- **The run still exits 0 and the cursor still moves.** The row is kept whole in the run folder, so a new fetch adds nothing a person needs, while one row the agent can never correct (a summary with nobody's exact words) would hold its source at the same window for ever.

## Large results

Claude Code does not show the agent a tool result over 25,000 tokens or 50,000 characters. It saves it under the session's `tool-results` folder in the Claude home, often as one line that `Read` cannot page, and `MAX_MCP_OUTPUT_TOKENS` does not lift the character limit. The agent may not read that folder, so `src/intake/large_results.py` brings the content to it: the `PostToolUse` hook takes the whole text, writes it to `<out>/<source>/large-results/<tool use id>.txt` in lines of at most 1,000 characters, and shows the agent that path in place of the result. The agent reads it there in pages.

- The hook follows a path in a result only when it is a file directly inside the running session's own `tool-results` folder, because the text that names it could come from an email.
- An attachment tool's response goes through the attachment capture first, so a large raw email gives its files to the script and only their metadata to the agent.

## Attachments

Attachments of an `attachment-tool` source, and the files of a local source, are saved before the parse. The model never sees an attachment's content (a recording's frames and transcript, which the pipeline produces, excepted).

1. **Fetch.** The agent calls the source's attachment tool, as its fetch hint says (for example, a mail connector's `get_message` in raw format, or a chat connector's file read). A local source has no fetch step: the script copies the files.
2. **Quarantine.** A `PostToolUse` hook gets the full tool result. It saves each file to `<out>/<source>/attachments/AT-nnnn-<name>`, read-only (mode 0400), never opened or run. It lists each file in `attachments.jsonl` (id, name, type, size, SHA-256, origin). It then replaces the result the model sees with metadata only: id, name, type, size. A file over 25 MB (a local recording: 2 GiB) is listed but not saved. A recording is then processed (see Media). A response the reader cannot unpack is saved whole as `unparsed-response.json`, and the model still sees metadata only. The hook blocks on failure, so a hook error never lets the bytes through.
3. **Decide.** In each item row, the agent cites every id in an `attachments` list: `{"id": "AT-0001", "store": "artifacts", "topic": "<folder>"}` keeps a copy, and `{"id": "AT-0002", "store": "none"}` keeps nothing. A bad decision (unknown id, bad store, a topic that is not one plain folder name) is dropped with a warning; the row stays.
4. **Store.** The script copies each `artifacts` file to `<project>/artifacts/<topic>/` (flag `--artifacts-dir`). It reuses an equal file, and it never overwrites a different one: that copy gets a `-<hash>` suffix.
5. **Record.** The row's decision gains `stored_path` (or `problem`) in `items.jsonl` and in the routing table. `summary.md` ends with a script-written `## Attachments` table. `run.json` counts `attachments_saved` and `attachments_stored`.

A `none` file stays only in the quarantine folder and is deleted with the run folder.

## State files

Default dir `<project>/tmp/intake/state/` (flag `--state-dir`). It outlives the run folders, so it holds timestamps, counts and key hashes only, never item text.

| File | Holds |
|---|---|
| `last-fetch-<source>.json` | `source`, `last_fetch_at` (the window end = the run start), `window_from`, `run_dir`, `items`, `exit_code`, `updated_at` |
| `seen-<source>.json` | SHA-256 keys of rows already taken, each with its first-seen time; pruned after 7 days |
| `LAST-FETCH.md` | A table of all the JSON files, for a human |

- One file per source, because `--source all` runs one child per source in parallel. Every write is atomic (temp file, then `os.replace`). The `all` parent re-renders `LAST-FETCH.md` after its children finish.
- A row's key is its `source_ref` (without a `#hh:mm:ss` offset, for a source that cites one) plus its quote, lower-cased with spaces collapsed. An `fyi` row with no quote uses its summary.
- The cursor and the seen index move only on a run with exit code 0 and every chunk complete. A failed run leaves both alone; the next run fetches the same window again, and dedup removes the overlap. The seen index is saved before the cursor, so a crash between the two writes does the same.

## Guardrails

- Read-only: each session allows only its source's read tools. A `PreToolUse` guard (`src/intake/guard.py`) denies every other tool, and a glob denies every other MCP server. `Bash`, `Write`, `Edit`, `MultiEdit` and `NotebookEdit` are denied always, and any `file_path`, `path`, `notebook_path`, `output_path`, `directory` or `cwd` argument of any tool must stay inside the run folder. The script writes every file.
- File tools are the only addition, and the guard confines them: a local source gets `Read`, `Glob` and `Grep` inside the run folder; a connector source gets `Read` inside its `large-results/` and `media/` folders alone (not `attachments/`, whose files are untrusted bytes the agent never opens). `Read` must name a `file_path` inside one of those folders (symlinks are resolved, so a link out of it is denied); `Glob` and `Grep` search from `path`, or from the run folder when it is absent, and a `Glob` `pattern` or a `Grep` `glob` that starts at `/` or `~`, climbs with `..`, or does so inside braces is denied. `ToolSearch` is allowed only for a connector source.
- At most 10 API turns per message. A day that needs more continues from the agent's `CURSOR` line, up to the source's continuation cap.
- At 800K context tokens (or 80% of the model window, if smaller) the agent writes a six-section checkpoint. The script checks it, then sends `/compact`. A bad checkpoint stops the run.
- The run refuses to start if an API key, OAuth token, cloud-provider flag or `ANTHROPIC_PROFILE` is set.
- A run folder that already holds `run.json` is refused. Run folders hold personal data, attachments, recordings and transcripts included: delete each one after its items are routed.
- Attachment bytes reach the script only, through the `PostToolUse` hook; the model sees metadata. File names and topics from the data are cut to one plain path segment before use. A local folder's files are copied by the script; links are never followed.

## Develop

intake is one of the packages of helm-kit's root project. In a clone of helm-kit, `uv sync --all-groups` at the root installs it with the rest, and `uv run python -m intake --help` runs it. Its tests are `kit/tests/test_intake_*.py`; they cover rejected rows and large results, not the whole skill.

```bash
uv run pytest kit/tests/test_intake_rejected_rows.py kit/tests/test_intake_large_results.py
uvx --offline ruff check core/skills/intake/src
```
