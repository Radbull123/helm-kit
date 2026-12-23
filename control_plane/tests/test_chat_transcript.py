"""The turn block and the conversation's title as the pane renders them, and a conversation file read back as messages: pure text, so
each rule is asked of the function alone."""

from __future__ import annotations

import pytest

from harness_control_plane.chat.transcript import TurnRecord, messages_of, render_block, title_of
from harness_control_plane.services.chat_port import ChatMessage, ChatOutcome

TURN_ID = "3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7"
ASKED_AT, ENDED_AT = "2026-12-16T10:02:11Z", "2026-12-16T10:02:30Z"
# The limits and the mark, written out so a changed constant in the code goes red here.
BLOCK_LIMIT = 65_536
CUT_MARK = "[reply cut]"
TITLE_LIMIT = 120
EMAIL = "mira.example@example.test"  # invented
EMAIL_LABEL = "[email]"
QUESTION = "Which record is this?"
FOUR_BYTE_TEXT = "😀" * 2000  # the most a form takes, at four bytes a character
LONG_REPLY_CHARACTERS = 20_000  # four-byte characters: 80 000 bytes, past the block limit
FOUR_BYTE_WIDTH = 4
LINE_SEPARATOR = "\u2028"  # ends a line for str.splitlines, though it is not "\n"; a title must stop there too


def turn(owner_text: str, reply: str) -> TurnRecord:
    return TurnRecord(turn_id=TURN_ID, owner_text=owner_text, asked_at=ASKED_AT, ended_at=ENDED_AT,
                      outcome=ChatOutcome(status="answered", text=reply))


def room_for_a_whole_reply(owner_text: str) -> int:
    """The bytes a reply may take before its block passes the limit: what a block with an empty reply leaves over."""
    return BLOCK_LIMIT - len(render_block(turn(owner_text, "")))


def reply_of_a_whole_block(owner_text: str) -> str:
    return "!" * room_for_a_whole_reply(owner_text)


def room_beside_the_mark(owner_text: str) -> int:
    """The bytes a cut reply keeps: what is left once the mark is in the block."""
    return room_for_a_whole_reply(owner_text) - len(f"\n{CUT_MARK}")


def reply_with_an_address_across_the_cut(owner_text: str) -> str:
    """Scrubbed, the reply is one byte too long, so it is cut after its [email]; cut before scrubbing, the cut would split the address."""
    before = room_beside_the_mark(owner_text) - 10
    return " " * before + EMAIL + " " * (room_for_a_whole_reply(owner_text) - before - len(EMAIL_LABEL) + 1)


def long_reply(owner_text: str) -> str:
    """Four-byte characters, with room for a whole number of them ruled out, so the byte cut lands inside one."""
    assert room_beside_the_mark(owner_text) % FOUR_BYTE_WIDTH != 0, "the cut must fall inside a character"
    return "😀" * LONG_REPLY_CHARACTERS


@pytest.mark.parametrize(("owner_text", "reply_for", "cut", "kept", "never"), [
    pytest.param(QUESTION, reply_of_a_whole_block, False, [], [], id="a block of exactly the limit"),
    pytest.param(QUESTION, reply_with_an_address_across_the_cut, True, [EMAIL_LABEL], ["mira"], id="one byte more, an address across the cut"),
    pytest.param(FOUR_BYTE_TEXT, long_reply, True, [FOUR_BYTE_TEXT], [], id="2000 four-byte characters of owner text and a long reply"),
])
def test_turn_block__when_the_reply_would_pass_the_block_limit__then_it_is_scrubbed_then_cut_to_fit_and_marked(
    owner_text, reply_for, cut, kept, never
):
    reply = reply_for(owner_text)

    block = render_block(turn(owner_text, reply)).decode("utf-8")

    assert len(block.encode("utf-8")) <= BLOCK_LIMIT
    assert (CUT_MARK in block, block.startswith(f"<!-- turn {TURN_ID} -->\n")) == (cut, True)
    assert all(text in block for text in kept) and not any(text in block for text in never)
    assert cut or reply in block


@pytest.mark.parametrize(("owner_text", "title"), [
    pytest.param("Call +380 44 123 4567 about it\nand then the rest", "Call [phone] about it", id="a phone number on the first line"),
    pytest.param("w" * 200 + "\nsecond line", "w" * TITLE_LIMIT, id="a first line past the limit"),
    pytest.param(f"Invoices by email?{LINE_SEPARATOR}And the rest", "Invoices by email?", id="a first line ended by a line separator"),
])
def test_conversation_title__when_taken_from_the_owner_s_first_text__then_it_is_the_first_line_scrubbed_and_cut_to_120_characters(
    owner_text, title
):
    assert title_of(owner_text) == title


SECOND_QUESTION = "And the unpaid ones?"
REPLY = "It is the question about invoices."
FAILED_SENTENCE = "the chat session could not run; tell Helm"
FAILED_TURN = TurnRecord(turn_id=TURN_ID, owner_text=SECOND_QUESTION, asked_at=ASKED_AT, ended_at=ENDED_AT,
                         outcome=ChatOutcome(status="failed", reason=FAILED_SENTENCE))
STOPPED_SENTENCE = "the chat session took too long; ask again"
STOPPED_TURN = TurnRecord(turn_id=TURN_ID, owner_text=QUESTION, asked_at=ASKED_AT, ended_at=ENDED_AT,
                          outcome=ChatOutcome(status="stopped", reason=STOPPED_SENTENCE))
PANE_FILE = b"".join(render_block(record) for record in (turn(QUESTION, REPLY), FAILED_TURN, STOPPED_TURN,
                                                         turn(QUESTION, "!" * BLOCK_LIMIT))).decode("utf-8")
CUT_REPLY = "!" * room_beside_the_mark(QUESTION) + f"\n{CUT_MARK}"
FILE_HEAD = "---\nabout: Q-billing-9101\nabout_rec_tag: rec:4e9a21ef\nsource: chat\n---\n# Q-billing-9101 · Shall we email invoices?\n\n"
HAND_FILE = f"{FILE_HEAD}**Owner** · {ASKED_AT}\n\nFirst line.\n\nSecond paragraph.\n\n**Session** · {ENDED_AT}\n\n{REPLY}\n"
BLOCK = f"<!-- turn {TURN_ID} -->\n**Owner** · {ASKED_AT}\n\nq1\n\n**Session** · {ENDED_AT} · answered\n\na1\n\n"
EDITED_MARK_FILE = f"{BLOCK}<!-- turn xyz -->\n**Owner** · {ASKED_AT}\n\nq2\n\n"
DAMAGED_HEAD_FILE = f"{BLOCK}<!-- turn xyz -->\n**Owner**, later\n\nq2\n"


@pytest.mark.parametrize(("text", "said"), [
    pytest.param(PANE_FILE, [("owner", QUESTION), ("session", REPLY), ("owner", SECOND_QUESTION), ("session", FAILED_SENTENCE),
                             ("owner", QUESTION), ("session", STOPPED_SENTENCE), ("owner", QUESTION), ("session", CUT_REPLY)],
                 id="the pane's own blocks, one failed, one stopped and one cut"),
    pytest.param(HAND_FILE, [("owner", "First line.\n\nSecond paragraph."), ("session", REPLY)], id="a file written by hand, with front matter"),
    pytest.param(EDITED_MARK_FILE, [("owner", "q1"), ("session", "a1"), ("owner", "q2")], id="a turn's mark edited by hand"),
    pytest.param(DAMAGED_HEAD_FILE, [("owner", "q1"), ("session", "a1\n\n<!-- turn xyz -->\n**Owner**, later\n\nq2")], id="an Owner line edited by hand"),
    pytest.param(f"{FILE_HEAD}Notes.\n", [], id="no Owner or Session line at all"),
])
def test_conversation_file__when_read_for_the_panel__then_it_is_each_side_s_words_in_order_and_nothing_else(text, said):
    assert messages_of(text) == [ChatMessage(author=author, text=words) for author, words in said]
