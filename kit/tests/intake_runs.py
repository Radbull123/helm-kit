"""What the intake tests share: a made-up connector source, and a scripted stand-in for the Claude Code session.

The stand-in enters by `IntakeSession`'s own `client_factory` seam. It replays replies and keeps the options it was
given, so a test can call the run's real hooks with what Claude Code hands them.
"""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import AsyncIterable, AsyncIterator
from datetime import date
from pathlib import Path
from typing import Any

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, Message, ResultMessage, TextBlock

from intake.config import KIND_MCP, SourceProfile
from intake.runner import IntakeSession, RunSettings

SOURCE = "postbox"
SERVER = "claude.ai Postbox"
TOOL_PREFIX = "mcp__postbox__"
DAY = date(2026, 1, 15)
MAIL_SOURCE = SourceProfile(
    kind=KIND_MCP,
    fetch_hint="Read the day's letters.",
    server_name=SERVER,
    tool_prefix=TOOL_PREFIX,
    read_tools=("get_thread", "get_message"),
    attachment_tool="get_message",
    attachment_reader="raw_mime",
)
MEETING_SOURCE = SourceProfile(
    kind=KIND_MCP,
    fetch_hint="Read the day's calls.",
    server_name=SERVER,
    tool_prefix=TOOL_PREFIX,
    read_tools=("get_thread",),
)


def item_row(**changed: object) -> dict[str, object]:
    return {
        "source": SOURCE, "source_ref": "letter-1", "when": "2026-01-15T09:00:00Z", "who": "Anna", "type": "knowledge",
        "module_guess": None, "quote": "the kiln opens at noon", "summary": "The kiln opens at noon.",
        "confidence": "high", **changed,
    }


def reply(*rows: dict[str, object], cursor: str | None = "DONE") -> str:
    body = "\n".join(json.dumps(row) for row in rows)
    return f"```jsonl\n{body}\n```" + (f"\nCURSOR: {cursor}" if cursor else "")


class ScriptedClient:
    """Answers each prompt with the next reply; a prompt past the script's end gets an empty finished one."""

    def __init__(self, replies: list[str]) -> None:
        self.replies = list(replies)
        self.prompts: list[str] = []
        self.marked: list[bool] = []  # whether each prompt is to be taken as written
        self.options: ClaudeAgentOptions | None = None
        self.profiles: list[str | None] = []  # the CLAUDE_CONFIG_DIR each session would inherit

    def __call__(self, options: ClaudeAgentOptions) -> ScriptedClient:
        self.options = options
        self.profiles.append(os.environ.get("CLAUDE_CONFIG_DIR"))
        return self

    async def connect(self) -> None: ...

    async def disconnect(self) -> None: ...

    async def get_mcp_status(self) -> dict[str, Any]:
        return {"mcpServers": [{"name": SERVER, "status": "connected"}]}

    async def get_context_usage(self) -> dict[str, Any]:
        return {"maxTokens": 1_000_000}

    async def query(self, prompt: str | AsyncIterable[dict[str, Any]]) -> None:
        if isinstance(prompt, str):
            self.prompts.append(prompt)
            self.marked.append(False)
            return
        async for message in prompt:
            self.prompts.append(message["message"]["content"])
            self.marked.append(message.get("client_composed") is True)

    async def receive_response(self) -> AsyncIterator[Message]:
        text = self.replies.pop(0) if self.replies else "CURSOR: DONE"
        yield AssistantMessage(content=[TextBlock(text=text)], model="scripted", message_id=f"m{len(self.prompts)}")
        yield ResultMessage(
            subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1, session_id="scripted"
        )


def intake_session(run_folder: Path, client: ScriptedClient) -> IntakeSession:
    settings = RunSettings(source=SOURCE, days=[DAY], request=None, module=None, source_dir=run_folder)
    return IntakeSession(settings, client)


def run_intake(run_folder: Path, client: ScriptedClient) -> int:
    return asyncio.run(intake_session(run_folder, client).run())
