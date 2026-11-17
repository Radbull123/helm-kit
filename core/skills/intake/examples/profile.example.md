# Project profile — intake (example)

Copy this file to `profile.md` beside `SKILL.md`, keep the source blocks the project uses, and edit them.
Everything the skill says and this file does not mention still governs.

**Sections this file may carry**, and nothing else: `Values`, `Sources`.

## Values

- `usage_ceiling`: `<percent>` of the plan's usage window. No run starts above it; check it (`get_usage`) before
  every run. Leave the line out for no ceiling beyond the plan's own limits.
- `INTAKE_MAX_SINCE_DAYS`: `<days>` — set `INTAKE_MAX_SINCE_DAYS=<days>` in `<project>/.env`. A `--since` window longer
  than that is refused; catch a longer gap up with `--from/--to` in pieces. Leave it out for no limit.

## Sources

One source element per source; `--source <name>` runs it. How to read each attribute is in `SKILL.md`, Sources.
Inside an attribute value or the hint, write `<` as `&lt;`, `>` as `&gt;` and `&` as `&amp;`. Intake refuses a
source that still has text in angle brackets where a real value belongs.

### Email: Gmail

<source name="gmail" kind="mcp" server="claude.ai Gmail" prefix="mcp__claude_ai_Gmail__"
        read="search_threads, get_thread, get_message, list_labels"
        deny-tools="apply_sensitive_message_label, apply_sensitive_thread_label, create_draft, create_label, delete_draft, delete_label, forward, get_draft, label_message, label_thread, list_drafts, mark_message_spam, mark_thread_spam, reply, send_message, trash_message, trash_thread, unlabel_message, unlabel_thread, unmark_message_spam, unmark_thread_spam, untrash_message, untrash_thread, update_draft, update_label, update_message_labels"
        attachment-tool="get_message" attachment-reader="raw_mime">
Find every thread with a message on the day: search_threads with after:/before: date bounds (before: is the next day)
and pageSize=50 (its maximum), page through all results with pageToken, then get_thread with
messageFormat=PLAIN_TEXT for each thread you need. For each message whose attachments list is not empty, call
get_message with messageFormat=RAW once: the script saves its files and returns only their metadata.
</source>

### Work chat: Slack

To limit the source to some channels, add `scope="C0XXXXXXXXX,C0YYYYYYYYY"` (channel ids, not names). The agent then
puts `in:<#id>` in every search, and the script drops every row whose permalink is in another channel.

<source name="slack" kind="mcp" server="claude.ai Slack" prefix="mcp__claude_ai_Slack__"
        read="slack_search_public_and_private, slack_search_public, slack_search_channels, slack_search_users, slack_read_channel, slack_read_thread, slack_read_user_profile, slack_list_user_channels, slack_read_file"
        deny-tools="slack_add_list_record, slack_add_reaction, slack_complete_file_upload, slack_create_canvas, slack_create_conversation, slack_create_list, slack_get_file_upload_url, slack_get_reactions, slack_list_channel_members, slack_read_canvas, slack_read_list, slack_schedule_message, slack_search_emojis, slack_send_message, slack_send_message_draft, slack_update_canvas, slack_update_list, slack_update_list_record"
        attachment-tool="slack_read_file" attachment-reader="slack_file"
        scope-filter="in:&lt;#{scope}&gt;" scope-ref="/archives/(?P&lt;scope&gt;[A-Z0-9]+)/">
Find every message posted on the day with slack_search_public_and_private (filters on:YYYY-MM-DD, limit=20, its
maximum), page through all results with cursor, and read the threads that carry decisions, questions or facts
(slack_read_thread limit=1000, slack_read_channel limit=100, their maxima). Use permalinks as source_ref. For each file
shared in a message you report, call slack_read_file with its file id once: the script saves the file and returns only
its metadata.
</source>

### Email: Outlook / Microsoft 365

Ask your session which tools the mail connector lists (ToolSearch, query the connector's name) and put only its
read-only ones in `read`. Replace each `&lt;...&gt;` below; do not guess tool names.

<source name="outlook" kind="mcp" server="&lt;connector name as the session lists it&gt;"
        prefix="&lt;tool prefix of that connector, mcp__...__&gt;"
        read="&lt;tool name your connector lists&gt;, &lt;tool name your connector lists&gt;">
Find every message received or sent on the day with &lt;the search tool&gt; (a date range, the next day as the end),
page through all results, and read each message you need with &lt;the read tool&gt;. Use the message's web link or id
as source_ref.
</source>

### Work chat: Microsoft Teams

Same as above: take the tool names from the connector's own listing.

<source name="teams" kind="mcp" server="&lt;connector name as the session lists it&gt;"
        prefix="&lt;tool prefix of that connector, mcp__...__&gt;"
        read="&lt;tool name your connector lists&gt;, &lt;tool name your connector lists&gt;">
Find every chat or channel message posted on the day with &lt;the search tool&gt;, page through all results, and read the
threads that carry decisions, questions or facts with &lt;the read tool&gt;. Use the message's link or id as source_ref.
</source>

### Local files: a documents folder

A run takes the files in the folder modified in its window. `include` is a comma-separated list of globs matched
against each path inside the folder; leave it out for every file.

<source name="documents" kind="local" path="/path/to/documents-folder" include="*.md, *.txt, *.pdf, *.docx">
Report the decisions, questions, facts, actions and risks the documents state. Use the file's path as source_ref.
</source>

### Local files: a recordings folder

Video and audio are split into frames (ffmpeg) and a timed transcript: the file's own captions when it has them (a
subtitle track, or a `.vtt`/`.srt` beside it with the same name), else local speech-to-text (faster-whisper).
`transcribe-model` is the model size (`tiny`, `base`, `small`, `medium`, `large-v3`; default `small`); `language`
is a code such as `en`, and without it the language is detected. `frame-scene` (0 to 1, lower cuts more frames),
`frame-gap` (the least seconds between frames) and `frame-max` (the most frames per recording) are optional.

<source name="recordings" kind="local" path="/path/to/recordings-folder" include="*.mp4, *.mov, *.m4a, *.mp3"
        transcribe-model="small" frame-scene="0.3" frame-gap="5" frame-max="40">
Report what is decided, asked, taught, planned or at risk in each recording. Use what is said and what the frames
show (a shared screen, a slide), and cite the offset of the cue as #hh:mm:ss.
</source>
