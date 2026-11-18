"""The read screens in a real browser through the real launcher: the front end draws, from the API, what the URL asks for."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

PAGE_SECONDS = 30  # the first load waits for Vite to pre-bundle Vue and its libraries, as in test_home_screen.py
READ_SCREENS = [
    pytest.param("/modules/billing/board", ("Send the invoice",), ("Fax the invoice",), id="board"),
    # BIL-005 is the fixture's one retired task; its card names its iteration.
    pytest.param("/modules/billing/board?retired=1", ("Fax the invoice", "In retired"), (), id="board with retired tasks"),
    pytest.param("/questions?priority=P1", ("Which currency does the invoice use?",), ("How often do we retry a payment?",), id="questions"),
    pytest.param("/decisions?by=lead", ("Retry a payment three times",), ("Invoices go out in euro",), id="decisions"),
    pytest.param("/search?q=invoice", ("Send the invoice",), ("Print the label",), id="search"),
]


@pytest.mark.parametrize(("path", "shown", "not_shown"), READ_SCREENS)
def test_read_screen__when_opened_at_its_url__then_the_front_end_draws_what_the_api_gives_for_it(
    read_project, owner_environ, start_harness_web, page: Page, path, shown, not_shown
):
    port = start_harness_web(read_project, owner_environ).port()
    page.goto(f"http://{LOOPBACK}:{port}{path}")
    app = page.locator("#app")
    for text in shown:
        expect(app).to_contain_text(text, timeout=PAGE_SECONDS * 1000)
    for text in not_shown:
        expect(app).not_to_contain_text(text)
