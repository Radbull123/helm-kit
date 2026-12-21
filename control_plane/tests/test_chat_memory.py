"""A chat turn written by the real `harness owner converse`, from a project whose harness is a copy of this tree: what memory holds
after a turn that answered, stopped, failed, was retried, or could not be written. These tests run once the harness CLI half has merged."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from control_plane.tests.chat_runs import (ANSWER, FOLLOW_UP, QUESTION, CliChat, ScriptedAgent, ScriptedConverseRunner, blocks_in_head, chat_page,
                                           cli_chat, conversation_files_in_head, head_text)  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.owner_memory import OWNER_QUESTION
from control_plane.tests.owner_runs import MovableClock, attempt_lines
from harness_control_plane.services.owner_port import CliResult
from harness_core.harness import OwnerStep, commit_stopped_text

TURN_MARK = "<!-- turn "


def landed_once(chat: CliChat, head: str, written: dict[str, Any]) -> None:
    """The turn's attempts line reads written: answered, and the one commit since head holds its block once."""
    line = attempt_lines(chat.locations)[-1]
    new_commits = chat.git("rev-list", f"{head}..HEAD")
    assert ({name: line.get(name) for name in ("kind", "id", "result")}, len(new_commits)) == (
        {"kind": "chat", "id": OWNER_QUESTION, "result": "written: answered"}, 1), line
    assert (chat.git("rev-parse", *line["commits"]), chat.git("rev-parse", written["commit"]), blocks_in_head(chat, written["turn_id"])) == (
        new_commits, new_commits, 1)


def test_chat_turn__when_answered__then_memory_gains_one_block_in_one_commit_and_the_reply_shows_it_as_head_holds_it(cli_chat):
    head = cli_chat.git("rev-parse", "HEAD")[0]
    clock = MovableClock()

    reply = chat_page(cli_chat.app(ScriptedAgent(), clock), clock).send(OWNER_QUESTION, QUESTION, new=True)

    landed_once(cli_chat, head, reply.json())
    shown = reply.json()["conversation"]
    assert (reply.status_code, shown["text"], ANSWER in shown["text"]) == (200, head_text(cli_chat, shown["path"]), True)


def test_chat_turn__when_it_follows_up_without_new__then_one_block_is_appended_to_the_same_file_and_the_record_is_untouched(cli_chat):
    clock = MovableClock()
    page = chat_page(cli_chat.app(ScriptedAgent(), clock), clock)
    first = page.send(OWNER_QUESTION, QUESTION, new=True).json()
    head = cli_chat.git("rev-parse", "HEAD")[0]

    reply = page.send(OWNER_QUESTION, FOLLOW_UP)

    landed_once(cli_chat, head, reply.json())
    shown = reply.json()["conversation"]
    assert (shown["path"], cli_chat.git("diff", "--name-only", head, "HEAD")) == (first["conversation"]["path"], [shown["path"]])
    assert (shown["text"].count(TURN_MARK), FOLLOW_UP in shown["text"], shown["text"]) == (2, True, head_text(cli_chat, shown["path"]))


KILLED_WRITE_STAMP = "20261216T090000Z"
HEAD_MOVED_REASON = commit_stopped_text(OwnerStep(label="conversation", build=lambda: None, planned_from={}),
                                        RuntimeError("git went away"), head_moved=True)


def the_record_moves_away(chat: CliChat) -> None:
    chat.git("rm", "--quiet", f"inbox/helm/{OWNER_QUESTION}.md")
    chat.git("commit", "--quiet", "--no-verify", "-m", "the question moves out of this memory")


def a_killed_write_s_leftover(chat: CliChat) -> None:
    """What a write the runner killed after its block reached the disk leaves: a block file HEAD's record does not name."""
    leftover = chat.memory / "conversations" / OWNER_QUESTION / f"{KILLED_WRITE_STAMP}.md"
    leftover.parent.mkdir(parents=True)
    leftover.write_text("<!-- turn 8c1d4e2f6a0b4c3d9e7f1a2b3c4d5e6f -->\n**Owner** · 2026-12-16T09:00:00Z\n\nA turn whose commit never ran.\n\n")


@pytest.mark.parametrize(("before_the_write", "named"), [
    pytest.param(the_record_moves_away, OWNER_QUESTION, id="the record moved away during the session"),
    pytest.param(a_killed_write_s_leftover, "harness doctor", id="a killed write's leftover on disk"),
])
def test_chat_turn__when_memory_cannot_take_it__then_it_is_reported_not_written_with_the_reply_and_memory_is_unchanged(
    cli_chat, before_the_write: Callable[[CliChat], None], named
):
    heads: list[str] = []

    def at_the_session_s_end() -> None:
        before_the_write(cli_chat)
        heads.append(cli_chat.git("rev-parse", "HEAD")[0])

    clock = MovableClock()
    page = chat_page(cli_chat.app(ScriptedAgent(on_run=at_the_session_s_end), clock), clock)

    reply = page.send(OWNER_QUESTION, QUESTION, new=True)

    problem = reply.json()
    assert (reply.status_code, problem.get("reason"), named in problem.get("detail", ""), problem.get("reply")) == (
        502, "not written", True, ANSWER)
    assert (cli_chat.git("rev-parse", "HEAD"), conversation_files_in_head(cli_chat)) == (heads, [])
    line = attempt_lines(cli_chat.locations)[-1]
    assert problem["detail"].startswith(line["result"])  # the attempts line carries the CLI's reason, as the reply's sentence does


def test_chat_turn__when_the_cli_says_the_turn_may_be_written__then_it_is_not_reported_not_written(cli_chat):
    clock = MovableClock()
    runner = ScriptedConverseRunner(CliResult(status="refused", reason=HEAD_MOVED_REASON))
    page = chat_page(cli_chat.app(ScriptedAgent(), clock, runner), clock)

    reply = page.send(OWNER_QUESTION, QUESTION, new=True)

    assert (reply.status_code, reply.json().get("reason"), attempt_lines(cli_chat.locations)[-1]["result"].startswith("not written")) == (
        200, None, False)
