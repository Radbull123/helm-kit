"""The digest page's day picker in a real, headless browser, through the API and Vite started as the containers run them: a list on
a wide window, a select on a phone."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS, control_plane_project
from control_plane.tests.digest_memory import DIGEST_DATE_ENVIRON, DIGEST_MEMORY_FILES, OLDER_DAY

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
