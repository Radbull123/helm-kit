"""The chat's session on the project owner's own Claude login: options that hold it to no tool, no MCP server, no settings and a
config folder of its own, and the one turn it runs through the Agent SDK."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Protocol

from claude_agent_sdk import AssistantMessage, CLIConnectionError, ClaudeAgentOptions, Message, SystemMessage, TextBlock

from harness_control_plane.models import FrozenModel
from harness_control_plane.services.chat_port import NO_ANSWER_IN_TIME, ChatOutcome, TurnInput

CHAT_MODEL = "claude-sonnet-5-5"
CHAT_EFFORT = "medium"
WORK_FOLDER = "work"
CONFIG_DIR_VARIABLE = "CLAUDE_CONFIG_DIR"
ROLE_TEXT = Path(__file__).with_name("prompt.md")
INIT_SUBTYPE = "init"
NO_CONVERSATION_YET = "(none yet)"
DRAIN_SECONDS = 5.0


def chat_options(chat_claude_dir: Path, system_prompt: str) -> ClaudeAgentOptions:
    """Endpoint-managed policy still loads whatever these say; a turn whose `init` lists a tool is failed when it is read."""
    return ClaudeAgentOptions(model=CHAT_MODEL, effort=CHAT_EFFORT, tools=[], mcp_servers={}, strict_mcp_config=True,
                              setting_sources=[], permission_mode="dontAsk", system_prompt=system_prompt,
                              env={CONFIG_DIR_VARIABLE: str(chat_claude_dir)}, cwd=str(chat_claude_dir / WORK_FOLDER))


def system_prompt(entry_md: Path) -> str:
    """The chat's role, then what Helm knows: harness/ENTRY.md, as every agent session of the project reads it."""
    return f"{ROLE_TEXT.read_text(encoding='utf-8')}\n\n{entry_md.read_text(encoding='utf-8')}"


class ChatClient(Protocol):
    """The part of ClaudeSDKClient one turn uses."""

    async def connect(self) -> None: ...

    async def query(self, prompt: str) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...

    async def interrupt(self) -> None: ...

    async def disconnect(self) -> None: ...


ChatClientFactory = Callable[[ClaudeAgentOptions], ChatClient]


class TurnEnding(FrozenModel):
    """How the session ended a turn, and the tools its `init` message offered it, which the worker's log keeps."""

    outcome: ChatOutcome
    offered_tools: list[str] = []


def user_message(turn: TurnInput) -> str:
    """The stable parts first, so prompt caching reuses the record and the earlier turns from one turn to the next."""
    return (f"The record:\n\n{turn.record_text}\n\nThe conversation so far:\n\n{turn.conversation_text or NO_CONVERSATION_YET}\n\n"
            f"The owner now says:\n\n{turn.owner_text}")


async def collected(client: ChatClient) -> TurnEnding:
    texts: list[str] = []
    offered: list[str] = []
    async for message in client.receive_response():
        if isinstance(message, SystemMessage) and message.subtype == INIT_SUBTYPE:
            offered = list(message.data.get("tools") or [])
        elif isinstance(message, AssistantMessage):
            texts += [block.text for block in message.content if isinstance(block, TextBlock)]
    return TurnEnding(outcome=ChatOutcome(status="answered", text="".join(texts)), offered_tools=offered)


async def drained(client: ChatClient) -> None:
    """After a deadline the session is interrupted and its stream read, for at most DRAIN_SECONDS; an interrupt the SDK fails on is not a crash."""
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(DRAIN_SECONDS):
            with contextlib.suppress(Exception):  # the SDK's control reply timeout is a plain Exception
                await client.interrupt()
            with contextlib.suppress(CLIConnectionError):  # a connect the deadline cancelled leaves no stream to read
                async for _message in client.receive_response():
                    pass


async def run_turn(client_factory: ChatClientFactory, options: ClaudeAgentOptions, turn: TurnInput, deadline_seconds: float) -> TurnEnding:
    """A fresh client per turn and no session resumed, so the session can never hold a turn memory does not. The deadline covers connect too."""
    client = client_factory(options)
    try:
        try:
            async with asyncio.timeout(deadline_seconds):
                await client.connect()
                await client.query(user_message(turn))
                return await collected(client)
        except TimeoutError:
            await drained(client)
            return TurnEnding(outcome=ChatOutcome(status="stopped", reason=NO_ANSWER_IN_TIME))
    finally:
        await client.disconnect()
