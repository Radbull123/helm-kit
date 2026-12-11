"""The five list screens in a real, headless browser, through the API and Vite started as the containers run them: Vue
draws each at its address from collection replies the server filtered, and a chip counts what choosing it shows. Every
count is written by hand from list_memory.py."""

from __future__ import annotations

import re

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS, control_plane_project
from control_plane.tests.list_memory import LIST_MEMORY_FILES

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]
WAIT_MS = PAGE_SECONDS * 1000
DECISION_COLUMN = 1  # Id, Decision, Status, Tags, By: the decisions table's second cell
BY_COLUMN = 4  # Id, Decision, Status, Tags, By: the same table's fifth cell
# The billing board with retired tasks hidden: BIL-906 sits in an iteration named retired but carries no mark, so it is live; BIL-911 is marked.
BOARD_COUNTS = {"pending": 2, "in_progress": 1, "blocked": 3, "done": 2}
RETIRED_PARTS = ("retired", "stale", "2026-12-10", "claude-code", "D-T-9001")  # the mark line's parts, asserted one at a time


def test_list_screens__when_opened_at_their_addresses__then_vue_draws_each_from_collections_the_server_filtered(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=LIST_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    asked: list[str] = []
    page.on("request", lambda request: asked.append(request.url))

    page.goto(f"{origin}/modules/billing/board")
    for status, count in BOARD_COUNTS.items():
        column = page.get_by_role("region", name=status)
        expect(column.get_by_role("article")).to_have_count(count, timeout=WAIT_MS)
        expect(column.locator("header")).to_contain_text(str(count))
    expect(page.get_by_role("article", name="BIL-903")).to_contain_text("1 decision · 1 open question")
    expect(page.get_by_role("article", name="BIL-911")).to_have_count(0)  # the retired task is the one hidden: the Done count alone would not say which
    page.get_by_role("group", name="Retired").get_by_role("link", name="show retired").click()
    expect(page).to_have_url(re.compile(r"[?&]retired=1(&|$)"))
    expect(page.get_by_role("region", name="done").get_by_role("article")).to_have_count(3, timeout=WAIT_MS)
    for part in RETIRED_PARTS:
        expect(page.get_by_role("article", name="BIL-911")).to_contain_text(part)
    page.get_by_role("group", name="Status").get_by_role("link", name="blocked", exact=True).click()
    expect(page).to_have_url(re.compile(r"[?&]status=blocked(&|$)"))
    expect(page.get_by_role("region", name="pending").get_by_role("article")).to_have_count(0, timeout=WAIT_MS)
    expect(page.get_by_role("region", name="blocked").get_by_role("article")).to_have_count(3)
    assert any("/api/tasks?" in url and "status=blocked" in url for url in asked), asked
    page.goto(f"{origin}/modules/billing/board?label=oauth2")
    expect(page.get_by_role("article")).to_have_count(1, timeout=WAIT_MS)
    expect(page.get_by_role("article", name="BIL-901")).to_contain_text("major")
    expect(page.get_by_role("article", name="BIL-901")).to_contain_text("oauth2")
    assert any("/api/tasks?" in url and "label=oauth2" in url for url in asked), asked
    page.get_by_role("navigation").get_by_role("link", name="Questions", exact=True).click()
    expect(page).to_have_url(re.compile(r"/questions\?label=oauth2$"))
    expect(page.locator("tbody tr")).to_have_count(2, timeout=WAIT_MS)
    expect(page.locator("tbody tr", has_text="Q-billing-9002")).to_contain_text("OAuth2")
    page.goto(f"{origin}/decisions?label=oauth2")
    page.get_by_role("link", name="Give verdicts in Waiting for you").click()
    expect(page).to_have_url(re.compile(r"/waiting\?type=decision&type=held-default&label=oauth2$"), timeout=WAIT_MS)
    page.goto(f"{origin}/tasks/BIL-901")
    expect(page.get_by_text("major", exact=True)).to_be_visible(timeout=WAIT_MS)
    expect(page.get_by_text("oauth2", exact=True)).to_be_visible()
    expect(page.locator("h3", has_text="Done when").locator("+ div")).to_contain_text("AC-billing-1", timeout=WAIT_MS)
    expect(page.locator("h3", has_text="Done when").locator("+ div")).not_to_contain_text("AC-billing-2")
    retired_item = page.locator("h3", has_text="Retired acceptance").locator("+ div")
    expect(retired_item).to_contain_text("AC-billing-2")
    expect(retired_item).to_contain_text("stale")
    expect(page.locator("table tr", has_text="Q-billing-9006")).to_have_count(0)
    show_retired = page.get_by_role("group", name="Retired").get_by_role("link", name="show retired")
    expect(show_retired).to_have_text(re.compile(r"show retired\s*1$"))  # the one retired linked record it left out
    show_retired.click()
    expect(page.locator("table tr", has_text="Q-billing-9006")).to_have_count(1)
    page.goto(f"{origin}/tasks/BIL-903")  # no linked record is retired, so the page offers no switch
    expect(page.locator("table tr", has_text="Q-billing-9001")).to_have_count(1, timeout=WAIT_MS)
    expect(page.get_by_role("group", name="Retired")).to_have_count(0)

    page.goto(f"{origin}/questions")
    billing = page.get_by_role("group", name="Module").get_by_role("link", name=re.compile(r"^billing"))
    expect(billing).to_contain_text("4", timeout=WAIT_MS)
    billing.click()
    expect(page.locator("tbody tr")).to_have_count(4, timeout=WAIT_MS)
    page.goto(f"{origin}/questions?retired=1")
    for part in RETIRED_PARTS:
        expect(page.locator("tbody tr", has_text="Q-billing-9006")).to_contain_text(part, timeout=WAIT_MS)

    page.goto(f"{origin}/decisions")
    expect(page.locator("tbody tr", has_text="D-T-9001").locator("td").nth(BY_COLUMN)).to_have_text("owner", timeout=WAIT_MS)
    # The heading's title, not the statement "Invoices are numbered per year." that list_memory.py writes under it.
    expect(page.locator("tbody tr", has_text="D-T-9001").locator("td").nth(DECISION_COLUMN)).to_have_text("Invoices are numbered per year", timeout=WAIT_MS)
    replaced = page.get_by_role("group", name="Status").get_by_role("link", name=re.compile(r"^replaced"))
    expect(replaced).to_contain_text("2")
    replaced.click()
    expect(page.locator("tbody tr")).to_have_count(2, timeout=WAIT_MS)

    page.goto(f"{origin}/")
    module_card = page.get_by_role("article", name="billing")
    expect(module_card).to_contain_text("4 open questions", timeout=WAIT_MS)
    expect(module_card).to_contain_text(re.compile(r"pending\s*2.*in progress\s*1.*blocked\s*3.*done\s*2"))
    newest_first = page.locator("h2", has_text="Newest decisions").locator("+ div").get_by_role("article").first
    expect(newest_first).to_have_attribute("aria-label", "D-T-9001")  # the one decided on 2026-03-06, after every other

    page.goto(f"{origin}/search?q=d-t-9001")
    expect(page).to_have_url(f"{origin}/decisions/D-T-9001", timeout=WAIT_MS)
    page.goto(f"{origin}/search?q=q-billing-9006")  # a retired record: the id read carries retired=true, or this would find nothing
    expect(page).to_have_url(f"{origin}/questions/Q-billing-9006", timeout=WAIT_MS)
    page.goto(f"{origin}/tasks/BIL-911")  # a retired record's own page marks it in the row under its heading
    for part in RETIRED_PARTS:
        expect(page.locator("h1 + div")).to_contain_text(part, timeout=WAIT_MS)

    page.goto(f"{origin}/modules/nothing/board")
    expect(page.locator("#app")).to_contain_text("Not found", timeout=WAIT_MS)
