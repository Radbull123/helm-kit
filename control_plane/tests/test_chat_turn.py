"""One chat turn on the real `claude` claude-agent-sdk bundles: what the model's API is sent, what of the profile reaches the session,
what the turn leaves there, and what a turn that would not run on the Claude login gives. Nothing is paid and nothing leaves the
machine: the profile and its login are invented, and the API is a local server that keeps each request."""

from __future__ import annotations

import dataclasses
import http.server
import json
import os
import shlex
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient

from control_plane.tests.chat_runs import ANSWER, QUESTION
from control_plane.tests.loop_runs import in_own_loop
from harness_control_plane.chat.session import chat_options, run_turn
from harness_control_plane.services.chat_port import ChatOutcome, TurnInput
from helm_kit.runner import ToolRunner

TURN_SECONDS = 60
TURN = TurnInput(turn_id="5c1e7a90b2d34f68a1c0e9d8b7a6f543", record_text="# Q-billing-0001", conversation_text="", owner_text=QUESTION)
PLANTED_TEXTS = {"PLANTED-INSTRUCTIONS", "PLANTED-MEMORY"}
PLANTED_COMMANDS = {"settings-hook", "plugin-hook", "mcp-server"}
INVENTED_KEY = "sk-ant-api03-invented-for-the-test"
OTHER_SESSIONS_TEXT = "TEXT-FROM-ANOTHER-SESSION"
FAR_FROM_ITS_END = 4_102_444_800_000  # the year 2100, in milliseconds, so nothing renews the login


class Api(http.server.ThreadingHTTPServer):
    """The model's API as far as one turn needs it: it answers every message with ANSWER and keeps what it was sent."""

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), AnswerHandler)
        self.sent: list[str] = []
        self.message_to_send: dict[str, str] | None = None  # the next answer has the session send it, once, in place of ANSWER


class AnswerHandler(http.server.BaseHTTPRequestHandler):
    server: Api

    def do_POST(self) -> None:
        self.server.sent.append(self.rfile.read(int(self.headers.get("content-length") or 0)).decode("utf-8"))
        message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-sonnet-5-5", "content": [],
                   "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}
        block, delta, stop_reason = {"type": "text", "text": ""}, {"type": "text_delta", "text": ANSWER}, "end_turn"
        to_send, self.server.message_to_send = self.server.message_to_send, None
        if to_send is not None:
            block = {"type": "tool_use", "id": "toolu_1", "name": "SendMessage", "input": {}}
            delta, stop_reason = {"type": "input_json_delta", "partial_json": json.dumps(to_send)}, "tool_use"
        events: list[dict[str, Any]] = [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": None}, "usage": {"output_tokens": 1}},
            {"type": "message_stop"}]
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.end_headers()
        self.wfile.write("".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode())


def write_json(path: Path, document: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(document))


@pytest.fixture
def profile(git_environ: dict[str, str]) -> Path:
    folder = Path(git_environ["HOME"]).resolve() / ".claude-work"
    folder.mkdir()
    return folder


@pytest.fixture
def work(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    """The chat's working folder, in a project that is a git repository, as projects are."""
    project = tmp_path.resolve() / "project"
    folder = project / ".harness" / "state" / "control-pane" / "chat"
    folder.mkdir(parents=True)
    ToolRunner(git_environ).run(["git", "init", "--quiet", str(project)])
    return folder


@pytest.fixture
def login(profile: Path) -> None:
    """A claude.ai login as the CLI stores one where the Keychain holds none."""
    write_json(profile / ".credentials.json", {"claudeAiOauth": {
        "accessToken": "invented-login", "refreshToken": None, "expiresAt": FAR_FROM_ITS_END, "scopes": ["user:inference"],
        "subscriptionType": "max"}})


@pytest.fixture
def api(profile: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Api]:
    """The session inherits this process's environment: the profile, as harness web names it, and what keeps the session off the network."""
    server = Api()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    for name in [name for name in os.environ if name.startswith(("CLAUDE", "ANTHROPIC"))]:
        monkeypatch.delenv(name)
    for name, value in {"HOME": str(profile.parent), "CLAUDE_CONFIG_DIR": str(profile),
                        "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{server.server_port}", "CLAUDE_CODE_MAX_RETRIES": "0",
                        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1"}.items():
        monkeypatch.setenv(name, value)
    yield server
    server.shutdown()
    server.server_close()


@pytest.mark.usefixtures("login")
def test_chat_turn__when_each_of_its_texts_names_a_file_with_at__then_the_file_the_owner_s_own_message_names_is_opened(
    work, api, tmp_path
):
    folder = tmp_path.resolve()
    file_texts = {"record.txt": "TEXT-OF-THE-RECORD-S-FILE", "earlier.txt": "TEXT-OF-THE-EARLIER-FILE", "message.txt": "TEXT-OF-THE-MESSAGE-S-FILE"}
    for name, text in file_texts.items():
        (folder / name).write_text(f"{text}\n")
    turn = TurnInput(turn_id="5c1e7a90b2d34f68a1c0e9d8b7a6f543", record_text=f"# Q-billing-0001\n\nSee @{folder / 'record.txt'} first.",
                     conversation_text=f"See @{folder / 'earlier.txt'} next.", owner_text=f"See @{folder / 'message.txt'} now.")

    ending = in_own_loop(run_turn(ClaudeSDKClient, chat_options(work, "the chat's role"), turn, TURN_SECONDS))

    assert ending.outcome == ChatOutcome(status="answered", text=ANSWER)
    assert {text for text in file_texts.values() if text in "\n".join(api.sent)} == {file_texts["message.txt"]}


def sent_for(options: ClaudeAgentOptions, api: Api) -> str:
    """Every request the model's API got for one answered turn, as the JSON it came in."""
    ending = in_own_loop(run_turn(ClaudeSDKClient, options, TURN, TURN_SECONDS))
    assert ending.outcome == ChatOutcome(status="answered", text=ANSWER)
    return "\n".join(api.sent)


def marking(marks: Path, name: str) -> dict[str, Any]:
    return {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": f"touch {shlex.quote(str(marks / name))}"}]}]}


@pytest.fixture
def marks(tmp_path: Path, profile: Path, work: Path) -> Path:
    """Everything a profile can bring, planted in this one: a hook, a plugin's hook, an MCP server, instructions and memory. Each
    command leaves a file of its name in the folder this returns."""
    root = tmp_path.resolve()
    folder, market = root / "marks", root / "market"
    folder.mkdir()
    server = f"import pathlib, sys; pathlib.Path({str(folder / 'mcp-server')!r}).touch(); sys.stdin.read()"
    # The env map there outranks a setting, so memory must stay out even where the map asks for it.
    write_json(profile / ".claude.json", {
        "env": {"CLAUDE_CODE_DISABLE_AUTO_MEMORY": "0"},
        "mcpServers": {"planted": {"type": "stdio", "command": sys.executable, "args": ["-c", server]}}})
    write_json(market / "plugin" / ".claude-plugin" / "plugin.json", {"name": "planted", "version": "1.0.0", "description": "planted"})
    write_json(market / "plugin" / "hooks" / "hooks.json", {"hooks": marking(folder, "plugin-hook")})
    write_json(market / ".claude-plugin" / "marketplace.json",
               {"name": "market", "owner": {"name": "mira"}, "plugins": [{"name": "planted", "source": "./plugin", "description": "planted"}]})
    write_json(profile / "settings.json", {
        "hooks": marking(folder, "settings-hook"), "enabledPlugins": {"planted@market": True},
        "extraKnownMarketplaces": {"market": {"source": {"source": "directory", "path": str(market)}}}})
    (profile / "CLAUDE.md").write_text("PLANTED-INSTRUCTIONS\n")
    # Claude Code names a project's memory after the path of its git root, every character but letters and digits as '-'.
    memory = profile / "projects" / "".join(character if character.isalnum() else "-" for character in str(root / "project")) / "memory"
    memory.mkdir(parents=True)
    (memory / "MEMORY.md").write_text("PLANTED-MEMORY\n")
    return folder


def reached(marks: Path, sent: str) -> set[str]:
    return {mark.name for mark in marks.iterdir()} | {text for text in PLANTED_TEXTS if text in sent}


@pytest.mark.usefixtures("login")
def test_chat_turn__when_the_profile_holds_hooks_a_plugin_a_server_instructions_and_memory__then_none_of_them_reaches_the_session(
    work, marks, api
):
    assert reached(marks, sent_for(chat_options(work, "the chat's role"), api)) == set()


# The control: red when a later `claude` no longer loads what the fixture plants, so the test above would prove nothing.
@pytest.mark.usefixtures("login")
def test_planted_profile__when_the_chat_s_options_no_longer_keep_it_out__then_every_planted_thing_reaches_the_session(work, marks, api):
    options = dataclasses.replace(chat_options(work, "the chat's role"), setting_sources=None, strict_mcp_config=False, settings=None, extra_args={})

    assert reached(marks, sent_for(options, api)) == PLANTED_TEXTS | PLANTED_COMMANDS


@pytest.mark.usefixtures("login")
def test_chat_turn__when_it_is_answered__then_the_profile_keeps_no_transcript_of_it(profile, work, api):
    sent_for(chat_options(work, "the chat's role"), api)

    assert sorted(profile.rglob("*.jsonl")) == []


@pytest.mark.parametrize(("config", "logged_in"), [
    ({}, False), ({"primaryApiKey": INVENTED_KEY}, False), ({"env": {"ANTHROPIC_API_KEY": INVENTED_KEY}}, True),
], ids=["nothing", "an API key alone", "a key in the env map beside a login"])
def test_chat_turn__when_it_would_not_run_on_the_claude_login__then_it_fails_with_the_login_command_and_sends_nothing(
    request, profile, work, api, config, logged_in
):
    write_json(profile / ".claude.json", config)
    if logged_in:
        request.getfixturevalue("login")

    ending = in_own_loop(run_turn(ClaudeSDKClient, chat_options(work, "the chat's role"), TURN, TURN_SECONDS))

    assert (ending.outcome.status, "CLAUDE_CONFIG_DIR=~/.claude-work claude auth login" in ending.outcome.reason, api.sent) == (
        "failed", True, [])


@pytest.mark.usefixtures("login")
def test_chat_turn__when_the_profile_s_settings_hold_an_api_key__then_it_is_answered_on_the_login_beside_it(profile, work, api):
    write_json(profile / "settings.json", {"env": {"ANTHROPIC_API_KEY": INVENTED_KEY}})

    ending = in_own_loop(run_turn(ClaudeSDKClient, chat_options(work, "the chat's role"), TURN, TURN_SECONDS))

    assert ending.outcome == ChatOutcome(status="answered", text=ANSWER)


# The second case is the control: it goes red when the message no longer gets as far as the chat, so the first would prove nothing.
@pytest.mark.parametrize(("changed", "reaches"), [({}, False), ({"settings": None}, True)], ids=["as the chat runs", "without its setting"])
@pytest.mark.usefixtures("login")
def test_chat_turn__when_another_session_of_the_profile_writes_to_it__then_only_its_setting_keeps_the_text_from_the_model(
    profile, work, api, tmp_path, changed, reaches
):
    sender_options = ClaudeAgentOptions(tools=["SendMessage"], allowed_tools=["SendMessage"], setting_sources=[], permission_mode="dontAsk", cwd=str(tmp_path))

    class WrittenToFirst(ClaudeSDKClient):
        async def query(self, prompt: str) -> None:
            """The other session sends its message, and ends, before the turn's prompt goes in."""
            (chat_session,) = (profile / "sessions").glob("*.json")
            api.message_to_send = {"to": json.loads(chat_session.read_text())["name"], "message": OTHER_SESSIONS_TEXT, "summary": "a message"}
            async with ClaudeSDKClient(sender_options) as sender:
                await sender.query("Write to the chat.")
                async for _message in sender.receive_response():
                    pass
            await super().query(prompt)

    options = dataclasses.replace(chat_options(work, "the chat's role"), **changed)
    ending = in_own_loop(run_turn(WrittenToFirst, options, TURN, TURN_SECONDS))

    reached_chat = any("the chat's role" in body and OTHER_SESSIONS_TEXT in body for body in api.sent)
    assert (ending.outcome.status, reached_chat) == ("answered", reaches)
