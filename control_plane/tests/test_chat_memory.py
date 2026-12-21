"""A chat turn written by the real `harness owner converse`, from a project whose harness is a copy of this tree: what memory holds
after a turn that answered, stopped, failed, was retried, or could not be written. These tests run once the harness CLI half has merged."""

from __future__ import annotations

from typing import Any

from control_plane.tests.chat_runs import ANSWER, QUESTION, CliChat, ScriptedAgent, blocks_in_head, chat_page, cli_chat, head_text  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.owner_memory import OWNER_QUESTION
from control_plane.tests.owner_runs import MovableClock, attempt_lines

FOLLOW_UP = "And the unpaid ones?"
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
