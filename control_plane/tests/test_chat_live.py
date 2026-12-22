"""The chat end to end on the real model: a headless browser on the owner's page, the API and Vite as the containers run them, the
worker's own loop on the developer's chat login, and the real `harness owner converse`. One Haiku turn from the plan quota; never in CI.
It fails, never skips, without the login, naming how to make one."""

from __future__ import annotations

import dataclasses
import json
import os
from pathlib import Path

import pytest
from claude_agent_sdk import ClaudeSDKClient
from playwright.sync_api import Page, expect

from control_plane.tests.chat_runs import running_worker, turn_on  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.control_plane_runs import (LOOPBACK, MEMORY_FOLDER, PAGE_SECONDS, UNLOCK_CODE, control_plane_project, fetch,
                                                   memory_locations, run_unlock, wait_until)
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION
from control_plane.tests.test_owner_flow import owner_origin
from harness_control_plane.chat.queue import CHAT_FOLDER
from harness_control_plane.chat.session import chat_options, system_prompt
from harness_control_plane.chat.worker import ENTRY_FILE, start_refusal
from harness_control_plane.layout import HarnessLayout
from helm_kit.runner import ToolRunner
from kit.classifier.call import CLASSIFIER_MODEL

pytestmark = [pytest.mark.live, pytest.mark.e2e, pytest.mark.front_end]

LIVE_LOGIN_VARIABLE = "HELM_CHAT_LIVE_CLAUDE_DIR"
LIVE_LOGIN_MISSING = ("set HELM_CHAT_LIVE_CLAUDE_DIR to a Claude config folder you logged in to once with "
                      'CLAUDE_CONFIG_DIR="<that folder>" claude auth login; the chat runs on a login only, never an API key')
PAGE_MS = PAGE_SECONDS * 1000
TURN_MS = 130 * 1000  # the worker's 120 s and the write
HEARTBEAT_SECONDS = 6
RELOAD_SECONDS = 10  # the API's 2 s re-read of memory, with room for a slow machine
WHICH_RECORD = "Which record is this? Answer with its id only."


def test_chat_panel__when_the_owner_asks__then_the_real_session_answers_with_no_tool_and_the_turn_is_in_the_record_history(
    tmp_path, git_environ, owner_environ, start_control_plane, running_worker, page: Page
):
    live_login = os.environ.get(LIVE_LOGIN_VARIABLE, "")
    if not live_login or not Path(live_login).is_dir():
        pytest.fail(LIVE_LOGIN_MISSING)
    refusal = start_refusal(os.environ, Path.home())  # the worker's own rule, since this one runs in the test's process
    if refusal is not None:
        pytest.fail(refusal)
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    locations = memory_locations(project, project / MEMORY_FOLDER)
    turn_on(locations)
    chat_dir = locations.state_dir / CHAT_FOLDER
    options = chat_options(Path(live_login), system_prompt(HarnessLayout.of_this_copy().root / ENTRY_FILE))
    running_worker(chat_dir, ClaudeSDKClient, options=dataclasses.replace(options, model=CLASSIFIER_MODEL))
    wait_until((chat_dir / "worker.alive").exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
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
    chat.get_by_label("Your words").fill(WHICH_RECORD)
    chat.get_by_role("button", name="Send").click()
    expect(chat).to_contain_text(WHICH_RECORD, timeout=TURN_MS)

    memory = ToolRunner(git_environ)
    (conversation,) = memory.run(["git", "-C", str(locations.memory_dir), "ls-tree", "-r", "--name-only", "HEAD", "--",
                                  f"conversations/{OWNER_QUESTION}/"]).stdout.split()
    text = memory.run(["git", "-C", str(locations.memory_dir), "show", f"HEAD:{conversation}"]).stdout
    session_part = text.split("**Session**", 1)[1]
    line = json.loads((chat_dir / "worker.log").read_text().splitlines()[-1])
    assert WHICH_RECORD in text
    assert "· answered" in session_part
    assert OWNER_QUESTION in session_part
    assert (line["status"], line["offered_tools"]) == ("answered", [])
    wait_until(lambda: b"Conversations" in fetch(web.web_port, f"/api/questions/{OWNER_QUESTION}", f"{LOOPBACK}:{web.web_port}").body,
               RELOAD_SECONDS, "the record's Conversations line served")
    page.reload()
    expect(page.locator("#app")).to_contain_text("Conversations", timeout=PAGE_MS)
