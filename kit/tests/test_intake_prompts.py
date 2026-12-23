"""Which of intake's messages Claude Code takes as written: every one but the compact command, which has to run."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from claude_agent_sdk import AssistantMessage, Message, SystemMessage

from intake import config
from intake.checkpoint import REQUIRED_SECTIONS
from kit.tests.intake_runs import MEETING_SOURCE, SOURCE, ScriptedClient, item_row, reply, run_intake

PAST_THE_THRESHOLD = {"input_tokens": 900_000}  # of the 1,000,000 the scripted window holds


class FullAfterTheFirstReply(ScriptedClient):
    """The first reply reports a full context, so the run writes a checkpoint and compacts once."""

    async def receive_response(self) -> AsyncIterator[Message]:
        if self.prompts[-1].startswith("/compact"):
            yield SystemMessage(subtype="compact_boundary", data={})
        async for message in super().receive_response():
            if isinstance(message, AssistantMessage) and len(self.prompts) == 1:
                message.usage = PAST_THE_THRESHOLD
            yield message


def test_intake__when_a_run_compacts__then_every_message_but_the_command_is_to_be_taken_as_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(config.SOURCES, SOURCE, MEETING_SOURCE)
    checkpoint = "\n".join(f"## {section}\nThe kiln schedule." for section in REQUIRED_SECTIONS)
    client = FullAfterTheFirstReply([reply(item_row(), cursor="notes.txt"), checkpoint, "", "CURSOR: DONE"])

    exit_code = run_intake(tmp_path / "run", client)

    assert exit_code == 0
    assert [prompt.startswith("/compact") for prompt in client.prompts] == [False, False, True, False, False], client.prompts
    assert client.marked == [True, True, False, True, True]
    # The command goes out unmarked, so it holds nothing the model wrote; the next message carries the cursor.
    assert "notes.txt" not in client.prompts[2] and "notes.txt" in client.prompts[3]
