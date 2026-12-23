"""The chat worker as harness web runs it, told to stop, and the real Claude program under it: a scripted session cannot show how long
the program reads on. The program has an invented login and a local address in the model's place whose answer never ends."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import stop_in_session, wait_until
from harness_control_plane.chat.queue import CHAT_FOLDER, HEARTBEAT_FILE, reply_file, turn_file, write_whole
from harness_control_plane.services.chat_port import TurnInput
from kit.tests.helm_kit_runs import EXECUTABLE_MODE

WORKER = [sys.executable, "-I", "-m", "harness_control_plane.chat.worker"]
START_SECONDS = 30
STOPPED_WITHIN_SECONDS = 3.0  # an interrupted answer is dropped in under half a second; without the interrupt it takes over 5
WORD_SECONDS = 0.05
TURN = TurnInput(turn_id="3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7", record_text="# Q-billing-9101", conversation_text="", owner_text="Which record is this?")
INVENTED_LOGIN = {"claudeAiOauth": {"accessToken": "invented-login", "refreshToken": None, "expiresAt": 4_102_444_800_000,
                                    "scopes": ["user:inference"], "subscriptionType": "max"}}
MESSAGE_START = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
                 "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}


class EndlessModel(ThreadingHTTPServer):
    """Answers a message one word at a time until the program hangs up, and notes both ends of the answer."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), EndlessAnswer)
        self.answering = threading.Event()
        self.dropped = threading.Event()


class EndlessAnswer(BaseHTTPRequestHandler):
    server: EndlessModel

    def log_message(self, *arguments: object) -> None:
        """The test reads the server's events, not a log."""

    def event(self, kind: str, **members: object) -> None:
        self.wfile.write(f"event: {kind}\ndata: {json.dumps({'type': kind, **members})}\n\n".encode())
        self.wfile.flush()

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("content-length") or 0))
        if not self.path.startswith("/v1/messages"):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        try:
            self.event("message_start", message=MESSAGE_START)
            self.event("content_block_start", index=0, content_block={"type": "text", "text": ""})
            while True:
                self.event("content_block_delta", index=0, delta={"type": "text_delta", "text": "word "})
                self.server.answering.set()
                time.sleep(WORD_SECONDS)
        except OSError:
            self.server.dropped.set()


def ignores_ctrl_c() -> None:
    """As the shell leaves a program harness web starts in the background: Ctrl-C reaches it only once it asks for it."""
    signal.signal(signal.SIGINT, signal.SIG_IGN)


@pytest.fixture
def endless_model() -> Iterator[EndlessModel]:
    model = EndlessModel()
    threading.Thread(target=model.serve_forever, daemon=True).start()
    yield model
    model.shutdown()
    model.server_close()


@pytest.fixture
def chat_dir(tmp_path: Path) -> Path:
    return tmp_path / "project" / ".harness" / "state" / CHAT_FOLDER


@pytest.fixture
def started_worker(tmp_path: Path, chat_dir: Path) -> Iterator[Callable[..., subprocess.Popen[str]]]:
    """The worker on a profile that holds the invented login, with a `security` that finds nothing, so no keychain is read."""
    profile, tools = tmp_path / "home" / ".claude-work", tmp_path / "tools"
    for folder in (profile, tools, chat_dir):
        folder.mkdir(parents=True)
    (profile / ".credentials.json").write_text(json.dumps(INVENTED_LOGIN))
    (tools / "security").write_text("#!/bin/sh\nexit 44\n")
    (tools / "security").chmod(EXECUTABLE_MODE)
    started: list[subprocess.Popen[str]] = []

    def start(model_address: str = "http://127.0.0.1:9") -> subprocess.Popen[str]:
        environ = {"PATH": f"{tools}{os.pathsep}{os.environ['PATH']}", "HOME": str(tmp_path / "home"), "LANG": "C.UTF-8",
                   "CLAUDE_CONFIG_DIR": str(profile), "ANTHROPIC_BASE_URL": model_address, "CLAUDE_CODE_MAX_RETRIES": "0",
                   "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}
        worker = subprocess.Popen([*WORKER, str(chat_dir.parents[1])], env=environ, stdin=subprocess.DEVNULL, start_new_session=True, text=True,
                                  preexec_fn=ignores_ctrl_c)
        started.append(worker)
        wait_until((chat_dir / HEARTBEAT_FILE).exists, START_SECONDS, "the worker's first heartbeat")
        return worker

    yield start
    for worker in started:
        stop_in_session(worker)


def by_signal(told: signal.Signals) -> Callable[[subprocess.Popen[str], Path], None]:
    return lambda worker, chat_dir: worker.send_signal(told)


def by_another_worker(worker: subprocess.Popen[str], chat_dir: Path) -> None:
    write_whole(chat_dir / HEARTBEAT_FILE, "4242")


@pytest.mark.parametrize("told", [by_signal(signal.SIGINT), by_signal(signal.SIGHUP), by_signal(signal.SIGTERM), by_another_worker],
                         ids=["Ctrl-C", "a closed terminal", "harness web's kill", "another worker's id in worker.alive"])
def test_chat_worker__when_it_is_told_to_stop__then_it_ends_by_itself(started_worker, chat_dir, told):
    worker = started_worker()

    told(worker, chat_dir)

    assert worker.wait(START_SECONDS) == 0


def test_chat_worker__when_the_pane_takes_a_turn_back__then_the_real_claude_program_drops_its_answer_at_once_and_no_reply_is_left(
    started_worker, endless_model, chat_dir
):
    started_worker(f"http://127.0.0.1:{endless_model.server_port}")
    write_whole(turn_file(chat_dir, TURN.turn_id), TURN.model_dump_json())
    assert endless_model.answering.wait(START_SECONDS), "the Claude program never asked the model"

    turn_file(chat_dir, TURN.turn_id).unlink()

    assert endless_model.dropped.wait(STOPPED_WITHIN_SECONDS), "the Claude program read on"
    assert not reply_file(chat_dir, TURN.turn_id).exists()


def test_chat_worker__when_it_is_stopped_mid_turn__then_the_real_claude_program_drops_its_answer_at_once_and_the_turn_is_handed_back_stopped(
    started_worker, endless_model, chat_dir
):
    worker = started_worker(f"http://127.0.0.1:{endless_model.server_port}")
    write_whole(turn_file(chat_dir, TURN.turn_id), TURN.model_dump_json())
    assert endless_model.answering.wait(START_SECONDS), "the Claude program never asked the model"

    worker.send_signal(signal.SIGTERM)

    assert endless_model.dropped.wait(STOPPED_WITHIN_SECONDS), "the Claude program read on"
    worker.wait(START_SECONDS)  # it writes the reply beside closing the program, so the reply is certain only once the worker ended
    assert json.loads(reply_file(chat_dir, TURN.turn_id).read_text()) == {
        "status": "stopped", "text": "",
        "reason": "the chat worker was stopped before the session answered, as it is when harness web stops; this question has no answer"}
