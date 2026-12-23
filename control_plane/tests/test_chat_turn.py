"""One chat turn on the real `claude` claude-agent-sdk bundles: what the model's API is sent. Nothing is paid and nothing leaves the
machine: the profile and its login are invented, and the API is a local server that keeps each request."""

from __future__ import annotations

import http.server
import json
import os
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeSDKClient

from control_plane.tests.chat_runs import ANSWER
from control_plane.tests.loop_runs import in_own_loop
from harness_control_plane.chat.session import WORK_FOLDER, chat_options, run_turn
from harness_control_plane.services.chat_port import ChatOutcome, TurnInput

TURN_SECONDS = 60


class Api(http.server.ThreadingHTTPServer):
    """The model's API as far as one turn needs it: it answers every message with ANSWER and keeps what it was sent."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), AnswerHandler)
        self.sent: list[str] = []


class AnswerHandler(http.server.BaseHTTPRequestHandler):
    server: Api

    def do_POST(self) -> None:
        self.server.sent.append(self.rfile.read(int(self.headers.get("content-length") or 0)).decode("utf-8"))
        message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
                   "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
        events: list[dict[str, Any]] = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": ANSWER}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 1}},
            {"type": "message_stop"}]
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.wfile.write("".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode())


@pytest.fixture
def profile(tmp_path: Path) -> Path:
    folder = tmp_path.resolve() / "home" / ".claude-work"
    (folder / WORK_FOLDER).mkdir(parents=True)
    return folder


@pytest.fixture
def api(profile: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Api]:
    """The session inherits this process's environment: the invented login, and what keeps the session off the network."""
    server = Api()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in [name for name in os.environ if name.startswith(("CLAUDE", "ANTHROPIC"))]:
        monkeypatch.delenv(name)
    for name, value in {"HOME": str(profile.parent), "CLAUDE_CODE_OAUTH_TOKEN": "invented-login",
                        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}", "CLAUDE_CODE_MAX_RETRIES": "0",
                        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}.items():
        monkeypatch.setenv(name, value)
    yield server
    server.shutdown()
    server.server_close()


def test_chat_turn__when_each_of_its_texts_names_a_file_with_at__then_the_file_the_owner_s_own_message_names_is_opened(
    profile, api, tmp_path
):
    folder = tmp_path.resolve()
    file_texts = {"record.txt": "TEXT-OF-THE-RECORD-S-FILE", "earlier.txt": "TEXT-OF-THE-EARLIER-FILE", "message.txt": "TEXT-OF-THE-MESSAGE-S-FILE"}
    for name, text in file_texts.items():
        (folder / name).write_text(f"{text}\n")
    turn = TurnInput(turn_id="5c1e7a90b2d34f68a1c0e9d8b7a6f543", record_text=f"# Q-billing-0001\n\nSee @{folder / 'record.txt'} first.",
                     conversation_text=f"See @{folder / 'earlier.txt'} next.", owner_text=f"See @{folder / 'message.txt'} now.")

    ending = in_own_loop(run_turn(ClaudeSDKClient, chat_options(profile, "the chat's role"), turn, TURN_SECONDS))

    assert ending.outcome == ChatOutcome(status="answered", text=ANSWER)
    assert {text for text in file_texts.values() if text in "\n".join(api.sent)} == {file_texts["message.txt"]}
