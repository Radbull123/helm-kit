"""The chat panel in a real, headless browser, through the API and Vite started as the containers run them, the worker's own loop over a
scripted session, and the real `harness owner converse`: only a browser has a layout to scroll. test_chat_live.py asks the real model."""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page, expect

from control_plane.tests.chat_runs import (FOLLOW_UP, answered_with, commit_conversation, running_worker, scripted_sdk)  # noqa: F401 - a fixture registers by being imported
from control_plane.tests.control_plane_runs import MEMORY_FOLDER, PAGE_SECONDS, PROJECT_FOLDER, control_plane_project, memory_locations, run_unlock, wait_until
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION
from control_plane.tests.record_memory import record_text
from control_plane.tests.test_owner_flow import owner_origin, unlock_in_browser
from harness_control_plane.chat.queue import CHAT_FOLDER, HEARTBEAT_FILE

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

PAGE_MS = PAGE_SECONDS * 1000
HEARTBEAT_SECONDS = 30.0  # written as the loop starts; the ceiling allows for a slow start on a loaded machine
WINDOW = {"width": 1280, "height": 720}
EARLIER_TURNS = 20  # several windows of text at 720 px
# Taller than the box and the button under the messages, so with nothing scrolled its end is below the window; shorter than the window.
TALL_ANSWER = "\n".join(f"Invoice {number} is still unpaid." for number in range(30, 42))
OVERLONG_ANSWER = "\n".join(f"Invoice {number} is still unpaid." for number in range(30, 90))  # taller than the window
LONG_CONVERSATION = record_text({"about": OWNER_QUESTION}, f"# {OWNER_QUESTION} · Which invoices are paid?\n\n") + "".join(
    f"**Owner** · 2026-12-15T09:{turn:02}:00Z\n\nWhat of invoice {turn}?\n\n"
    f"**Session** · 2026-12-15T09:{turn:02}:20Z · answered\n\nInvoice {turn} is paid.\nNothing is left to do on it.\n\n"
    for turn in range(EARLIER_TURNS))


@pytest.fixture
def opened_chat(tmp_path, git_environ, owner_environ, start_control_plane, running_worker, page: Page):  # noqa: F811
    """Opens the panel on a long conversation from before Start; then starts the chat, whose own conversation is as long, with a session
    that answers the next turn with the given text."""
    def open_with(answer: str) -> Locator:
        project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
        locations = memory_locations(project, project / MEMORY_FOLDER)
        commit_conversation(locations, git_environ, OWNER_QUESTION, "20261215T090000Z", LONG_CONVERSATION)
        chat_dir = locations.state_dir / CHAT_FOLDER
        running_worker(chat_dir, scripted_sdk(answered_with(answer)))
        wait_until((chat_dir / HEARTBEAT_FILE).exists, HEARTBEAT_SECONDS, "the worker's first heartbeat")
        web = start_control_plane(project, owner_environ)
        origin = owner_origin(web)
        page.set_viewport_size(WINDOW)
        unlock_in_browser(page, origin, run_unlock(project, owner_environ, web.web_port))
        page.goto(f"{origin}/questions/{OWNER_QUESTION}")
        chat = page.get_by_role("complementary", name="Chat")
        chat.get_by_role("button", name="Chat").click()
        return chat

    def start_on_a_long_conversation(chat: Locator) -> None:
        chat.get_by_role("button", name="Start").click()
        expect(chat.get_by_text("The chat is open. Ask your first question.")).to_be_visible(timeout=PAGE_MS)
        project = tmp_path.resolve() / PROJECT_FOLDER
        locations = memory_locations(project, project / MEMORY_FOLDER)
        commit_conversation(locations, git_environ, OWNER_QUESTION, "20261216T090000Z", LONG_CONVERSATION)
        chat.get_by_role("button", name="Hide chat").click()
        chat.get_by_role("button", name="Chat").click()
        expect(chat.get_by_text("The session", exact=True)).to_have_count(EARLIER_TURNS, timeout=PAGE_MS)

    return open_with, start_on_a_long_conversation


def send_follow_up(chat: Locator) -> None:
    chat.get_by_label("Your words").fill(FOLLOW_UP)
    chat.get_by_role("button", name="Send").click()
    expect(chat.get_by_text("The session", exact=True)).to_have_count(EARLIER_TURNS + 1, timeout=PAGE_MS)


def test_chat_panel__when_a_conversation_longer_than_the_window_is_opened_or_answered__then_its_newest_message_is_in_view_with_no_scroll(
    opened_chat
):
    open_with, start_on_a_long_conversation = opened_chat
    chat = open_with(TALL_ANSWER)
    newest = chat.get_by_role("article").last
    expect(newest).to_be_in_viewport(ratio=1, timeout=PAGE_MS)
    expect(chat.get_by_role("button", name="Hide chat")).to_be_in_viewport(ratio=1)  # the panel's head does not scroll away
    expect(chat.get_by_role("button", name="Start")).to_be_in_viewport(ratio=1)  # nor is the button under it cut off
    start_on_a_long_conversation(chat)
    expect(newest).to_be_in_viewport(ratio=1)

    send_follow_up(chat)

    expect(newest).to_contain_text(TALL_ANSWER)
    expect(newest).to_be_in_viewport(ratio=1)
    expect(chat.get_by_role("button", name="Send")).to_be_in_viewport(ratio=1)
    expect(chat.get_by_role("button", name="Finish")).to_be_in_viewport(ratio=1)


def test_chat_panel__when_an_answer_is_taller_than_the_window__then_it_is_shown_from_its_first_line_below_the_panel_s_head(opened_chat):
    open_with, start_on_a_long_conversation = opened_chat
    chat = open_with(OVERLONG_ANSWER)
    start_on_a_long_conversation(chat)

    send_follow_up(chat)

    newest = chat.get_by_role("article").last
    expect(newest).to_contain_text(OVERLONG_ANSWER)
    head_box, newest_box = chat.locator("header").bounding_box(), newest.bounding_box()
    assert head_box["y"] + head_box["height"] <= newest_box["y"] < WINDOW["height"] / 2
