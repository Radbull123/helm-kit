"""The read screens in a real browser through the real launcher: the front end draws, from the API, what the URL asks for."""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

READ_SCREENS = [
    pytest.param("/modules/billing/board", ("Send the invoice",), ("Fax the invoice",), id="board"),
    # BIL-005 is the fixture's one retired task; its card names its iteration.
    pytest.param("/modules/billing/board?retired=1", ("Fax the invoice", "In retired"), (), id="board with retired tasks"),
    pytest.param("/questions?priority=P1", ("Which currency does the invoice use?",), ("How often do we retry a payment?",), id="questions"),
    pytest.param("/decisions?by=lead", ("Retry a payment three times",), ("Invoices go out in euro",), id="decisions"),
    pytest.param("/search?q=invoice", ("Send the invoice",), ("Print the label",), id="search"),
    # Its answer note holds an email the scrub hides (read_memory.py), so the row also shows the screen draws the scrubbed text.
    pytest.param("/questions/Q-shipping-0004", ("Which label printer do we use?", "Keep the old printer for now"), ("ops@example.com",), id="record"),
    # On 127.0.0.1 the owner's form cannot work, so the screen says where to type the code; either way it is no Not found.
    pytest.param("/owner/unlock", ("Unlock", "Type the code on the owner host"), ("Not found",), id="unlock, at the address unlock prints"),
    pytest.param("/waiting", ("Archive paid invoices after a year",), ("Not found",), id="waiting"),
    pytest.param("/waiting?type=decision", ("Archive paid invoices after a year",), ("Which currency does the invoice use?",), id="waiting, decisions only"),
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


CANONICAL_ADDRESSES = [
    # D-CTO-0003 is the file decisions/D-CTO-0003.md in read_memory.py, so its own collection is decisions.
    pytest.param("/tasks/D-CTO-0003", "/decisions/D-CTO-0003", "Retry a payment three times", id="a record under another kind's collection"),
    pytest.param("/search?q=bil-001", "/tasks/BIL-001", "Send the invoice", id="a search for a record's id in lower case"),
]


@pytest.mark.parametrize(("path", "own_path", "title"), CANONICAL_ADDRESSES)
def test_record_screen__when_reached_by_an_address_that_is_not_its_own__then_the_address_becomes_its_own(
    read_project, owner_environ, start_harness_web, page: Page, path, own_path, title
):
    origin = f"http://{LOOPBACK}:{start_harness_web(read_project, owner_environ).port()}"
    page.goto(f"{origin}{path}")
    expect(page).to_have_url(f"{origin}{own_path}", timeout=PAGE_SECONDS * 1000)
    expect(page.locator("#app")).to_contain_text(title)
