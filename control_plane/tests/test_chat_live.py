"""The chat end to end on the real model: a headless browser on the owner's page, the API and Vite as the containers run them, the
worker's own loop on the developer's chat login, and the real `harness owner converse`. One Haiku turn from the plan quota; never in CI.
It fails, never skips, without the login, naming how to make one. The session inherits the test process's environment, without
CLAUDECODE, which the SDK strips, with CLAUDE_CONFIG_DIR set to the login's folder, as harness web sets it for the worker."""

from __future__ import annotations

import dataclasses
import json
import os
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, Message, SystemMessage
from playwright.sync_api import Page, expect

from control_plane.tests.chat_runs import running_worker  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.control_plane_runs import (LOOPBACK, MEMORY_FOLDER, PAGE_SECONDS, UNLOCK_CODE, control_plane_project, fetch,
                                                   memory_locations, run_unlock, wait_until)
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION
from control_plane.tests.test_owner_flow import owner_origin
from harness_control_plane.chat.host_worker_agent import API_DEADLINE_SECONDS
from harness_control_plane.chat.queue import CHAT_FOLDER, HEARTBEAT_FILE
from harness_control_plane.chat.session import CONFIG_DIR_VARIABLE, INIT_SUBTYPE, chat_options, system_prompt
from harness_control_plane.chat.worker import ENTRY_FILE, LOG_FILE, start_refusal
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.owner.runner import CLI_TIMEOUT_SECONDS
from helm_kit.runner import ToolRunner
from kit.classifier.call import CLASSIFIER_MODEL

pytestmark = [pytest.mark.live, pytest.mark.e2e, pytest.mark.front_end]

LIVE_LOGIN_VARIABLE = "HELM_CHAT_LIVE_CLAUDE_DIR"
LIVE_LOGIN_MISSING = ("set HELM_CHAT_LIVE_CLAUDE_DIR to a Claude config folder you logged in to once with "
                      'CLAUDE_CONFIG_DIR="<that folder>" claude auth login; the chat runs on a login only, never an API key')
MILLISECONDS_PER_SECOND = 1000
PAGE_MS = PAGE_SECONDS * MILLISECONDS_PER_SECOND
# The worker's deadline on the turn, then the converse write the owner's turn waits for after it.
TURN_MS = (API_DEADLINE_SECONDS + CLI_TIMEOUT_SECONDS) * MILLISECONDS_PER_SECOND
HEARTBEAT_SECONDS = 6
RELOAD_SECONDS = 10  # the API's 2 s re-read of memory, with room for a slow machine
WHICH_RECORD = "Which record is this? Answer with its id only."


class InitRecorder:
    """Wraps the real client and keeps each `init` message the worker's loop reads, as the SDK delivered it; nothing else changes."""

    def __init__(self, client: ClaudeSDKClient, inits: list[dict[str, object]]) -> None:
        self.client = client
        self.inits = inits

    async def connect(self) -> None:
        await self.client.connect()

    async def get_server_info(self) -> dict[str, object] | None:
        return await self.client.get_server_info()

    async def query(self, prompt: str) -> None:
        await self.client.query(prompt)

    async def receive_response(self) -> AsyncIterator[Message]:
        async for message in self.client.receive_response():
            if isinstance(message, SystemMessage) and message.subtype == INIT_SUBTYPE:
                self.inits.append(message.data)
            yield message

    async def interrupt(self) -> None:
        await self.client.interrupt()

    async def disconnect(self) -> None:
        await self.client.disconnect()


def test_chat_panel__when_the_owner_asks__then_the_real_session_answers_with_no_tool_and_the_turn_is_in_the_record_history(
    tmp_path, git_environ, owner_environ, start_control_plane, running_worker, page: Page, monkeypatch
):
    live_login = os.environ.get(LIVE_LOGIN_VARIABLE, "")
    if not live_login or not Path(live_login).is_dir():
        pytest.fail(LIVE_LOGIN_MISSING)
    refusal = start_refusal(os.environ, Path.home())  # the worker's own rule, since this one runs in the test's process
    if refusal is not None:
        pytest.fail(refusal)
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    locations = memory_locations(project, project / MEMORY_FOLDER)
    chat_dir = locations.state_dir / CHAT_FOLDER
    monkeypatch.setenv(CONFIG_DIR_VARIABLE, live_login)
    options: ClaudeAgentOptions = chat_options(chat_dir, system_prompt(HarnessLayout.of_this_copy().root / ENTRY_FILE))
    inits: list[dict[str, object]] = []
    running_worker(chat_dir, lambda chosen: InitRecorder(ClaudeSDKClient(chosen), inits),
                   options=dataclasses.replace(options, model=CLASSIFIER_MODEL))
    wait_until((chat_dir / HEARTBEAT_FILE).exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
    web = start_control_plane(project, owner_environ)
    origin = owner_origin(web)
    code = UNLOCK_CODE.search(run_unlock(project, owner_environ, web.web_port).stdout)
    assert code is not None

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(code.group(1))
    page.get_by_role("button", name="Unlock").click()
    expect(page.locator("#app")).to_contain_text("You are logged in as the owner until", timeout=PAGE_MS)
    page.goto(f"{origin}/questions/{OWNER_QUESTION}")
    chat = page.get_by_role("complementary", name="Chat")
    chat.get_by_role("button", name="Chat").click()
    chat.get_by_role("button", name="Start").click()
    chat.get_by_label("Your words").fill(WHICH_RECORD)
    chat.get_by_role("button", name="Send").click()
    # The label over the session's answer: the owner's own words are on the panel from the moment he sends them.
    expect(chat.get_by_text("The session", exact=True)).to_be_visible(timeout=TURN_MS)

    memory = ToolRunner(git_environ)
    (conversation,) = memory.run(["git", "-C", str(locations.memory_dir), "ls-tree", "-r", "--name-only", "HEAD", "--",
                                  f"conversations/{OWNER_QUESTION}/"]).stdout.split()
    text = memory.run(["git", "-C", str(locations.memory_dir), "show", f"HEAD:{conversation}"]).stdout
    session_part = text.split("**Session**", 1)[1]
    line = json.loads((chat_dir / LOG_FILE).read_text().splitlines()[-1])
    assert WHICH_RECORD in text
    assert "· answered" in session_part
    assert OWNER_QUESTION in session_part
    assert (line["status"], line["offered_tools"]) == ("answered", [])
    assert len(inits) == 1, "the worker's loop read no init message for the turn"
    assert inits[0]["tools"] == []
    assert inits[0]["mcp_servers"] == []
    wait_until(lambda: b"Conversations" in fetch(web.web_port, f"/api/questions/{OWNER_QUESTION}", f"{LOOPBACK}:{web.web_port}").body,
               RELOAD_SECONDS, "the record's Conversations line served")
    page.reload()
    expect(page.locator("#app")).to_contain_text("Conversations", timeout=PAGE_MS)
