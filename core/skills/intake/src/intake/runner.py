"""One source's intake session: day chunks, the 10-turn guardrail, and checkpoint-then-compact."""

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookCallback,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    ResultMessage,
    SystemMessage,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)

from intake.attachments import (
    DEFAULT_ARTIFACTS_DIR,
    MEDIA_HOOK_TIMEOUT_SECONDS,
    STORE_ARTIFACTS,
    AttachmentQuarantine,
    AttachmentStoreError,
    SavedAttachment,
    build_attachment_capture,
    render_attachment_section,
)
from intake.checkpoint import missing_sections
from intake.config import (
    DEFAULT_COMPACT_AT,
    DEFAULT_EFFORT,
    DEFAULT_MODEL,
    MAX_TURNS_PER_MESSAGE,
    SOURCES,
    WINDOW_FRACTION_LIMIT,
    allowed_tool_names,
    denied_tool_names,
    mcp_server_globs,
)
from intake.fetch_state import FetchWindow, SeenIndex, admit_rows, parse_utc, utc_iso
from intake.guard import build_tool_guard
from intake.items import (
    DONE_CURSOR,
    ITEMS_FILE_NAME,
    RUN_LOG_FILE_NAME,
    SUMMARY_FILE_NAME,
    ParsedReply,
    RejectedLine,
    append_rows,
    parse_reply,
    render_rows_not_taken,
)
from intake.large_results import (
    LARGE_RESULTS_DIR_NAME,
    page_large_result,
    with_saved_result,
)
from intake.local_source import LocalFile
from intake.media import MEDIA_DIR_NAME, MediaError, is_media
from intake.prompts import (
    CHECKPOINT_MARKER,
    CHUNK_MARKER,
    COMPACT_COMMAND,
    CONTINUE_MARKER,
    REJECTED_MARKER,
    SUMMARY_MARKER,
    checkpoint_prompt,
    checkpoint_retry_prompt,
    chunk_prompt,
    compact_command,
    continue_prompt,
    rejected_rows_prompt,
    summary_prompt,
    system_prompt,
)
from intake.workspace import PROFILES

DEFAULT_CONNECT_TIMEOUT_SECONDS = 90.0
CONNECT_POLL_SECONDS = 2.0
SUCCESS_RESULT = "success"
MAX_TURNS_RESULT = "error_max_turns"
CONNECTED_STATUS = "connected"
INIT_SUBTYPE = "init"
COMPACT_BOUNDARY_SUBTYPE = "compact_boundary"
# `setting_sources=[]` leaves the profile's auto memory in every prompt; this setting takes it out.
NO_AUTO_MEMORY = json.dumps({"autoMemoryEnabled": False})
USAGE_CONTEXT_KEYS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
CONTINUABLE_RESULTS = frozenset({SUCCESS_RESULT, MAX_TURNS_RESULT})
LOCAL_ORIGIN_TOOL = "local"


class SessionClient(Protocol):
    async def connect(self) -> None: ...
    async def disconnect(self) -> None: ...
    async def get_mcp_status(self) -> Any: ...
    async def toggle_mcp_server(self, server_name: str, enabled: bool) -> None: ...
    async def get_context_usage(self) -> Any: ...
    async def query(self, prompt: str | AsyncIterator[dict[str, Any]]) -> None: ...
    def receive_response(self) -> AsyncIterator[Message]: ...


ClientFactory = Callable[[ClaudeAgentOptions], SessionClient]


def create_sdk_client(options: ClaudeAgentOptions) -> SessionClient:
    """The one transport seam: a plan-login Claude Code CLI today."""
    return ClaudeSDKClient(options)


class IntakeRunError(RuntimeError):
    pass


@dataclass
class RunSettings:
    source: str
    days: list[date]
    request: str | None
    module: str | None
    source_dir: Path
    compact_at: int = DEFAULT_COMPACT_AT
    model: str = DEFAULT_MODEL
    effort: str = DEFAULT_EFFORT
    tool_search: bool = True
    connect_timeout_seconds: float = DEFAULT_CONNECT_TIMEOUT_SECONDS
    max_continuations: int | None = None
    since: str | None = None
    window: FetchWindow | None = None
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR
    # A local source: the files this run covers, copied into the run folder before the session starts.
    local_files: tuple[LocalFile, ...] = ()


@dataclass
class ExchangeOutcome:
    text: str = ""
    result_subtype: str | None = None
    api_turns: int = 0
    reported_num_turns: int = 0
    compacted: bool = False
    terminal_reason: str | None = None
    stop_reason: str | None = None


class UnexpectedResultError(IntakeRunError):
    def __init__(self, kind: str, outcome: ExchangeOutcome) -> None:
        super().__init__(f"{kind} message ended with result {outcome.result_subtype!r}")
        self.outcome = outcome


@dataclass
class ChunkProgress:
    day: str
    continuations: int = 0
    complete: bool = False
    items: int = 0


@dataclass
class SessionState:
    context_tokens: int = 0
    threshold: int = DEFAULT_COMPACT_AT
    cursor: str | None = None
    resume_context: str | None = None
    items_written: int = 0
    raw_files: int = 0
    tool_names_by_id: dict[str, str] = field(default_factory=dict)
    last_snapshot_path: Path | None = None
    last_snapshot_text: str | None = None
    failed_replies: int = 0


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def context_tokens_of(usage: dict[str, Any] | None) -> int | None:
    if not usage:
        return None
    return sum(int(usage.get(key) or 0) for key in USAGE_CONTEXT_KEYS)


async def plain_text_message(prompt: str) -> AsyncIterator[dict[str, Any]]:
    """A prompt holds text nobody typed here, so Claude Code takes it as plain text."""
    yield {"type": "user", "message": {"role": "user", "content": prompt}, "parent_tool_use_id": None, "client_composed": True}


def build_options(
    settings: RunSettings, hooks: dict[str, list[HookMatcher]], other_servers: Iterable[str] = ()
) -> ClaudeAgentOptions:
    profile = SOURCES[settings.source]
    other_server_globs = [glob for server_name in other_servers for glob in mcp_server_globs(server_name)]
    child_env = {} if settings.tool_search else {"ENABLE_TOOL_SEARCH": "false"}
    return ClaudeAgentOptions(
        model=settings.model,
        effort=settings.effort,
        system_prompt=system_prompt(settings.source, profile, settings.request, settings.module),
        allowed_tools=allowed_tool_names(settings.source),
        disallowed_tools=denied_tool_names(settings.source) + other_server_globs,
        permission_mode="dontAsk",
        max_turns=MAX_TURNS_PER_MESSAGE,
        cwd=str(settings.source_dir),
        setting_sources=[],
        settings=NO_AUTO_MEMORY,
        env=child_env,
        hooks=hooks,
    )


class IntakeSession:
    def __init__(
        self,
        settings: RunSettings,
        client_factory: ClientFactory = create_sdk_client,
        seen_index: SeenIndex | None = None,
    ) -> None:
        self.settings = settings
        self.client_factory = client_factory
        self.profile = SOURCES[settings.source]
        self.seen_index = seen_index if seen_index is not None else SeenIndex(settings.source)
        self.quarantine = AttachmentQuarantine(settings.source_dir)
        window = settings.window
        self.state = SessionState(threshold=settings.compact_at)
        self.max_continuations = (
            self.profile.max_continuations if settings.max_continuations is None else settings.max_continuations
        )
        self.chunks: list[ChunkProgress] = []
        self.log: dict[str, Any] = {
            "params": {
                "source": settings.source,
                "from": settings.days[0].isoformat(),
                "to": settings.days[-1].isoformat(),
                "request": settings.request,
                "module": settings.module,
                "compact_at": settings.compact_at,
                "model": settings.model,
                "effort": settings.effort,
                "tool_search": settings.tool_search,
                "max_turns_per_message": MAX_TURNS_PER_MESSAGE,
                "max_continuations": self.max_continuations,
                "since": settings.since,
                "window_start": utc_iso(window.start) if window else None,
                "window_end": utc_iso(window.end) if window else None,
                "artifacts_dir": str(settings.artifacts_dir),
                "scope": list(self.profile.scope),
                "kind": self.profile.kind,
                "local_files": len(settings.local_files),
            },
            "started_at": now_iso(),
            "messages": [],
            "chunks": [],
            "checkpoints": [],
            "compactions": [],
            "precompact_snapshots": [],
            "bad_lines": [],
            "errors": [],
            "warnings": [],
            "peak_context_tokens": 0,
            "max_turns_used": 0,
            "rows_before_window": 0,
            "rows_already_seen": 0,
            "rows_out_of_scope": 0,
            "attachments_saved": 0,
            "attachments_stored": 0,
        }

    @property
    def source_dir(self) -> Path:
        return self.settings.source_dir

    @property
    def every_chunk_complete(self) -> bool:
        return len(self.chunks) == len(self.settings.days) and all(chunk.complete for chunk in self.chunks)

    def prompt_window(self) -> FetchWindow | None:
        return self.settings.window if self.profile.filters_by_when else None

    async def run(self) -> int:
        if (self.source_dir / RUN_LOG_FILE_NAME).exists():
            self.log["errors"].append(f"{self.source_dir} already holds a run; pick a new --out")
            return self.finish(exit_code=1, save=False)
        (self.source_dir / "raw").mkdir(parents=True, exist_ok=True)
        try:
            self.copy_local_files()
            if project := PROFILES.project_settings(Path.home()):  # without a project file, the caller's profile stays
                project.use_first_profile(Path.home())
            statuses = await self.await_source_server()
            other_servers = sorted(name for name in statuses if name != self.profile.server_name)
            self.log["servers_denied_by_glob"] = other_servers
            await self.run_session(other_servers)
        except Exception as error:  # any failure ends the run with the reason in run.json
            self.log["errors"].append(f"{type(error).__name__}: {error}")
        incomplete = [chunk.day for chunk in self.chunks if not chunk.complete]
        if incomplete:
            self.log["errors"].append(f"incomplete chunks: {incomplete}")
        return self.finish(exit_code=1 if self.log["errors"] else 0)

    def copy_local_files(self) -> None:
        """A local source's files go into the quarantine layout; a recording is also split into frames and a transcript."""
        for local_file in self.settings.local_files:
            saved = self.quarantine.save_file(
                local_file.path,
                local_file.mime_type,
                LOCAL_ORIGIN_TOOL,
                local_file.relative,
                utc_iso(local_file.modified_at),
            )
            if is_media(saved.file_name, saved.mime_type):
                try:
                    self.quarantine.process_recording(saved, self.profile.media, original=local_file.path)
                except MediaError as error:
                    self.log["errors"].append(f"{saved.attachment_id} {local_file.relative}: {error}")

    def files_of_day(self, day: date) -> list[SavedAttachment] | None:
        """A local source's files modified on `day`; None for a source that fetches through tools."""
        if not self.profile.is_local:
            return None
        return [saved for saved in self.quarantine.saved if saved.modified_at and parse_utc(saved.modified_at).date() == day]

    async def run_session(self, other_servers: list[str]) -> None:
        client = self.client_factory(build_options(self.settings, self.hooks(), other_servers))
        await client.connect()
        try:
            # Each CLI process connects its own connectors, so the session waits for its source too.
            await self.wait_for_source_server(client)
            await self.read_context_limits(client)
            for day in self.settings.days:
                await self.run_chunk(client, day)
            await self.write_summary(client)
        finally:
            await client.disconnect()

    def finish(self, exit_code: int, save: bool = True) -> int:
        self.log["finished_at"] = now_iso()
        self.log["exit_code"] = exit_code
        if save:
            self.save_log()
        return exit_code

    def save_log(self) -> None:
        self.log["chunks"] = [vars(chunk) for chunk in self.chunks]
        self.log["items_written"] = self.state.items_written
        self.log["raw_files"] = self.state.raw_files
        self.log["attachments_saved"] = len(self.quarantine.saved)
        run_log_text = json.dumps(self.log, indent=2, default=str) + "\n"
        (self.source_dir / RUN_LOG_FILE_NAME).write_text(run_log_text, encoding="utf-8")

    def hooks(self) -> dict[str, list[HookMatcher]]:
        fetched_roots = (self.source_dir / LARGE_RESULTS_DIR_NAME, self.source_dir / MEDIA_DIR_NAME)
        file_roots = (self.source_dir,) if self.profile.is_local else fetched_roots
        guard = build_tool_guard(frozenset(allowed_tool_names(self.settings.source)), self.source_dir, file_roots)
        hooks = {
            "PreToolUse": [HookMatcher(matcher=None, hooks=[guard], on_failure="block")],
            "PreCompact": [HookMatcher(matcher=None, hooks=[self.precompact_snapshot])],
        }
        if not self.profile.is_local:
            # Blocking on failure: a capture error must never let the file bytes through to the model.
            hooks["PostToolUse"] = [
                HookMatcher(
                    matcher=None, hooks=[self.result_hook()], on_failure="block", timeout=MEDIA_HOOK_TIMEOUT_SECONDS
                )
            ]
        return hooks

    def result_hook(self) -> HookCallback:
        """One hook, so an attachment's bytes are always captured before a large result is written out for the agent."""
        capture = build_attachment_capture(self.profile, self.quarantine, self.log["errors"].append)

        async def handle_result(hook_input: HookInput, tool_use_id: str | None, context: HookContext) -> HookJSONOutput:
            whole_input = with_saved_result(hook_input)
            captured = await capture(whole_input, tool_use_id, context)
            return captured or page_large_result(hook_input, whole_input, tool_use_id, self.source_dir)

        return handle_result

    async def precompact_snapshot(
        self, hook_input: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        snapshot_number = len(self.log["precompact_snapshots"]) + 1
        snapshot = {
            "trigger": hook_input.get("trigger"),
            "at": now_iso(),
            "cursor": self.state.cursor,
            "items_written": self.state.items_written,
            "messages_sent": len(self.log["messages"]),
            "context_tokens": self.state.context_tokens,
            "chunks": [vars(chunk) for chunk in self.chunks],
        }
        snapshot_path = self.source_dir / f"precompact-snapshot-{snapshot_number}.json"
        snapshot_text = json.dumps(snapshot, indent=2)
        snapshot_path.write_text(snapshot_text + "\n", encoding="utf-8")
        self.log["precompact_snapshots"].append(str(snapshot_path))
        self.state.last_snapshot_path = snapshot_path
        self.state.last_snapshot_text = snapshot_text
        return {}

    async def await_source_server(self) -> dict[str, str]:
        """A status-only client: it sends no query, so it costs no tokens and changes no server state."""
        status_client = self.client_factory(build_options(self.settings, self.hooks()))
        await status_client.connect()
        try:
            return await self.wait_for_source_server(status_client)
        finally:
            await status_client.disconnect()

    async def server_statuses(self, client: SessionClient) -> dict[str, str]:
        status_response = await client.get_mcp_status()
        return {server["name"]: server["status"] for server in status_response.get("mcpServers", [])}

    async def wait_for_source_server(self, client: SessionClient) -> dict[str, str]:
        deadline = time.monotonic() + self.settings.connect_timeout_seconds
        while True:
            statuses = await self.server_statuses(client)
            if self.profile.server_name is None:  # a local source has no connector; the list only feeds the deny globs
                return statuses
            source_status = statuses.get(self.profile.server_name, "absent")
            self.log["source_server_status"] = source_status
            if source_status == CONNECTED_STATUS:
                return statuses
            if time.monotonic() >= deadline:
                raise IntakeRunError(f"{self.profile.server_name} never connected (last status {source_status})")
            await asyncio.sleep(CONNECT_POLL_SECONDS)

    async def read_context_limits(self, client: SessionClient) -> None:
        try:
            usage = await client.get_context_usage()
        except Exception as error:  # the ResultMessage window still caps the threshold later
            self.log["warnings"].append(f"get_context_usage failed: {error!r}")
            usage = {}
        self.log["context_limits"] = {
            "model": usage.get("model"),
            "window": usage.get("maxTokens"),
            "auto_compact_threshold": usage.get("autoCompactThreshold"),
            "auto_compact_enabled": usage.get("isAutoCompactEnabled"),
        }
        if usage.get("maxTokens"):
            self.apply_window(int(usage["maxTokens"]))
        else:
            self.log["context_limits"]["threshold"] = self.state.threshold

    def apply_window(self, window: int) -> None:
        threshold = min(self.settings.compact_at, int(WINDOW_FRACTION_LIMIT * window))
        self.state.threshold = threshold
        limits = self.log.setdefault("context_limits", {})
        limits["window"] = window
        limits["threshold"] = threshold
        auto_compact_threshold = limits.get("auto_compact_threshold")
        if auto_compact_threshold and auto_compact_threshold <= threshold:
            self.log["warnings"].append(
                f"built-in auto-compact at {auto_compact_threshold} fires before our threshold {threshold}"
            )

    async def exchange(self, client: SessionClient, prompt: str, kind: str, day: date | None) -> ExchangeOutcome:
        outcome = ExchangeOutcome()
        text_parts: list[str] = []
        api_turn_keys: set[str] = set()
        # /compact has to run as a command, so it alone goes unmarked, and every word of it is the script's own.
        await client.query(prompt if kind == COMPACT_COMMAND else plain_text_message(prompt))
        async for message in client.receive_response():
            if isinstance(message, AssistantMessage):
                # One API round trip streams one AssistantMessage per block, all with the same message_id.
                api_turn_keys.add(message.message_id or f"unidentified-{len(api_turn_keys)}")
                text_parts.extend(self.observe_assistant(message))
            elif isinstance(message, UserMessage):
                self.save_tool_results(message, day)
            elif isinstance(message, SystemMessage):
                outcome.compacted |= self.observe_system(message)
            elif isinstance(message, ResultMessage):
                outcome.result_subtype = message.subtype
                outcome.reported_num_turns = message.num_turns
                outcome.terminal_reason = message.terminal_reason
                outcome.stop_reason = message.stop_reason
                self.observe_result(message)
        outcome.text = "\n".join(text_parts)
        outcome.api_turns = len(api_turn_keys)
        if outcome.compacted and kind != COMPACT_COMMAND:
            self.record_unplanned_compaction(kind, day)
        self.record_message(kind, day, outcome)
        if outcome.result_subtype not in CONTINUABLE_RESULTS:
            self.save_failed_reply(outcome.text)
            raise UnexpectedResultError(kind, outcome)
        return outcome

    def save_failed_reply(self, reply_text: str) -> None:
        self.state.failed_replies += 1
        failed_path = self.source_dir / f"failed-reply-{self.state.failed_replies}.md"
        failed_path.write_text(reply_text + "\n", encoding="utf-8")

    def record_unplanned_compaction(self, kind: str, day: date | None) -> None:
        snapshot_path = self.state.last_snapshot_path
        self.log["compactions"].append(
            {
                "planned": False,
                "message_kind": kind,
                "day": day.isoformat() if day else None,
                "snapshot": str(snapshot_path) if snapshot_path else None,
            }
        )
        self.log["warnings"].append(f"unplanned compaction during a {kind} message; resuming from its snapshot")
        self.state.context_tokens = 0
        if self.state.last_snapshot_text:
            self.state.resume_context = (
                f"Mechanical snapshot saved at {snapshot_path} before an automatic compaction:\n"
                f"{self.state.last_snapshot_text}"
            )

    def observe_assistant(self, message: AssistantMessage) -> list[str]:
        text_parts = []
        for block in message.content:
            if isinstance(block, TextBlock):
                text_parts.append(block.text)
            elif isinstance(block, ToolUseBlock):
                self.state.tool_names_by_id[block.id] = block.name
        context_tokens = context_tokens_of(message.usage)
        if context_tokens is not None:
            self.state.context_tokens = context_tokens
            self.log["peak_context_tokens"] = max(self.log["peak_context_tokens"], context_tokens)
        return text_parts

    def observe_system(self, message: SystemMessage) -> bool:
        if message.subtype == INIT_SUBTYPE and "init_tools" not in self.log:
            init_tools = list(message.data.get("tools") or [])
            self.log["init_tools"] = init_tools
            self.log["tools_beyond_allowlist"] = sorted(set(init_tools) - set(allowed_tool_names(self.settings.source)))
        return message.subtype == COMPACT_BOUNDARY_SUBTYPE

    def observe_result(self, message: ResultMessage) -> None:
        windows = {
            model: int(usage["contextWindow"])
            for model, usage in (message.model_usage or {}).items()
            if usage.get("contextWindow")
        }
        if self.settings.model in windows:
            self.apply_window(windows[self.settings.model])
        elif windows:
            self.apply_window(min(windows.values()))

    def save_tool_results(self, message: UserMessage, day: date | None) -> None:
        if not isinstance(message.content, list):
            return
        raw_dir = self.source_dir / "raw" / (day.isoformat() if day else "session")
        for block in message.content:
            if not isinstance(block, ToolResultBlock):
                continue
            raw_dir.mkdir(parents=True, exist_ok=True)
            self.state.raw_files += 1
            tool_name = self.state.tool_names_by_id.get(block.tool_use_id, "unknown")
            raw_record = {
                "tool_use_id": block.tool_use_id,
                "tool": tool_name,
                "is_error": block.is_error,
                "content": block.content,
            }
            raw_path = raw_dir / f"{self.state.raw_files:05d}-{tool_name}.json"
            raw_path.write_text(json.dumps(raw_record, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def record_message(self, kind: str, day: date | None, outcome: ExchangeOutcome) -> None:
        self.log["messages"].append(
            {
                "kind": kind,
                "day": day.isoformat() if day else None,
                "at": now_iso(),
                "result_subtype": outcome.result_subtype,
                "api_turns": outcome.api_turns,
                "reported_num_turns": outcome.reported_num_turns,
                "terminal_reason": outcome.terminal_reason,
                "stop_reason": outcome.stop_reason,
                "context_tokens": self.state.context_tokens,
                "compacted": outcome.compacted,
            }
        )
        self.log["max_turns_used"] = max(self.log["max_turns_used"], outcome.api_turns)
        if outcome.api_turns > MAX_TURNS_PER_MESSAGE:
            self.log["errors"].append(
                f"{kind} message used {outcome.api_turns} API turns, above {MAX_TURNS_PER_MESSAGE}"
            )
        self.save_log()

    def take_resume_context(self) -> str | None:
        resume_context, self.state.resume_context = self.state.resume_context, None
        return resume_context

    async def run_chunk(self, client: SessionClient, day: date) -> None:
        chunk = ChunkProgress(day=day.isoformat())
        self.chunks.append(chunk)
        self.state.cursor = None
        prompt = chunk_prompt(
            self.settings.source, day, self.take_resume_context(), self.prompt_window(), self.files_of_day(day)
        )
        kind = CHUNK_MARKER
        while True:
            try:
                outcome = await self.exchange(client, prompt, kind, day)
            except UnexpectedResultError as error:
                self.record_rows_not_taken(self.record_items(error.outcome.text, chunk), set(), chunk)
                raise
            rejected = self.record_items(outcome.text, chunk)
            if rejected:
                await self.retry_rejected_rows(client, rejected, chunk, day)
            if self.state.context_tokens >= self.state.threshold:
                await self.checkpoint_and_compact(client)
            if outcome.result_subtype == SUCCESS_RESULT and self.state.cursor == DONE_CURSOR:
                chunk.complete = True
                return
            if chunk.continuations >= self.max_continuations:
                self.log["errors"].append(f"{chunk.day}: stopped after {chunk.continuations} continuations")
                return
            chunk.continuations += 1
            prompt = continue_prompt(self.settings.source, day, self.state.cursor, self.take_resume_context())
            kind = CONTINUE_MARKER

    def rows_in_scope(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """A row whose source_ref names no listed scope is dropped, including one that names none at all."""
        if not self.profile.scope:
            return rows
        in_scope = [row for row in rows if self.profile.scope_of(str(row["source_ref"])) in self.profile.scope]
        self.log["rows_out_of_scope"] += len(rows) - len(in_scope)
        return in_scope

    def admitted_rows(self, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        rows = self.rows_in_scope(rows)
        window = self.settings.window
        if window is None:
            return rows
        admitted = admit_rows(rows, window.start, self.profile.filters_by_when, self.seen_index, window.end)
        self.log["rows_before_window"] += admitted.before_window
        self.log["rows_already_seen"] += admitted.already_seen
        return admitted.kept

    def store_attachments(self, rows: list[dict[str, Any]], day: str) -> None:
        """Carry out the parse's decisions and write where each file went back into its row."""
        for row in rows:
            for decision in row.get("attachments") or []:
                decision["stored_path"] = None
                if decision["store"] != STORE_ARTIFACTS:
                    continue
                try:
                    stored_path = self.quarantine.store(decision["id"], decision["topic"], self.settings.artifacts_dir)
                except AttachmentStoreError as error:
                    decision["problem"] = str(error)
                    self.log["warnings"].append(f"{day}: {row['source_ref']}: {error}")
                    continue
                decision["stored_path"] = str(stored_path)
                self.log["attachments_stored"] += 1

    def record_items(self, reply_text: str, chunk: ChunkProgress) -> list[RejectedLine]:
        """Take the reply's valid rows and its cursor; the rows that failed the check go back to the caller."""
        parsed = parse_reply(reply_text, self.settings.source)
        self.take_rows(parsed, chunk)
        if parsed.cursor:
            self.state.cursor = parsed.cursor
        self.save_log()
        return parsed.rejected

    async def retry_rejected_rows(
        self, client: SessionClient, rejected: list[RejectedLine], chunk: ChunkProgress, day: date
    ) -> None:
        """Ask once for the rejected rows again; a row that does not come back right is left for a person."""
        corrected: set[int] = set()
        try:
            outcome = await self.exchange(client, rejected_rows_prompt(rejected), REJECTED_MARKER, day)
            parsed = parse_reply(outcome.text, self.settings.source)
            self.take_rows(parsed, chunk)
            corrected = parsed.corrected
        finally:
            self.record_rows_not_taken(rejected, corrected, chunk)

    def record_rows_not_taken(self, rejected: list[RejectedLine], corrected: set[int], chunk: ChunkProgress) -> None:
        not_taken = [line for number, line in enumerate(rejected, start=1) if number not in corrected]
        if not not_taken:
            return
        self.log["bad_lines"].extend({"day": chunk.day, "reason": line.reason, "line": line.line} for line in not_taken)
        self.log["warnings"].append(
            f"{chunk.day}: {len(not_taken)} of {len(rejected)} rejected rows not corrected; see Rows not taken in "
            f"{SUMMARY_FILE_NAME}"
        )
        self.save_log()

    def take_rows(self, parsed: ParsedReply, chunk: ChunkProgress) -> None:
        rows = self.admitted_rows(parsed.rows)
        self.store_attachments(rows, chunk.day)
        append_rows(self.source_dir / ITEMS_FILE_NAME, rows)
        self.state.items_written += len(rows)
        chunk.items += len(rows)
        for warning in parsed.warnings:
            self.log["warnings"].append(f"{chunk.day}: {warning}")

    async def obtain_valid_checkpoint(self, client: SessionClient, checkpoint_number: int) -> Path:
        """Ask for the checkpoint, ask once more if a section is missing or empty, else stop the run."""
        context_before = self.state.context_tokens
        first_prompt = checkpoint_prompt(checkpoint_number, self.state.cursor)
        outcome = await self.exchange(client, first_prompt, CHECKPOINT_MARKER, None)
        missing = missing_sections(outcome.text)
        retried = bool(missing)
        if missing:
            retry_prompt = checkpoint_retry_prompt(checkpoint_number, missing)
            outcome = await self.exchange(client, retry_prompt, CHECKPOINT_MARKER, None)
            missing = missing_sections(outcome.text)
        if missing:
            rejected_path = self.source_dir / f"checkpoint-{checkpoint_number}.rejected.md"
            rejected_path.write_text(outcome.text, encoding="utf-8")
            raise IntakeRunError(f"checkpoint {checkpoint_number} still lacks {missing}; not compacting")
        checkpoint_path = self.source_dir / f"checkpoint-{checkpoint_number}.md"
        checkpoint_path.write_text(outcome.text, encoding="utf-8")
        self.log["checkpoints"].append(
            {
                "number": checkpoint_number,
                "path": str(checkpoint_path),
                "context_tokens": context_before,
                "cursor": self.state.cursor,
                "retried": retried,
            }
        )
        self.state.resume_context = outcome.text
        return checkpoint_path

    async def checkpoint_and_compact(self, client: SessionClient) -> None:
        checkpoint_number = len(self.log["checkpoints"]) + 1
        context_before = self.state.context_tokens
        checkpoint_path = await self.obtain_valid_checkpoint(client, checkpoint_number)
        compact_prompt = compact_command(str(checkpoint_path))
        compact_outcome = await self.exchange(client, compact_prompt, COMPACT_COMMAND, None)
        self.log["compactions"].append(
            {
                "planned": True,
                "checkpoint": checkpoint_number,
                "context_before": context_before,
                "boundary_seen": compact_outcome.compacted,
            }
        )
        if not compact_outcome.compacted:
            raise IntakeRunError(f"/compact after checkpoint {checkpoint_number} showed no compact_boundary")
        self.state.context_tokens = 0
        self.save_log()

    async def write_summary(self, client: SessionClient) -> None:
        days = self.settings.days
        prompt = summary_prompt(self.settings.source, days[0], days[-1])
        outcome = await self.exchange(client, prompt, SUMMARY_MARKER, None)
        summary_text = outcome.text + "\n"
        if self.log["bad_lines"]:
            summary_text += "\n" + render_rows_not_taken(self.log["bad_lines"])
        if self.quarantine.saved:
            summary_text += "\n" + render_attachment_section(self.quarantine)
        (self.source_dir / SUMMARY_FILE_NAME).write_text(summary_text, encoding="utf-8")
