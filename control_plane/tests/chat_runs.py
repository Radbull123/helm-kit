"""What the chat's tests share: the real app over a real memory with the chat turned on or left off, the owner's page that reads the
chat and sends turns, and a scripted session agent. The agent stands above the queue and the worker, which test_chat_worker.py crosses."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic import ConfigDict

from control_plane.tests.control_plane_runs import PUBLIC_PORT, REPOSITORY_ROOT
from control_plane.tests.owner_memory import OWNER_QUESTION
from control_plane.tests.owner_runs import HOLD_SECONDS, OWNER_API, OWNER_HOST, MovableClock, OwnerLogin, log_in, owner_client, post_form
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.main import create_app
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import OwnerAction
from harness_control_plane.services.chat_port import ChatAgent, ChatOutcome, TurnInput
from harness_control_plane.services.owner_port import CliRecord, CliResult, ConverseCall, OwnerRunner
from harness_control_plane.settings import WebSettings
from kit.tests.helm_kit_runs import git_lines

CHAT_API = f"{OWNER_API}/chat"
SETTINGS_FILE = "harness-web.json"
READ_ON_EVERY_REQUEST = 0
QUESTION = "Which record is this?"
ANSWER = "It is the question about sending invoices by email."
UNKNOWN_RECORD = "Q-billing-9999"  # in the fixture range, and in no memory
NOT_FOUND = {"type": "about:blank", "title": "Not Found", "status": 404}


def turn_on(locations: ProjectLocations) -> Path:
    """The settings file harness web reads, holding the line that turns the chat on."""
    settings_file = locations.state_dir / SETTINGS_FILE
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(json.dumps({"chat": "on"}) + "\n")
    return settings_file


class ScriptedAgent:
    """Stands in for the host worker above the queue: answers each turn as scripted and keeps what it was given. A held agent
    answers only once the test lets it go; unreleased after HOLD_SECONDS, it raises, so the test fails instead of hanging."""

    def __init__(self, outcome: ChatOutcome | None = None, alive: bool = True, held: bool = False,
                 on_run: Callable[[], None] = lambda: None) -> None:
        self.outcome = outcome if outcome is not None else ChatOutcome(status="answered", text=ANSWER)
        self.is_alive = alive
        self.on_run = on_run
        self.turns: list[TurnInput] = []
        self.started = threading.Event()
        self.release = threading.Event()
        if not held:
            self.release.set()

    async def run(self, turn: TurnInput) -> ChatOutcome:
        self.turns.append(turn)
        self.started.set()
        if not self.release.is_set() and not await asyncio.to_thread(self.release.wait, HOLD_SECONDS):
            raise TimeoutError("the test never let the held turn go")
        self.on_run()
        return self.outcome

    async def alive(self) -> bool:
        return self.is_alive


def chat_app(locations: ProjectLocations, agent: ChatAgent, runner: OwnerRunner | None = None, clock: Callable[[], float] = time.time,
             harness_root: Path = REPOSITORY_ROOT) -> FastAPI:
    """The real app over a real memory at a public port nothing binds, with the chat's agent the test gives it."""
    settings = WebSettings(project=locations, port=PUBLIC_PORT, refresh_seconds=READ_ON_EVERY_REQUEST)
    return create_app(settings, layout=HarnessLayout(root=harness_root), runner=runner, clock=clock, chat_agent=agent)


class ChatPage(FrozenModel):
    """The owner's page on the chat: the app's client, the login it unlocked, and the two calls the panel makes."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    client: TestClient
    login: OwnerLogin

    def read(self, record_id: str | None, headers: dict[str, str] | None = None) -> Response:
        """None asks the bare read, which the panel makes before a record is bound."""
        path = CHAT_API if record_id is None else f"{CHAT_API}/{record_id}"
        return self.client.get(path, headers={"Host": OWNER_HOST, **self.login.headers(), **(headers or {})})

    def send(self, record_id: str, text: str, new: bool = False, headers: dict[str, str] | None = None, csrf: str | None = None,
             extra_fields: dict[str, str] | None = None) -> Response:
        """extra_fields are sent beside the turn's own, as a page that is not the panel might."""
        fields = {"csrf": self.login.csrf if csrf is None else csrf, "text": text, **({"new": "1"} if new else {}), **(extra_fields or {})}
        return post_form(self.client, f"{CHAT_API}/{record_id}/turns", fields, {**self.login.headers(), **(headers or {})})


def chat_page(app: FastAPI, clock: MovableClock) -> ChatPage:
    client = owner_client(app)
    return ChatPage(client=client, login=log_in(client, clock.now))


WRITTEN_TURN = CliResult(status="written", commits=["c0ffee1"], records=[CliRecord(step="converse", id="Q-billing-9101", commit="c0ffee1")])


class SeenConverse(FrozenModel):
    """One `harness owner converse` call as the pane made it: the signed arguments and the block it sent on stdin."""

    call: ConverseCall
    body: bytes


class ScriptedConverseRunner:
    """Stands in for `harness owner converse` above CliRunner: keeps each call with its block and answers as scripted. A held runner
    answers only once the test lets it go. test_chat_memory.py crosses the real CLI."""

    def __init__(self, answer: CliResult = WRITTEN_TURN, held: bool = False) -> None:
        self.answer = answer
        self.calls: list[SeenConverse] = []
        self.write_started = threading.Event()
        self.release = threading.Event()
        if not held:
            self.release.set()

    async def run(self, action: OwnerAction | ConverseCall, dry_run: bool, body: bytes = b"") -> CliResult:
        if not isinstance(action, ConverseCall):
            raise TypeError("the chat runs harness owner converse and nothing else")
        self.calls.append(SeenConverse(call=action, body=body))
        self.write_started.set()
        if not self.release.is_set() and not await asyncio.to_thread(self.release.wait, HOLD_SECONDS):
            raise TimeoutError("the test never let the held write go")
        return self.answer

    async def finish_writes(self) -> None:
        """A scripted write leaves no child to wait for."""


def memory_head(locations: ProjectLocations, environ: dict[str, str]) -> str:
    return git_lines(locations.memory_dir, environ, "rev-parse", "HEAD")[0]


EARLIER_STAMP = "20261215T090000Z"
EARLIER_CONVERSATION = (f"# {OWNER_QUESTION} · Shall we email invoices?\n\n<!-- turn 8c1d4e2f6a0b4c3d9e7f1a2b3c4d5e6f -->\n"
                        "**Owner** · 2026-12-15T09:00:00Z\n\nShall we email invoices?\n\n"
                        "**Session** · 2026-12-15T09:00:20Z · answered\n\nOnly the paid ones.\n\n")


def commit_memory_file(locations: ProjectLocations, environ: dict[str, str], relative_path: str, text: str, message: str) -> Path:
    """A file written into memory and committed, so HEAD holds what the test put there."""
    path = locations.memory_dir / relative_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    git_lines(locations.memory_dir, environ, "add", "--all")
    git_lines(locations.memory_dir, environ, "commit", "--quiet", "-m", message)
    return path


def commit_conversation(locations: ProjectLocations, environ: dict[str, str], record_id: str, stamp: str, text: str) -> Path:
    """A conversation file committed to memory, where converse keeps one."""
    return commit_memory_file(locations, environ, f"conversations/{record_id}/{stamp}.md", text, f"{record_id} conversation {stamp}")
