"""`harness owner converse`: the owner's chat turn written into a record's conversation, one commit per turn.

Each rule is entered by the real command in its own process, over a real git memory, with a proof made the way the
Control Plane makes one and the turn block on stdin.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from kit.tests.conversation_runs import (
    DECISION_ID,
    ESCALATION_ID,
    FIRST_STAMP,
    GIT_TIMEOUT_ONE_SECOND,
    HOST_EDIT,
    KILLED_FILE,
    KILLED_LINE,
    LOCK_HELD_SECONDS,
    MAX_CONVERSATION_BYTES,
    NEW,
    NEWEST_FILE,
    NEWEST_STAMP,
    OTHER_TURN_ID,
    QUESTION_ID,
    QUESTION_TEXT,
    QUOTED_FOLDER,
    RECORD_FILES,
    SLOWER_THAN_THE_TIMEOUT_SECONDS,
    STAMP_NAME,
    TITLE,
    TURN_ID,
    conversation_paths,
    conversation_project,
    conversation_text,
    conversations_of,
    converse_tokens,
    digest_of,
    git_shim,
    head_sha,
    hold_index_lock,
    leave_killed_block,
    leave_killed_file,
    leave_killed_line,
    memory_of,
    memory_tree,
    quoted_folder_project,
    read_memory_file,
    record_project,
    record_tag,
    run_converse,
    stamp_day,
    stamp_turn_id,
    thread_line,
    thread_path,
    turn_block,
)
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, git_lines, write_files
from kit.tests.roadmap_runs import MEMORY_FOLDER, memory_commit_count

RECORD_CASES = pytest.param(QUESTION_ID, id="a question in processing"), pytest.param(ESCALATION_ID, id="an escalation"), pytest.param(DECISION_ID, id="a decision, its own section last")
RECORD_PLACES = [
    pytest.param(QUESTION_ID, RECORD_FILES[QUESTION_ID], id="a question in processing"),
    pytest.param(ESCALATION_ID, RECORD_FILES[ESCALATION_ID], id="an escalation"),
    pytest.param(DECISION_ID, RECORD_FILES[DECISION_ID], id="a decision, its own section last"),
    pytest.param(QUESTION_ID, f"inbox/helm/{QUESTION_ID}.md", id="a question still in the inbox"),
    pytest.param(QUESTION_ID, f"inbox/helm/archive/{QUESTION_ID}.md", id="an answered question in the archive"),
]


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return conversation_project(tmp_path, git_environ)


@pytest.mark.parametrize(("record_id", "record_path"), RECORD_PLACES)
def test_converse__when_a_new_conversation_starts__then_one_commit_holds_the_file_and_the_record_line_with_the_pane_trailers(
    tmp_path, git_environ, record_id, record_path
):
    project = record_project(tmp_path, git_environ, record_id, record_path)
    record_before = read_memory_file(project, record_path)
    tag = record_tag(project, git_environ, record_id)
    commits_before = memory_commit_count(project, git_environ)
    block = turn_block()

    written = run_converse(project, git_environ, record_id, block, **NEW)

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert memory_commit_count(project, git_environ) == commits_before + 1
    [file_path] = conversation_paths(project, record_id)
    assert STAMP_NAME.fullmatch(Path(file_path).name), file_path
    conversation = read_memory_file(project, file_path)
    assert conversation.startswith("---\n")
    for field_line in ("recorded_by: control-pane", "provenance: observed", f"record: {record_id}", f"about_rec_tag: {tag}", f"title: {json.dumps(TITLE)}"):
        assert field_line in conversation.split("\n---\n")[0].splitlines(), conversation
    assert conversation.endswith(f"\n---\n# {record_id} · {TITLE}\n\n{block}"), conversation
    record_line = f"- {stamp_day(file_path)} · {file_path} · {TITLE}\n"
    assert read_memory_file(project, record_path) == f"{record_before.rstrip(chr(10))}\n\n## Conversations\n{record_line}"
    memory = memory_of(project)
    assert sorted(git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD")) == sorted([file_path, record_path])
    message = "\n".join(git_lines(memory, git_environ, "log", "-1", "--format=%B"))
    assert message.splitlines()[0] == f"control-pane: {record_id} conversation turn — {TITLE}"
    for trailer in ("Channel: control-pane", f"Rec-Tag: {tag}", f"Record: {record_id}"):
        assert trailer in message.splitlines(), message
    assert written.answer["commits"] == [head_sha(project, git_environ)]
    assert written.answer["records"] == [{"step": "converse", "id": record_id, "commit": head_sha(project, git_environ)}]


@pytest.mark.parametrize("record_id", RECORD_CASES)
def test_converse__when_a_new_conversation_starts__then_the_records_rec_tag_is_unchanged(project, git_environ, record_id):
    tag_before = record_tag(project, git_environ, record_id)

    written = run_converse(project, git_environ, record_id, turn_block(), **NEW)

    assert written.status == "written", written
    assert "## Conversations" in read_memory_file(project, RECORD_FILES[record_id])
    assert record_tag(project, git_environ, record_id) == tag_before


BLOCK = turn_block()


# An input the design does not list and a person will meet: a Conversations section the record already has, before another.

def test_converse__when_the_record_already_has_a_conversations_section_before_another__then_the_line_ends_that_section(
    tmp_path, git_environ
):
    old_line = f"- 2026-10-01 · conversations/{QUESTION_ID}/{FIRST_STAMP}.md · {TITLE}\n"
    files = conversations_of(QUESTION_ID, [FIRST_STAMP])
    record_before = QUESTION_TEXT.replace("## Already checked", f"## Conversations\n{old_line}\n## Already checked")
    project = conversation_project(tmp_path, git_environ, {**files, RECORD_FILES[QUESTION_ID]: record_before})

    written = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)

    assert written.status == "written", written
    [new_file] = [path for path in conversation_paths(project, QUESTION_ID) if FIRST_STAMP not in path]
    new_line = f"- {stamp_day(new_file)} · {new_file} · {TITLE}\n"
    assert read_memory_file(project, RECORD_FILES[QUESTION_ID]) == record_before.replace(old_line, old_line + new_line)


UNKNOWN_RECORD = "Q-billing-0099"
NOT_UTF8 = f"<!-- turn {TURN_ID} -->\n".encode() + b"\xff\xfe\n"
MAX_TURN_BYTES = 65536
MAX_TITLE_CHARACTERS = 120
SUBJECT_CHARACTERS = 72
REFUSALS = [
    pytest.param(UNKNOWN_RECORD, NEW, ["no record Q-billing-0099 in the memory", "open it in the pane again"], id="an unknown record"),
    pytest.param("EV-billing-0001", {}, ["'EV-billing-0001'", "Q-<team>-nnnn, E-nnnn or D-"], id="an evidence id"),
    pytest.param(QUESTION_ID, {**NEW, "turn_id": "not-hex"}, ["--turn-id", "'not-hex'", "32 lowercase hex"], id="a turn id that is not hex"),
    pytest.param(QUESTION_ID, {**NEW, "body_sha256": "abc"}, ["--body-sha256", "'abc'", "64 lowercase hex"], id="a digest that is not hex"),
    pytest.param(QUESTION_ID, {**NEW, "deadline": "soon"}, ["--deadline", "'soon'", "not a unix time in seconds"], id="a deadline that is not a time"),
    pytest.param(QUESTION_ID, {**NEW, "deadline": "9" * 4301}, ["--deadline", "not a unix time in seconds"], id="a deadline of more digits than int() reads"),
    pytest.param(QUESTION_ID, {**NEW, "block": ""}, ["stdin is empty", "the pane sends one turn block"], id="an empty block"),
    pytest.param(QUESTION_ID, {**NEW, "block": NOT_UTF8}, ["not UTF-8 text", "the pane sends UTF-8"], id="a block that is not UTF-8"),
    pytest.param(QUESTION_ID, {**NEW, "block": turn_block(OTHER_TURN_ID)}, ["does not start with its turn id", "the pane sends the block it rendered"], id="a block of another turn"),
    pytest.param(QUESTION_ID, {"new": True}, ["--new needs --title=", "at most 120 characters"], id="--new without a title"),
    pytest.param(QUESTION_ID, {"new": True, "title": "t" * 121}, ["--title is 121 characters", "at most 120"], id="a title of 121 characters"),
    pytest.param(QUESTION_ID, {"new": True, "title": "two\nlines"}, ["--title is one line", "drop the line break"], id="a title of two lines"),
    pytest.param(QUESTION_ID, {"title": TITLE}, ["--title goes with --new only"], id="a title without --new"),
    pytest.param(QUESTION_ID, {}, ["Q-billing-0001 has no conversation yet", "start one with --new"], id="no --new while the record has no conversation"),
]


@pytest.mark.parametrize(("record_id", "call", "named"), REFUSALS)
def test_converse__when_an_input_cannot_be_kept__then_it_is_refused_naming_the_fix_and_nothing_is_written(
    project, git_environ, record_id, call, named
):
    arguments = {"block": BLOCK, **call}
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, record_id, arguments.pop("block"), **arguments)

    assert (refused.result.exit_code, refused.status) == (1, "refused"), refused
    assert all(fragment in refused.reason for fragment in named), refused.reason
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


def padded_block(size: int) -> str:
    """A turn block of exactly `size` bytes, all ASCII."""
    return turn_block(reply="r" * (size - len(turn_block(reply="").encode())))


def test_converse__when_the_block_is_at_the_size_limit__then_65536_bytes_is_written_and_one_byte_more_is_refused(project, git_environ):
    refused = run_converse(project, git_environ, QUESTION_ID, padded_block(MAX_TURN_BYTES + 1), **NEW)
    written = run_converse(project, git_environ, QUESTION_ID, padded_block(MAX_TURN_BYTES), **NEW)

    assert (refused.status, "is 65537 bytes; at most 65536" in refused.reason) == ("refused", True), refused
    assert written.status == "written", written


@pytest.mark.parametrize(
    "case", ["a block that is not the signed one", "a digest the proof does not cover", "no proof", "no proof and an empty block", "a proof a minute old"]
)
def test_converse__when_the_call_is_not_signed_as_it_arrives__then_it_is_refused_before_any_write(project, git_environ, case):
    deadline = int(time.time()) + 100
    unsigned_digest = [token for token in converse_tokens(QUESTION_ID, TURN_ID, digest_of(BLOCK), deadline, True, TITLE) if not token.startswith("--body-sha256=")]
    call, named = {
        "a block that is not the signed one": ({"block": turn_block(owner_text="other words"), "body_sha256": digest_of(BLOCK)}, "does not match --body-sha256"),
        "a digest the proof does not cover": ({"block": BLOCK, "signed": unsigned_digest}, "owner proof does not match this call"),
        "no proof": ({"block": BLOCK, "with_proof": False}, "owner proof missing"),
        # An empty block would be refused too, but only after the proof: the proof's refusal showing proves stdin is not read first.
        "no proof and an empty block": ({"block": "", "with_proof": False}, "owner proof missing"),
        "a proof a minute old": ({"block": BLOCK, "proof_age_seconds": 60.0}, "owner proof expired"),
    }[case]
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, call.pop("block"), deadline=deadline, **call, **NEW)

    assert (refused.result.exit_code, refused.status) == (1, "refused"), refused
    assert named in refused.reason, refused.reason
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


def test_converse__when_a_turn_has_no_new_flag__then_one_block_is_appended_to_the_newest_conversation_and_the_record_is_untouched(
    tmp_path, git_environ
):
    project = conversation_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [FIRST_STAMP, NEWEST_STAMP]))
    newest, first = (f"conversations/{QUESTION_ID}/{stamp}.md" for stamp in (NEWEST_STAMP, FIRST_STAMP))
    newest_before, first_before, record_before = (read_memory_file(project, path) for path in (newest, first, RECORD_FILES[QUESTION_ID]))
    commits_before = memory_commit_count(project, git_environ)
    block = turn_block(OTHER_TURN_ID, owner_text="And the year after?")

    written = run_converse(project, git_environ, QUESTION_ID, block, turn_id=OTHER_TURN_ID)

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert read_memory_file(project, newest) == newest_before + block
    assert read_memory_file(project, first) == first_before
    assert read_memory_file(project, RECORD_FILES[QUESTION_ID]) == record_before
    assert memory_commit_count(project, git_environ) == commits_before + 1
    memory = memory_of(project)
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == [newest]
    assert git_lines(memory, git_environ, "log", "-1", "--format=%s") == [f"control-pane: {QUESTION_ID} conversation turn — {TITLE}"]


def test_converse__when_earlier_turns_end_their_lines_with_crlf__then_an_appended_turn_leaves_their_bytes_as_they_were(tmp_path, git_environ):
    seeded = conversations_of(QUESTION_ID, [NEWEST_STAMP])
    seeded[NEWEST_FILE] = seeded[NEWEST_FILE].replace("\n", "\r\n")
    project = conversation_project(tmp_path, git_environ, seeded)

    appended = run_converse(project, git_environ, QUESTION_ID, BLOCK)

    assert appended.status == "written", appended
    assert (memory_of(project) / NEWEST_FILE).read_bytes() == seeded[NEWEST_FILE].encode() + BLOCK.encode()


def test_converse__when_the_memory_lies_in_a_folder_whose_name_git_quotes_and_splits__then_a_turn_is_appended_to_its_newest_conversation(tmp_path, git_environ):
    project, folder_environ = quoted_folder_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [NEWEST_STAMP]))
    newest = memory_of(project) / QUOTED_FOLDER / NEWEST_FILE
    newest_before = newest.read_text()
    block = turn_block(OTHER_TURN_ID, owner_text="And the year after?")

    written = run_converse(project, git_environ, QUESTION_ID, block, turn_id=OTHER_TURN_ID, command_environ=folder_environ)

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert newest.read_text() == newest_before + block


THREAD = {thread_path(QUESTION_ID): thread_line(1)}


@pytest.mark.parametrize("call", [pytest.param({}, id="the newest chat goes on"), pytest.param(NEW, id="a new chat")])
@pytest.mark.parametrize(("committed", "only_on_disk"), [
    pytest.param(THREAD, {}, id="a committed thread"),
    pytest.param({}, THREAD, id="a thread line that never reached its commit"),
    pytest.param(THREAD, {f"conversations/{QUESTION_ID}/.thread.jsonl.tmp": thread_line(2)}, id="the temporary file a killed thread write left"),
])
def test_converse__when_the_record_has_a_thread_beside_its_chats__then_the_turn_goes_into_a_chat_and_the_thread_is_untouched(tmp_path, git_environ, call, committed, only_on_disk):
    project = conversation_project(tmp_path, git_environ, {**conversations_of(QUESTION_ID, [NEWEST_STAMP]), **committed})
    write_files(memory_of(project), only_on_disk)

    written = run_converse(project, git_environ, QUESTION_ID, BLOCK, **call)

    assert written.status == "written", written
    [holder] = [path for path in conversation_paths(project, QUESTION_ID) if TURN_ID in read_memory_file(project, path)]
    assert (holder == NEWEST_FILE) is (not call), holder
    assert read_memory_file(project, thread_path(QUESTION_ID)) == thread_line(1)


TWO_BYTE_CHARACTER = "я"


def padded_conversation(record_id: str, size: int) -> str:
    """A conversation file of exactly `size` bytes ending in a newline, with one two-byte character so bytes and characters differ."""
    bare = conversation_text(record_id)
    padding = "p" * (size - len(bare.encode()) - len(TWO_BYTE_CHARACTER.encode()) - 1)
    return bare + TWO_BYTE_CHARACTER + padding + "\n"


def test_converse__when_the_file_would_end_at_262144_bytes__then_the_turn_is_written_and_one_byte_more_is_refused(tmp_path, git_environ):
    block = turn_block()
    size_of_block = len(block.encode())
    texts = conversations_of(QUESTION_ID, [NEWEST_STAMP])
    newest = f"conversations/{QUESTION_ID}/{NEWEST_STAMP}.md"
    cases = {"over": MAX_CONVERSATION_BYTES - size_of_block + 1, "at": MAX_CONVERSATION_BYTES - size_of_block}

    for name, existing_size in cases.items():
        project = conversation_project(tmp_path / name, git_environ, {**texts, newest: padded_conversation(QUESTION_ID, existing_size)})
        tree_before = memory_tree(project)

        result = run_converse(project, git_environ, QUESTION_ID, block)

        if name == "over":
            assert (result.result.exit_code, result.status) == (1, "refused"), result
            assert f"{newest} would pass 262144 bytes; start a new conversation with --new" in result.reason, result.reason
            assert memory_tree(project) == tree_before
        else:
            assert (result.result.exit_code, result.status) == (0, "written"), result
            assert len(read_memory_file(project, newest).encode()) == MAX_CONVERSATION_BYTES


def test_converse__when_the_words_are_ukrainian_with_quotes_and_a_colon__then_the_title_counts_characters_and_comes_back_on_the_next_commit(
    tmp_path, git_environ
):
    project = conversation_project(tmp_path, git_environ)
    # Exactly 120 characters (about 230 bytes), so a limit counted in bytes, or refusing at the limit, fails the accepted case.
    at_limit = ("Рік: «початок» відліку. " * 6)[:119] + "."
    block = turn_block(owner_text="Чи варто закрити це питання? Так: «закрити».")

    refused = run_converse(project, git_environ, QUESTION_ID, block, new=True, title=at_limit + "я")
    written = run_converse(project, git_environ, QUESTION_ID, block, new=True, title=at_limit)

    assert len(at_limit) == MAX_TITLE_CHARACTERS
    assert (refused.status, "121 characters" in refused.reason) == ("refused", True), refused
    assert written.status == "written", written
    [file_path] = conversation_paths(project, QUESTION_ID)
    conversation = read_memory_file(project, file_path)
    assert f"title: {json.dumps(at_limit, ensure_ascii=False)}\n" in conversation and conversation.endswith(block)

    later = run_converse(project, git_environ, QUESTION_ID, turn_block(OTHER_TURN_ID, owner_text="А далі?"), turn_id=OTHER_TURN_ID)

    assert later.status == "written", later
    subject = git_lines(memory_of(project), git_environ, "log", "-1", "--format=%s")[0]
    full_subject = f"control-pane: {QUESTION_ID} conversation turn — {at_limit}"
    assert subject == full_subject[: SUBJECT_CHARACTERS - 1].rstrip() + "…"  # the commit subject is cut to 72 characters, not bytes


@pytest.mark.parametrize(
    ("first_run", "retry", "turn_id"),
    [
        pytest.param({}, {}, OTHER_TURN_ID, id="a plain retry"),
        pytest.param(None, NEW, stamp_turn_id(FIRST_STAMP), id="a retry that starts a conversation, the turn in an older one"),
        pytest.param(NEW, NEW, OTHER_TURN_ID, id="a retry that starts a conversation, after a run whose answer was lost"),
    ],
)
def test_converse__when_the_turn_id_is_already_in_head__then_it_is_reported_written_with_no_new_commit_and_no_new_file(
    tmp_path, git_environ, first_run, retry, turn_id
):
    project = conversation_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [FIRST_STAMP, NEWEST_STAMP]))
    block = turn_block(turn_id)
    if first_run is not None:  # the run whose answer the pane never read
        first = run_converse(project, git_environ, QUESTION_ID, block, turn_id=turn_id, **first_run)
        assert (first.status, bool(first.answer["commits"])) == ("written", True), first
    tree_before, commits_before = memory_tree(project), memory_commit_count(project, git_environ)

    again = run_converse(project, git_environ, QUESTION_ID, block, turn_id=turn_id, **retry)

    assert (again.result.exit_code, again.status, again.answer["records"], again.answer["commits"]) == (0, "written", [], []), again
    assert memory_tree(project) == tree_before
    assert memory_commit_count(project, git_environ) == commits_before


def test_converse__when_dry_run_is_given__then_the_files_are_previewed_and_nothing_is_written(project, git_environ, tmp_path):
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    previewed = run_converse(project, git_environ, QUESTION_ID, BLOCK, dry_run=True, **NEW)

    assert (previewed.result.exit_code, previewed.status) == (0, "preview"), previewed
    [conversation, record] = previewed.answer["preview"]["files"]
    assert STAMP_NAME.fullmatch(Path(conversation).name) and Path(conversation).parent.as_posix() == f"conversations/{QUESTION_ID}", conversation
    assert record == RECORD_FILES[QUESTION_ID]
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before

    appending = conversation_project(tmp_path / "appending", git_environ, conversations_of(QUESTION_ID, [FIRST_STAMP, NEWEST_STAMP]))
    tree_before, head_before = memory_tree(appending), head_sha(appending, git_environ)

    previewed = run_converse(appending, git_environ, QUESTION_ID, BLOCK, dry_run=True)

    assert (previewed.result.exit_code, previewed.status) == (0, "preview"), previewed
    assert previewed.answer["preview"]["files"] == [f"conversations/{QUESTION_ID}/{NEWEST_STAMP}.md"]
    assert memory_tree(appending) == tree_before
    assert head_sha(appending, git_environ) == head_before


RETITLE = "Retitled by another writer"


def with_host_edit(project: Path) -> str:
    """The question's file with a line another harness write has applied and not yet committed; its text after."""
    record = memory_of(project) / RECORD_FILES[QUESTION_ID]
    record.write_text(record.read_text() + HOST_EDIT)
    return record.read_text()


def test_converse__when_another_writers_edit_to_the_record_is_not_committed__then_a_new_conversation_is_refused_and_the_edit_stays(project, git_environ):
    edited = with_host_edit(project)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)

    assert (refused.result.exit_code, refused.status) == (1, "refused"), refused
    assert refused.reason == f"{QUESTION_ID} has uncommitted changes from another harness write; wait for it to commit, then send the turn again"
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before
    assert read_memory_file(project, RECORD_FILES[QUESTION_ID]) == edited


def with_retitled_line(project: Path) -> str:
    """The question's file with the title of its one Conversations line (and not its heading) changed by another writer and not yet committed; its text after."""
    record = memory_of(project) / RECORD_FILES[QUESTION_ID]
    record.write_text(record.read_text().replace(f"{NEWEST_FILE} · {TITLE}\n", f"{NEWEST_FILE} · {RETITLE}\n"))
    return record.read_text()


@pytest.mark.parametrize(
    "edit_the_record",
    [pytest.param(with_host_edit, id="a line is added"), pytest.param(with_retitled_line, id="the title of a conversation's line is changed")],
)
def test_converse__when_another_writers_edit_to_the_record_is_not_committed__then_an_appended_turn_leaves_the_edit_uncommitted(
    tmp_path, git_environ, edit_the_record
):
    project = conversation_project(tmp_path, git_environ, conversations_of(QUESTION_ID, [NEWEST_STAMP]))
    edited = edit_the_record(project)

    appended = run_converse(project, git_environ, QUESTION_ID, BLOCK)

    assert appended.status == "written", appended
    assert read_memory_file(project, RECORD_FILES[QUESTION_ID]) == edited
    memory = memory_of(project)
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == [f"conversations/{QUESTION_ID}/{NEWEST_STAMP}.md"]
    assert git_lines(memory, git_environ, "diff", "--name-only") == [RECORD_FILES[QUESTION_ID]]


def changed_when_git_is_asked_for_head(path: Path, marker: Path, tmp_path: Path, git_environ: dict[str, str]) -> Path:
    """A git stand-in that has a second writer add `HOST_EDIT` to `path` the moment the command asks git for HEAD, which is between the command's read and its apply."""
    return git_shim(tmp_path / "shim", git_environ, f'[ "$3 $4" = "rev-parse HEAD" ] && [ ! -e "{marker}" ] && : > "{marker}" && printf \'{HOST_EDIT}\' >> "{path}"')


@pytest.mark.parametrize(
    ("starting", "extra_files", "changed_file"),
    [
        pytest.param(NEW, None, RECORD_FILES[QUESTION_ID], id="a new conversation, the record changes"),
        pytest.param({}, conversations_of(QUESTION_ID, [NEWEST_STAMP]), f"conversations/{QUESTION_ID}/{NEWEST_STAMP}.md", id="an appended turn, the conversation file changes"),
    ],
)
def test_converse__when_a_file_changes_between_its_read_and_its_apply__then_the_turn_is_refused_and_the_other_writers_edit_stays(
    tmp_path, git_environ, starting, extra_files, changed_file
):
    project = conversation_project(tmp_path / "memory", git_environ, extra_files)
    marker = tmp_path / "edited"
    shim = changed_when_git_is_asked_for_head(memory_of(project) / changed_file, marker, tmp_path, git_environ)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, BLOCK, path_first=shim, **starting)

    assert marker.exists(), "the stand-in git never saw the command ask for HEAD"
    assert (refused.result.exit_code, refused.status) == (1, "refused"), refused
    assert refused.reason == f"{QUESTION_ID} changed while the turn was being written; send it again"
    assert memory_tree(project) == {**tree_before, changed_file: tree_before[changed_file] + HOST_EDIT.encode()}
    assert head_sha(project, git_environ) == head_before


# The lines the memory's real pre-commit hook prints when gitleaks finds a secret: its first line and its last differ.
HOOK_FIRST_LINE = "Finding:     REDACTED"
HOOK_ADVICE = "Take the secret out, stage the file again and commit; write where the secret lives (an environment variable, a vault path) instead."
REJECTING_HOOK = f"""#!/bin/sh
echo '{HOOK_FIRST_LINE}' >&2
echo 'leaks found: 1' >&2
echo 'memory: commit refused: gitleaks found a secret in the staged changes, or could not scan them.' >&2
echo '{HOOK_ADVICE}' >&2
exit 1
"""


def reject_by_hook(project: Path, git_environ: dict[str, str]) -> None:
    hook = memory_of(project) / ".git" / "hooks" / "pre-commit"
    hook.write_text(REJECTING_HOOK)
    hook.chmod(EXECUTABLE_MODE)


def move_to_another_branch(project: Path, git_environ: dict[str, str]) -> None:
    git_lines(memory_of(project), git_environ, "checkout", "--quiet", "-b", "scratch")


@pytest.mark.parametrize(
    ("break_the_commit", "named"),
    [
        pytest.param(reject_by_hook, [f"pre-commit check refused the commit: {HOOK_ADVICE}; nothing was written"], id="a pre-commit hook rejects it"),
        pytest.param(move_to_another_branch, [f"{MEMORY_FOLDER} is on scratch, not main"], id="the memory is on another branch"),
    ],
)
def test_converse__when_git_will_not_commit__then_it_is_refused_with_gits_reason_and_every_file_is_put_back(project, git_environ, break_the_commit, named):
    break_the_commit(project, git_environ)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)

    assert (refused.result.exit_code, refused.status) == (1, "refused"), refused
    assert all(fragment in refused.reason for fragment in named) and refused.reason.endswith("nothing was written"), refused.reason
    assert HOOK_FIRST_LINE not in refused.reason, refused.reason  # the hook's advice is its last line; its first is the finding
    assert str(project) not in refused.reason, refused.reason  # the pane shows the sentence to a person: no path of this machine in it
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []


def test_converse__when_git_commits_and_then_times_out__then_the_turn_stays_committed_and_the_working_tree_equals_head(project, git_environ, tmp_path):
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "commit" ] && {{ "$REAL_GIT" "$@"; sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}; exit; }}')
    head_before = head_sha(project, git_environ)

    stopped = run_converse(project, git_environ, QUESTION_ID, BLOCK, path_first=shim, command_environ=GIT_TIMEOUT_ONE_SECOND, **NEW)

    assert (stopped.result.exit_code, stopped.status) == (1, "refused"), stopped
    assert "timed out" in stopped.reason and "may be written" in stopped.reason and "send the turn again" in stopped.reason, stopped.reason
    assert "nothing was written" not in stopped.reason, stopped.reason  # the commit landed: the turn is in
    memory = memory_of(project)
    assert git_lines(memory, git_environ, "status", "--porcelain") == []  # nothing is put back over the commit that landed
    assert head_sha(project, git_environ) != head_before
    [conversation] = conversation_paths(project, QUESTION_ID)
    assert git_lines(memory, git_environ, "show", "--name-only", "--format=", "HEAD") == sorted([conversation, RECORD_FILES[QUESTION_ID]])
    commits_before_resend = memory_commit_count(project, git_environ)

    resent = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)  # the fix the reason names

    assert (resent.status, resent.answer["records"], resent.answer["commits"]) == ("written", [], []), resent
    assert memory_commit_count(project, git_environ) == commits_before_resend


def test_converse__when_another_writer_edits_the_record_while_git_refuses_the_commit__then_the_edit_stays(project, git_environ, tmp_path):
    record = memory_of(project) / RECORD_FILES[QUESTION_ID]
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3" = "commit" ] && {{ printf \'{HOST_EDIT}\' >> "{record}"; echo "fatal: no commit today" >&2; exit 1; }}')
    head_before = head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, BLOCK, path_first=shim, **NEW)

    assert (refused.result.exit_code, refused.status) == (1, "refused"), refused
    assert record.read_text().endswith(HOST_EDIT)
    assert conversation_paths(project, QUESTION_ID) == []  # the run's own new file is put back
    assert head_sha(project, git_environ) == head_before


def test_converse__when_git_times_out_reading_the_record_from_head__then_the_timeout_is_reported_and_not_called_an_edit_by_another_writer(
    project, git_environ, tmp_path
):
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3 $4" = "show HEAD:{RECORD_FILES[QUESTION_ID]}" ] && sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}')
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    stopped = run_converse(project, git_environ, QUESTION_ID, BLOCK, path_first=shim, command_environ=GIT_TIMEOUT_ONE_SECOND, allow_traceback=True, **NEW)

    printed = stopped.result.stdout + stopped.result.stderr
    assert "timed out" in printed, stopped
    assert "another harness write" not in printed, stopped  # the record was never judged to be another writer's
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


INDEX_LOCKED = "the memory's git index is locked by another write; send the turn again in a minute"


def test_converse__when_git_holds_its_index_lock_at_the_start__then_it_waits_for_the_lock_and_writes_the_turn(project, git_environ):
    lock = hold_index_lock(project)
    release = threading.Timer(LOCK_HELD_SECONDS, lock.unlink)
    release.start()
    try:
        written = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)
    finally:
        release.cancel()

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert not lock.exists()


def test_converse__when_the_index_lock_never_clears__then_it_is_refused_naming_the_wait_and_nothing_is_touched(project, git_environ):
    lock = hold_index_lock(project)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, BLOCK, command_environ=GIT_TIMEOUT_ONE_SECOND, **NEW)

    assert (refused.result.exit_code, refused.status, refused.reason) == (1, "refused", INDEX_LOCKED), refused
    assert lock.exists()
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


def test_converse__when_git_times_out_asking_where_the_index_lock_is__then_the_turn_is_not_written(project, git_environ, tmp_path):
    shim = git_shim(tmp_path / "shim", git_environ, f'[ "$3 $4" = "rev-parse --git-path" ] && sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS}')
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    stopped = run_converse(project, git_environ, QUESTION_ID, BLOCK, path_first=shim, command_environ=GIT_TIMEOUT_ONE_SECOND, allow_traceback=True, **NEW)

    assert "timed out" in stopped.result.stdout + stopped.result.stderr, stopped  # a lock that could not be looked for is not a lock that is gone
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


UNFINISHED_WRITE = f"conversations/{QUESTION_ID} holds an unfinished write; run harness doctor and the command it names, then send the turn again"
HEADING_WITH_TRAILING_SPACE = f"{QUESTION_TEXT}\n## Conversations \n"  # the writer does not take it for the section, so its line goes under a second heading


def leave_deleted_conversation(project: Path) -> None:
    """A conversation file `HEAD` holds, gone from the disk."""
    (memory_of(project) / NEWEST_FILE).unlink()


@pytest.mark.parametrize(
    ("leftover", "committed", "call"),
    [
        pytest.param(leave_killed_file, {}, NEW, id="an untracked conversation file"),
        pytest.param(leave_killed_line, {}, NEW, id="an uncommitted line of the record"),
        pytest.param(leave_killed_line, {RECORD_FILES[QUESTION_ID]: HEADING_WITH_TRAILING_SPACE}, NEW, id="an uncommitted line when the record's heading ends in a space"),
        pytest.param(leave_killed_block, conversations_of(QUESTION_ID, [NEWEST_STAMP]), {}, id="an uncommitted block in a tracked conversation"),
        pytest.param(leave_deleted_conversation, conversations_of(QUESTION_ID, [NEWEST_STAMP]), {}, id="a tracked conversation gone from the disk"),
        pytest.param(leave_killed_file, conversations_of(QUESTION_ID, [NEWEST_STAMP]), {"turn_id": stamp_turn_id(NEWEST_STAMP)}, id="a turn already in HEAD, which is not reported written"),
    ],
)
def test_converse__when_a_killed_write_left_bytes_behind__then_it_is_refused_naming_harness_doctor_and_nothing_is_touched(
    tmp_path, git_environ, leftover, committed, call
):
    project = conversation_project(tmp_path, git_environ, committed)
    leftover(project)
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)

    refused = run_converse(project, git_environ, QUESTION_ID, turn_block(call.get("turn_id", TURN_ID)), **call)  # a turn the killed write held, or one HEAD already holds

    assert (refused.result.exit_code, refused.status, refused.reason) == (1, "refused", UNFINISHED_WRITE), refused
    assert memory_tree(project) == tree_before
    assert head_sha(project, git_environ) == head_before


def residual_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    """A project whose record's line in HEAD names a conversation file HEAD does not hold; the file is on disk, untracked, and holds `TURN_ID`."""
    record_text = f"{QUESTION_TEXT.rstrip(chr(10))}\n\n## Conversations\n{KILLED_LINE}"
    project = conversation_project(tmp_path, git_environ, {RECORD_FILES[QUESTION_ID]: record_text})
    leave_killed_file(project)
    return project


@pytest.mark.parametrize(
    "stage_the_file",
    [pytest.param(False, id="the file is untracked"), pytest.param(True, id="the file is staged, as a run killed between git add and git commit leaves it")],
)
def test_converse__when_head_names_a_file_it_does_not_hold__then_that_line_never_blocks_a_new_conversation_and_its_file_is_untouched(
    tmp_path, git_environ, stage_the_file
):
    project = residual_project(tmp_path, git_environ)
    if stage_the_file:
        git_lines(memory_of(project), git_environ, "add", "--", KILLED_FILE)
    residual_bytes = (memory_of(project) / KILLED_FILE).read_bytes()
    status_before = git_lines(memory_of(project), git_environ, "status", "--porcelain", "--untracked-files=all", "--", KILLED_FILE)

    written = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert (memory_of(project) / KILLED_FILE).read_bytes() == residual_bytes
    assert git_lines(memory_of(project), git_environ, "status", "--porcelain", "--untracked-files=all", "--", KILLED_FILE) == status_before
    [in_head] = git_lines(memory_of(project), git_environ, "ls-tree", "-r", "--name-only", "HEAD", "--", f"conversations/{QUESTION_ID}/")
    assert in_head != KILLED_FILE


def test_converse__when_the_turn_id_is_on_disk_but_not_in_head__then_the_turn_is_written_and_not_reported_as_already_written(tmp_path, git_environ):
    project = residual_project(tmp_path, git_environ)
    assert TURN_ID in read_memory_file(project, KILLED_FILE) and TURN_ID in BLOCK  # the call's turn id is on disk
    commits_before = memory_commit_count(project, git_environ)

    written = run_converse(project, git_environ, QUESTION_ID, BLOCK, **NEW)

    assert (written.result.exit_code, written.status) == (0, "written"), written
    assert len(written.answer["commits"]) == 1 and memory_commit_count(project, git_environ) == commits_before + 1, written  # a turn found on disk is not a turn written


OUT_OF_TIME = "the write ran out of time before its commit; nothing was written; send the turn again"
GIT_TIMEOUT_TWO_SECONDS = {"HARNESS_GIT_TIMEOUT_SECONDS": "2"}  # with the 5 s margin the command needs 7 s before its deadline
GIT_TIMEOUT_TEN_SECONDS = {"HARNESS_GIT_TIMEOUT_SECONDS": "10"}  # with the margin 15 s: a deadline 12 s ahead fits the margin alone, not the timeout
# The edge is 7 s. A deadline 6 s ahead is one second short of it. The one that fits is 12 s ahead, not the 8 s next to the edge: a run takes up to a second
# to reach its commit and `int` takes up to one off the deadline, so 8 s would fail on a slow machine; the refusals, which carry the safety, stay exact.
FITS_SECONDS, TOO_SHORT_SECONDS, FITS_THE_MARGIN_ONLY_SECONDS = 12, 6, 12


def test_converse__when_a_commit_could_end_after_the_signed_deadline__then_none_is_started_and_every_file_is_put_back(project, git_environ):
    tree_before, head_before = memory_tree(project), head_sha(project, git_environ)
    # the two refusals: a deadline short of the timeout and the margin, and one that only the timeout carries past
    for git_timeout, seconds_ahead in ((GIT_TIMEOUT_TWO_SECONDS, TOO_SHORT_SECONDS), (GIT_TIMEOUT_TEN_SECONDS, FITS_THE_MARGIN_ONLY_SECONDS)):
        refused = run_converse(project, git_environ, QUESTION_ID, BLOCK, deadline=int(time.time()) + seconds_ahead, command_environ=git_timeout, **NEW)

        assert (refused.result.exit_code, refused.status, refused.reason) == (1, "refused", OUT_OF_TIME), refused
        assert memory_tree(project) == tree_before
        assert head_sha(project, git_environ) == head_before
        assert git_lines(memory_of(project), git_environ, "status", "--porcelain") == []

    written = run_converse(project, git_environ, QUESTION_ID, BLOCK, deadline=int(time.time()) + FITS_SECONDS, command_environ=GIT_TIMEOUT_TWO_SECONDS, **NEW)

    assert (written.result.exit_code, written.status) == (0, "written"), written
