"""The slice's one end-to-end test: a real browser, headless, opens a real `harness web`, and Vue draws Home from the API."""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import control_plane_project

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

PAGE_SECONDS = 30  # the first load waits for Vite to pre-bundle Vue and its libraries
HOME_MEMORY = {
    "STANDARD.md": "# STANDARD\n",
    "modules/billing/roadmap.json": json.dumps({"module": "billing", "features": [
        {"id": "BIL-001", "title": "Send the invoice", "status": "pending"},
        {"id": "BIL-002", "title": "Retry a failed charge", "status": "in_progress"},
        {"id": "BIL-003", "title": "Refund a charge", "status": "in_progress"},
        {"id": "BIL-004", "title": "Print a receipt", "status": "done"},
    ]}) + "\n",
    "modules/shipping/roadmap.json": json.dumps({"module": "shipping", "features": [
        {"id": "SHP-001", "title": "Book a courier", "status": "blocked"},
        {"id": "SHP-002", "title": "Track a parcel", "status": "done"},
    ]}) + "\n",
    "decisions/D-T-0001.md": "\n".join([
        "---", "id: D-T-0001", "status: active", "decided_by: human:owner", "recorded_at: 2026-11-01T09:00:00Z", "---",
        "# D-T-0001 · Invoices go out in euro", "", "## Decision", "Every invoice is in euro.", "",
    ]),
}
# Written by hand from HOME_MEMORY: each card's text in reading order. The modules' counts follow the board's columns,
# and no question is open; the decision has no question, so its foot is its recorded day alone.
EXPECTED_CARDS = {
    "billing": ["billing", "pending", "1", "in progress", "2", "blocked", "0", "done", "1", "0 open questions"],
    "shipping": ["shipping", "pending", "0", "in progress", "0", "blocked", "1", "done", "1", "0 open questions"],
    "D-T-0001": ["Decision", "D-T-0001", "Invoices go out in euro", "Decided by human:owner", "active", "Recorded 2026-11-01"],
}


def test_home_screen__when_opened_in_a_browser__then_it_shows_each_module_s_task_counts_and_the_newest_decision(
    tmp_path, git_environ, owner_environ, start_harness_web, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOME_MEMORY)
    port = start_harness_web(project, owner_environ).port()

    page.goto(f"http://127.0.0.1:{port}/")

    for linked_name, words in EXPECTED_CARDS.items():
        card = page.get_by_role("article").filter(has=page.get_by_role("link", name=linked_name, exact=True))
        expect(card).to_have_text(re.compile(r"^\s*" + r"\s*".join(map(re.escape, words)) + r"\s*$"),
                                  timeout=PAGE_SECONDS * 1000)
