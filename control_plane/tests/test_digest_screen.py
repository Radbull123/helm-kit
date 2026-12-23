"""The digest page in a real, headless browser, through the API and Vite started as the containers run them: its day picker is a list
on a wide window and a select on a phone, and each verdict button of its cards is written by the real `harness owner`."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, MEMORY_FOLDER, PAGE_SECONDS, control_plane_project, run_unlock
from control_plane.tests.digest_memory import (DIGEST_DATE_ENVIRON, DIGEST_MEMORY_FILES, NEWER_DAY, OLDER_DAY, WAITING_ID, decision_text,
                                               digest_text)
from control_plane.tests.test_owner_flow import owner_origin, unlock_in_browser
from helm_kit.runner import ToolRunner

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]
WAIT_MS = PAGE_SECONDS * 1000
PHONE = {"width": 390, "height": 844}
WIDE_WINDOW = {"width": 1280, "height": 800}
PICKER = "Digests"


def test_digest_screen__when_the_window_is_a_phone_s_or_wide__then_only_that_window_s_own_picker_opens_a_day(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, {**git_environ, **DIGEST_DATE_ENVIRON}, memory_files=DIGEST_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    select = page.get_by_role("combobox", name=PICKER)
    day_list = page.get_by_role("navigation", name=PICKER)
    older_head = page.get_by_text(f"digest/{OLDER_DAY}.md · Daily digest")

    page.set_viewport_size(PHONE)
    page.goto(f"{origin}/digest")
    expect(select).to_be_visible(timeout=WAIT_MS)
    expect(day_list).to_be_hidden()
    select.select_option(OLDER_DAY)
    expect(older_head).to_be_visible(timeout=WAIT_MS)
    expect(page).to_have_url(f"{origin}/digest/{OLDER_DAY}")

    page.set_viewport_size(WIDE_WINDOW)
    page.goto(f"{origin}/digest")
    expect(day_list).to_be_visible(timeout=WAIT_MS)
    expect(select).to_be_hidden()
    day_list.get_by_role("link", name=re.compile(r"^Thu 5 Nov")).click()
    expect(older_head).to_be_visible(timeout=WAIT_MS)
    expect(page).to_have_url(f"{origin}/digest/{OLDER_DAY}")


def test_digest_screen__when_the_owner_presses_each_verdict_button__then_memory_holds_that_verdict_and_its_card_is_gone(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    pressed = [(WAITING_ID, "✓ ok", "ok", ""), ("D-T-9104", "✕ no, the answer is…", "no", "Number them per customer."),
               ("D-T-9105", "Narrow it…", "clarify", "Number only the new ones.")]
    listing = digest_text(NEWER_DAY, WAITING_ID)
    row = next(line for line in listing.splitlines() if WAITING_ID in line)
    files = {**DIGEST_MEMORY_FILES, **{f"decisions/{case[0]}.md": decision_text(case[0], "pending-review") for case in pressed},
             f"digest/{NEWER_DAY}.md": listing.replace(row, "\n".join(row.replace(WAITING_ID, case[0]) for case in pressed))}
    project = control_plane_project(tmp_path, {**git_environ, **DIGEST_DATE_ENVIRON}, memory_files=files)
    web = start_control_plane(project, owner_environ)
    origin = owner_origin(web)
    unlock_in_browser(page, origin, run_unlock(project, owner_environ, web.web_port))
    page.goto(f"{origin}/digest")

    for decision_id, button, _verdict, words in pressed:
        card = page.get_by_role("article", name=decision_id)
        card.get_by_role("button", name=button).click(timeout=WAIT_MS)
        if words:
            card.get_by_role("textbox").fill(words)
            card.get_by_role("button", name="Preview").click()
        card.get_by_role("button", name="Record it").click(timeout=WAIT_MS)
        expect(card).to_have_count(0, timeout=WAIT_MS)

    log = ToolRunner(git_environ).run(["git", "-C", str(project / MEMORY_FOLDER), "log", "--format=%B"]).stdout
    assert [(f"Verdict: {decision_id} {verdict} (" in log, words in log) for decision_id, _button, verdict, words in pressed] == [(True, True)] * 3
