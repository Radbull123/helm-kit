"""PreCompact hook, Helm's main thread only: saves what a compaction must not lose to
<state>/helm-processing.json (the project's state folder).

- `claimed`: each question in inbox/helm/processing/ (claims made with `harness claim`), with its team, priority, status and feature.
- `shown`: each question or escalation id Helm showed the owner, with its recommendation tag (`rec:<8 hex>` or
  `rec:none`) and its `asked_at`, read from Helm's own messages in the transcript (text and AskUserQuestion
  input, each question of an AskUserQuestion read as its own text; never the user's text). A tag pairs with the
  last id before it on the same line; that id's asked_at is the first asked_at after it on the line, else the one
  asked_at its text carries. `last_shown` keeps the latest per id, with `shown_at`: the UTC time of the message
  that showed it (its transcript timestamp, kept only in the `…Z` form), so the 4-hour point survives even when the
  text names no asked_at.
Earlier shows saved for the same session are kept when the transcript no longer holds them. Files are read only
when regular (a FIFO never hangs the hook). Never blocks; an error is a stderr note. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from helm_common import (  # noqa: E402
    PROCESSING_FOLDER,
    content_blocks,
    inbox_dir,
    is_helm_main_thread,
    memory_root,
    read_payload,
    read_record_file,
    read_regular_bytes,
    transcript_entries,
)
from project_settings import load_project_settings  # noqa: E402

STATE_FILE_NAME = "helm-processing.json"
SHOWN_ID = re.compile(r"\b(Q-[a-z0-9]+(?:-[a-z0-9]+)*-[0-9]{4}|E-[0-9]{4})\b")
REC_TAG = re.compile(r"\brec:([0-9a-f]{8}|none)\b")
UTC_TIMESTAMP = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?Z")
ASKED_AT = re.compile(r"\basked_at[:=]?\s*([0-9]{4}-[0-9]{2}-[0-9]{2}[T ][0-9]{2}:[0-9]{2}(?::[0-9]{2})?Z)")
CLAIM_FIELDS = ("from", "module", "priority", "status", "blocking", "feature")
QUESTION_TOOL = "AskUserQuestion"


def claimed_questions(root: Path) -> list[dict]:
    processing = inbox_dir(root) / PROCESSING_FOLDER
    claimed = []
    for path in sorted(processing.glob("*.md")) if processing.is_dir() else []:
        record = read_record_file(path)
        fields = record.fields if record else {}
        item = {"id": str(fields.get("id") or path.stem), "path": path.relative_to(root).as_posix()}
        item.update({name: fields.get(name) for name in CLAIM_FIELDS})
        claimed.append(item)
    return claimed


def shown_texts(entry: dict) -> list[str]:
    if entry.get("type") != "assistant":
        return []
    texts = []
    for block in content_blocks(entry):
        if block.get("type") == "text":
            texts.append(str(block.get("text") or ""))
        elif block.get("type") == "tool_use" and block.get("name") == QUESTION_TOOL:
            texts.extend(question_texts(block.get("input")))
    return texts


def question_texts(tool_input: object) -> list[str]:
    """One text per AskUserQuestion question: its header, question and option labels and descriptions."""
    questions = tool_input.get("questions") if isinstance(tool_input, dict) else None
    texts = []
    for question in questions if isinstance(questions, list) else []:
        if not isinstance(question, dict):
            continue
        parts = [str(question.get(key) or "") for key in ("header", "question")]
        for option in question.get("options") or []:
            if isinstance(option, dict):
                parts.extend(str(option.get(key) or "") for key in ("label", "description"))
        texts.append("\n".join(part for part in parts if part))
    return texts


def shows_in_text(text: str) -> list[tuple[str, str, str | None]]:
    message_times = set(ASKED_AT.findall(text))
    message_time = message_times.pop() if len(message_times) == 1 else None
    shows = []
    for line in text.splitlines():
        times = list(ASKED_AT.finditer(line))
        for tag in REC_TAG.finditer(line):
            ids_before = list(SHOWN_ID.finditer(line[: tag.start()]))
            if not ids_before:
                continue
            shown_id = ids_before[-1]
            after = [found.group(1) for found in times if found.start() > shown_id.start()]
            shows.append((shown_id.group(1), f"rec:{tag.group(1)}", after[0] if after else message_time))
    return shows


def shown_to_owner(transcript: Path) -> list[dict]:
    shown = []
    for entry in transcript_entries(transcript):
        for text in shown_texts(entry):
            for question_id, rec, asked_at in shows_in_text(text):
                shown.append(
                    {
                        "id": question_id,
                        "rec": rec,
                        "asked_at": asked_at,
                        "entry_uuid": entry.get("uuid"),
                        "timestamp": entry.get("timestamp"),
                    }
                )
    return shown


def utc_time(value: object) -> str | None:
    return value if isinstance(value, str) and UTC_TIMESTAMP.fullmatch(value) else None


def merged(previous: list[dict], current: list[dict]) -> list[dict]:
    keys = {(item.get("id"), item.get("rec"), item.get("asked_at"), item.get("entry_uuid")) for item in current}
    kept = [item for item in previous if (item.get("id"), item.get("rec"), item.get("asked_at"), item.get("entry_uuid")) not in keys]
    return kept + current


def write_state(path: Path, document: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(document, indent=2) + "\n")
    os.replace(temporary, path)


def main() -> int:
    try:
        payload = read_payload(sys.stdin)
        environ = dict(os.environ)
        if not is_helm_main_thread(payload, environ):
            return 0
        session_id = str(payload.get("session_id") or "")
        state_path = load_project_settings(environ).state_dir / STATE_FILE_NAME
        previous_shown: list[dict] = []
        try:
            previous = json.loads(read_regular_bytes(state_path))
            if isinstance(previous, dict) and previous.get("session_id") == session_id:
                previous_shown = [item for item in previous.get("shown") or [] if isinstance(item, dict)]
        except (OSError, ValueError):
            pass
        root = memory_root(environ)
        shown = merged(previous_shown, shown_to_owner(Path(str(payload.get("transcript_path") or ""))))
        last_shown = {
            item["id"]: {
                "rec": item["rec"],
                "asked_at": item["asked_at"],
                "entry_uuid": item.get("entry_uuid"),
                "shown_at": utc_time(item.get("timestamp")),
            }
            for item in shown
        }
        write_state(
            state_path,
            {
                "session_id": session_id,
                "trigger": payload.get("trigger"),
                "memory_root": str(root),
                "claimed": claimed_questions(root),
                "shown": shown,
                "last_shown": last_shown,
            },
        )
    except Exception as error:  # noqa: BLE001 - a compaction must never be blocked by this hook
        print(f"helm_precompact: {type(error).__name__}: {error}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
