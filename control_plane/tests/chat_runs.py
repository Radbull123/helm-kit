"""What the chat's tests share: the real app over a real memory, the owner's page that starts the chat, reads it and sends turns, and a
scripted session agent. The agent stands above the queue and the worker, which test_chat_worker.py crosses."""

from __future__ import annotations

import asyncio
import contextlib
import json
import shlex
import shutil
import threading
import time
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import AssistantMessage, CLIConnectionError, ClaudeAgentOptions, Message, ResultMessage, SystemMessage, TextBlock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from httpx2 import Response
from pydantic import ConfigDict

from control_plane.tests.control_plane_runs import (MEMORY_FOLDER, PUBLIC_PORT, REPOSITORY_ROOT, TEST_OWNER_KEY, control_plane_project,
                                                    memory_locations)
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION
from control_plane.tests.owner_runs import HOLD_SECONDS, OWNER_API, OWNER_HOST, MovableClock, OwnerLogin, log_in, owner_client, post_form
from harness_control_plane.chat.queue import QUEUE_FOLDER
from harness_control_plane.chat.session import CHAT_MODEL, ChatClient, chat_options
from harness_control_plane.chat.worker import WORKER_DEADLINE_SECONDS, serve
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.main import create_app
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import OwnerAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import CLI_TIMEOUT_SECONDS, CliRunner
from harness_control_plane.services.chat_port import ChatAgent, ChatOutcome, TurnInput
from harness_control_plane.services.owner_port import CliRecord, CliResult, ConverseCall, OwnerRunner
from harness_control_plane.settings import WebSettings
from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, git_lines

CHAT_API = f"{OWNER_API}/chat"
SETTINGS_FILE = "harness-web.json"
READ_ON_EVERY_REQUEST = 0
QUESTION = "Which record is this?"
FOLLOW_UP = "And the unpaid ones?"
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

    def __init__(self, outcome: ChatOutcome | None = None, worker_id: str | None = "4242", held: bool = False,
                 on_run: Callable[[], None] = lambda: None) -> None:
        self.outcome = outcome if outcome is not None else ChatOutcome(status="answered", text=ANSWER)
        self.worker_id = worker_id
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

    async def worker(self) -> str | None:
        return self.worker_id


def chat_app(locations: ProjectLocations, agent: ChatAgent, runner: OwnerRunner | None = None, clock: Callable[[], float] = time.time,
             harness_root: Path = REPOSITORY_ROOT) -> FastAPI:
    """The real app over a real memory at a public port nothing binds, with the chat's agent the test gives it."""
    settings = WebSettings(project=locations, port=PUBLIC_PORT, refresh_seconds=READ_ON_EVERY_REQUEST)
    return create_app(settings, layout=HarnessLayout(root=harness_root), runner=runner, clock=clock, chat_agent=agent)


class ChatPage(FrozenModel):
    """The owner's page on the chat: the app's client, the login it unlocked, and the calls the panel makes."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    client: TestClient
    login: OwnerLogin

    def read(self, record_id: str | None, headers: dict[str, str] | None = None) -> Response:
        """None asks the bare read, which the panel makes before a record is bound."""
        path = CHAT_API if record_id is None else f"{CHAT_API}/{record_id}"
        return self.client.get(path, headers={"Host": OWNER_HOST, **self.login.headers(), **(headers or {})})

    def press(self, button: str, record_id: str = OWNER_QUESTION, csrf: str | None = None) -> Response:
        """Start or Finish, `start` or `finish` in the route."""
        return post_form(self.client, f"{CHAT_API}/{record_id}/{button}", {"csrf": self.login.csrf if csrf is None else csrf}, self.login.headers())

    def send(self, record_id: str, text: str, headers: dict[str, str] | None = None, csrf: str | None = None,
             extra_fields: dict[str, str] | None = None) -> Response:
        """extra_fields are sent beside the turn's own, as a page that is not the panel might."""
        fields = {"csrf": self.login.csrf if csrf is None else csrf, "text": text, **(extra_fields or {})}
        return post_form(self.client, f"{CHAT_API}/{record_id}/turns", fields, {**self.login.headers(), **(headers or {})})


def chat_page(app: FastAPI, clock: MovableClock, start: str | None = OWNER_QUESTION) -> ChatPage:
    """The owner's page after Start on that record; None leaves the chat not open."""
    client = owner_client(app)
    page = ChatPage(client=client, login=log_in(client, clock.now))
    if start is not None:
        started = page.press("start", start)
        assert started.status_code == 200, started.text
    return page


WRITTEN_TURN = CliResult(status="written", commits=["c0ffee1"], records=[CliRecord(step="converse", id="Q-billing-9101", commit="c0ffee1")])


class SeenConverse(FrozenModel):
    """One `harness owner converse` call as the pane made it: the signed arguments and the block it sent on stdin."""

    call: ConverseCall
    body: bytes


class ScriptedConverseRunner:
    """Stands in for `harness owner converse` above CliRunner: keeps each call with its block and answers as scripted. A held runner
    answers only once the test lets it go. test_chat_memory.py crosses the real CLI."""

    def __init__(self, answer: CliResult = WRITTEN_TURN, held: bool = False, then: CliResult | None = None) -> None:
        """`then`, when given, answers every call after the first."""
        self.answer = answer
        self.then = then
        self.calls: list[SeenConverse] = []
        self.write_started = threading.Event()
        self.release = threading.Event()
        if not held:
            self.release.set()

    async def run(self, action: OwnerAction | ConverseCall, dry_run: bool, body: bytes = b"") -> CliResult:
        if not isinstance(action, ConverseCall):
            raise TypeError("the chat runs harness owner converse and nothing else")
        answer = self.answer if self.then is None or not self.calls else self.then
        self.calls.append(SeenConverse(call=action, body=body))
        self.write_started.set()
        if not self.release.is_set() and not await asyncio.to_thread(self.release.wait, HOLD_SECONDS):
            raise TimeoutError("the test never let the held write go")
        return answer

    async def finish_writes(self) -> None:
        """A scripted write leaves no child to wait for."""


def memory_head(locations: ProjectLocations, environ: dict[str, str]) -> str:
    return git_lines(locations.memory_dir, environ, "rev-parse", "HEAD")[0]


EARLIER_STAMP = "20261215T090000Z"
EARLIER_CONVERSATION = (f"# {OWNER_QUESTION} · Shall we email invoices?\n\n<!-- turn 8c1d4e2f6a0b4c3d9e7f1a2b3c4d5e6f -->\n"
                        "**Owner** · 2026-12-15T09:00:00Z\n\nShall we email invoices?\n\n"
                        "**Session** · 2026-12-15T09:00:20Z · answered\n\nOnly the paid ones.\n\n")
EARLIER_MESSAGES = [{"author": "owner", "text": "Shall we email invoices?"}, {"author": "session", "text": "Only the paid ones."}]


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


SDK_SESSION = "chat-test-session"
WORKER_STOP_SECONDS = 10
INIT_ONLY: list[Message] = [SystemMessage(subtype="init", data={"tools": []})]
INTERRUPTED = ResultMessage(subtype="error_during_execution", duration_ms=1, duration_api_ms=1, is_error=True, num_turns=1,
                            session_id=SDK_SESSION)


def answered_with(text: str, tools: list[str] | None = None) -> list[Message]:
    """What the SDK streams for a turn it answers: `init` with the tools it offers, the assistant's text, then the result."""
    return [SystemMessage(subtype="init", data={"tools": tools or []}), AssistantMessage(content=[TextBlock(text=text)], model=CHAT_MODEL),
            ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1, session_id=SDK_SESSION)]


class ScriptedChatClient:
    """Stands in for ClaudeSDKClient above the SDK boundary, which test_chat_live.py crosses: one stream per turn, of the SDK's own message
    types, and the prompts it was sent. One that hangs sends nothing more until it is interrupted, then ends the turn as the CLI does."""

    def __init__(self, messages: list[Message], hangs: bool = False, connect_error: Exception | None = None,
                 disconnect_error: Exception | None = None) -> None:
        self.messages = messages
        self.hangs = hangs
        self.connect_error = connect_error
        self.disconnect_error = disconnect_error
        self.next_message = 0
        self.interrupted: asyncio.Event | None = None
        self.connected = False
        self.prompts: list[str] = []

    async def connect(self) -> None:
        self.interrupted = asyncio.Event()
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = True

    async def get_server_info(self) -> dict[str, Any]:
        """What the CLI reports of a claude.ai login before any prompt."""
        return {"account": {"subscriptionType": "Claude Max"}}

    async def query(self, prompt: str) -> None:
        self.prompts.append(prompt)

    async def receive_response(self) -> AsyncIterator[Message]:
        """A read after an interrupt goes on where the last one stopped, as the SDK's does; before connect it raises as the SDK does."""
        if not self.connected:
            raise CLIConnectionError("Not connected. Call connect() first.")
        while self.next_message < len(self.messages):
            self.next_message += 1
            yield self.messages[self.next_message - 1]
        if self.hangs and self.interrupted is not None:
            await self.interrupted.wait()
            self.hangs = False
            yield INTERRUPTED

    async def interrupt(self) -> None:
        if not self.connected:
            raise CLIConnectionError("Not connected. Call connect() first.")
        if self.interrupted is not None:
            self.interrupted.set()

    async def disconnect(self) -> None:
        """A scripted client holds no child to stop, and as the SDK's does, forgets its connection; one given a disconnect error
        raises it, as a CLI whose pipe already closed does."""
        self.connected = False
        if self.disconnect_error is not None:
            raise self.disconnect_error


def scripted_sdk(messages: list[Message], hangs: bool = False,
                 connect_error: Exception | None = None) -> Callable[[ClaudeAgentOptions], ChatClient]:
    """A client factory whose every client streams the same script."""
    return lambda options: ScriptedChatClient(messages, hangs, connect_error)


class RunningWorker:
    """The worker's `serve`, its heartbeat and its turn loop, on an event loop in a thread of its own, over the real queue folder."""

    def __init__(self, chat_dir: Path, client_factory: Callable[[ClaudeAgentOptions], ChatClient], deadline_seconds: float,
                 options: ClaudeAgentOptions | None = None) -> None:
        (chat_dir / QUEUE_FOLDER).mkdir(parents=True, exist_ok=True)
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        options = options if options is not None else chat_options(chat_dir, "the chat's role")
        asyncio.run_coroutine_threadsafe(serve(chat_dir, options, client_factory, deadline_seconds), self.loop)

    async def cancelled(self) -> None:
        serving = asyncio.all_tasks() - {asyncio.current_task()}
        for task in serving:
            task.cancel()
        await asyncio.gather(*serving, return_exceptions=True)
        await self.loop.shutdown_default_executor()

    def stop(self) -> None:
        with contextlib.suppress(TimeoutError):
            asyncio.run_coroutine_threadsafe(self.cancelled(), self.loop).result(WORKER_STOP_SECONDS)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(WORKER_STOP_SECONDS)
        self.loop.close()


@pytest.fixture
def running_worker() -> Iterator[Callable[..., RunningWorker]]:
    started: list[RunningWorker] = []

    def start(chat_dir: Path, client_factory: Callable[[ClaudeAgentOptions], ChatClient],
              deadline_seconds: float = WORKER_DEADLINE_SECONDS, options: ClaudeAgentOptions | None = None) -> RunningWorker:
        started.append(RunningWorker(chat_dir, client_factory, deadline_seconds, options=options))
        return started[-1]

    yield start
    for worker in started:
        worker.stop()


class CliChat(FrozenModel):
    """A project whose harness is a copy of this tree, so `harness owner converse` is the real CLI; the key in its .env, the chat on."""

    project: Path
    locations: ProjectLocations
    environ: dict[str, str]

    @property
    def memory(self) -> Path:
        return self.locations.memory_dir

    def app(self, agent: ChatAgent, clock: Callable[[], float], runner: OwnerRunner | None = None) -> FastAPI:
        return chat_app(self.locations, agent, runner, clock, harness_root=self.project / "harness")

    def git(self, *arguments: str) -> list[str]:
        return git_lines(self.memory, self.environ, *arguments)


@pytest.fixture
def cli_chat(tmp_path: Path, git_environ: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> CliChat:
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git commits with the test's identity, never the developer's
    locations = memory_locations(project, project / MEMORY_FOLDER)
    turn_on(locations)
    return CliChat(project=project, locations=locations, environ=git_environ)


def blocks_in_head(chat: CliChat, turn_id: str) -> int:
    """How many times HEAD's conversations hold this turn's marker."""
    found = ToolRunner(chat.environ).run(["git", "grep", "--count", "-F", f"<!-- turn {turn_id} -->", "HEAD", "--", "conversations/"],
                                         cwd=chat.memory)
    return sum(int(line.rsplit(":", 1)[1]) for line in found.stdout.splitlines())


def head_text(chat: CliChat, path: str) -> str:
    return ToolRunner(chat.environ).run(["git", "show", f"HEAD:{path}"], cwd=chat.memory).stdout


def conversation_files_in_head(chat: CliChat) -> list[str]:
    return chat.git("ls-tree", "-r", "--name-only", "HEAD", "--", "conversations/")


# A harness.py that runs the project's real CLI: with a git shim first on its PATH, with variables added, or with its first answer
# replaced by text that is not one, as a lost answer reads to the runner. Filled in with repr() literals.
CLI_WRAPPER = '''import os
import subprocess
import sys
from pathlib import Path

environment = {{**os.environ, **{added!r}}}
if {shim_folder!r}:
    environment["PATH"] = {shim_folder!r} + os.pathsep + environment["PATH"]
command = [sys.executable, "-I", {real_cli!r}, *sys.argv[1:]]
if not {garble_first_answer!r}:
    os.execve(sys.executable, command, environment)
ran = subprocess.run(command, input=sys.stdin.buffer.read(), env=environment, stdout=subprocess.PIPE)
answered_once = Path({answered_once!r})
if answered_once.exists():
    sys.stdout.buffer.write(ran.stdout)
else:
    answered_once.touch()
    print("not an answer")
sys.exit(ran.returncode)
'''
GIT_SHIM = '''#!/bin/sh
for word in "$@"; do
  if [ "$word" = commit ]; then
    {on_commit}
  fi
done
exec {real_git} "$@"
'''
FAIL_FIRST_COMMIT = 'if [ ! -e {mark} ]; then : > {mark}; echo "the shim fails this commit once" >&2; exit 1; fi'
SLOW_COMMIT = "echo $$ >> {pids}; sleep {seconds}"


def wrapped_cli(folder: Path, chat: CliChat, on_commit: str = "", added: dict[str, str] | None = None,
                garble_first_answer: bool = False) -> Path:
    folder.mkdir(parents=True)
    shim_folder = ""
    if on_commit:
        shim = folder / "shim" / "git"
        shim.parent.mkdir()
        real_git = shutil.which("git")
        assert real_git is not None, "git is not on this machine's PATH"
        shim.write_text(GIT_SHIM.format(on_commit=on_commit, real_git=shlex.quote(real_git)))
        shim.chmod(EXECUTABLE_MODE)
        shim_folder = str(shim.parent)
    wrapper = folder / "harness.py"
    wrapper.write_text(CLI_WRAPPER.format(added=added or {}, shim_folder=shim_folder, garble_first_answer=garble_first_answer,
                                          real_cli=str(chat.project / "harness" / "bin" / "harness.py"),
                                          answered_once=str(folder / "answered-once")))
    return wrapper


def wrapped_runner(chat: CliChat, harness_py: Path, timeout_seconds: float = CLI_TIMEOUT_SECONDS) -> CliRunner:
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    return CliRunner(owner_key, chat.memory, harness_py=harness_py, timeout_seconds=timeout_seconds)


def shim_pids(folder: Path) -> list[int]:
    pids = folder / "commit.pids"
    return [int(line) for line in pids.read_text().split()] if pids.exists() else []
