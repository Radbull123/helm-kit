"""Item rows: parsed from the agent's reply, appended to items.jsonl, converted to a meeting-intake routing table."""

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from intake.attachments import (
    ATTACHMENT_ID_PATTERN,
    STORE_ARTIFACTS,
    STORE_CHOICES,
    topic_problem,
)
from intake.config import SOURCES
from intake.workspace import WORKSPACE_ROOT, shown_with_tilde

ITEM_FIELDS = (
    "source", "source_ref", "when", "who", "type", "module_guess", "quote", "summary", "confidence", "attachments"
)
REQUIRED_TEXT_FIELDS = ("source_ref", "when", "who", "summary")
ITEM_TYPES = frozenset({"decision", "question", "knowledge", "action", "risk", "fyi"})
CONFIDENCE_LEVELS = frozenset({"high", "medium", "low"})
NOISE_TYPE = "fyi"
DONE_CURSOR = "DONE"

JSONL_BLOCK_PATTERN = re.compile(r"```jsonl[^\n]*\n(?P<body>.*?)```", re.DOTALL)
CURSOR_PATTERN = re.compile(r"^CURSOR:\s*(?P<cursor>.+?)\s*$", re.MULTILINE)
JSON_FENCE_PATTERN = re.compile(r"```json(?![A-Za-z])")
JSONL_FENCE_OPEN = "```jsonl"
ANY_FENCED_BLOCK_PATTERN = re.compile(r"```.*?```", re.DOTALL)
CLOCK_SUFFIX_PATTERN = re.compile(r"(?P<clock>\d{2}:\d{2}:\d{2})$")

# An email or Slack statement is never a decision; the invoking lead routes every non-noise row.
ROUTING_BY_ITEM_TYPE = {
    "decision": ("decision-needed", "lead"),
    "question": ("question", "lead"),
    "knowledge": ("knowledge", "lead"),
    "action": ("action", "lead"),
    "risk": ("question", "lead"),
    "fyi": ("noise", "none"),
}
ROUTING_CLI = shown_with_tilde(WORKSPACE_ROOT / "harness" / "bin" / "harness", Path.home())
ROUTING_FILE_NAME = "intake-routing.json"
RUN_LOG_FILE_NAME = "run.json"
ITEMS_FILE_NAME = "items.jsonl"
SUMMARY_FILE_NAME = "summary.md"


@dataclass(frozen=True)
class RejectedLine:
    line: str
    reason: str


@dataclass
class ParsedReply:
    rows: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[RejectedLine] = field(default_factory=list)
    cursor: str | None = None
    # The numbers of the rejected rows a retry reply corrected, from each taken row's `row` field.
    corrected: set[int] = field(default_factory=set)
    warnings: list[str] = field(default_factory=list)


def row_problem(row: object, expected_source: str) -> str | None:
    if not isinstance(row, dict):
        return "row is not a JSON object"
    if row.get("source") != expected_source:
        return f"source must be {expected_source!r}"
    if row.get("type") not in ITEM_TYPES:
        return f"type {row.get('type')!r} is not one of {sorted(ITEM_TYPES)}"
    if row.get("confidence") not in CONFIDENCE_LEVELS:
        return f"confidence {row.get('confidence')!r} is not one of {sorted(CONFIDENCE_LEVELS)}"
    for field_name in REQUIRED_TEXT_FIELDS:
        if not str(row.get(field_name) or "").strip():
            return f"{field_name} is empty"
    if row["type"] != NOISE_TYPE and not str(row.get("quote") or "").strip():
        return "quote is empty"
    try:
        datetime.fromisoformat(str(row["when"]))
    except ValueError:
        return f"when {row['when']!r} is not an ISO timestamp"
    return None


@dataclass(frozen=True)
class AttachmentDecisions:
    kept: list[dict[str, str]]
    problems: list[str]


def attachment_decision_problem(decision: object) -> str | None:
    if not isinstance(decision, dict):
        return f"attachment decision {decision!r} is not an object"
    attachment_id = decision.get("id")
    if not isinstance(attachment_id, str) or not ATTACHMENT_ID_PATTERN.match(attachment_id):
        return f"attachment id {attachment_id!r} is not AT-nnnn"
    if decision.get("store") not in STORE_CHOICES:
        return f"attachment {attachment_id} store {decision.get('store')!r} is not one of {sorted(STORE_CHOICES)}"
    if decision["store"] == STORE_ARTIFACTS:
        problem = topic_problem(decision.get("topic"))
        if problem:
            return f"attachment {attachment_id} {problem}"
    return None


def checked_attachment_decisions(decisions: object) -> AttachmentDecisions:
    """A bad decision is dropped with a warning; the row itself is kept."""
    if decisions is None:
        return AttachmentDecisions(kept=[], problems=[])
    if not isinstance(decisions, list):
        return AttachmentDecisions(kept=[], problems=[f"attachments {decisions!r} is not a list"])
    kept, problems = [], []
    for decision in decisions:
        problem = attachment_decision_problem(decision)
        if problem:
            problems.append(problem)
            continue
        normalised = {"id": decision["id"], "store": decision["store"]}
        if decision["store"] == STORE_ARTIFACTS:
            normalised["topic"] = decision["topic"]
        kept.append(normalised)
    return AttachmentDecisions(kept=kept, problems=problems)


def format_warnings(reply_text: str, closed_jsonl_blocks: int) -> list[str]:
    """Item rows the parser cannot see: a json fence, an unclosed jsonl fence, or JSON lines outside a fence."""
    warnings = []
    json_fences = len(JSON_FENCE_PATTERN.findall(reply_text))
    if json_fences:
        warnings.append(f"{json_fences} ```json fence(s) instead of ```jsonl; their rows were not read")
    if reply_text.count(JSONL_FENCE_OPEN) > closed_jsonl_blocks:
        warnings.append("an unclosed ```jsonl fence; its rows were not read")
    outside_fences = ANY_FENCED_BLOCK_PATTERN.sub("", reply_text)
    bare_lines = [
        line for line in outside_fences.splitlines() if line.strip().startswith("{") and line.strip().endswith("}")
    ]
    if bare_lines:
        warnings.append(f"{len(bare_lines)} JSON lines outside a ```jsonl fence; they were not read")
    return warnings


def parse_reply(reply_text: str, expected_source: str) -> ParsedReply:
    parsed = ParsedReply()
    jsonl_blocks = list(JSONL_BLOCK_PATTERN.finditer(reply_text))
    parsed.warnings = format_warnings(reply_text, len(jsonl_blocks))
    for block in jsonl_blocks:
        for line in block.group("body").splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                parsed.rejected.append(RejectedLine(line=line, reason=f"not JSON: {error.msg}"))
                continue
            problem = row_problem(row, expected_source)
            if problem:
                parsed.rejected.append(RejectedLine(line=line, reason=problem))
                continue
            decisions = checked_attachment_decisions(row.get("attachments"))
            parsed.warnings.extend(f"{row['source_ref']}: {problem}" for problem in decisions.problems)
            kept_row = {field_name: row.get(field_name) for field_name in ITEM_FIELDS}
            kept_row["attachments"] = decisions.kept
            parsed.rows.append(kept_row)
            if isinstance(row.get("row"), int):
                parsed.corrected.add(row["row"])
    cursors = CURSOR_PATTERN.findall(reply_text)
    parsed.cursor = cursors[-1] if cursors else None
    return parsed


def render_rows_not_taken(bad_lines: list[dict[str, str]]) -> str:
    entries = "\n".join(f"- {bad['day']}, {bad['reason']}:\n\n  ````\n  {bad['line']}\n  ````" for bad in bad_lines)
    return (
        "## Rows not taken\n\n"
        "Written by the script. These rows failed the row check twice, so they are not in `items.jsonl` and no later "
        f"run fetches them again. Check each against its source and route it by hand, or drop it.\n\n{entries}\n"
    )


def append_rows(items_path: Path, rows: Iterable[dict[str, Any]]) -> None:
    with items_path.open("a", encoding="utf-8") as items_file:
        for row in rows:
            items_file.write(json.dumps(row, ensure_ascii=False) + "\n")


def read_rows(items_path: Path) -> list[dict[str, Any]]:
    if not items_path.exists():
        return []
    return [json.loads(line) for line in items_path.read_text(encoding="utf-8").splitlines() if line.strip()]


def finding_clock(row: dict[str, Any]) -> str:
    if SOURCES[row["source"]].cites_offsets:
        offset_match = CLOCK_SUFFIX_PATTERN.search(str(row["source_ref"]))
        if offset_match:
            return offset_match.group("clock")
    moment = datetime.fromisoformat(str(row["when"]))
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC)
    return moment.strftime("%H:%M:%S")


def row_to_finding(row: dict[str, Any], position: int) -> dict[str, Any]:
    finding_type, route = ROUTING_BY_ITEM_TYPE[row["type"]]
    is_noise = finding_type == "noise"
    return {
        "id": f"F-{position:03d}",
        "times": [finding_clock(row)],
        "speaker": row["who"],
        "quote": row.get("quote") or "",
        "finding": row["summary"],
        "type": finding_type,
        "subtype": None,
        "group": None,
        "decided_by": None,
        "category": None,
        "tags": [],
        "route": route,
        "module": row.get("module_guess"),
        "topic": None,
        "dup_of": None,
        "supersedes": None,
        "record": None,
        "reason": f"{row['source']} fyi: context with no durable fact" if is_noise else None,
        "source": row["source"],
        "source_ref": row["source_ref"],
        "when": row["when"],
        "item_type": row["type"],
        "confidence": row["confidence"],
        "attachments": row.get("attachments") or [],
    }


def to_routing(rows: list[dict[str, Any]], dump: str, first_day: str) -> dict[str, Any]:
    return {
        "dump": dump,
        "meeting_date": first_day,
        "memory_sha": None,
        "code_sha": None,
        "cli": ROUTING_CLI,
        "runner": "sub-agent",
        "findings": [row_to_finding(row, position) for position, row in enumerate(rows, start=1)],
    }


def write_routing(source_dir: Path) -> Path:
    run_log = json.loads((source_dir / RUN_LOG_FILE_NAME).read_text(encoding="utf-8"))
    routing = to_routing(read_rows(source_dir / ITEMS_FILE_NAME), str(source_dir), run_log["params"]["from"])
    routing_path = source_dir / ROUTING_FILE_NAME
    routing_path.write_text(json.dumps(routing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return routing_path
