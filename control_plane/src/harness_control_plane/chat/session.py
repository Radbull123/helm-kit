"""The chat's session on the login of the project's first Claude profile: options that let none of that profile's hooks, plugins, MCP
servers, instructions or memory in and leave no transcript in it, and the one turn it runs through the Agent SDK."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shlex
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Protocol

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, Message, ResultMessage, SystemMessage, TextBlock

from harness_control_plane.memory.redact import scrub
from harness_control_plane.models import FrozenModel
from harness_control_plane.services.chat_port import DRAIN_SECONDS, NO_ANSWER_IN_TIME, ChatOutcome, TurnInput

CHAT_MODEL = "claude-sonnet-5-5"
CHAT_EFFORT = "medium"
CONFIG_DIR_VARIABLE = "CLAUDE_CONFIG_DIR"
ROLE_TEXT = Path(__file__).with_name("prompt.md")
# The rules are named here because the session loads no settings, and so not the project's `.claude/rules`.
GUIDE_FILES = ("ENTRY.md", "core/rules/helm-kit.md")
INIT_SUBTYPE = "init"
NO_CONVERSATION_YET = "(none yet)"
DEFAULT_PROFILE = "~/.claude"
LOGIN_FAILED = "the Claude login of the profile {profile} is missing or expired; in a terminal run {command}, then send again"
SESSION_SETTINGS = {"crossSessionInbound": "refuse"}  # else the owner's other sessions can write into a turn
# No transcript, because the relay check reads the profile's for the owner's typed words. Safe mode, because setting_sources=[]
# still lets the profile's memory in, and the env map of its .claude.json can undo the setting that stops it.
SESSION_FLAGS = {"no-session-persistence": None, "safe-mode": None}
COULD_NOT_RUN = "the chat session could not run; tell Helm"
TOOLS_OFFERED = "the chat session was offered tools it must not have; tell Helm"
MODEL_ERROR = "the model ended the turn with an error; send again"
SUCCESS = "success"
AUTHENTICATION_FAILED = "authentication_failed"
LOGIN_STATUSES = frozenset({401, 403})


def chat_options(work_folder: Path, system_prompt: str) -> ClaudeAgentOptions:
    """Endpoint-managed policy still loads whatever these say; a turn whose `init` lists a tool is failed when it is read. The
    profile is not named here: the session inherits CLAUDE_CONFIG_DIR, set or absent, from the worker."""
    return ClaudeAgentOptions(model=CHAT_MODEL, effort=CHAT_EFFORT, tools=[], mcp_servers={}, strict_mcp_config=True,
                              setting_sources=[], settings=json.dumps(SESSION_SETTINGS), extra_args=SESSION_FLAGS,
                              permission_mode="dontAsk", system_prompt=system_prompt, cwd=str(work_folder))


def login_sentence() -> str:
    """Names the profile the session inherited and the command that logs in to it from any terminal; ~ keeps the home folder's
    path out of memory."""
    folder = os.environ.get(CONFIG_DIR_VARIABLE)
    if not folder:
        return LOGIN_FAILED.format(profile=DEFAULT_PROFILE, command=f"env -u {CONFIG_DIR_VARIABLE} claude auth login")
    home = Path.home()
    in_home = Path(folder).is_relative_to(home)
    profile = f"~/{shlex.quote(str(Path(folder).relative_to(home)))}" if in_home else shlex.quote(folder)
    return LOGIN_FAILED.format(profile=profile, command=f"{CONFIG_DIR_VARIABLE}={profile} claude auth login")


def system_prompt(harness_root: Path) -> str:
    """The chat's role, then what Helm knows, scrubbed like the record, the conversation and the owner's words."""
    files = (ROLE_TEXT, *(harness_root / guide_file for guide_file in GUIDE_FILES))
    return scrub("\n\n".join(file.read_text(encoding="utf-8") for file in files))


class ChatClient(Protocol):
    """The part of ClaudeSDKClient one turn uses."""

    async def connect(self) -> None: ...

    async def get_server_info(self) -> dict[str, Any] | None: ...

    async def query(self, prompt: str) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...

    async def interrupt(self) -> None: ...

    async def disconnect(self) -> None: ...


ChatClientFactory = Callable[[ClaudeAgentOptions], ChatClient]


class TurnEnding(FrozenModel):
    """How the session ended a turn, and the tools its `init` message offered it, which the worker's log keeps."""

    outcome: ChatOutcome
    offered_tools: list[str] = []


def at_signs_escaped(text: str) -> str:
    """Claude Code opens a file named with `@`, but not after a backslash, which is how Markdown writes a plain `@`."""
    return text.replace("@", "\\@")


def user_message(turn: TurnInput) -> str:
    """The stable parts first, so prompt caching reuses the record and the earlier turns from one turn to the next. Only the owner's
    own message names files."""
    return (f"The record:\n\n{at_signs_escaped(turn.record_text)}\n\n"
            f"The conversation so far:\n\n{at_signs_escaped(turn.conversation_text) or NO_CONVERSATION_YET}\n\n"
            f"The owner now says:\n\n{turn.owner_text}")


def failed(sentence: str, offered: list[str]) -> TurnEnding:
    return TurnEnding(outcome=ChatOutcome(status="failed", reason=sentence), offered_tools=offered)


def ended(result: ResultMessage, text: str, login_failed: bool, offered: list[str] | None) -> TurnEnding:
    """A turn whose tools no `init` listed is not answered: nothing shows the session had none."""
    tools = offered or []
    if login_failed or result.api_error_status in LOGIN_STATUSES:
        return failed(login_sentence(), tools)
    if result.is_error or result.subtype != SUCCESS:
        return failed(MODEL_ERROR, tools)
    if offered is None:
        return failed(COULD_NOT_RUN, tools)
    return TurnEnding(outcome=ChatOutcome(status="answered", text=text or result.result or ""), offered_tools=offered)


async def collected(client: ChatClient) -> TurnEnding:
    """The `init` check detects a tool an endpoint policy or an SDK change offered and keeps that turn's answer out of memory; it
    cannot stop a tool the CLI ran before `init` was read."""
    texts: list[str] = []
    offered: list[str] | None = None  # until an `init` lists the session's tools
    login_failed = False
    async for message in client.receive_response():
        if isinstance(message, SystemMessage) and message.subtype == INIT_SUBTYPE:
            listed = message.data.get("tools")
            offered = list(listed) if isinstance(listed, list) else None
            if offered:
                return failed(TOOLS_OFFERED, offered)
        elif isinstance(message, AssistantMessage):
            login_failed = login_failed or message.error == AUTHENTICATION_FAILED
            texts += [block.text for block in message.content if isinstance(block, TextBlock)]
        elif isinstance(message, ResultMessage):
            return ended(message, "".join(texts), login_failed, offered)
    return failed(COULD_NOT_RUN, offered or [])


async def drained(client: ChatClient) -> None:
    """After a deadline the session is interrupted and its stream read, for at most DRAIN_SECONDS; an interrupt the SDK fails on is not a crash."""
    with contextlib.suppress(TimeoutError):
        async with asyncio.timeout(DRAIN_SECONDS):
            with contextlib.suppress(Exception):  # the SDK's control reply timeout is a plain Exception
                await client.interrupt()
            with contextlib.suppress(Exception):  # a connect the deadline cancelled, or an error message, leaves nothing to read
                async for _message in client.receive_response():
                    pass


async def has_login(client: ChatClient) -> bool:
    """Read before the prompt is sent: the CLI names a subscription only when the turn would run on the Claude login, and not on a
    key, a token or a cloud account the profile holds."""
    account = (await client.get_server_info() or {}).get("account") or {}
    return bool(account.get("subscriptionType"))


async def run_turn(client_factory: ChatClientFactory, options: ClaudeAgentOptions, turn: TurnInput, deadline_seconds: float) -> TurnEnding:
    """A fresh client per turn and no session resumed, so the session can never hold a turn memory does not. The deadline covers connect too."""
    client = client_factory(options)
    try:
        try:
            async with asyncio.timeout(deadline_seconds):
                await client.connect()
                if not await has_login(client):
                    return failed(login_sentence(), [])
                await client.query(user_message(turn))
                return await collected(client)
        except TimeoutError:
            await drained(client)
            return TurnEnding(outcome=ChatOutcome(status="stopped", reason=NO_ANSWER_IN_TIME))
        except asyncio.CancelledError:
            await drained(client)  # without the interrupt the model writes on until the SDK gives up on its CLI, 5 seconds later
            raise
    finally:
        with contextlib.suppress(Exception):  # nothing a disconnect raises changes how the turn ended
            await client.disconnect()
