"""`harness thread add` and `harness thread show`: any session adds a line to a record's history, one commit each, and reads
the history back with the record's chats and whose turn it is, 20 entries at a time; and the line every status change adds to its feature's history.

Each rule is entered by the real command in its own process, over a real git memory; the reader the control plane calls in
its own process is entered the way the control plane enters it.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from harness_core.harness import Memory, thread_page
from helm_kit.runner import CommandResult
from kit.tests.conversation_runs import (
    ACTION_ID,
    ANSWERED_ID,
    DECISION_ID,
    ESCALATION_ID,
    EVIDENCE_ID,
    FEATURE_ID,
    FIRST_STAMP,
    NEWEST_STAMP,
    QUESTION_ID,
    RECORD_FILES,
    TITLE,
    committed_at,
    conversations_of,
    git_shim,
    head_sha,
    memory_of,
    memory_tree,
    run_owner_comment,
    run_owner_status,
    thread_entries,
    thread_line,
    thread_path,
    thread_project,
    with_path_first,
)
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, git_lines
from kit.tests.roadmap_runs import MODULE, decision_file, feature_of, memory_commit_count, run_harness

COMMENT = "Count from the first invoice."
COMMENT_LIMIT = 2000
THREAD = thread_path(QUESTION_ID)
SESSION_ID = "1b2c3d4e-0000-4000-8000-000000000000"
UNPARSABLE_STAMP = "20261201T080000Z"  # after the newest chat of `conversations_of`
POLL_SECONDS = 0.05
COMMIT_HELD_SECONDS = 3  # past a second command's own pace to its read of HEAD, so one that does not wait reads it before the first commit lands


def add(project: Path, environ: Mapping[str, str], record_id: str, text: str, *options: str) -> CommandResult:
    return run_harness(project, environ, ["thread", "add", record_id, f"--text={text}", *options])


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return thread_project(tmp_path, git_environ)


@pytest.mark.parametrize("record_id", [ANSWERED_ID, DECISION_ID, FEATURE_ID, EVIDENCE_ID, ESCALATION_ID, ACTION_ID])
def test_thread_add__when_the_record_is_in_the_memory__then_one_commit_adds_one_entry_to_its_thread(project, git_environ, record_id):
    commits_before = memory_commit_count(project, git_environ)

    added = add(project, git_environ, record_id, COMMENT)

    assert (added.exit_code, added.stdout) == (0, f"{record_id}: reply added to its history\n"), added
    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert git_lines(memory_of(project), git_environ, "show", "--name-only", "--format=", "HEAD") == [thread_path(record_id)]
    message = git_lines(memory_of(project), git_environ, "log", "-1", "--format=%B")
    assert message[0] == f"{MODULE}: {record_id} comment — {COMMENT}"
    assert f"Record: {record_id}" in message
    assert [(entry["entry_kind"], entry["text"]) for entry in thread_entries(project, record_id)] == [("reply", COMMENT)]


@pytest.mark.parametrize(("record_id", "text", "named"), [
    pytest.param("Q-billing-0099", COMMENT, ("no record Q-billing-0099", "feature, evidence record or action"), id="an unknown id"),
    pytest.param("../../STANDARD", COMMENT, ("no record ../../STANDARD",), id="a path as an id"),
    pytest.param(QUESTION_ID, " \n\t", ("the comment is empty", "--text"), id="blank text"),
    pytest.param(QUESTION_ID, "x" * (COMMENT_LIMIT + 1), ("2001 characters", "at most 2000", "split"), id="one character over the limit"),
])
def test_thread_add__when_a_comment_cannot_be_kept__then_it_is_refused_naming_the_fix_and_the_memory_is_untouched(project, git_environ, record_id, text, named):
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = add(project, git_environ, record_id, text)

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert refused.stderr.startswith("refused: ") and all(phrase in refused.stderr for phrase in named), refused.stderr
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree_before, head_before)


@pytest.mark.parametrize("kind", ["reply", "question", "result", "error", "step"])
def test_thread_add__when_a_session_names_a_kind__then_its_entry_has_it(project, git_environ, kind):
    added = add(project, git_environ, QUESTION_ID, COMMENT, f"--kind={kind}")

    assert (added.exit_code, added.stdout) == (0, f"{QUESTION_ID}: {kind} added to its history\n"), added
    assert [(entry["entry_kind"], entry["text"]) for entry in lines_shown(project, git_environ, QUESTION_ID)] == [(kind, COMMENT)]


@pytest.mark.parametrize("kind", [
    pytest.param("comment", id="the owner's kind"),
    pytest.param("status", id="the CLI's kind"),
    pytest.param("poll", id="a word that is no kind"),
])
def test_thread_add__when_the_kind_is_not_a_session_s__then_refused_and_nothing_is_written(project, git_environ, kind):
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = add(project, git_environ, QUESTION_ID, COMMENT, f"--kind={kind}")

    assert refused.exit_code != 0 and all(word in refused.stderr for word in (kind, "reply", "question", "result", "error", "step")), refused
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree_before, head_before)


def test_thread_add__when_the_text_is_at_the_limit__then_it_is_written(project, git_environ):
    assert add(project, git_environ, QUESTION_ID, f" {'я' * COMMENT_LIMIT}\n").exit_code == 0

    assert [entry["text"] for entry in thread_entries(project, QUESTION_ID)] == ["я" * COMMENT_LIMIT]


def test_thread_add__when_the_pre_commit_check_refuses_it__then_nothing_of_it_stays(project, git_environ):
    hook = memory_of(project) / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\necho 'take the secret out' >&2\nexit 1\n")
    hook.chmod(EXECUTABLE_MODE)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = add(project, git_environ, QUESTION_ID, COMMENT)

    assert (refused.exit_code, refused.stderr) == (1, "refused: the memory's pre-commit check refused the commit: take the secret out; nothing was written\n"), refused
    assert (memory_tree(project), head_sha(project, git_environ)) == (tree_before, head_before)
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []


@pytest.mark.parametrize(("session", "label"), [
    pytest.param({"CLAUDE_CODE_SESSION_ID": SESSION_ID, "HARNESS_ROLE": f"team:{MODULE}", "is_helm": "yes"}, "helm · 1b2c3d4e", id="the session the role file names"),
    pytest.param({"CLAUDE_CODE_SESSION_ID": SESSION_ID, "HARNESS_ROLE": f"team:{MODULE}"}, f"{MODULE} · 1b2c3d4e", id="a team session"),
    pytest.param({"CLAUDE_CODE_SESSION_ID": SESSION_ID, "HARNESS_AGENT": "codex"}, "codex · 1b2c3d4e", id="a session with an agent name and no role"),
    pytest.param({}, "claude-code", id="no session id"),
])
def test_thread_add__when_a_session_comments__then_the_cli_names_the_author_from_that_session(project, git_environ, session, label):
    role_file = project / ".harness" / "state" / "helm-session-id"
    role_file.parent.mkdir()
    role_file.write_text(f"{SESSION_ID if session.get('is_helm') else 'another-session'}\n")
    environ = {**git_environ, **{name: value for name, value in session.items() if name != "is_helm"}}

    assert add(project, environ, QUESTION_ID, COMMENT).exit_code == 0

    assert [entry["author"] for entry in thread_entries(project, QUESTION_ID)] == [{"kind": "session", "label": label}]


def leave_line(project: Path) -> None:
    """What a write killed before its commit leaves: one more line at the end of the thread, on disk only."""
    thread = memory_of(project) / THREAD
    thread.write_text(thread.read_text() + thread_line(2, "never committed"))


def test_thread_add__when_a_line_is_only_on_disk__then_it_is_not_shown_and_the_comment_is_added_to_what_head_holds(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ, {THREAD: thread_line(1)})
    leave_line(project)
    assert [entry["text"] for entry in lines_shown(project, git_environ, QUESTION_ID)] == ["Comment 1."]

    assert add(project, git_environ, QUESTION_ID, COMMENT).exit_code == 0

    assert [entry["text"] for entry in thread_entries(project, QUESTION_ID)] == ["Comment 1.", COMMENT]
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []


def test_thread_add__when_two_comments_are_sent_at_once__then_both_are_kept(tmp_path, git_environ):
    project = thread_project(tmp_path / "memory", git_environ)
    marker = tmp_path / "first-is-committing"
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "commit" ] && [ ! -e "{marker}" ] && : > "{marker}" && sleep {COMMIT_HELD_SECONDS}')
    environ = with_path_first(git_environ, shim)

    with ThreadPoolExecutor(max_workers=1) as other_session:
        first = other_session.submit(add, project, environ, QUESTION_ID, "The first.")
        while not (marker.exists() or first.done()):
            time.sleep(POLL_SECONDS)
        second = add(project, environ, QUESTION_ID, "The second.")

    assert (first.result().exit_code, second.exit_code) == (0, 0), (first.result(), second)
    assert [entry["text"] for entry in thread_entries(project, QUESTION_ID)] == ["The first.", "The second."]


def shown_page(project: Path, environ: Mapping[str, str], record_id: str, *options: str) -> dict:
    shown = run_harness(project, environ, ["thread", "show", record_id, "--json", *options])
    assert shown.exit_code == 0, shown
    return json.loads(shown.stdout)


def lines_shown(project: Path, environ: Mapping[str, str], record_id: str) -> list[dict]:
    """The entries of a page that are lines of the thread, without what git says of the record."""
    return [entry for entry in shown_page(project, environ, record_id)["entries"] if ":" not in entry["id"]]


@pytest.mark.parametrize("text", [
    pytest.param("First line.\n\n  Third line.\r\nFourth.\rFifth\u2028sixth\u0085seventh", id="every kind of line break"),
    pytest.param(f"See:\n{thread_line(1)}2026-12-01T00:00:00Z · owner Anna · comment", id="lines that look like entries"),
])
def test_thread_show__when_a_comment_was_added__then_its_text_comes_back_exactly(project, git_environ, text):
    assert add(project, git_environ, QUESTION_ID, text).exit_code == 0

    shown = lines_shown(project, git_environ, QUESTION_ID)
    printed = run_harness(project, git_environ, ["thread", "show", QUESTION_ID])

    assert [entry["text"] for entry in shown] == [text]
    entry_lines = [line for line in printed.stdout.splitlines()[1:-1] if not line.startswith("    ")]
    assert len(entry_lines) == 2, printed  # the question's `open` and the comment: every line of the words is indented, so none passes for an entry


TURN_LINE = f"turn: owner, because {ESCALATION_ID} is open"
ASKED_AT = "2026-09-01T08:00:00Z"  # before every chat and line of these tests


def test_thread_show__when_there_are_21_comments__then_page_1_is_the_newest_20_and_page_2_what_stands_before_them(tmp_path, git_environ):
    project = thread_project(tmp_path, committed_at(git_environ, ASKED_AT), {THREAD: "".join(map(thread_line, range(1, 22)))})

    pages = [shown_page(project, git_environ, QUESTION_ID, f"--page={number}") for number in (1, 2)]
    printed = [run_harness(project, git_environ, ["thread", "show", QUESTION_ID, "--page", number]).stdout.splitlines() for number in ("1", "2")]
    past_the_end = run_harness(project, git_environ, ["thread", "show", QUESTION_ID, "--page", "3"])

    assert [[entry["text"] for entry in page["entries"]] for page in pages] == [[f"Comment {number}." for number in range(2, 22)], ["open", "Comment 1."]]
    assert [(page["record_id"], page["total"], page["older"]) for page in pages] == [(QUESTION_ID, 22, f"{2:032x}"), (QUESTION_ID, 22, None)]
    assert printed[0][:3] == [f"{QUESTION_ID} · 22 entries · page 1 of 2, oldest first", "2026-12-01T00:02:00Z · session claude-code · reply", "    Comment 2."]
    assert printed[0][-2:] == [TURN_LINE, f"older entries: harness thread show {QUESTION_ID} --page 2"]
    assert printed[1][1:] == [f"{ASKED_AT} · session a commit by hand · status · open", "2026-12-01T00:01:00Z · session claude-code · reply", "    Comment 1.", TURN_LINE]
    assert pages[0]["turn"] == {"whose": "owner", "record": ESCALATION_ID, "entry": None, "state": "open", "problem": None}
    assert (past_the_end.exit_code, "2 page(s); --page 3" in past_the_end.stderr) == (1, True), past_the_end


@pytest.mark.parametrize(("record_id", "broken", "turn"), [
    pytest.param(FEATURE_ID, {}, f"turn: agent, because {FEATURE_ID} is pending", id="a feature"),
    pytest.param(
        EVIDENCE_ID, {f"modules/{MODULE}/evidence/{EVIDENCE_ID}.md": "---\nid: broken\nno closing line\n"},
        f"turn: nobody, because {EVIDENCE_ID} has no state; not certain: modules/{MODULE}/evidence/{EVIDENCE_ID}.md cannot be read", id="evidence that cannot be read",
    ),
])
def test_thread_show__when_the_record_has_no_history__then_it_says_so(tmp_path, git_environ, record_id, broken, turn):
    project = thread_project(tmp_path, git_environ, broken)

    shown = run_harness(project, git_environ, ["thread", "show", record_id])

    heading, turn_line = shown.stdout.splitlines()
    assert (shown.exit_code, heading, turn_line.partition(" (")[0]) == (0, f"{record_id} has no history yet", turn), shown  # the reason in brackets is the parser's


def test_thread_show__when_the_record_has_chats__then_each_is_one_entry_at_the_time_it_started(tmp_path, git_environ):
    between = thread_line(1, at="2026-10-15T00:00:00Z")
    unparsable = {f"conversations/{QUESTION_ID}/{UNPARSABLE_STAMP}.md": "---\nrecorded_at: 2026-12-01T08:00:00Z\nno closing line\n"}
    project = thread_project(tmp_path, committed_at(git_environ, ASKED_AT), {**conversations_of(QUESTION_ID, [FIRST_STAMP, NEWEST_STAMP]), **unparsable, THREAD: between})

    entries = shown_page(project, git_environ, QUESTION_ID)["entries"]
    printed = run_harness(project, git_environ, ["thread", "show", QUESTION_ID]).stdout.splitlines()

    assert [entry["entry_kind"] for entry in entries] == ["status", "chat", "reply", "chat", "chat"]
    assert entries[-1]["text"] == QUESTION_ID  # a chat nobody can parse stands under its record's id
    first_file = f"conversations/{QUESTION_ID}/{FIRST_STAMP}.md"
    assert entries[1] == {
        "id": f"chat:{FIRST_STAMP}", "at": "2026-10-01T08:00:00Z", "author": {"kind": "owner", "label": "Anna", "agent": False}, "entry_kind": "chat", "text": TITLE, "source": first_file,
        "picked": None, "decision": None, "verdict": None, "before": None, "after": None,
    }
    assert entries[2]["source"] == THREAD
    assert printed[2] == f"2026-10-01T08:00:00Z · owner Anna · chat · {TITLE} ({first_file})"


def test_thread_show__when_a_session_is_labelled_with_the_owners_name__then_its_line_says_session(project, git_environ):
    assert add(project, {**git_environ, "HARNESS_AGENT": "Anna"}, QUESTION_ID, COMMENT).exit_code == 0

    printed = run_harness(project, git_environ, ["thread", "show", QUESTION_ID]).stdout.splitlines()

    assert printed[2].endswith(" · session Anna · reply"), printed


def test_thread_show__when_a_session_commented_before_kinds__then_it_reads_as_a_reply(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ, {THREAD: thread_line(1)})
    assert run_owner_comment(project, git_environ, QUESTION_ID, COMMENT).status == "written"

    entries = lines_shown(project, git_environ, QUESTION_ID)

    assert [(entry["author"]["kind"], entry["entry_kind"]) for entry in entries] == [("session", "reply"), ("owner", "comment")]
    assert [entry["entry_kind"] for entry in thread_entries(project, QUESTION_ID)] == ["comment", "comment"]  # the file keeps what was written


def test_thread_show__when_a_line_has_a_kind_nobody_knows__then_it_is_shown_as_written(tmp_path, git_environ):
    project = thread_project(tmp_path, git_environ, {THREAD: thread_line(1, "First.\nSecond.").replace('"comment"', '"poll", "asked": "Which year?"')})  # and a field nobody knows

    [entry] = lines_shown(project, git_environ, QUESTION_ID)
    printed = run_harness(project, git_environ, ["thread", "show", QUESTION_ID]).stdout.splitlines()

    assert (entry["entry_kind"], entry["text"]) == ("poll", "First.\nSecond.")
    assert printed[1:4] == ["2026-12-01T00:01:00Z · session claude-code · poll", "    First.", "    Second."]


def pages_back(memory: Memory, record_id: str) -> list[list[tuple[str, str]]]:
    """The id and words of every entry, two to a page, newest page first, as `older` leads from one to the next."""
    pages, before = [], None
    while not pages or before:
        page = thread_page(memory, record_id, before=before, limit=2)
        pages.append([(entry["id"], entry["text"]) for entry in page["entries"]])
        before = page["older"]
    return pages


def test_thread_page__when_older_is_followed__then_it_leads_through_old_and_new_back_to_the_first_entry(tmp_path, git_environ):
    started = "2026-10-01T08:00:00Z"  # FIRST_STAMP's second, in which the question is asked, the chat starts and the first lines are written
    lines = [thread_line(1, at=started), thread_line(2, at=started), thread_line(3)]
    project = thread_project(tmp_path, committed_at(git_environ, started), {**conversations_of(QUESTION_ID, [FIRST_STAMP]), THREAD: "".join(lines)})
    memory = Memory(memory_of(project))

    seen = pages_back(memory, QUESTION_ID)

    assert [[words for _, words in page] for page in seen] == [["Comment 2.", "Comment 3."], [TITLE, "Comment 1."], ["open"]]
    assert pages_back(memory, QUESTION_ID) == seen
    with pytest.raises(SystemExit, match="no entry chat:20200101T000000Z in Q-billing-0001's history"):
        thread_page(memory, QUESTION_ID, before="chat:20200101T000000Z")


def commit_bad_byte(project: Path, environ: Mapping[str, str], path: str) -> None:
    """The file ends in a byte no UTF-8 text holds, on disk and in `HEAD`."""
    file = memory_of(project) / path
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(thread_line(1).encode() + b"\xff\n")
    git_lines(memory_of(project), environ, "add", "--", path)
    git_lines(memory_of(project), environ, "commit", "--quiet", "-m", "a bad byte")


FAILING_LOG = '[ "$3" = "log" ] && echo "fatal: the stand-in git has no log" >&2 && exit 128'
FAILING_LISTING = '[ "$3" = "ls-tree" ] && echo "fatal: the stand-in git cannot read HEAD" >&2 && exit 128'


def bad_byte_in_the_thread(project: Path, environ: Mapping[str, str]) -> None:
    commit_bad_byte(project, environ, THREAD)


@pytest.mark.parametrize(("files", "shim_body", "damage", "named"), [
    pytest.param({THREAD: thread_line(1) + "<<<<<<< HEAD\n"}, "", None, (THREAD, "a line that is not an entry", "from git history"), id="a line that is no entry"),
    pytest.param({THREAD: thread_line(1).replace('"session"', '"robot"')}, "", None, (THREAD, "a line that is not an entry"), id="an author who is neither the owner nor a session"),
    pytest.param({RECORD_FILES[QUESTION_ID]: "---\nid: Q-billing-0001\nno closing line\n"}, "", None, (QUESTION_ID, "cannot be read", "fix it by hand"), id="a malformed record"),
    pytest.param({}, "", bad_byte_in_the_thread, (THREAD, "cannot be read", "not UTF-8 text", "from git history"), id="a byte no text holds"),
    pytest.param({}, FAILING_LISTING, None, ("git could not read", "the stand-in git cannot read HEAD", "try again"), id="git cannot read HEAD"),
    pytest.param({}, FAILING_LOG, None, ("git could not read", "the stand-in git has no log", "try again"), id="git cannot list the commits"),
])
def test_thread_show__when_the_history_cannot_be_read__then_it_is_refused_naming_the_fix(tmp_path, git_environ, files, shim_body, damage, named):
    project = thread_project(tmp_path / "memory", git_environ, files)
    if damage:
        damage(project, git_environ)
    shim = git_shim(tmp_path / "shim", git_environ, shim_body)

    refused = run_harness(project, with_path_first(git_environ, shim), ["thread", "show", QUESTION_ID])

    assert (refused.exit_code, refused.stdout) == (1, ""), refused
    assert refused.stderr.startswith("refused: ") and all(phrase in refused.stderr for phrase in named), refused.stderr


SESSION = {"kind": "session", "label": "claude-code"}
OWNER = {"kind": "owner", "label": "Anna"}
FEATURE_THREAD = {thread_path(FEATURE_ID): thread_line(1)}
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
DECISION_NAMING_THE_FEATURE = {f"decisions/{DECISION_ID}.md": decision_file(DECISION_ID, MODULE, "", f"{FEATURE_ID} is paused")}
READ_ONLY_FOLDER = 0o555


def owner_moves(project: Path, environ: Mapping[str, str]) -> CommandResult:
    return run_owner_status(project, environ, FEATURE_ID, "blocked", "pending").result


def lead_moves(project: Path, environ: Mapping[str, str]) -> CommandResult:
    return run_harness(project, environ, ["feature", MODULE, FEATURE_ID, "--status", "blocked", "--why", "It waits."])


def lead_moves_under_a_decision(project: Path, environ: Mapping[str, str]) -> CommandResult:
    return run_harness(project, environ, ["feature", MODULE, FEATURE_ID, "--status", "blocked", "--decision", DECISION_ID, "--why", "It waits."])


@pytest.mark.parametrize(("move", "author"), [
    pytest.param(lead_moves, SESSION, id="by a lead"),
    pytest.param(lead_moves_under_a_decision, SESSION, id="by a lead, under a decision"),
    pytest.param(owner_moves, OWNER, id="by the owner"),
])
def test_status_change__when_a_feature_moves__then_the_same_commit_adds_its_line_to_the_feature_s_history(tmp_path, git_environ, move, author):
    project = thread_project(tmp_path, git_environ, {**DECISION_NAMING_THE_FEATURE, **FEATURE_THREAD})
    commits_before = memory_commit_count(project, git_environ)

    moved = move(project, git_environ)

    assert moved.exit_code == 0, moved
    assert memory_commit_count(project, git_environ) == commits_before + 1
    assert git_lines(memory_of(project), git_environ, "show", "--name-only", "--format=", "HEAD") == [thread_path(FEATURE_ID), ROADMAP_FILE]
    [_, line] = thread_entries(project, FEATURE_ID)
    assert (line["entry_kind"], line["text"], line["author"]) == ("status", "pending → blocked", author)


def test_feature__when_its_status_does_not_move__then_no_line_is_added(project, git_environ):
    changed = run_harness(project, git_environ, ["feature", MODULE, FEATURE_ID, "--status", "pending", "--priority", "3", "--why", "It is less urgent."])

    assert changed.exit_code == 0, changed
    assert git_lines(memory_of(project), git_environ, "show", "--name-only", "--format=", "HEAD") == [ROADMAP_FILE]


@pytest.mark.parametrize(("move", "folder_mode", "shim_body", "not_text", "named"), [
    pytest.param(lead_moves, READ_ONLY_FOLDER, "", False, "Permission denied", id="a lead's, the history's folder cannot be written"),
    pytest.param(owner_moves, READ_ONLY_FOLDER, "", False, "Permission denied", id="the owner's, the history's folder cannot be written"),
    pytest.param(lead_moves, None, FAILING_LISTING, False, "git could not read BIL-001's history", id="a lead's, git cannot say what HEAD holds"),
    pytest.param(owner_moves, None, "", True, f"{thread_path(FEATURE_ID)} cannot be read (not UTF-8 text", id="the owner's, the history holds a byte no text holds"),
])
def test_status_change__when_its_line_cannot_be_written__then_the_status_does_not_move(tmp_path, git_environ, move, folder_mode, shim_body, not_text, named):
    project = thread_project(tmp_path / "memory", git_environ, FEATURE_THREAD)
    if not_text:
        commit_bad_byte(project, git_environ, thread_path(FEATURE_ID))
    environ = with_path_first(git_environ, git_shim(tmp_path / "shim", git_environ, shim_body))
    folder = (memory_of(project) / thread_path(FEATURE_ID)).parent
    head_before, mode_before = head_sha(project, git_environ), folder.stat().st_mode
    folder.chmod(folder_mode or mode_before)

    try:
        refused = move(project, environ)
    finally:
        folder.chmod(mode_before)

    output = refused.stdout + refused.stderr
    assert (refused.exit_code, named in output, "Traceback" in output) == (1, True, False), refused
    assert feature_of(project, FEATURE_ID)["status"] == "pending"
    assert (git_lines(memory_of(project), git_environ, "status", "--porcelain"), head_sha(project, git_environ)) == ([], head_before)
