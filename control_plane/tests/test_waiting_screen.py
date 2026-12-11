"""The Waiting screen in a real, headless browser, through the API and Vite started as the containers run them: Vue draws
it at /waiting from /api/waiting, which filtered the list on the server. Every count is written by hand from
waiting_memory.py."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS, control_plane_project
from control_plane.tests.waiting_memory import (ESCALATED_OPTIONS, ESCALATED_RECOMMENDATION, STRAY_OPTIONS, TEAM_OPTIONS,
                                                WAITING_MEMORY_FILES)

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]
WAIT_MS = PAGE_SECONDS * 1000
WAITING_TOTAL = 16
ESCALATIONS = 3  # Q-billing-9001, E-9003 and Q-billing-9011
TYPE_CHIPS = 7  # All, and each of the six reasons, every one counting a record
ROWS = "a[id^='r-']"
ASKED = "What you are asked"
RETIRED_PARTS = ("retired", "stale", "2026-12-10", "claude-code", "D-T-9001")  # the mark line's parts, as record_memory.py writes them


def test_waiting_screen__when_opened_at_its_address__then_vue_draws_it_from_the_list_the_server_filtered(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=WAITING_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))

    page.goto(f"{origin}/waiting")
    top_link = page.locator("header").get_by_role("link", name=re.compile(r"^Waiting for you"))
    expect(top_link).to_contain_text(str(WAITING_TOTAL), timeout=WAIT_MS)
    escalation_chip = page.get_by_role("group", name="Type").get_by_role("link", name=re.compile(r"^Escalation"))
    expect(escalation_chip).to_contain_text(str(ESCALATIONS), timeout=WAIT_MS)
    escalation_chip.click()
    expect(page.locator(ROWS)).to_have_count(ESCALATIONS, timeout=WAIT_MS)
    assert any("/api/waiting?" in url and "reason=escalation" in url for url in asked), asked

    page.locator("#r-Q-billing-9001").click()
    ask = page.get_by_role("region", name=ASKED)
    expect(ask).to_contain_text(ESCALATED_OPTIONS, timeout=WAIT_MS)
    expect(ask).to_contain_text(ESCALATED_RECOMMENDATION)
    expect(ask.get_by_role("link", name="Your answer ↗")).to_have_attribute("href", "/reply/Q-billing-9001")
    page.get_by_role("link", name="↓ Next").click()
    expect(page).to_have_url(re.compile(r"[?&]open=E-9003(&|$)"), timeout=WAIT_MS)
    expect(ask.get_by_role("link", name="Your answer ↗")).to_have_attribute("href", "/reply/E-9003")

    page.goto(f"{origin}/waiting?open=Q-billing-9005")
    expect(ask).to_contain_text(TEAM_OPTIONS, timeout=WAIT_MS)
    expect(ask).not_to_contain_text(STRAY_OPTIONS)

    page.goto(f"{origin}/waiting?open=Q-billing-9002")
    expect(ask.get_by_role("link", name="Your verdict ↗")).to_have_attribute("href", "/reply/Q-billing-9002", timeout=WAIT_MS)

    page.goto(f"{origin}/waiting?retired=1")  # a retired record kept shows its mark in the row's meta line
    for part in RETIRED_PARTS:
        expect(page.locator("#r-Q-billing-9013")).to_contain_text(part, timeout=WAIT_MS)

    page.goto(f"{origin}/waiting?module=nothing")
    expect(page).to_have_url(f"{origin}/waiting", timeout=WAIT_MS)
    expect(page.locator(ROWS)).to_have_count(WAITING_TOTAL, timeout=WAIT_MS)

    page.goto(f"{origin}/waiting?type=decision&priority=P0")
    expect(page.get_by_text("Nothing waits on you here.")).to_be_visible(timeout=WAIT_MS)
    expect(page.get_by_role("group", name="Type").get_by_role("link")).to_have_count(TYPE_CHIPS)
