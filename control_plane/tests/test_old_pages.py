"""The pages Python still draws, entered by their own routes: they must read as main's did while the memory layer keeps
every field and every text whole, until each screen moves to Vue."""

from __future__ import annotations

import pytest

from control_plane.tests.control_plane_runs import api_client
from control_plane.tests.record_memory import LONG_TEXT

OLD_PAGES = [
    pytest.param("/r/EV-billing-9001", ["<dt>criterion</dt>"], ["claude-code", "noted while reading"],
                 id="provenance stays out of the rail"),
    pytest.param("/r/A-billing-9001", ["<dt>target</dt>"], ["EV-billing-9001"],
                 id="a record named only in another's source is not related"),
    pytest.param("/r/D-T-9001", ["<h3>Text</h3>", LONG_TEXT], ["<h3>Alternatives</h3>"],
                 id="an unnamed section, a none section and a text past the old cut"),
    pytest.param("/r/Q-billing-9001", ["<dt>Where</dt><dd>closed</dd>", LONG_TEXT], ["archive"],
                 id="the place in words and an answer past the old cut"),
    pytest.param("/waiting", ["E-9001"], ["<h3>Options</h3>"], id="an escalation's none Options on Waiting"),
    pytest.param("/board/billing?sort=created&dir=desc", ["BIL-901"], [], id="board drawn when sorted by created day"),
    pytest.param("/questions?state=all&sort=task&dir=desc", ["Q-billing-9001"], [], id="questions drawn when sorted by task"),
    pytest.param("/decisions?by=owner&sort=question&dir=desc", ["D-T-9001", "D-T-9002"], [],
                 id="owner decisions drawn when sorted by question"),
    pytest.param("/design", ["<h1>Design book</h1>"], [], id="the book the server still draws, its heading apart from the nav link"),
]


@pytest.mark.parametrize(("path", "shown", "not_shown"), OLD_PAGES)
def test_old_page__when_drawn__then_it_reads_as_main_s_did_with_the_record_whole(record_project, path, shown, not_shown):
    page = api_client(record_project).get(path)
    assert page.status_code == 200
    assert [part for part in shown if part not in page.text] == []
    assert [part for part in not_shown if part in page.text] == []
