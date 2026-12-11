"""Hover cards in a real, headless browser, started as the other browser tests start it: pointing at a linked id shows the record its own API
address answers, read as body text wherever the link sits."""

from __future__ import annotations

from typing import NamedTuple

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import LOOPBACK, PAGE_SECONDS, control_plane_project
from control_plane.tests.record_memory import (HOVER_DECISION_STATEMENT, HOVER_DECISION_TITLE, HOVER_ITEM, HOVER_ITEM_LINE,
                                               HOVER_LONG_END, HOVER_LONG_ID, HOVER_LONG_TITLE, HOVER_MEMORY_FILES, HOVER_TASK_TITLE)

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]
WAIT_MS = PAGE_SECONDS * 1000
CARD = "[data-hover-card]"
CARD_FRAME = f"{CARD} > div"  # the card itself: the root around it is only sized to the window
QUESTION_TEXT = 'h3:text-is("Question") + div'  # the body of a record's Question section
CLAMP_LINES = 3  # what the old clamp showed: a card that shows its whole text is taller than this
PIXEL_SLACK = 1  # a laid-out box may round a fraction of a pixel up
DESCRIPTION_START = 60  # enough of a description to know it, short of where a clamp could cut it
# The description's laid-out height and line height, and the text-transform it inherits.
DESCRIPTION_BOX = """(description) => {
  const style = getComputedStyle(description);
  return { height: description.getBoundingClientRect().height, line: parseFloat(style.lineHeight), transform: style.textTransform };
}"""
# How the title wraps: a nowrap, or the pre-wrap of a section's text, inherited from where the link sits, shows here.
TITLE_WRAP = "(title) => getComputedStyle(title).whiteSpace"
LONG_DECISION_LINK = f'td a[href="/decisions/{HOVER_LONG_ID}"]'
LONG_TEXT_NAME = f"Text of {HOVER_LONG_ID}"  # the accessible name of the card's scrolling text
BODY = f'{CARD} [role="region"]'
OPEN_LABEL = "Open ↗"
MAX_CARD_WIDTH_PX = 360
MAX_CARD_HEIGHT_PX = 384  # 24 rem
WHEEL_STEP_PX = 300
SHORT_WINDOW = {"width": 1280, "height": 320}  # shorter than the card's own bound
# Windows where the card is taller than the room on either side of a link set near the middle: the card must pick a side and keep it.
MID_WINDOW_HEIGHTS_PX = (700, 768)
MID_LINK_OFFSETS_PX = (-23.3, 12.25)  # the link's top, from the window's middle: just above it and just below it
WATCHED_FRAMES = 30  # a card that never settles is rewritten on nearly every one of them
STRAY_UPDATE_FRAMES = 2  # one stray update can write the style twice: the bound cleared, then set
# Puts the link's top at a given distance from the window's top, by pushing its table down.
PLACE_LINK = """(link, top) => {
  const table = link.closest('table');
  table.style.marginTop = `${top - link.getBoundingClientRect().top + parseFloat(getComputedStyle(table).marginTop)}px`;
}"""
# How many of the next animation frames find the card's root restyled since the frame before.
FRAMES_WITH_STYLE_CHANGE = """async (card, frames) => {
  let restyled = false;
  new MutationObserver(() => { restyled = true; }).observe(card, { attributes: true, attributeFilter: ['style'] });
  let changed = 0;
  for (let frame = 0; frame < frames; frame++) {
    await new Promise((next) => requestAnimationFrame(next));
    if (restyled) changed++;
    restyled = false;
  }
  return changed;
}"""
CARD_SIZE = "(card) => { const box = card.getBoundingClientRect(); return { width: box.width, height: box.height }; }"
BODY_SCROLL = """(body) => ({ scrollHeight: body.scrollHeight, clientHeight: body.clientHeight, scrollWidth: body.scrollWidth,
  clientWidth: body.clientWidth, overflowY: getComputedStyle(body).overflowY })"""
SCROLLED = "(selector) => document.querySelector(selector).scrollTop > 0"
SCROLLED_TO_END = """({ selector, slack }) => {
  const body = document.querySelector(selector);
  return body.scrollTop + body.clientHeight >= body.scrollHeight - slack;
}"""
CARD_IN_WINDOW = """({ selector, slack }) => {
  const box = document.querySelector(selector).getBoundingClientRect();
  return box.top >= -slack && box.bottom <= window.innerHeight + slack;
}"""
# Whether the last words, as a text range, lie inside the scrolling body: the body's own scroll height proves nothing about them.
LAST_WORDS_SHOWN = """(body, { lastWords, slack }) => {
  const texts = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  for (let node = texts.nextNode(); node !== null; node = texts.nextNode()) {
    const start = node.textContent.indexOf(lastWords);
    if (start < 0) continue;
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, start + lastWords.length);
    const words = range.getBoundingClientRect();
    const frame = body.getBoundingClientRect();
    return words.top >= frame.top - slack && words.bottom <= frame.bottom + slack;
  }
  return false;
}"""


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
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    laid_out = {}

    for pointed in POINTED_IDS:
        page.goto(f"{origin}{pointed.path}")
        page.locator(pointed.link).hover(timeout=WAIT_MS)
        card = page.locator(CARD)
        for shown in (pointed.kind, pointed.record_id, pointed.title, pointed.description_start):
            expect(card).to_contain_text(shown, timeout=WAIT_MS)
        box = card.locator("p").evaluate(DESCRIPTION_BOX)
        title_wrap = card.get_by_text(pointed.title, exact=True).evaluate(TITLE_WRAP)
        laid_out[pointed.where] = [box["height"] > CLAMP_LINES * box["line"] + PIXEL_SLACK, box["transform"], title_wrap]

    assert laid_out == {pointed.where: [True, "none", "normal"] for pointed in POINTED_IDS}


def test_hover_card__when_an_acceptance_id_in_a_text_is_pointed_at__then_its_card_shows_the_item_and_its_task(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"

    page.goto(f"{origin}/questions/Q-team-0001")
    page.locator(QUESTION_TEXT).get_by_role("link", name="AC-TEAM-001").hover(timeout=WAIT_MS)

    card = page.locator(CARD)
    for shown in ("Acceptance item", "AC-TEAM-001", f"In TASK-001 · {HOVER_TASK_TITLE}", HOVER_ITEM[:DESCRIPTION_START]):
        expect(card).to_contain_text(shown, timeout=WAIT_MS)
    expect(card.get_by_role("link", name=OPEN_LABEL)).to_have_attribute("href", "/tasks/TASK-001")


def test_hover_card__when_the_text_is_longer_than_the_card_holds__then_the_card_keeps_its_bound_and_its_body_scrolls_under_the_wheel(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"

    page.goto(f"{origin}/decisions")
    page.locator(LONG_DECISION_LINK).hover(timeout=WAIT_MS)
    card = page.locator(CARD)
    expect(card).to_contain_text(HOVER_LONG_TITLE, timeout=WAIT_MS)
    body = card.get_by_role("region", name=LONG_TEXT_NAME)
    card_size = card.evaluate(CARD_SIZE)
    scroll = body.evaluate(BODY_SCROLL, timeout=WAIT_MS)

    assert card_size["width"] <= MAX_CARD_WIDTH_PX + PIXEL_SLACK
    assert card_size["height"] <= MAX_CARD_HEIGHT_PX + PIXEL_SLACK
    assert scroll["scrollHeight"] > scroll["clientHeight"]
    assert scroll["overflowY"] == "auto"
    assert scroll["scrollWidth"] <= scroll["clientWidth"]  # the 80-character token broke at the card's edge

    box = body.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.wheel(0, WHEEL_STEP_PX)
    page.wait_for_function(SCROLLED, arg=BODY, timeout=WAIT_MS)
    expect(card).to_be_visible(timeout=WAIT_MS)
    expect(card.get_by_role("link", name=HOVER_LONG_ID)).to_be_in_viewport(timeout=WAIT_MS)
    expect(card.get_by_role("link", name=OPEN_LABEL)).to_be_in_viewport(timeout=WAIT_MS)


def test_hover_card__when_the_window_is_shorter_than_the_card__then_it_lies_inside_the_window_and_its_text_is_reached_by_keys(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    page.set_viewport_size(SHORT_WINDOW)

    page.goto(f"{origin}/decisions")
    link = page.locator(LONG_DECISION_LINK)
    link.focus(timeout=WAIT_MS)  # keyboard focus, no pointer press
    card = page.locator(CARD)
    expect(card).to_contain_text(HOVER_LONG_TITLE, timeout=WAIT_MS)
    page.wait_for_function(CARD_IN_WINDOW, arg={"selector": CARD_FRAME, "slack": PIXEL_SLACK}, timeout=WAIT_MS)
    region = card.get_by_role("region", name=LONG_TEXT_NAME)
    page.keyboard.press("Tab")  # the card's id link
    page.keyboard.press("Tab")  # the text
    expect(region).to_be_focused(timeout=WAIT_MS)
    page.keyboard.press("End")
    page.wait_for_function(SCROLLED_TO_END, arg={"selector": BODY, "slack": PIXEL_SLACK}, timeout=WAIT_MS)

    assert region.evaluate(LAST_WORDS_SHOWN, {"lastWords": HOVER_LONG_END, "slack": PIXEL_SLACK}) is True
    page.keyboard.press("Escape")
    expect(card).to_be_hidden(timeout=WAIT_MS)
    expect(link).to_be_focused(timeout=WAIT_MS)


@pytest.mark.parametrize("window_height", MID_WINDOW_HEIGHTS_PX)
def test_hover_card__when_neither_side_of_the_link_has_room_for_the_card__then_it_settles_inside_the_window(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page, window_height
):
    project = control_plane_project(tmp_path, git_environ, memory_files=HOVER_MEMORY_FILES)
    origin = f"http://{LOOPBACK}:{start_control_plane(project, owner_environ).web_port}"
    page.set_viewport_size({"width": 1280, "height": window_height})
    page.goto(f"{origin}/decisions")
    link = page.locator(LONG_DECISION_LINK)
    expect(link).to_be_visible(timeout=WAIT_MS)
    card = page.locator(CARD)
    placed: dict[float, dict] = {}

    for offset in MID_LINK_OFFSETS_PX:
        link.evaluate(PLACE_LINK, window_height / 2 + offset)
        link.hover(timeout=WAIT_MS)
        expect(card).to_contain_text(HOVER_LONG_TITLE, timeout=WAIT_MS)
        page.wait_for_function(CARD_IN_WINDOW, arg={"selector": CARD_FRAME, "slack": PIXEL_SLACK}, timeout=WAIT_MS)
        restyled_frames = card.evaluate(FRAMES_WITH_STYLE_CHANGE, WATCHED_FRAMES)
        placed[offset] = {"in_window": page.evaluate(CARD_IN_WINDOW, {"selector": CARD_FRAME, "slack": PIXEL_SLACK}),
                          "settled": restyled_frames <= STRAY_UPDATE_FRAMES, "restyled_frames": restyled_frames}
        page.mouse.move(0, 0)  # leave the link, so the next offset opens a card of its own
        expect(card).to_be_hidden(timeout=WAIT_MS)

    assert {offset: (place["in_window"], place["settled"]) for offset, place in placed.items()} == {offset: (True, True) for offset in MID_LINK_OFFSETS_PX}, placed
