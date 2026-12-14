#!/usr/bin/env python3
"""Extract weekly per-session and per-task timing metrics from Claude Code transcripts and harness ledgers.

The output holds ids, counts and timestamps only. Message text, prompts, tool inputs and tool
outputs are read to classify records but never written, and never printed to stdout or stderr.
Ids are kept raw while computing and checked only when written: a valid id is copied, and each
distinct invalid value gets its own opaque label ("other#1", "other#2", ...), so two never merge.

Time fields per session (UTC ISO week, Monday 00:00 to Monday 00:00):
    active_seconds                  sum of gaps between records shorter than IDLE_GAP_THRESHOLD
    agent_active_seconds            active_seconds minus the parts that fall inside a wait for a human
    wait_for_human_seconds          from an assistant turn end to the next human message, uncapped;
                                    a wait that crosses the week start or end is clipped to the week
    wait_for_human_bounded_seconds  the same waits, each capped at WAIT_FOR_HUMAN_BOUND, so an
                                    overnight absence does not dominate a weekly sum

Memory layout: with archive/.migrated present (the STANDARD v1.0 cutover marker, the same rule the hooks use),
tasks report as module ids, steps come from roadmap.json features (archived step ledgers before the cutover,
roadmap.json git history after it), and questions from inbox/helm/ and inbox/helm/archive/. Without the marker
the old tasks/ layout is read exactly as before.

Usage:
    extract_metrics.py --week 2026-W43 [--projects-dir DIR] [--memory DIR] [--out DIR] [--force]
    extract_metrics.py --since-last [--projects-dir DIR] [--memory DIR] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_profiles import project_locations  # noqa: E402

SCHEMA_VERSION = "helm-metrics/1"
IDLE_GAP_THRESHOLD = timedelta(minutes=10)
WAIT_FOR_HUMAN_BOUND = timedelta(hours=1)
COMMIT_MATCH_SLACK = timedelta(seconds=2)
WEEK_LENGTH = timedelta(days=7)

CLAUDE_PROJECTS_FOLDER = "projects"
METRICS_FOLDER = "metrics"
TRANSCRIPT_FOLDER_UNSAFE_CHARACTER = re.compile(r"[^A-Za-z0-9]")

UNASSIGNED_TASK = "unassigned"
MIGRATED_MARKER = PurePosixPath("archive", ".migrated")
MIGRATED_LAYOUT_LABEL = "v1.0"
LEGACY_TASKS_DIR = PurePosixPath("tasks")
ARCHIVED_TASKS_DIR = PurePosixPath("archive", "tasks")
MODULES_DIR = PurePosixPath("modules")
ROADMAP_FILE = "roadmap.json"
QUESTION_INBOX_DIR = PurePosixPath("inbox", "helm")
QUESTION_ARCHIVE_DIR = PurePosixPath("inbox", "helm", "archive")
QUESTION_PROCESSING_DIR = PurePosixPath("inbox", "helm", "processing")
OUTBOX_DIR = PurePosixPath("outbox")
ANSWERED_NOTE_SUFFIX = ".answered.md"
FRONTMATTER_FENCE = "---\n"
FRONTMATTER_END = "\n---\n"
LEGACY_ID_SEPARATOR = "/"
OTHER_ID = "other"
INVALID_ID_PREFIX = "other#"
SPLIT_TIME_FIELDS = (
    "active_seconds",
    "agent_active_seconds",
    "wait_for_human_seconds",
    "wait_for_human_bounded_seconds",
)
TASK_SHARE_DECIMALS = 4
STEP_STATUSES = frozenset({"pending", "in_progress", "blocked", "done", "retired"})
QUESTION_PRIORITIES = frozenset({"P0", "P1", "P2", "P3"})

MODEL_PATTERN = re.compile(r"^claude-[a-z0-9.-]+$|^<synthetic>$")
ID_PATTERN = re.compile(r"^[A-Za-z0-9_<][A-Za-z0-9_.:@<>/-]{0,63}( \([a-z]+\))?$")
SECRET_SHAPE_PATTERN = re.compile(
    r"(?i:secret|token|passw|bearer|private|credential|api[_-]?key)"
    r"|ghp_|gho_|ghu_|ghs_|ghr_|github_pat_|sk-ant-|xox[abprs]-|AKIA|AIza|[A-Za-z0-9]{32,}"
)
WEEK_LABEL_PATTERN = re.compile(r"^(\d{4})-W(\d{2})$")
RECORD_TRAILER_PATTERN = re.compile(r"^Record:\s*tasks/([^/\s,]+)/", re.MULTILINE)
TASK_TRAILER_PATTERN = re.compile(r"^Task:\s*(.+?)\s*$", re.MULTILINE)
JOB_TRAILER_PATTERN = re.compile(r"^Job:\s*(\S+)\s*$", re.MULTILINE)
MODULE_TRAILER_PATTERN = re.compile(r"^Module:\s*(.+?)\s*$", re.MULTILINE)
SESSION_TRAILER_PATTERN = re.compile(r"^Session:\s*(\S+)\s*$", re.MULTILINE)
PROSE_SUBJECT_PATTERN = re.compile(r"^(.+?): prose — ")
PROSE_OWNER_WITHOUT_MODULE = "memory"
MODULE_LIST_SEPARATOR = ","
GIT_FIELD_SEPARATOR = "\x1f"
GIT_RECORD_SEPARATOR = "\x1e"
GIT_LOG_FIELD_COUNT = 3

TURN_END_STOP_REASONS = frozenset({"end_turn", "stop_sequence"})
TYPED_COMMAND_PREFIX = "<command-"
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

# UnicodeDecodeError and json.JSONDecodeError are ValueError subclasses.
MALFORMED_RECORD_ERRORS = (ValueError, TypeError, AttributeError, KeyError)

EXIT_USAGE_ERROR = 2
EXIT_REFUSED_SHRINK = 3
EXIT_SOURCE_ERROR = 4


class WeekLabelError(ValueError):
    pass


class SourceError(RuntimeError):
    pass


class ShrinkRefusedError(Exception):
    pass


def safe_int(raw_value: object) -> int:
    return raw_value if isinstance(raw_value, int) and not isinstance(raw_value, bool) and raw_value >= 0 else 0


def is_safe_id(raw_value: object) -> bool:
    return (
        isinstance(raw_value, str) and bool(ID_PATTERN.match(raw_value)) and not SECRET_SHAPE_PATTERN.search(raw_value)
    )


def safe_model(raw_value: object) -> str:
    return raw_value if isinstance(raw_value, str) and MODEL_PATTERN.match(raw_value) else OTHER_ID


class OutputIds:
    """Writes a valid id as is and gives each distinct invalid value its own opaque label."""

    def __init__(self) -> None:
        self._label_by_raw: dict[str, str] = {}

    def __call__(self, raw_value: object) -> str | None:
        if raw_value is None:
            return None
        if is_safe_id(raw_value):
            return raw_value
        raw_key = repr(raw_value)
        if raw_key not in self._label_by_raw:
            self._label_by_raw[raw_key] = f"{INVALID_ID_PREFIX}{len(self._label_by_raw) + 1}"
        return self._label_by_raw[raw_key]


def safe_choice(raw_value: object, allowed_values: frozenset[str]) -> str | None:
    if raw_value is None:
        return None
    return raw_value if raw_value in allowed_values else OTHER_ID


@dataclass(frozen=True)
class WeekWindow:
    label: str
    start: datetime
    end: datetime

    def contains(self, moment: datetime) -> bool:
        return self.start <= moment < self.end

    def clip_seconds(self, interval_start: datetime, interval_end: datetime) -> float:
        clipped_start = max(interval_start, self.start)
        clipped_end = min(interval_end, self.end)
        return max((clipped_end - clipped_start).total_seconds(), 0.0)


@dataclass
class TokenUsage:
    input: int = 0
    output: int = 0
    cache_creation: int = 0
    cache_read: int = 0

    @classmethod
    def from_usage_block(cls, usage_block: dict) -> TokenUsage:
        return cls(
            input=safe_int(usage_block.get("input_tokens")),
            output=safe_int(usage_block.get("output_tokens")),
            cache_creation=safe_int(usage_block.get("cache_creation_input_tokens")),
            cache_read=safe_int(usage_block.get("cache_read_input_tokens")),
        )

    def add(self, other: TokenUsage) -> None:
        self.input += other.input
        self.output += other.output
        self.cache_creation += other.cache_creation
        self.cache_read += other.cache_read

    def as_dict(self) -> dict[str, int]:
        return {
            "input": self.input,
            "output": self.output,
            "cache_creation": self.cache_creation,
            "cache_read": self.cache_read,
        }


@dataclass(frozen=True)
class TranscriptEvent:
    at: datetime
    is_assistant: bool
    is_human: bool
    ends_turn: bool

    @property
    def is_turn_event(self) -> bool:
        return self.is_assistant or self.is_human


@dataclass(frozen=True)
class ToolCallSpan:
    started_at: datetime
    finished_at: datetime

    def covers(self, moment: datetime) -> bool:
        return self.started_at - COMMIT_MATCH_SLACK <= moment <= self.finished_at + COMMIT_MATCH_SLACK

    @property
    def duration(self) -> timedelta:
        return self.finished_at - self.started_at


@dataclass
class ParsedTranscript:
    events: list[TranscriptEvent] = field(default_factory=list)
    clipped: bool = False
    lead_in: TranscriptEvent | None = None
    follow_up: TranscriptEvent | None = None
    usage_by_message_id: dict[str, TokenUsage] = field(default_factory=dict)
    model_by_message_id: dict[str, str] = field(default_factory=dict)
    tool_use_started_at: dict[str, datetime] = field(default_factory=dict)
    tool_use_finished_at: dict[str, datetime] = field(default_factory=dict)

    def tool_call_spans(self) -> list[ToolCallSpan]:
        return [
            ToolCallSpan(started_at, self.tool_use_finished_at[tool_use_id])
            for tool_use_id, started_at in self.tool_use_started_at.items()
            if tool_use_id in self.tool_use_finished_at
        ]

    def note_outside_event(self, event: TranscriptEvent, window: WeekWindow) -> None:
        """Keep the last turn event before the week and the first after it, to clip waits that cross a boundary."""
        self.clipped = True
        if not event.is_turn_event:
            return
        if event.at < window.start and (self.lead_in is None or event.at >= self.lead_in.at):
            self.lead_in = event
        if event.at >= window.end and (self.follow_up is None or event.at < self.follow_up.at):
            self.follow_up = event


@dataclass(frozen=True)
class TimingMetrics:
    active_seconds: float
    agent_active_seconds: float
    wait_for_human_seconds: float
    wait_for_human_bounded_seconds: float
    human_messages: int


@dataclass(frozen=True)
class MemoryCommit:
    sha: str
    committed_at: datetime
    task_ids: tuple[str, ...]
    job: str | None
    session: str | None = None
    prose_modules: tuple[str, ...] = ()


@dataclass(frozen=True)
class MemoryLayout:
    """Which memory layout is live: the old tasks/ ledgers, or STANDARD v1.0 after the cutover marker."""

    migrated: bool
    tasks_dir: Path
    roadmaps: dict[str, dict]
    module_by_task: dict[str, str]
    cutover_sha: str | None
    cutover_at: datetime | None

    def owner(self, task_id: str) -> str:
        return self.module_by_task.get(task_id, task_id)


@dataclass
class SessionUnit:
    session_id: str
    agent_id: str | None
    agent_type: object
    transcript: ParsedTranscript
    timing: TimingMetrics
    subagent_count: int = 0
    claimed_commits: list[MemoryCommit] = field(default_factory=list)
    task: str = UNASSIGNED_TASK
    mapping: str = "none"
    tasks_touched: dict[str, int] = field(default_factory=dict)

    @property
    def kind(self) -> str:
        return "main" if self.agent_id is None else "subagent"

    @property
    def start(self) -> datetime:
        return self.transcript.events[0].at

    @property
    def end(self) -> datetime:
        return self.transcript.events[-1].at

    @property
    def task_weights(self) -> dict[str, int]:
        return dict(self.tasks_touched) if self.tasks_touched else {self.task: 1}

    def session_seconds(self) -> dict[str, int]:
        return {
            "active_seconds": round(self.timing.active_seconds),
            "agent_active_seconds": round(self.timing.agent_active_seconds),
            "wait_for_human_seconds": round(self.timing.wait_for_human_seconds),
            "wait_for_human_bounded_seconds": round(self.timing.wait_for_human_bounded_seconds),
        }

    def split_times(self) -> dict[str, dict[str, int]]:
        """Each time field split across touched tasks by commit share; the parts sum to the session total."""
        session_seconds = self.session_seconds()
        return {
            time_field: split_seconds_by_share(session_seconds[time_field], self.task_weights)
            for time_field in SPLIT_TIME_FIELDS
        }

    @property
    def tool_calls(self) -> int:
        return len(self.transcript.tool_use_started_at)

    def tokens(self) -> TokenUsage:
        total = TokenUsage()
        for usage in self.transcript.usage_by_message_id.values():
            total.add(usage)
        return total


@dataclass(frozen=True)
class LedgerItemSummary:
    record: dict
    blocked_intervals: list[tuple[datetime, datetime]]


@dataclass
class TaskLedgerSummary:
    steps: list[dict] = field(default_factory=list)
    blocking_questions: list[dict] = field(default_factory=list)
    blocked_intervals: list[tuple[datetime, datetime]] = field(default_factory=list)

    @property
    def has_activity(self) -> bool:
        return bool(self.steps or self.blocking_questions)


def split_seconds_by_share(total_seconds: int, weight_by_task: dict[str, int]) -> dict[str, int]:
    """Largest-remainder split, so integer parts always add up to the total; ties go to the lower task id."""
    total_weight = sum(weight_by_task.values())
    exact_parts = {task: total_seconds * weight / total_weight for task, weight in weight_by_task.items()}
    split = {task: int(exact_part) for task, exact_part in exact_parts.items()}
    leftover_seconds = total_seconds - sum(split.values())
    by_largest_remainder = sorted(exact_parts, key=lambda task: (-(exact_parts[task] - split[task]), task))
    for task in by_largest_remainder[:leftover_seconds]:
        split[task] += 1
    return split


def format_timestamp(moment: datetime | None) -> str | None:
    return None if moment is None else moment.astimezone(UTC).strftime(TIMESTAMP_FORMAT)


def parse_timestamp(raw_timestamp: object) -> datetime | None:
    if not isinstance(raw_timestamp, str) or not raw_timestamp:
        return None
    try:
        parsed = datetime.fromisoformat(raw_timestamp.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def week_window(week_label: str) -> WeekWindow:
    label_match = WEEK_LABEL_PATTERN.match(week_label)
    if label_match is None:
        raise WeekLabelError(f"week must look like YYYY-Www, got {week_label!r}")
    iso_year, iso_week = int(label_match.group(1)), int(label_match.group(2))
    try:
        monday = date.fromisocalendar(iso_year, iso_week, 1)
    except ValueError as error:
        raise WeekLabelError(f"week {week_label!r} does not exist in ISO year {iso_year}") from error
    start = datetime(monday.year, monday.month, monday.day, tzinfo=UTC)
    return WeekWindow(label=week_label, start=start, end=start + WEEK_LENGTH)


def week_label_of(moment: datetime) -> str:
    iso_year, iso_week, _ = moment.astimezone(UTC).isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def next_week_label(week_label: str) -> str:
    return week_label_of(week_window(week_label).end)


def read_json_lines(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            if isinstance(record, dict):
                yield record


def message_text_head(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content.lstrip()[: len(TYPED_COMMAND_PREFIX)]
    if isinstance(content, list):
        for block in content:
            if isinstance(block, dict) and block.get("type") == "text":
                return str(block.get("text", "")).lstrip()[: len(TYPED_COMMAND_PREFIX)]
    return ""


def is_human_message(record: dict) -> bool:
    if record.get("isMeta") or record.get("toolUseResult") is not None or record.get("isCompactSummary"):
        return False
    origin = record.get("origin")
    if isinstance(origin, dict):
        return origin.get("kind") == "human"
    if record.get("turnOrigin") is not None:
        return record.get("turnOrigin") == "human"
    message = record.get("message")
    if not isinstance(message, dict):
        return False
    content = message.get("content")
    if isinstance(content, list) and any(
        isinstance(block, dict) and block.get("type") == "tool_result" for block in content
    ):
        return False
    head = message_text_head(message)
    return not head.startswith("<") or head.startswith(TYPED_COMMAND_PREFIX)


def content_blocks(message: dict) -> list[dict]:
    content = message.get("content")
    return [block for block in content if isinstance(block, dict)] if isinstance(content, list) else []


def classify_event(record: dict, message: dict, moment: datetime, humans_possible: bool) -> TranscriptEvent:
    record_type = record.get("type")
    is_assistant = record_type == "assistant"
    stop_reason = message.get("stop_reason")
    return TranscriptEvent(
        at=moment,
        is_assistant=is_assistant,
        is_human=humans_possible and record_type == "user" and is_human_message(record),
        ends_turn=is_assistant and isinstance(stop_reason, str) and stop_reason in TURN_END_STOP_REASONS,
    )


def record_in_window_details(parsed: ParsedTranscript, record: dict, message: dict, moment: datetime) -> None:
    if record.get("type") == "assistant":
        message_id = str(message.get("id") or f"anonymous-{len(parsed.events)}")
        if isinstance(message.get("usage"), dict):
            parsed.usage_by_message_id[message_id] = TokenUsage.from_usage_block(message["usage"])
        if "model" in message:
            parsed.model_by_message_id[message_id] = safe_model(message["model"])
        for block in content_blocks(message):
            if block.get("type") == "tool_use" and block.get("id"):
                parsed.tool_use_started_at.setdefault(str(block["id"]), moment)
    elif record.get("type") == "user":
        for block in content_blocks(message):
            if block.get("type") == "tool_result" and block.get("tool_use_id"):
                parsed.tool_use_finished_at.setdefault(str(block["tool_use_id"]), moment)


def parse_transcript(path: Path, window: WeekWindow, humans_possible: bool) -> ParsedTranscript:
    parsed = ParsedTranscript()
    for record in read_json_lines(path):
        moment = parse_timestamp(record.get("timestamp"))
        if moment is None:
            continue
        message = record.get("message") if isinstance(record.get("message"), dict) else {}
        event = classify_event(record, message, moment, humans_possible)
        if not window.contains(moment):
            parsed.note_outside_event(event, window)
            continue
        record_in_window_details(parsed, record, message, moment)
        parsed.events.append(event)
    parsed.events.sort(key=lambda event: event.at)
    return parsed


def overlap_seconds(gap_start: datetime, gap_end: datetime, intervals: list[tuple[datetime, datetime]]) -> float:
    return sum(
        max((min(gap_end, interval_end) - max(gap_start, interval_start)).total_seconds(), 0.0)
        for interval_start, interval_end in intervals
    )


def wait_intervals_in_window(transcript: ParsedTranscript, window: WeekWindow) -> list[tuple[datetime, datetime]]:
    wait_intervals: list[tuple[datetime, datetime]] = []
    lead_in = transcript.lead_in
    last_assistant_event: TranscriptEvent | None = None
    if lead_in is not None and lead_in.ends_turn:
        last_assistant_event = TranscriptEvent(at=window.start, is_assistant=True, is_human=False, ends_turn=True)
    for event in transcript.events:
        if event.is_assistant:
            last_assistant_event = event
        elif event.is_human:
            if last_assistant_event is not None and last_assistant_event.ends_turn:
                wait_intervals.append((last_assistant_event.at, event.at))
            last_assistant_event = None
    follow_up = transcript.follow_up
    if last_assistant_event is not None and last_assistant_event.ends_turn and follow_up and follow_up.is_human:
        wait_intervals.append((last_assistant_event.at, window.end))
    return wait_intervals


def compute_timing(transcript: ParsedTranscript, window: WeekWindow) -> TimingMetrics:
    events = transcript.events
    wait_intervals = wait_intervals_in_window(transcript, window)
    active_seconds = 0.0
    agent_active_seconds = 0.0
    for earlier_event, later_event in zip(events, events[1:], strict=False):
        gap = later_event.at - earlier_event.at
        if gap >= IDLE_GAP_THRESHOLD:
            continue
        active_seconds += gap.total_seconds()
        agent_active_seconds += gap.total_seconds() - overlap_seconds(earlier_event.at, later_event.at, wait_intervals)

    wait_lengths = [wait_end - wait_start for wait_start, wait_end in wait_intervals]
    return TimingMetrics(
        active_seconds=active_seconds,
        agent_active_seconds=agent_active_seconds,
        wait_for_human_seconds=sum(wait_length.total_seconds() for wait_length in wait_lengths),
        wait_for_human_bounded_seconds=sum(
            min(wait_length, WAIT_FOR_HUMAN_BOUND).total_seconds() for wait_length in wait_lengths
        ),
        human_messages=sum(event.is_human for event in events),
    )


def read_agent_type(transcript_path: Path) -> object:
    meta_path = transcript_path.with_name(transcript_path.stem + ".meta.json")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return meta.get("agentType") if isinstance(meta, dict) else None


@dataclass(frozen=True)
class TranscriptFile:
    path: Path
    session_id: str
    agent_id: str | None


def list_transcript_files(projects_dir: Path) -> list[TranscriptFile]:
    main_files = [TranscriptFile(path, path.stem, None) for path in sorted(projects_dir.glob("*.jsonl"))]
    subagent_files = [
        TranscriptFile(path, path.parent.parent.name, path.stem.removeprefix("agent-"))
        for path in sorted(projects_dir.glob("*/subagents/*.jsonl"))
    ]
    return main_files + subagent_files


@dataclass
class CollectedSessions:
    units: list[SessionUnit] = field(default_factory=list)
    files_read: int = 0
    files_skipped_older_than_week: int = 0
    files_vanished: int = 0
    files_unreadable: int = 0


def report_skipped_file(transcript_file: TranscriptFile, error: Exception) -> None:
    file_id = transcript_file.path.stem if is_safe_id(transcript_file.path.stem) else OTHER_ID
    print(f"skipped transcript {file_id}: {type(error).__name__}", file=sys.stderr)


def collect_sessions(projects_dir: Path, window: WeekWindow) -> CollectedSessions:
    collected = CollectedSessions()
    for transcript_file in list_transcript_files(projects_dir):
        try:
            modified_at = datetime.fromtimestamp(transcript_file.path.stat().st_mtime, UTC)
            if modified_at < window.start:
                collected.files_skipped_older_than_week += 1
                continue
            is_subagent = transcript_file.agent_id is not None
            transcript = parse_transcript(transcript_file.path, window, humans_possible=not is_subagent)
        except OSError:
            collected.files_vanished += 1
            continue
        except MALFORMED_RECORD_ERRORS as error:
            collected.files_unreadable += 1
            report_skipped_file(transcript_file, error)
            continue
        collected.files_read += 1
        if not transcript.events:
            continue
        collected.units.append(
            SessionUnit(
                session_id=transcript_file.session_id,
                agent_id=transcript_file.agent_id,
                agent_type=read_agent_type(transcript_file.path) if is_subagent else None,
                transcript=transcript,
                timing=compute_timing(transcript, window),
            )
        )
    subagents_per_session = Counter(unit.session_id for unit in collected.units if unit.agent_id is not None)
    for unit in collected.units:
        if unit.agent_id is None:
            unit.subagent_count = subagents_per_session[unit.session_id]
    collected.units.sort(key=lambda unit: (unit.start, unit.session_id, unit.agent_id or ""))
    return collected


def read_task_titles(tasks_dir: Path) -> dict[str, str]:
    task_id_by_title: dict[str, str] = {}
    for task_file in sorted(tasks_dir.glob("*/task.json")):
        try:
            title = json.loads(task_file.read_text(encoding="utf-8")).get("title")
        except (OSError, ValueError, AttributeError):
            continue
        if isinstance(title, str):
            task_id_by_title[title.strip()] = task_file.parent.name
    return task_id_by_title


def run_git(memory_dir: Path, *git_args: str) -> str:
    completed = subprocess.run(
        ["git", "-C", str(memory_dir), *git_args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise SourceError(f"git {git_args[0]} failed in {memory_dir}")
    return completed.stdout


def legacy_task_from_body(body: str, task_id_by_title: dict[str, str]) -> str | None:
    record_match = RECORD_TRAILER_PATTERN.search(body)
    if record_match is not None:
        return record_match.group(1)
    task_match = TASK_TRAILER_PATTERN.search(body)
    return task_id_by_title.get(task_match.group(1)) if task_match is not None else None


def module_list(raw_modules: str) -> tuple[str, ...]:
    return tuple(module.strip() for module in raw_modules.split(MODULE_LIST_SEPARATOR) if module.strip())


def task_ids_from_body(body: str, task_id_by_title: dict[str, str], layout: MemoryLayout) -> tuple[str, ...]:
    if not layout.migrated:
        legacy_task = legacy_task_from_body(body, task_id_by_title)
        return (legacy_task,) if legacy_task is not None else ()
    module_match = MODULE_TRAILER_PATTERN.search(body)
    if module_match is not None:
        return module_list(module_match.group(1))
    legacy_task = legacy_task_from_body(body, task_id_by_title)
    return (layout.owner(legacy_task),) if legacy_task is not None else ()


def prose_modules_from_subject(body: str) -> tuple[str, ...]:
    subject_match = PROSE_SUBJECT_PATTERN.match(body)
    if subject_match is None:
        return ()
    return tuple(module for module in module_list(subject_match.group(1)) if module != PROSE_OWNER_WITHOUT_MODULE)


def read_memory_commits(memory_dir: Path, layout: MemoryLayout) -> list[MemoryCommit]:
    task_id_by_title = read_task_titles(layout.tasks_dir)
    log_format = GIT_FIELD_SEPARATOR.join(["%H", "%cI", "%B"]) + GIT_RECORD_SEPARATOR
    raw_log = run_git(memory_dir, "log", f"--format={log_format}")
    commits: list[MemoryCommit] = []
    for raw_commit in raw_log.split(GIT_RECORD_SEPARATOR):
        fields = raw_commit.strip("\n").split(GIT_FIELD_SEPARATOR)
        if len(fields) != GIT_LOG_FIELD_COUNT:
            continue
        sha, raw_committed_at, body = fields
        committed_at = parse_timestamp(raw_committed_at)
        if committed_at is None:
            continue
        job_match = JOB_TRAILER_PATTERN.search(body)
        session_match = SESSION_TRAILER_PATTERN.search(body) if layout.migrated else None
        commits.append(
            MemoryCommit(
                sha=sha,
                committed_at=committed_at,
                task_ids=task_ids_from_body(body, task_id_by_title, layout),
                job=job_match.group(1) if job_match is not None else None,
                session=session_match.group(1) if session_match is not None else None,
                prose_modules=prose_modules_from_subject(body) if layout.migrated else (),
            )
        )
    commits.sort(key=lambda commit: commit.committed_at)
    return commits


def claim_commits_by_tool_call(units: list[SessionUnit], week_commits: list[MemoryCommit]) -> set[str]:
    """Give each commit to the unit whose covering tool call is shortest, so a sub-agent beats its waiting parent."""
    spans_by_unit = [(unit, unit.transcript.tool_call_spans()) for unit in units]
    claimed_shas: set[str] = set()
    for commit in week_commits:
        covering = [
            (span.duration, unit_index)
            for unit_index, (unit, spans) in enumerate(spans_by_unit)
            for span in spans
            if span.covers(commit.committed_at)
        ]
        if not covering:
            continue
        _, best_unit_index = min(covering)
        spans_by_unit[best_unit_index][0].claimed_commits.append(commit)
        claimed_shas.add(commit.sha)
    return claimed_shas


def commit_task_counts(commits: Iterable[MemoryCommit]) -> Counter[str]:
    return Counter(task_id for commit in commits for task_id in commit.task_ids)


def dominant_task(task_counts: Counter[str], commits: list[MemoryCommit]) -> str:
    highest_count = max(task_counts.values())
    return next(task_id for commit in commits for task_id in commit.task_ids if task_counts[task_id] == highest_count)


def resolve_prose_commits(commits: list[MemoryCommit], units: list[SessionUnit]) -> list[MemoryCommit]:
    """A Stop-hook prose commit has no Module trailer: take its session's module, else the modules its subject names."""
    task_by_session = {
        unit.session_id: unit.task for unit in units if unit.agent_id is None and unit.task != UNASSIGNED_TASK
    }
    resolved: list[MemoryCommit] = []
    for commit in commits:
        if commit.task_ids or (commit.session is None and not commit.prose_modules):
            resolved.append(commit)
            continue
        session_task = task_by_session.get(commit.session)
        resolved.append(replace(commit, task_ids=(session_task,) if session_task else commit.prose_modules))
    return resolved


def assign_tasks(units: list[SessionUnit], week_commits: list[MemoryCommit]) -> None:
    claimed_shas = claim_commits_by_tool_call(units, week_commits)
    unclaimed_commits = [commit for commit in week_commits if commit.sha not in claimed_shas]
    task_by_main_session: dict[str, str] = {}
    for unit in sorted(units, key=lambda unit: unit.agent_id is not None):
        precise_counts = commit_task_counts(unit.claimed_commits)
        window_commits = [commit for commit in unclaimed_commits if unit.start <= commit.committed_at <= unit.end]
        window_counts = commit_task_counts(window_commits)
        parent_task = task_by_main_session.get(unit.session_id, UNASSIGNED_TASK)
        if precise_counts:
            unit.task, unit.mapping = dominant_task(precise_counts, unit.claimed_commits), "tool_call"
            unit.tasks_touched = dict(precise_counts)
        elif unit.agent_id is not None and parent_task != UNASSIGNED_TASK:
            unit.task, unit.mapping = parent_task, "parent"
        elif window_counts:
            unit.task, unit.mapping = dominant_task(window_counts, window_commits), "window"
            unit.tasks_touched = dict(window_counts)
        if unit.agent_id is None:
            task_by_main_session[unit.session_id] = unit.task


def latest_revisions(ledger_path: Path, window: WeekWindow) -> dict[str, list[tuple[datetime, dict]]]:
    revisions_by_id: dict[str, list[tuple[datetime, dict]]] = {}
    if not ledger_path.exists():
        return revisions_by_id
    for record in read_json_lines(ledger_path):
        recorded_at = parse_timestamp(record.get("recorded_at"))
        record_id = record.get("id")
        if recorded_at is None or not isinstance(record_id, str) or recorded_at >= window.end:
            continue
        revisions_by_id.setdefault(record_id, []).append((recorded_at, record))
    for revisions in revisions_by_id.values():
        revisions.sort(key=lambda revision: (revision[0], safe_int(revision[1].get("rev"))))
    return revisions_by_id


def step_matters_this_week(revisions: list[tuple[datetime, dict]], window: WeekWindow) -> bool:
    if any(window.contains(at) for at, _ in revisions):
        return True
    revisions_before_week = [record for at, record in revisions if at < window.start]
    return bool(revisions_before_week) and revisions_before_week[-1].get("status") == "blocked"


def summarise_step(
    step_id: str, revisions: list[tuple[datetime, dict]], window: WeekWindow, ids: OutputIds
) -> LedgerItemSummary:
    in_progress_at = next((at for at, record in revisions if record.get("status") == "in_progress"), None)
    done_at = next(
        (
            at
            for at, record in revisions
            if record.get("status") == "done" and (in_progress_at is None or at >= in_progress_at)
        ),
        None,
    )
    blocked_intervals: list[tuple[datetime, datetime]] = []
    for revision_index, (at, record) in enumerate(revisions):
        if record.get("status") != "blocked":
            continue
        next_change_at = revisions[revision_index + 1][0] if revision_index + 1 < len(revisions) else window.end
        blocked_intervals.append((at, next_change_at))
    step_record = {
        "id": ids(step_id),
        "in_progress_at": format_timestamp(in_progress_at),
        "done_at": format_timestamp(done_at),
        "cycle_seconds": round((done_at - in_progress_at).total_seconds()) if in_progress_at and done_at else None,
        "blocked_seconds_in_week": round(sum(window.clip_seconds(start, end) for start, end in blocked_intervals)),
        "status_at_week_end": safe_choice(revisions[-1][1].get("status"), STEP_STATUSES),
    }
    return LedgerItemSummary(record=step_record, blocked_intervals=blocked_intervals)


def summarise_question(
    question_id: str, revisions: list[tuple[datetime, dict]], window: WeekWindow, ids: OutputIds
) -> LedgerItemSummary | None:
    latest_record = revisions[-1][1]
    blocked_steps = latest_record.get("blocks") if isinstance(latest_record.get("blocks"), list) else []
    if not blocked_steps:
        return None
    opened_at = revisions[0][0]
    answered_revision = next(((at, record) for at, record in revisions if record.get("status") == "answered"), None)
    answered_at = None
    answered_by = None
    if answered_revision is not None:
        answered_at = parse_timestamp(answered_revision[1].get("answered_at")) or answered_revision[0]
        answered_by = ids(answered_revision[1].get("answered_by"))
    if answered_at is not None and answered_at < window.start:
        return None
    open_until = answered_at or window.end
    question_record = {
        "id": ids(question_id),
        "priority": safe_choice(latest_record.get("priority"), QUESTION_PRIORITIES),
        "blocks": [ids(step) for step in blocked_steps if isinstance(step, str)],
        "opened_at": format_timestamp(opened_at),
        "answered_at": format_timestamp(answered_at),
        "answered_by": answered_by,
        "open_seconds_in_week": round(window.clip_seconds(opened_at, open_until)),
    }
    return LedgerItemSummary(record=question_record, blocked_intervals=[(opened_at, open_until)])


def summarise_task_ledgers(task_dir: Path, window: WeekWindow, ids: OutputIds) -> TaskLedgerSummary:
    summary = TaskLedgerSummary()
    for step_id, revisions in sorted(latest_revisions(task_dir / "steps.jsonl", window).items()):
        if not step_matters_this_week(revisions, window):
            continue
        step_summary = summarise_step(step_id, revisions, window, ids)
        summary.steps.append(step_summary.record)
        summary.blocked_intervals.extend(step_summary.blocked_intervals)
    for question_id, revisions in sorted(latest_revisions(task_dir / "questions.jsonl", window).items()):
        question_summary = summarise_question(question_id, revisions, window, ids)
        if question_summary is None:
            continue
        summary.blocking_questions.append(question_summary.record)
        summary.blocked_intervals.extend(question_summary.blocked_intervals)
    return summary


def union_seconds_in_window(intervals: list[tuple[datetime, datetime]], window: WeekWindow) -> float:
    clipped_intervals = sorted((max(start, window.start), min(end, window.end)) for start, end in intervals)
    total_seconds = 0.0
    covered_until = window.start
    for interval_start, interval_end in clipped_intervals:
        counted_from = max(interval_start, covered_until)
        if interval_end > counted_from:
            total_seconds += (interval_end - counted_from).total_seconds()
            covered_until = interval_end
    return total_seconds


def read_roadmaps(memory_dir: Path) -> dict[str, dict]:
    roadmaps: dict[str, dict] = {}
    for roadmap_path in sorted((memory_dir / MODULES_DIR).glob(f"*/{ROADMAP_FILE}")):
        try:
            roadmap = json.loads(roadmap_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(roadmap, dict):
            roadmaps[roadmap_path.parent.name] = roadmap
    return roadmaps


def roadmap_items(roadmap: dict, item_kind: str) -> list[dict]:
    items = roadmap.get(item_kind)
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def legacy_ids_of(item: dict) -> list[str]:
    legacy_ids = item.get("legacy_ids")
    return [legacy_id for legacy_id in legacy_ids if isinstance(legacy_id, str)] if isinstance(legacy_ids, list) else []


def as_id_list(raw_value: object) -> list[str]:
    if isinstance(raw_value, list):
        return [item for item in raw_value if isinstance(item, str)]
    return [raw_value] if isinstance(raw_value, str) else []


def legacy_task_owners(roadmaps: dict[str, dict]) -> dict[str, str]:
    """Old task name -> module, from the roadmap's, its iterations' and its features' legacy_ids."""
    module_by_task: dict[str, str] = {}
    for module, roadmap in roadmaps.items():
        for item in (roadmap, *roadmap_items(roadmap, "iterations"), *roadmap_items(roadmap, "features")):
            for legacy_id in legacy_ids_of(item):
                module_by_task.setdefault(legacy_id.split(LEGACY_ID_SEPARATOR)[0], module)
    return module_by_task


def legacy_step_owners(roadmaps: dict[str, dict]) -> dict[str, tuple[str, str]]:
    """Old 'task/step' id -> (module, feature or iteration id) it became."""
    owners: dict[str, tuple[str, str]] = {}
    for module, roadmap in roadmaps.items():
        for item in (*roadmap_items(roadmap, "iterations"), *roadmap_items(roadmap, "features")):
            if not isinstance(item.get("id"), str):
                continue
            for legacy_id in legacy_ids_of(item):
                if LEGACY_ID_SEPARATOR in legacy_id:
                    owners.setdefault(legacy_id, (module, item["id"]))
    return owners


@dataclass(frozen=True)
class Cutover:
    """The commit that added the migration marker; both fields are None when git has no such commit."""

    sha: str | None
    at: datetime | None


def read_cutover(memory_dir: Path) -> Cutover:
    log = run_git(
        memory_dir, "log", "--diff-filter=A", f"--format=%H{GIT_FIELD_SEPARATOR}%cI", "--", str(MIGRATED_MARKER)
    )
    added = [line.split(GIT_FIELD_SEPARATOR) for line in log.splitlines() if GIT_FIELD_SEPARATOR in line]
    if not added:
        return Cutover(None, None)
    cutover_sha, raw_cutover_at = added[-1]
    return Cutover(cutover_sha, parse_timestamp(raw_cutover_at))


def read_memory_layout(memory_dir: Path) -> MemoryLayout:
    if not (memory_dir / MIGRATED_MARKER).exists():
        return MemoryLayout(False, memory_dir / LEGACY_TASKS_DIR, {}, {}, None, None)
    roadmaps = read_roadmaps(memory_dir)
    cutover = read_cutover(memory_dir)
    return MemoryLayout(
        True, memory_dir / ARCHIVED_TASKS_DIR, roadmaps, legacy_task_owners(roadmaps), cutover.sha, cutover.at
    )


def parse_frontmatter_value(raw_text: str) -> object:
    text = raw_text.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [parse_frontmatter_value(item) for item in inner.split(",")] if inner else []
    if text.startswith('"'):
        try:
            return json.loads(text)
        except ValueError:
            return text
    if text in ("", "null", "~"):
        return None
    if text in ("true", "false"):
        return text == "true"
    return text


def read_frontmatter(record_path: Path) -> dict:
    """The record's frontmatter fields only; the Markdown body is never read into the result."""
    text = record_path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith(FRONTMATTER_FENCE):
        return {}
    header, separator, _ = text[len(FRONTMATTER_FENCE) :].partition(FRONTMATTER_END)
    if not separator:
        return {}
    fields: dict = {}
    block_list_key: str | None = None
    for line in header.splitlines():
        stripped = line.strip()
        if block_list_key and stripped.startswith("- "):
            fields[block_list_key].append(parse_frontmatter_value(stripped[2:]))
            continue
        if line.startswith((" ", "\t")) or ":" not in line:
            continue
        key, _, raw_value = line.partition(":")
        block_list_key = key.strip() if not raw_value.strip() else None
        fields[key.strip()] = [] if block_list_key else parse_frontmatter_value(raw_value)
    return fields


def roadmap_status_changes(memory_dir: Path, module: str, layout: MemoryLayout) -> list[tuple[datetime, str, str]]:
    """(when, feature, new status) from roadmap.json's git history; the cutover version only seeds the states."""
    roadmap_path = f"{MODULES_DIR}/{module}/{ROADMAP_FILE}"
    log = run_git(
        memory_dir, "log", "--reverse", "--no-renames", f"--format=%H{GIT_FIELD_SEPARATOR}%cI", "--", roadmap_path
    )
    previous_statuses: dict[str, object] = {}
    changes: list[tuple[datetime, str, str]] = []
    for line in log.splitlines():
        sha, _, raw_changed_at = line.partition(GIT_FIELD_SEPARATOR)
        changed_at = parse_timestamp(raw_changed_at)
        try:
            roadmap = json.loads(run_git(memory_dir, "show", f"{sha}:{roadmap_path}"))
        except (SourceError, ValueError):
            previous_statuses = {}
            continue
        statuses = {
            feature["id"]: feature.get("status")
            for feature in roadmap_items(roadmap if isinstance(roadmap, dict) else {}, "features")
            if isinstance(feature.get("id"), str)
        }
        if sha != layout.cutover_sha and changed_at is not None:
            changes.extend(
                (changed_at, feature_id, status)
                for feature_id, status in statuses.items()
                if isinstance(status, str)
                and (feature_id not in previous_statuses or previous_statuses[feature_id] != status)
            )
        previous_statuses = statuses
    return changes


def migrated_step_timelines(
    memory_dir: Path, layout: MemoryLayout, window: WeekWindow
) -> dict[tuple[str, str], list[tuple[datetime, dict]]]:
    step_owners = legacy_step_owners(layout.roadmaps)
    timelines: dict[tuple[str, str], list[tuple[datetime, dict]]] = defaultdict(list)
    for task_dir in sorted(layout.tasks_dir.glob("*/")):
        for step_id, revisions in latest_revisions(task_dir / "steps.jsonl", window).items():
            legacy_key = f"{task_dir.name}{LEGACY_ID_SEPARATOR}{step_id}"
            timelines[step_owners.get(legacy_key, (layout.owner(task_dir.name), legacy_key))].extend(revisions)
    for module in layout.roadmaps:
        for changed_at, feature_id, status in roadmap_status_changes(memory_dir, module, layout):
            if changed_at < window.end:
                timelines[(module, feature_id)].append((changed_at, {"status": status}))
    for revisions in timelines.values():
        revisions.sort(key=lambda revision: revision[0])
    return timelines


@dataclass(frozen=True)
class QuestionAddHistory:
    """When each question file name first appeared anywhere under inbox/helm/, and when it reached archive/."""

    opened_at_by_name: dict[str, datetime]
    archived_at_by_path: dict[str, datetime]


def question_add_history(memory_dir: Path, layout: MemoryLayout) -> QuestionAddHistory:
    """A git mv into processing/ or archive/ is a delete plus an add, so the first add of the file name wins."""
    log = run_git(
        memory_dir,
        "log",
        "--reverse",
        "--no-renames",
        "--diff-filter=A",
        f"--format={GIT_RECORD_SEPARATOR}%H{GIT_FIELD_SEPARATOR}%cI",
        "--name-only",
        "--",
        str(QUESTION_INBOX_DIR),
    )
    first_add_by_name: dict[str, tuple[str, datetime]] = {}
    archived_at_by_path: dict[str, datetime] = {}
    for chunk in log.split(GIT_RECORD_SEPARATOR):
        lines = [line.strip() for line in chunk.strip().splitlines() if line.strip()]
        if not lines or GIT_FIELD_SEPARATOR not in lines[0]:
            continue
        sha, _, raw_added_at = lines[0].partition(GIT_FIELD_SEPARATOR)
        added_at = parse_timestamp(raw_added_at)
        if added_at is None:
            continue
        for added_path in lines[1:]:
            first_add_by_name.setdefault(PurePosixPath(added_path).name, (sha, added_at))
            if sha != layout.cutover_sha and PurePosixPath(added_path).parent == QUESTION_ARCHIVE_DIR:
                archived_at_by_path.setdefault(added_path, added_at)
    opened_at_by_name = {
        name: added_at for name, (sha, added_at) in first_add_by_name.items() if sha != layout.cutover_sha
    }
    return QuestionAddHistory(opened_at_by_name, archived_at_by_path)


def read_answered_notes(memory_dir: Path) -> dict[str, dict]:
    notes: dict[str, dict] = {}
    for note_path in sorted((memory_dir / OUTBOX_DIR).glob(f"*/*{ANSWERED_NOTE_SUFFIX}")):
        try:
            notes[note_path.name.removesuffix(ANSWERED_NOTE_SUFFIX)] = read_frontmatter(note_path)
        except OSError:
            continue
    return notes


@dataclass(frozen=True)
class QuestionAnswer:
    answered_at: datetime
    answered_by: object


def legacy_answer(revisions: list[tuple[datetime, dict]]) -> QuestionAnswer | None:
    answered = next(((at, record) for at, record in revisions if record.get("status") == "answered"), None)
    if answered is None:
        return None
    return QuestionAnswer(
        parse_timestamp(answered[1].get("answered_at")) or answered[0], answered[1].get("answered_by")
    )


@dataclass
class MigratedQuestionSources:
    legacy_revisions: dict[str, list[tuple[datetime, dict]]]
    add_history: QuestionAddHistory
    answered_notes: dict[str, dict]


def migrated_question_revisions(
    question_path: Path, fields: dict, sources: MigratedQuestionSources, memory_dir: Path, window: WeekWindow
) -> list[tuple[datetime, dict]]:
    legacy = sorted(
        (
            revision
            for legacy_id in as_id_list(fields.get("legacy_ids"))
            for revision in sources.legacy_revisions.pop(legacy_id, [])
        ),
        key=lambda revision: revision[0],
    )
    relative_path = question_path.relative_to(memory_dir).as_posix()
    archived = question_path.parent.name == QUESTION_ARCHIVE_DIR.name
    opened_at = legacy[0][0] if legacy else None
    opened_at = (
        opened_at
        or sources.add_history.opened_at_by_name.get(question_path.name)
        or parse_timestamp(fields.get("recorded_at"))
    )
    answer = legacy_answer(legacy)
    if answer is None and archived:
        note = sources.answered_notes.get(question_path.stem, {})
        answered_at = (
            parse_timestamp(note.get("answered_at"))
            or sources.add_history.archived_at_by_path.get(relative_path)
            or parse_timestamp(fields.get("recorded_at"))
        )
        answer = QuestionAnswer(answered_at, note.get("answered_by")) if answered_at else None
    if opened_at is None or opened_at >= window.end:
        return []
    blocks = as_id_list(fields.get("feature")) if fields.get("blocking") is True else []
    question_state = {"blocks": blocks, "priority": fields.get("priority")}
    revisions = [(opened_at, {**question_state, "status": "open"})]
    if answer is not None and answer.answered_at < window.end:
        revisions.append(
            (
                answer.answered_at,
                {
                    **question_state,
                    "status": "answered",
                    "answered_at": format_timestamp(answer.answered_at),
                    "answered_by": answer.answered_by,
                },
            )
        )
    return revisions


def remapped_legacy_question(
    legacy_key: str, revisions: list[tuple[datetime, dict]], step_owners: dict[str, tuple[str, str]]
) -> list[tuple[datetime, dict]]:
    task_id = legacy_key.split(LEGACY_ID_SEPARATOR)[0]
    remapped: list[tuple[datetime, dict]] = []
    for at, record in revisions:
        blocks = [
            step_owners.get(f"{task_id}{LEGACY_ID_SEPARATOR}{step}", ("", f"{task_id}{LEGACY_ID_SEPARATOR}{step}"))[1]
            for step in as_id_list(record.get("blocks"))
        ]
        remapped.append((at, {**record, "blocks": blocks}))
    return remapped


def question_module(fields: dict) -> str:
    for module_field in ("module", "from"):
        if isinstance(fields.get(module_field), str) and fields[module_field]:
            return fields[module_field]
    return UNASSIGNED_TASK


def summarise_migrated_ledgers(
    memory_dir: Path, layout: MemoryLayout, window: WeekWindow, ids: OutputIds
) -> dict[str, TaskLedgerSummary]:
    summaries: dict[str, TaskLedgerSummary] = defaultdict(TaskLedgerSummary)
    for (module, step_id), revisions in sorted(migrated_step_timelines(memory_dir, layout, window).items()):
        if not step_matters_this_week(revisions, window):
            continue
        step_summary = summarise_step(step_id, revisions, window, ids)
        summaries[module].steps.append(step_summary.record)
        summaries[module].blocked_intervals.extend(step_summary.blocked_intervals)

    legacy_revisions = {
        f"{task_dir.name}{LEGACY_ID_SEPARATOR}{question_id}": revisions
        for task_dir in sorted(layout.tasks_dir.glob("*/"))
        for question_id, revisions in latest_revisions(task_dir / "questions.jsonl", window).items()
    }
    sources = MigratedQuestionSources(
        legacy_revisions, question_add_history(memory_dir, layout), read_answered_notes(memory_dir)
    )
    question_paths = [
        question_path
        for question_dir in (QUESTION_INBOX_DIR, QUESTION_PROCESSING_DIR, QUESTION_ARCHIVE_DIR)
        for question_path in sorted((memory_dir / question_dir).glob("*.md"))
    ]
    question_records: list[tuple[str, str, list[tuple[datetime, dict]]]] = []
    for question_path in question_paths:
        try:
            fields = read_frontmatter(question_path)
        except OSError:
            continue
        revisions = migrated_question_revisions(question_path, fields, sources, memory_dir, window)
        question_records.append((question_module(fields), question_path.stem, revisions))
    step_owners = legacy_step_owners(layout.roadmaps)
    for legacy_key, revisions in sorted(sources.legacy_revisions.items()):
        module = layout.owner(legacy_key.split(LEGACY_ID_SEPARATOR)[0])
        question_records.append((module, legacy_key, remapped_legacy_question(legacy_key, revisions, step_owners)))

    for module, question_id, revisions in question_records:
        question_summary = summarise_question(question_id, revisions, window, ids) if revisions else None
        if question_summary is None:
            continue
        summaries[module].blocking_questions.append(question_summary.record)
        summaries[module].blocked_intervals.extend(question_summary.blocked_intervals)
    return dict(summaries)


def session_record(unit: SessionUnit, ids: OutputIds) -> dict:
    return {
        "session_id": ids(unit.session_id),
        "agent_id": ids(unit.agent_id),
        "kind": unit.kind,
        "agent_type": ids(unit.agent_type),
        "start": format_timestamp(unit.start),
        "end": format_timestamp(unit.end),
        "clipped": unit.transcript.clipped,
        **unit.session_seconds(),
        "human_messages": unit.timing.human_messages,
        "assistant_messages": len(unit.transcript.usage_by_message_id),
        "tool_calls": unit.tool_calls,
        "subagents": unit.subagent_count,
        "tokens": unit.tokens().as_dict(),
        "models": dict(sorted(Counter(unit.transcript.model_by_message_id.values()).items())),
        "task": ids(unit.task),
        "mapping": unit.mapping,
        "tasks_touched": {ids(task): count for task, count in sorted(unit.tasks_touched.items())},
        "task_shares": {
            ids(task): round(weight / sum(unit.task_weights.values()), TASK_SHARE_DECIMALS)
            for task, weight in sorted(unit.task_weights.items())
        },
        "jobs": {
            ids(job): count
            for job, count in sorted(Counter(commit.job for commit in unit.claimed_commits if commit.job).items())
        },
    }


def empty_task_rollup() -> dict:
    return {
        "sessions": 0,
        "subagent_sessions": 0,
        **dict.fromkeys(SPLIT_TIME_FIELDS, 0),
        "window_mapped_seconds": 0,
        "tool_calls": 0,
        "tokens": TokenUsage().as_dict(),
        "commits": 0,
        "first_seen": None,
        "last_seen": None,
        "first_record_at": None,
        "steps": [],
        "blocking_questions": [],
        "blocked_seconds_in_week": 0,
    }


def widen_seen_range(rollup: dict, earliest: datetime, latest: datetime) -> None:
    earliest_text, latest_text = format_timestamp(earliest), format_timestamp(latest)
    rollup["first_seen"] = min(filter(None, [rollup["first_seen"], earliest_text]))
    rollup["last_seen"] = max(filter(None, [rollup["last_seen"], latest_text]))


def add_session_to_rollups(rollups: dict[str, dict], unit: SessionUnit) -> None:
    for time_field, seconds_by_task in unit.split_times().items():
        for task, task_seconds in seconds_by_task.items():
            rollups.setdefault(task, empty_task_rollup())[time_field] += task_seconds
            if unit.mapping == "window" and time_field == "active_seconds":
                rollups[task]["window_mapped_seconds"] += task_seconds
    for task in unit.task_weights:
        widen_seen_range(rollups[task], unit.start, unit.end)
    rollup = rollups[unit.task]
    rollup["subagent_sessions" if unit.agent_id else "sessions"] += 1
    rollup["tool_calls"] += unit.tool_calls
    rollup["tokens"] = {
        token_kind: rollup["tokens"][token_kind] + token_count
        for token_kind, token_count in unit.tokens().as_dict().items()
    }


def add_ledgers_to_rollup(rollup: dict, ledger_summary: TaskLedgerSummary, window: WeekWindow) -> None:
    rollup["steps"] = ledger_summary.steps
    rollup["blocking_questions"] = ledger_summary.blocking_questions
    rollup["blocked_seconds_in_week"] = round(union_seconds_in_window(ledger_summary.blocked_intervals, window))


def build_task_rollups(
    units: list[SessionUnit],
    all_commits: list[MemoryCommit],
    ledger_summaries: Callable[[], dict[str, TaskLedgerSummary]],
    window: WeekWindow,
    ids: OutputIds,
) -> dict[str, dict]:
    rollups: dict[str, dict] = {UNASSIGNED_TASK: empty_task_rollup()}
    for unit in units:
        add_session_to_rollups(rollups, unit)

    first_commit_at_by_task: dict[str, datetime] = {}
    for commit in all_commits:
        if commit.committed_at >= window.end:
            continue
        for task_id in commit.task_ids:
            first_commit_at_by_task.setdefault(task_id, commit.committed_at)
            if window.contains(commit.committed_at):
                rollup = rollups.setdefault(task_id, empty_task_rollup())
                rollup["commits"] += 1
                widen_seen_range(rollup, commit.committed_at, commit.committed_at)

    for task_id, ledger_summary in sorted(ledger_summaries().items()):
        if ledger_summary.has_activity or task_id in rollups:
            add_ledgers_to_rollup(rollups.setdefault(task_id, empty_task_rollup()), ledger_summary, window)

    for task_id, rollup in rollups.items():
        rollup["first_record_at"] = format_timestamp(first_commit_at_by_task.get(task_id))
    return {ids(task_id): rollup for task_id, rollup in sorted(rollups.items())}


def build_report(projects_dir: Path, memory_dir: Path, window: WeekWindow, generated_at: datetime) -> dict:
    collected = collect_sessions(projects_dir, window)
    layout = read_memory_layout(memory_dir)
    all_commits = read_memory_commits(memory_dir, layout)
    week_commits = [commit for commit in all_commits if window.contains(commit.committed_at)]
    assign_tasks(collected.units, week_commits)
    if layout.migrated:
        all_commits = resolve_prose_commits(all_commits, collected.units)
    ids = OutputIds()
    sessions = [session_record(unit, ids) for unit in collected.units]
    return {
        "schema": SCHEMA_VERSION,
        "week": window.label,
        "window": {"start": format_timestamp(window.start), "end": format_timestamp(window.end)},
        "generated_at": format_timestamp(generated_at),
        "idle_threshold_seconds": round(IDLE_GAP_THRESHOLD.total_seconds()),
        "wait_for_human_bound_seconds": round(WAIT_FOR_HUMAN_BOUND.total_seconds()),
        "commit_match_slack_seconds": round(COMMIT_MATCH_SLACK.total_seconds()),
        "sources": {
            "projects_dir": str(projects_dir),
            "memory_head": run_git(memory_dir, "rev-parse", "HEAD").strip(),
            "transcript_files_read": collected.files_read,
            "files_skipped_older_than_week": collected.files_skipped_older_than_week,
            "files_vanished": collected.files_vanished,
            "files_unreadable": collected.files_unreadable,
            "memory_commits_in_week": len(week_commits),
            **layout_sources(layout),
        },
        "sessions": sessions,
        "tasks": build_task_rollups(
            collected.units, all_commits, lambda: ledger_summaries(memory_dir, layout, window, ids), window, ids
        ),
    }


def layout_sources(layout: MemoryLayout) -> dict:
    if not layout.migrated:
        return {}
    return {"layout": MIGRATED_LAYOUT_LABEL, "cutover_at": format_timestamp(layout.cutover_at)}


def ledger_summaries(memory_dir: Path, layout: MemoryLayout, window: WeekWindow, ids: OutputIds) -> dict:
    if layout.migrated:
        return summarise_migrated_ledgers(memory_dir, layout, window, ids)
    return {
        task_dir.name: summarise_task_ledgers(task_dir, window, ids) for task_dir in sorted(layout.tasks_dir.glob("*/"))
    }


def write_report(report: dict, out_dir: Path, force: bool) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    target_path = out_dir / f"{report['week']}.json"
    if target_path.exists() and not force:
        try:
            existing_sessions = len(json.loads(target_path.read_text(encoding="utf-8")).get("sessions", []))
        except (OSError, ValueError, AttributeError):
            existing_sessions = 0
        if existing_sessions > len(report["sessions"]):
            raise ShrinkRefusedError(
                f"{target_path.name}: existing file has {existing_sessions} sessions, new run has "
                f"{len(report['sessions'])}; transcripts may have expired. Re-run with --force to replace."
            )
    staging_path = target_path.with_suffix(".json.tmp")
    staging_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(staging_path, target_path)
    return target_path


def summary_lines(report: dict, written_path: Path) -> list[str]:
    lines = [f"{report['week']}: {len(report['sessions'])} sessions -> {written_path}"]
    for task_id, rollup in report["tasks"].items():
        if rollup["sessions"] or rollup["subagent_sessions"] or rollup["commits"]:
            lines.append(
                f"  {task_id}: {rollup['sessions']} sessions, {rollup['subagent_sessions']} sub-agents, "
                f"{rollup['commits']} commits, active {rollup['active_seconds']}s, "
                f"wait {rollup['wait_for_human_seconds']}s, blocked {rollup['blocked_seconds_in_week']}s"
            )
    return lines


def first_record_moment(transcript_file: TranscriptFile) -> datetime | None:
    try:
        return next(
            (
                moment
                for record in read_json_lines(transcript_file.path)
                if (moment := parse_timestamp(record.get("timestamp"))) is not None
            ),
            None,
        )
    except (OSError, *MALFORMED_RECORD_ERRORS):
        return None


def oldest_transcript_moment(projects_dir: Path) -> datetime | None:
    first_moments = [first_record_moment(transcript_file) for transcript_file in list_transcript_files(projects_dir)]
    return min(filter(None, first_moments), default=None)


def extracted_before_week_end(week_file: Path) -> bool:
    try:
        generated_at = parse_timestamp(json.loads(week_file.read_text(encoding="utf-8")).get("generated_at"))
    except (OSError, ValueError, AttributeError):
        return True
    return generated_at is None or generated_at < week_window(week_file.stem).end


def existing_week_files(out_dir: Path) -> dict[str, Path]:
    if not out_dir.exists():
        return {}
    week_files: dict[str, Path] = {}
    for path in out_dir.glob("*.json"):
        try:
            week_window(path.stem)
        except WeekLabelError:
            continue
        week_files[path.stem] = path
    return week_files


def missing_week_labels(out_dir: Path, projects_dir: Path, now: datetime) -> list[str]:
    """Every complete week from the oldest transcript (or oldest file) whose file is missing or was written mid-week."""
    last_complete_start = week_window(week_label_of(now)).start - WEEK_LENGTH
    week_files = existing_week_files(out_dir)
    start_candidates = [week_window(label).start for label in week_files]
    oldest_moment = oldest_transcript_moment(projects_dir)
    if oldest_moment is not None:
        start_candidates.append(oldest_moment)
    if not start_candidates:
        return []
    week_labels: list[str] = []
    candidate = week_label_of(min(start_candidates))
    while week_window(candidate).start <= last_complete_start:
        if candidate not in week_files or extracted_before_week_end(week_files[candidate]):
            week_labels.append(candidate)
        candidate = next_week_label(candidate)
    return week_labels


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--week", help="ISO week to extract, e.g. 2026-W43 (UTC Monday 00:00 to Monday 00:00)")
    target.add_argument("--since-last", action="store_true", help="extract every complete week missing from --out")
    parser.add_argument("--projects-dir", type=Path)
    parser.add_argument("--memory", type=Path)
    parser.add_argument("--out", type=Path, help="directory for YYYY-Www.json files")
    parser.add_argument("--force", action="store_true", help="replace a week file even if the new run is smaller")
    parser.add_argument("--now", help=argparse.SUPPRESS)
    arguments = parser.parse_args(argv)
    if None in (arguments.projects_dir, arguments.memory, arguments.out):
        fill_project_defaults(arguments, Path.home())
    return arguments


def fill_project_defaults(arguments: argparse.Namespace, home: Path) -> None:
    """Transcripts, memory and output of the project this copy sits in, from its project file or the generic defaults."""
    locations = project_locations(home)
    if arguments.projects_dir is None:
        transcript_folder = claude_transcript_folder(locations.workspace_root)
        arguments.projects_dir = locations.profile_dirs[0] / CLAUDE_PROJECTS_FOLDER / transcript_folder
    if arguments.memory is None:
        arguments.memory = locations.memory_dir
    if arguments.out is None:
        arguments.out = locations.state_dir / METRICS_FOLDER


def claude_transcript_folder(workspace_root: Path) -> str:
    """Claude Code names a project's transcript folder after its path, every character but letters and digits as '-'."""
    return TRANSCRIPT_FOLDER_UNSAFE_CHARACTER.sub("-", str(workspace_root))


def run_extraction(arguments: argparse.Namespace) -> int:
    now = parse_timestamp(arguments.now) if arguments.now else datetime.now(UTC)
    if now is None:
        raise WeekLabelError("--now must be an ISO timestamp")
    week_labels = (
        [arguments.week] if arguments.week else missing_week_labels(arguments.out, arguments.projects_dir, now)
    )
    windows = [week_window(week_label) for week_label in week_labels]
    if not windows:
        print("metrics are up to date; no missing complete week")
        return 0
    exit_code = 0
    for window in windows:
        report = build_report(arguments.projects_dir, arguments.memory, window, now)
        try:
            written_path = write_report(report, arguments.out, arguments.force)
        except ShrinkRefusedError as refusal:
            print(str(refusal), file=sys.stderr)
            exit_code = EXIT_REFUSED_SHRINK
            continue
        print("\n".join(summary_lines(report, written_path)))
    return exit_code


def main(argv: list[str]) -> int:
    arguments = parse_arguments(argv)
    try:
        return run_extraction(arguments)
    except WeekLabelError as error:
        print(str(error), file=sys.stderr)
        return EXIT_USAGE_ERROR
    except SourceError as error:
        print(str(error), file=sys.stderr)
        return EXIT_SOURCE_ERROR
    except Exception as error:  # the message could quote transcript text, so print only the class
        print(f"extraction failed: {type(error).__name__}", file=sys.stderr)
        return EXIT_SOURCE_ERROR


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
