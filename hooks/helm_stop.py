"""Stop hook, Helm's main thread only: Helm may not end a turn with its records out of step.

Whole-repo checks: every `answered` outbox file names a decision file that exists; every archived question
(inbox/helm/archive/, migrated ones with legacy_ids excepted) has a decision naming it, an escalation naming it,
or an answered outbox file whose decision exists; decisions/INDEX.md rows equal the top-level decision files.
Session check: every decision this session's `harness decide` printed has its outbox file: an answered file
carrying it, or a corrected file carrying or replacing it, or the question held as a lead answer with it; a
correction has a `<old>.corrected.md` in every module of the decision it replaces.
It blocks once per stop chain (exit 2, reason on stderr); inside a chain it only reports, so the session can end.
Never blocks on its own error. Runs on Python 3.9+.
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
    ARCHIVE_FOLDER,
    PROCESSING_FOLDER,
    content_blocks,
    inbox_dir,
    is_helm_main_thread,
    memory_root,
    read_payload,
    read_record_file,
    tool_result_text,
    transcript_entries,
)

DECISION_FILE = re.compile(r"D-[A-Z]+-[0-9]+\.md")
INDEX_ROW = re.compile(r"^\| (D-[A-Z]+-[0-9]+) \|", re.MULTILINE)
DECIDE_COMMAND = re.compile(r"(?:^|[\s;&|(/])harness(?:\.py)?\s+decide\b")
PRINTED_DECISION = re.compile(r"^(D-[A-Z]+-[0-9]+)\s*$", re.MULTILINE)
LEAD_ANSWER_FIELD = "lead_answer"
ANSWERED_NOTE_FIELDS = ("decision",)
# A correction note names the new decision and the one it replaces; both are carried by it.
CORRECTED_NOTE_FIELDS = ("decision", "replaces")
BLOCK_EXIT = 2
MAX_PROBLEMS_SHOWN = 12


def decision_records(root: Path) -> dict:
    folder = root / "decisions"
    records = {}
    for path in sorted(folder.iterdir()) if folder.is_dir() else []:
        if path.is_file() and DECISION_FILE.fullmatch(path.name):
            records[path.stem] = read_record_file(path)
    return records


def outbox_notes(root: Path, suffix: str) -> dict[Path, object]:
    outbox = root / "outbox"
    return {path: read_record_file(path) for path in sorted(outbox.glob(f"*/*{suffix}"))} if outbox.is_dir() else {}


def repo_problems(root: Path, decisions: dict) -> list[str]:
    problems = []
    answered = outbox_notes(root, ".answered.md")
    for path, note in answered.items():
        decision_id = note.fields.get("decision") if note else None
        if decision_id not in decisions:
            problems.append(f"{path.relative_to(root).as_posix()} names {decision_id}, which has no decision file")
    question_links = {
        record.fields.get("question") for record in decisions.values() if record is not None
    }
    escalations = root / "escalations"
    for path in sorted(escalations.glob("E-*.md")) if escalations.is_dir() else []:
        escalation = read_record_file(path)
        if escalation:
            question_links.add(escalation.fields.get("question"))
    answered_questions = {
        path.name.split(".")[0] for path, note in answered.items() if note and note.fields.get("decision") in decisions
    }
    archive = inbox_dir(root) / ARCHIVE_FOLDER
    for path in sorted(archive.glob("*.md")) if archive.is_dir() else []:
        question = read_record_file(path)
        if question is None or question.fields.get("legacy_ids"):
            continue
        question_id = str(question.fields.get("id") or path.stem)
        if question_id not in question_links and question_id not in answered_questions:
            problems.append(f"{path.relative_to(root).as_posix()} has no decision and no escalation")
    index = root / "decisions" / "INDEX.md"
    rows = set(INDEX_ROW.findall(index.read_text(encoding="utf-8", errors="replace"))) if index.is_file() else set()
    only_rows, only_files = sorted(rows - set(decisions)), sorted(set(decisions) - rows)
    if only_rows:
        problems.append(f"decisions/INDEX.md rows without a decision file: {', '.join(only_rows)}")
    if only_files:
        problems.append(f"decision files without an INDEX.md row: {', '.join(only_files)}")
    return problems


def decisions_written(transcript: Path) -> list[str]:
    """Ids printed by this session's successful `harness decide` calls (the CLI prints the new id alone)."""
    decide_calls: set[str] = set()
    written: list[str] = []
    for entry in transcript_entries(transcript):
        for block in content_blocks(entry):
            if block.get("type") == "tool_use" and block.get("name") == "Bash":
                command = str((block.get("input") or {}).get("command") or "")
                if DECIDE_COMMAND.search(command):
                    decide_calls.add(str(block.get("id")))
            elif block.get("type") == "tool_result" and str(block.get("tool_use_id")) in decide_calls:
                if block.get("is_error"):
                    continue
                for decision_id in PRINTED_DECISION.findall(tool_result_text(block)):
                    if decision_id not in written:
                        written.append(decision_id)
    return written


def carried_by(notes: dict, decision_id: str, fields: tuple[str, ...]) -> bool:
    return any(
        note is not None and any(note.fields.get(field) == decision_id for field in fields) for note in notes.values()
    )


def held_as_lead_answer(root: Path, question_id: str, decision_id: str) -> bool:
    inbox = inbox_dir(root)
    for path in (inbox / f"{question_id}.md", inbox / PROCESSING_FOLDER / f"{question_id}.md"):
        question = read_record_file(path)
        if question and question.fields.get(LEAD_ANSWER_FIELD) == decision_id:
            return True
    return False


def session_problems(root: Path, decisions: dict, written: list[str]) -> list[str]:
    problems = []
    answered = outbox_notes(root, ".answered.md")
    corrected = outbox_notes(root, ".corrected.md")
    for decision_id in written:
        record = decisions.get(decision_id)
        if record is None:
            problems.append(f"{decision_id} was written this session but decisions/{decision_id}.md is missing")
            continue
        question_id = record.fields.get("question")
        if question_id and not (
            carried_by(answered, decision_id, ANSWERED_NOTE_FIELDS)
            or carried_by(corrected, decision_id, CORRECTED_NOTE_FIELDS)
            or held_as_lead_answer(root, question_id, decision_id)
        ):
            problems.append(
                f"{decision_id} answers {question_id} but no outbox file carries it: run harness answer {question_id} "
                f"--decision {decision_id}"
            )
        replaced = record.fields.get("supersedes") or []
        for old_id in replaced if isinstance(replaced, list) else [replaced]:
            old = decisions.get(old_id)
            modules = old.fields.get("modules") if old else None
            for module in modules if isinstance(modules, list) else []:
                note_path = root / "outbox" / str(module) / f"{old_id}.corrected.md"
                note = read_record_file(note_path)
                if note is None or note.fields.get("decision") != decision_id:
                    problems.append(f"{decision_id} replaces {old_id} but outbox/{module}/{old_id}.corrected.md does not carry it")
    return problems


def main() -> int:
    try:
        payload = read_payload(sys.stdin)
        environ = dict(os.environ)
        if not is_helm_main_thread(payload, environ):
            return 0
        root = memory_root(environ)
        decisions = decision_records(root)
        problems = repo_problems(root, decisions)
        problems += session_problems(root, decisions, decisions_written(Path(str(payload.get("transcript_path") or ""))))
    except Exception as error:  # noqa: BLE001 - a broken check reports, it never traps the session
        print(json.dumps({"systemMessage": f"helm_stop check failed ({type(error).__name__}: {error}); records NOT checked."}))
        return 0
    if not problems:
        return 0
    shown = problems[:MAX_PROBLEMS_SHOWN]
    hidden = len(problems) - len(shown)
    reason = "Helm's records are out of step (Helm Stop check):\n- " + "\n- ".join(shown) + (f"\n- and {hidden} more" if hidden else "")
    if payload.get("stop_hook_active"):
        print(json.dumps({"systemMessage": reason + "\nNot blocking again inside this stop chain; fix it next turn."}))
        return 0
    print(reason, file=sys.stderr)
    return BLOCK_EXIT


if __name__ == "__main__":
    sys.exit(main())
