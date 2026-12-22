"""The record screen in a real, headless browser, through the API and Vite started as the containers run them: Vue draws
a record from the API's replies."""

from __future__ import annotations

import json

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS, control_plane_project
from control_plane.tests.record_memory import RECORD_MEMORY_FILES, UNTITLED_HEADING

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]
PR_BASE = "https://example.invalid/acme/pull/"
WAIT_MS = PAGE_SECONDS * 1000


def test_record_screen__when_opened_at_a_record_s_address__then_vue_draws_it_from_the_api_s_replies(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=RECORD_MEMORY_FILES)
    settings_file = project / ".harness" / "state" / "harness-web.json"
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(json.dumps({"pr_url_base": PR_BASE}))
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    app = page.locator("#app")

    page.goto(f"{origin}/decisions/D-T-9001")
    expect(page.locator("h1")).to_have_text("Invoices are numbered per year", timeout=WAIT_MS)
    expect(app).to_contain_text("Number invoices per calendar year, as #12 does.")
    expect(page.get_by_role("region", name="Summary")).to_contain_text("Invoices carry a yearly number, starting at 1 each January.")
    expect(app).to_contain_text("Decision · billing")
    expect(page.locator("dt", has_text="Decided by")).to_be_visible()
    expect(page.locator(f'a[href="{PR_BASE}12"]').first).to_have_text("#12")
    expect(page.locator("table tr", has_text="Q-billing-9001")).to_contain_text("How are invoices numbered?")
    expect(app).not_to_contain_text("claude-code")
    page.locator('table a[href="/questions/Q-billing-9001"]').click()
    expect(page).to_have_url(f"{origin}/questions/Q-billing-9001")
    # The decision's related row carries this title too, so only the question screen's own heading proves it was drawn.
    expect(page.locator("h1")).to_have_text("How are invoices numbered?")
    # The question's priority rides in its badge, as priorityOf reads it from the record's fields.
    expect(app.get_by_text("P1", exact=True)).to_be_visible()

    page.goto(f"{origin}/decisions/D-T-9999")
    expect(app).to_contain_text("Not found", timeout=WAIT_MS)


def test_record_screen__when_a_decision_writes_no_title__then_its_heading_is_its_statement_as_before(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=RECORD_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"

    page.goto(f"{origin}/decisions/D-T-9002")
    expect(page.locator("h1")).to_have_text(UNTITLED_HEADING, timeout=WAIT_MS)
