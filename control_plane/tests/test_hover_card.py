"""Hover cards in a real, headless browser, through the real launcher: pointing at a linked id shows the record its own API
address answers, read as body text wherever the link sits."""

from __future__ import annotations

from typing import NamedTuple

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS, control_plane_project
from control_plane.tests.record_memory import (HOVER_DECISION_STATEMENT, HOVER_DECISION_TITLE, HOVER_ITEM, HOVER_ITEM_LINE,
                                               HOVER_MEMORY_FILES, HOVER_TASK_TITLE)

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]
WAIT_MS = PAGE_SECONDS * 1000
CARD = "[data-hover-card]"
QUESTION_TEXT = 'h3:text-is("Question") + div'  # the body of a record's Question section
MAX_LINES = 3
PIXEL_SLACK = 1  # a laid-out box may round a fraction of a pixel up
DESCRIPTION_START = 60  # enough of a description to know it, short of where a clamp could cut it
# The description's laid-out height and line height, and the text-transform it inherits.
DESCRIPTION_BOX = """(description) => {
  const style = getComputedStyle(description);
  return { height: description.getBoundingClientRect().height, line: parseFloat(style.lineHeight), transform: style.textTransform };
}"""
# How the title wraps: a nowrap, or the pre-wrap of a section's text, inherited from where the link sits, shows here.
TITLE_WRAP = "(title) => getComputedStyle(title).whiteSpace"


class PointedId(NamedTuple):
    where: str
    path: str
    link: str
    kind: str
    record_id: str
    title: str
    description_start: str


POINTED_IDS = [
    PointedId("an id in a record's text", "/questions/Q-team-0001", f'{QUESTION_TEXT} a[href="/decisions/D-T-0001"]',
              "Decision", "D-T-0001", HOVER_DECISION_TITLE, HOVER_DECISION_STATEMENT[:DESCRIPTION_START]),
    PointedId("a list's id cell", "/decisions", 'td a[href="/decisions/D-T-0001"]',
              "Decision", "D-T-0001", HOVER_DECISION_TITLE, HOVER_DECISION_STATEMENT[:DESCRIPTION_START]),
    PointedId("a board card's id", "/modules/team/board", 'article[aria-label="TASK-001"] a[href="/tasks/TASK-001"]',
              "Task", "TASK-001", HOVER_TASK_TITLE, HOVER_ITEM_LINE[:DESCRIPTION_START]),
]


def test_hover_card__when_a_record_id_is_pointed_at__then_its_card_shows_the_record_from_the_api(
    tmp_path, git_environ, owner_environ, start_harness_web, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_harness_web(project, owner_environ).port()}"
    laid_out = {}

    for pointed in POINTED_IDS:
        page.goto(f"{origin}{pointed.path}")
        page.locator(pointed.link).hover(timeout=WAIT_MS)
        card = page.locator(CARD)
        for shown in (pointed.kind, pointed.record_id, pointed.title, pointed.description_start):
            expect(card).to_contain_text(shown, timeout=WAIT_MS)
        box = card.locator("p").evaluate(DESCRIPTION_BOX)
        title_wrap = card.get_by_text(pointed.title, exact=True).evaluate(TITLE_WRAP)
        laid_out[pointed.where] = [box["line"] < box["height"] <= MAX_LINES * box["line"] + PIXEL_SLACK, box["transform"], title_wrap]

    assert laid_out == {pointed.where: [True, "none", "normal"] for pointed in POINTED_IDS}


def test_hover_card__when_an_acceptance_id_in_a_text_is_pointed_at__then_its_card_shows_the_item_and_its_task(
    tmp_path, git_environ, owner_environ, start_harness_web, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_harness_web(project, owner_environ).port()}"

    page.goto(f"{origin}/questions/Q-team-0001")
    page.locator(QUESTION_TEXT).get_by_role("link", name="AC-TEAM-001").hover(timeout=WAIT_MS)

    card = page.locator(CARD)
    for shown in ("Acceptance item", "AC-TEAM-001", f"In TASK-001 · {HOVER_TASK_TITLE}", HOVER_ITEM[:DESCRIPTION_START]):
        expect(card).to_contain_text(shown, timeout=WAIT_MS)
    expect(card.get_by_role("link", name="Open ↗")).to_have_attribute("href", "/tasks/TASK-001")
