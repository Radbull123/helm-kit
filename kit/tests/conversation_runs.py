"""A project whose memory holds a question, an escalation and a decision, and `harness owner converse` started as the
Control Plane starts it: the real command in its own process, a proof made with the Control Plane's own function, and the
turn block on stdin.

The block goes in through a shell redirect, not `ToolRunner`'s text input, so a test can send bytes that are not UTF-8.

It also holds the project and runner of `harness owner status`, the project and the file of a record's history, the runner
of `harness owner comment`, and the reader of the digest's owner-records table, which the tests of the owner verbs and of
`harness thread` share.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import time
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

from harness_control_plane.owner.keys import CLI_PROOF_LABEL, KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import owner_proof
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, FOLDER_MARK, git_lines, project_files
from kit.tests.roadmap_runs import FEATURE_PREFIX, MEMORY_FOLDER, MODULE, feature, harness_project, item_id, roadmap, roadmap_text, run_harness

OWNER_KEY = "test-owner-key-" + "c" * 32
QUESTION_ID = "Q-billing-0001"
ESCALATION_ID = "E-0001"
DECISION_ID = "D-T-0001"
TURN_ID = "3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7"
OTHER_TURN_ID = "b81c6d2e4f9a40c3a7d5e1f20839c4b6"
TITLE = "Year the count starts"
STAMP_NAME = re.compile(r"\d{8}T\d{6}Z\.md")
DEADLINE_SECONDS = 600  # far past any run's pace, so a loaded machine never trips the commit deadline; only its own test moves it
STDIN_FILE = "stdin.bin"
NEW = {"new": True, "title": TITLE}  # the keyword arguments that start a conversation
LOCK_FILE = ".lock"
LOCK_HELD_SECONDS = 1.5  # well past the command's own pace to its first write, so a run that did not wait fails while the lock is still held
GIT_TIMEOUT_ONE_SECOND = {"HARNESS_GIT_TIMEOUT_SECONDS": "1"}  # the environment of a run that must give up on a held lock within a second
SLOWER_THAN_THE_TIMEOUT_SECONDS = 5  # how long a git stand-in sleeps to outlast `GIT_TIMEOUT_ONE_SECOND`
HOST_EDIT = "a host edit\n"  # a line another writer adds to a file of the memory while a run is under way
HEAD = "HEAD"
RECORD_FILES = {
    QUESTION_ID: f"inbox/helm/processing/{QUESTION_ID}.md",
    ESCALATION_ID: f"escalations/{ESCALATION_ID}.md",
    DECISION_ID: f"decisions/{DECISION_ID}.md",
}
QUESTION_TEXT = f"""---
id: {QUESTION_ID}
recorded_at: 2026-12-10T09:00:00Z
recorded_by: claude-code
provenance: user-confirmed
legacy_ids: []
from: billing
to: architecture
module: billing
scope: module
category: product
kind: decision
priority: P1
blocking: false
feature: BIL-001
status: open
---
# {QUESTION_ID} · {TITLE}

## Context
The invoice export counts from a year nobody wrote down.

## Question
{TITLE}

## What the team would do
Count from the first invoice's year, because every later report agrees with it.

## Already checked
- decisions/INDEX.md: nothing on the count.
"""
ESCALATION_TEXT = f"""---
id: {ESCALATION_ID}
recorded_at: 2026-12-10T09:30:00Z
recorded_by: claude-code
provenance: user-confirmed
legacy_ids: []
question: {QUESTION_ID}
desk: architecture
modules: [billing]
blocking: [billing]
reason: adviser-conflict
status: open
---
# {ESCALATION_ID} · The advisers disagree on the count

## Recommendation
Count from the first invoice's year, because every later report agrees with it.

## Owner's answer
"""
DECISION_TEXT = f"""---
id: {DECISION_ID}
recorded_at: 2026-12-10T10:00:00Z
recorded_by: claude-code
provenance: user-confirmed
legacy_ids: []
question: null
modules: [billing]
scope: module
category: product
desk: owner
decided_by: human:anna
status: active
precedents: []
supersedes: []
superseded_by: []
criteria: {{}}
revisit_when: null
---
# {DECISION_ID} · The count starts at the first invoice

## Context
Reports disagreed on the first year.

## Decision
The count starts at the first invoice's year.
"""
MEMORY_RECORDS = {
    RECORD_FILES[QUESTION_ID]: QUESTION_TEXT,
    RECORD_FILES[ESCALATION_ID]: ESCALATION_TEXT,
    RECORD_FILES[DECISION_ID]: DECISION_TEXT,
}


FIRST_STAMP = "20261001T080000Z"
NEWEST_STAMP = "20261105T080000Z"
MAX_CONVERSATION_BYTES = 262144


KILLED_STAMP = "20261216T100000Z"
KILLED_FILE = f"conversations/{QUESTION_ID}/{KILLED_STAMP}.md"
KILLED_LINE = f"- 2026-12-16 · {KILLED_FILE} · {TITLE}\n"
NEWEST_FILE = f"conversations/{QUESTION_ID}/{NEWEST_STAMP}.md"
GIT_SHIM = """#!/bin/sh
REAL_GIT="{real_git}"
{body}
exec "$REAL_GIT" "$@"
"""


class Converse(NamedTuple):
    """What one `harness owner` run printed: the process result, and its last line read as the JSON the pane reads."""

    result: CommandResult
    answer: dict

    @property
    def status(self) -> str:
        return self.answer.get("status", "")

    @property
    def reason(self) -> str:
        return self.answer.get("reason", "")


def turn_block(turn_id: str = TURN_ID, owner_text: str = "Which record is this?", reply: str = "The billing question about the year.") -> str:
    """One turn block as the pane renders it: the marker, the owner's words, the session's reply."""
    return (
        f"<!-- turn {turn_id} -->\n**Owner** · 2026-12-16T10:02:11Z\n\n{owner_text}\n\n"
        f"**Session** · 2026-12-16T10:02:30Z · answered\n\n{reply}\n\n"
    )


def digest_of(block: str | bytes) -> str:
    return hashlib.sha256(block.encode() if isinstance(block, str) else block).hexdigest()


def stamp_turn_id(stamp: str) -> str:
    """The turn id `conversations_of` gives the one block of the conversation with this stamp."""
    return stamp.lower()[:8].ljust(32, "0")


def stamp_day(stamp: str) -> str:
    """The `YYYY-MM-DD` day of a conversation stamp, or of a path ending in one."""
    digits = stamp.removesuffix(".md")[-16:]
    return f"{digits[0:4]}-{digits[4:6]}-{digits[6:8]}"


def conversation_text(record_id: str, title: str = TITLE, blocks: Sequence[str] = ()) -> str:
    """A conversation file as `converse` makes one, written out here so a test does not use the code that is under test."""
    return (
        "---\nrecorded_at: 2026-10-01T08:00:00Z\nrecorded_by: control-pane\nprovenance: observed\n"
        f"why: Anna's conversation about {record_id} in the control plane, written turn by turn.\n"
        f"source: Anna via control pane; 2026-10-01T08:00:00Z; rec:00000000\nlegacy_ids: []\nrecord: {record_id}\n"
        f"about_rec_tag: rec:00000000\ntitle: {json.dumps(title)}\n---\n# {record_id} · {title}\n\n{''.join(blocks)}"
    )


def conversations_of(record_id: str, stamps: Sequence[str], record_text: str | None = None) -> dict[str, str]:
    """Memory files for a record that already has one conversation per stamp, oldest first, each with its line in the record."""
    texts = {RECORD_FILES[record_id]: record_text or MEMORY_RECORDS[RECORD_FILES[record_id]]}
    lines = ""
    for stamp in stamps:
        path = f"conversations/{record_id}/{stamp}.md"
        texts[path] = conversation_text(record_id, blocks=[turn_block(stamp_turn_id(stamp))])
        lines += f"- {stamp_day(stamp)} · {path} · {TITLE}\n"
    texts[RECORD_FILES[record_id]] = f"{texts[RECORD_FILES[record_id]].rstrip(chr(10))}\n\n## Conversations\n{lines}"
    return texts


def conversation_project(tmp_path: Path, environ: Mapping[str, str], extra_files: Mapping[str, str] | None = None) -> Path:
    """The project of `harness_project`, its memory holding the three records and `extra_files`; the lock file is
    ignored, as in a memory the kit made."""
    return harness_project(tmp_path, environ, {**MEMORY_RECORDS, ".gitignore": ".lock\n", **(extra_files or {})})


QUOTED_FOLDER = "équipe billing"  # git quotes a non-ASCII name in plain output, and a space splits it


class QuotedFolderProject(NamedTuple):
    """A project whose memory lies under `QUOTED_FOLDER`, and the environment that points the harness there."""

    project: Path
    environ: dict[str, str]


def quoted_folder_project(tmp_path: Path, environ: Mapping[str, str], extra_files: Mapping[str, str] | None = None) -> QuotedFolderProject:
    """The project of `conversation_project`, its memory one folder down under `QUOTED_FOLDER` as `HARNESS_MEMORY_ROOT`
    names it; with the environment that points the harness there."""
    files = {**MEMORY_RECORDS, **(extra_files or {})}
    project = harness_project(tmp_path, environ, {f"{QUOTED_FOLDER}/{path}": text for path, text in files.items()} | {".gitignore": ".lock\n"})
    return QuotedFolderProject(project, {"HARNESS_MEMORY_ROOT": str(memory_of(project) / QUOTED_FOLDER)})


def record_project(tmp_path: Path, environ: Mapping[str, str], record_id: str, record_path: str) -> Path:
    """The project of `harness_project`, its memory holding one record at `record_path`; the lock file is ignored."""
    return harness_project(tmp_path, environ, {record_path: MEMORY_RECORDS[RECORD_FILES[record_id]], ".gitignore": ".lock\n"})


def memory_of(project: Path) -> Path:
    return project / MEMORY_FOLDER


def hold_index_lock(project: Path) -> Path:
    """Takes git's index lock in the memory, as a git process still finishing would hold it."""
    lock = memory_of(project) / ".git" / "index.lock"
    lock.touch()
    return lock


def read_memory_file(project: Path, relative: str) -> str:
    return (memory_of(project) / relative).read_text()


def converse_tokens(
    record_id: str, turn_id: str, body_sha256: str, deadline: int | str, new: bool, title: str | None
) -> list[str]:
    """The signed argv words after `owner`, in the order the Control Plane signs them."""
    tokens = ["converse", record_id, f"--turn-id={turn_id}", f"--body-sha256={body_sha256}", f"--deadline={deadline}"]
    return tokens + (["--new"] if new else []) + ([] if title is None else [f"--title={title}"])


def run_converse(
    project: Path,
    environ: Mapping[str, str],
    record_id: str,
    block: str | bytes,
    *,
    turn_id: str = TURN_ID,
    new: bool = False,
    title: str | None = None,
    deadline: int | str | None = None,
    body_sha256: str | None = None,
    signed: Sequence[str] | None = None,
    dry_run: bool = False,
    with_proof: bool = True,
    proof_age_seconds: float = 0.0,
    path_first: Path | None = None,
    command_environ: Mapping[str, str] | None = None,
    allow_traceback: bool = False,
) -> Converse:
    """`harness owner converse` with a proof for the call it makes (or for `signed`, when the call must differ from what
    was signed) and `block` on stdin. `path_first` puts a folder before the rest of PATH, for a git stand-in; `allow_traceback`
    is for a run whose point is a failure the command does not turn into a refusal."""
    when = int(time.time()) + DEADLINE_SECONDS if deadline is None else deadline
    argv_tokens = converse_tokens(record_id, turn_id, digest_of(block) if body_sha256 is None else body_sha256, when, new, title)
    stdin_path = project.parent / STDIN_FILE
    stdin_path.write_bytes(block.encode() if isinstance(block, str) else block)
    base = with_path_first({**environ, **(command_environ or {})}, path_first)
    command = ["sh", "-c", 'exec "$@" < "$0"', str(stdin_path), *owner_command(project, argv_tokens, dry_run)]
    finished = ToolRunner(base).run(command, cwd=project, extra_environ=owner_call_environ(argv_tokens if signed is None else signed, with_proof, proof_age_seconds))
    assert allow_traceback or "Traceback" not in finished.stderr, finished.stderr
    return reply_of(finished)


def owner_command(project: Path, tokens: Sequence[str], dry_run: bool) -> list[str]:
    """The real `harness owner <tokens> --json` command line: this test's own interpreter on the project's `harness/bin/harness.py`."""
    return [sys.executable, str(project / "harness" / "bin" / "harness.py"), "owner", *tokens, "--json", *(["--dry-run"] if dry_run else [])]


def with_path_first(environ: Mapping[str, str], path_first: Path | None) -> dict[str, str]:
    """The environment with `path_first`, when there is one, ahead of the rest of PATH, for a git stand-in."""
    return {**environ, **({"PATH": f"{path_first}:{environ['PATH']}"} if path_first is not None else {})}


def owner_call_environ(signed: Sequence[str], with_proof: bool = True, proof_age_seconds: float = 0.0) -> dict[str, str]:
    """The key, the proof over the signed words and the job, as the Control Plane's runner gives them to one owner call."""
    cli_key = OwnerKey.from_text(OWNER_KEY).derive(CLI_PROOF_LABEL)
    proof = owner_proof(cli_key, list(signed), time.time() - proof_age_seconds)
    return {KEY_NAME: OWNER_KEY, **({"HARNESS_OWNER_PROOF": proof} if with_proof else {}), "HARNESS_JOB": "control-pane"}


def reply_of(finished: CommandResult) -> Converse:
    return Converse(finished, json.loads(finished.stdout.splitlines()[-1]) if finished.stdout.strip() else {})


FEATURE_ID = f"{FEATURE_PREFIX}-001"
SHORT_SHA_LENGTH = 9
HEADING_AND_TABLE_HEAD_LINES = 3  # the "## Owner records" heading, the column names and the separator row, before the first row


def status_project(tmp_path: Path, environ: Mapping[str, str], *statuses: str) -> Path:
    """The project of `conversation_project`, its billing roadmap holding one feature in iteration I1 per status given:
    BIL-001 in the first, BIL-002 in the second, and so on."""
    features = [feature(f"{FEATURE_PREFIX}-{number:03d}", status=status) for number, status in enumerate(statuses, start=1)]
    return conversation_project(tmp_path, environ, {f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap(features))})


def run_owner_status(
    project: Path, environ: Mapping[str, str], feature_id: str, to_status: str, from_status: str, *,
    dry_run: bool = False, with_proof: bool = True, path_first: Path | None = None, signed_to_status: str | None = None,
) -> Converse:
    """`harness owner status` as the pane's runner starts it: the real command in its own process, with a proof over the
    words it signs, in the order the Control Plane signs them. `path_first` puts a folder before the rest of PATH, for a
    git stand-in; `signed_to_status` signs a different `--to` than the one sent. A traceback fails the run."""
    tokens = ["status", MODULE, feature_id, f"--to={to_status}", f"--from={from_status}"]
    signed = [f"--to={signed_to_status}" if word.startswith("--to=") and signed_to_status else word for word in tokens]
    command = owner_command(project, tokens, dry_run)
    finished = ToolRunner(with_path_first(environ, path_first)).run(command, cwd=project, extra_environ=owner_call_environ(signed, with_proof))
    assert "Traceback" not in finished.stderr, finished.stderr
    return reply_of(finished)


EVIDENCE_ID = f"EV-{MODULE}-0001"
ACTION_ID = f"A-{MODULE}-0001"
ANSWERED_ID = f"Q-{MODULE}-0002"  # answered, so in the archive
THREAD_FILES = {
    f"inbox/helm/archive/{ANSWERED_ID}.md": QUESTION_TEXT.replace(QUESTION_ID, ANSWERED_ID).replace("status: open", "status: answered"),
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([feature(FEATURE_ID)])),
    f"modules/{MODULE}/evidence/{EVIDENCE_ID}.md": f"---\nid: {EVIDENCE_ID}\nresult: pass\n---\n# {EVIDENCE_ID}\n",
    f"modules/{MODULE}/actions/{ACTION_ID}.md": f"---\nid: {ACTION_ID}\nstatus: requested\n---\n# {ACTION_ID}\n",
}


def committed_at(environ: Mapping[str, str], moment: str) -> dict[str, str]:
    """The environment in which git commits at `moment`, so a test can say where a commit stands among lines with fixed times."""
    return {**environ, "GIT_AUTHOR_DATE": moment, "GIT_COMMITTER_DATE": moment}


def thread_project(tmp_path: Path, environ: Mapping[str, str], extra_files: Mapping[str, str] | None = None) -> Path:
    """The project of `conversation_project`, its memory holding one record of each kind that has a history, and an answered question."""
    return conversation_project(tmp_path, environ, {**THREAD_FILES, **(extra_files or {})})


def thread_path(record_id: str) -> str:
    return f"conversations/{record_id}/thread.jsonl"


def thread_line(number: int, text: str = "", at: str = "") -> str:
    """One comment as STANDARD 6.16 writes it, spelled out here so a test does not use the code that is under test."""
    entry = {
        "id": f"{number:032x}", "at": at or f"2026-12-01T00:{number:02d}:00Z", "author": {"kind": "session", "label": "claude-code"},
        "entry_kind": "comment", "text": text or f"Comment {number}.",
    }
    return json.dumps(entry, ensure_ascii=False) + "\n"


def thread_entries(project: Path, record_id: str) -> list[dict]:
    """The entries of a record's thread file on disk, oldest first."""
    return [json.loads(line) for line in read_memory_file(project, thread_path(record_id)).split("\n") if line]


def run_owner_comment(
    project: Path, environ: Mapping[str, str], record_id: str, text: str, *,
    turn_id: str = TURN_ID, with_proof: bool = True, signed_text: str | None = None, path_first: Path | None = None,
) -> Converse:
    """`harness owner comment` as the pane's runner starts it: the real command, with a proof over the words it signs.
    `signed_text` signs other words than the ones sent. A traceback fails the run."""
    tokens = ["comment", record_id, f"--turn-id={turn_id}", f"--text={text}"]
    signed = [*tokens[:-1], f"--text={signed_text}"] if signed_text else tokens
    finished = ToolRunner(with_path_first(environ, path_first)).run(owner_command(project, tokens, dry_run=False), cwd=project, extra_environ=owner_call_environ(signed, with_proof))
    assert "Traceback" not in finished.stderr, finished.stderr
    return reply_of(finished)


def run_owner_call(
    project: Path, environ: Mapping[str, str], *tokens: str, dry_run: bool = False, with_proof: bool = True, path_first: Path | None = None
) -> Converse:
    """`harness owner <tokens>` as the pane's runner starts it: the real command, with a proof over the words it signs. A traceback fails the run."""
    command = owner_command(project, tokens, dry_run)
    finished = ToolRunner(with_path_first(environ, path_first)).run(command, cwd=project, extra_environ=owner_call_environ(tokens, with_proof))
    assert "Traceback" not in finished.stderr, finished.stderr
    return reply_of(finished)


def run_owner_answer(project: Path, environ: Mapping[str, str], *tokens: str, path_first: Path | None = None) -> Converse:
    """An answer or a verdict as the page sends one: previewed, then written with the digest of what that preview showed."""
    previewed = run_owner_call(project, environ, *tokens, dry_run=True)
    return run_owner_call(project, environ, *tokens, shown_flag(previewed), path_first=path_first)


def shown_flag(previewed: Converse) -> str:
    """The digest the page sends back, worked out here so a test does not use the code that is under test."""
    preview = previewed.answer.get("preview") or {}
    shown = {
        "answer": preview.get("answer", ""), "answered": previewed.answer.get("answered", []), "bottom_line": preview.get("bottom_line", ""),
        "released": previewed.answer.get("released", []), "statement": preview.get("statement", ""),
    }
    return f"--shown-sha256={hashlib.sha256(json.dumps(shown, separators=(',', ':')).encode()).hexdigest()}"


def shown_tag(item: str) -> str:
    """The tag the page sends for an item it showed, worked out here so a test does not use the code that is under test."""
    return "t" + hashlib.sha256(item.encode()).hexdigest()[:8]


def run_owner_checklist(project: Path, environ: Mapping[str, str], verb: str, item: str, **options: bool | Path | None) -> Converse:
    """The owner's Approve or Reject of an item as the page showed it, or his Add of a text, through `harness owner checklist` on BIL-001."""
    words = [f"--add={item}"] if verb == "add" else [f"--{verb}={item_id(item)}", f"--seen={shown_tag(item)}"]
    return run_owner_call(project, environ, "checklist", MODULE, FEATURE_ID, *words, **options)


def clicked(project: Path, environ: Mapping[str, str], verb: str, item: str) -> str:
    """A click that must be written; the id of the decision it wrote."""
    written = run_owner_checklist(project, environ, verb, item)
    assert written.status == "written", written
    return written.answer["records"][0]["id"]


def conversation_paths(project: Path, record_id: str, in_head: bool = False, environ: Mapping[str, str] | None = None) -> list[str]:
    """The files under `conversations/<record id>/`, oldest name first: on disk, or as `HEAD` holds them."""
    folder = f"conversations/{record_id}/"
    if in_head:
        assert environ is not None
        return sorted(git_lines(memory_of(project), environ, "ls-tree", "-r", "--name-only", HEAD, "--", folder))
    return sorted(path.relative_to(memory_of(project)).as_posix() for path in (memory_of(project) / folder).glob("*.md"))


def head_sha(project: Path, environ: Mapping[str, str]) -> str:
    return git_lines(memory_of(project), environ, "rev-parse", HEAD)[0]


def memory_tree(project: Path) -> dict[str, bytes]:
    """Every file of the memory with its bytes, so a refusal can be shown to have touched nothing. Folders are left out:
    git holds none, and a refused write may leave an empty one."""
    return {path: held for path, held in project_files(memory_of(project)).items() if path != LOCK_FILE and held != FOLDER_MARK}


def record_tag(project: Path, environ: Mapping[str, str], record_id: str) -> str:
    """`harness rectag`, the command a person would run to read a record's tag."""
    tagged = run_harness(project, environ, ["rectag", record_id])
    assert tagged.exit_code == 0, tagged
    return tagged.stdout.strip()


def git_shim(folder: Path, environ: Mapping[str, str], body: str) -> Path:
    """A `git` that runs the shell `body` (the arguments are in "$@", the real git in "$REAL_GIT") and then the real git;
    the folder to put first on PATH."""
    folder.mkdir()
    shim = folder / "git"
    shim.write_text(GIT_SHIM.format(body=body, real_git=shutil.which("git", path=environ["PATH"])))
    shim.chmod(EXECUTABLE_MODE)
    return folder


def leave_killed_file(project: Path) -> None:
    """What a write killed before its commit leaves: the conversation file, untracked, holding the turn that was never acknowledged."""
    leftover = memory_of(project) / KILLED_FILE
    leftover.parent.mkdir(parents=True, exist_ok=True)
    leftover.write_text(conversation_text(QUESTION_ID, blocks=[turn_block()]))


def leave_killed_line(project: Path) -> None:
    """The record's own line of that write, uncommitted, its file gone."""
    record = memory_of(project) / RECORD_FILES[QUESTION_ID]
    record.write_text(f"{record.read_text().rstrip(chr(10))}\n\n## Conversations\n{KILLED_LINE}")


def leave_killed_block(project: Path) -> None:
    """A later turn killed the same way: its block already appended to the newest conversation, uncommitted."""
    newest = memory_of(project) / NEWEST_FILE
    newest.write_text(newest.read_text() + turn_block())


def owner_records_rows(project: Path, environ: Mapping[str, str], memory: Path | None = None) -> list[list[str]]:
    """The cells of each row of today's digest's Owner records table, after `harness digest build`; `memory` is the folder
    when it is not the project's own."""
    today = datetime.now(UTC).date().isoformat()
    built = run_harness(project, environ, ["digest", "build", "--date", today])
    assert built.exit_code == 0, built
    lines = ((memory or memory_of(project)) / "digest" / f"{today}.md").read_text().splitlines()
    table = lines[lines.index("## Owner records") + HEADING_AND_TABLE_HEAD_LINES :]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in table[: table.index("")]]
