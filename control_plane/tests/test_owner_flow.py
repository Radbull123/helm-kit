"""The owner's screens end to end: in a real, headless browser, through the API and Vite started as the containers run
them, and `harness owner`, the owner unlocks, confirms a reply on the page he reads, which the CLI writes, and locks; and a
code the API refuses is explained on screen."""

from __future__ import annotations

import json
import math
import time
from itertools import zip_longest
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import (
    MEMORY_FOLDER,
    PAGE_SECONDS,
    UNLOCK_CODE,
    ControlPlaneServers,
    control_plane_project,
    run_unlock,
    wait_until,
)
from control_plane.tests.owner_memory import (
    OWNER_MEMORY_FILES,
    OWNER_QUESTION,
    OWNER_QUESTION_ASKED,
    OWNER_QUESTION_TITLE,
    QUESTION_TEXT,
    VERDICT_ON,
    owner_question,
)
from harness_control_plane.owner.keys import MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes
from helm_kit.runner import CommandResult, ToolRunner

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

OWNER_HOST_NAME = "helm-cp.localhost"
PAGE_MS = PAGE_SECONDS * 1000
PHONE = {"width": 375, "height": 812}
NEXT_SECOND_WAIT_SECONDS = 2  # the wait is under one second; the rest is slack for a loaded machine
ANOTHER_KEY = OwnerKey(b"o" * MIN_KEY_BYTES)  # not the project's key, so a code made with it is forged
ANSWER_STEPS = ("answer", "decision", "claim")  # newest first: harness owner commits an approved answer as claim, the owner's D-T, then the answer
# The owner question as one the real CLI can answer and Waiting for you lists: from a module the memory has, with the category the
# owner's D-T takes, on a feature in progress.
BILLING_FEATURE = "BIL-9101"
BILLING_ROADMAP = {"module": "billing", "features": [{"id": BILLING_FEATURE, "title": "Send invoices by email", "status": "in_progress"}]}
ANSWERABLE_QUESTION = owner_question(
    OWNER_QUESTION, OWNER_QUESTION_TITLE, OWNER_QUESTION_ASKED, QUESTION_TEXT,
    {"from": "billing", "category": "process", "feature": BILLING_FEATURE})
REPLY_MEMORY_FILES: dict[str, str] = {
    **OWNER_MEMORY_FILES, "modules/billing/dossier.md": "# billing\n", f"inbox/helm/{OWNER_QUESTION}.md": ANSWERABLE_QUESTION,
    "modules/billing/roadmap.json": json.dumps(BILLING_ROADMAP) + "\n",
}


def owner_origin(web: ControlPlaneServers) -> str:
    """The owner host on the Control Plane's port, once the second it started in has passed: a code issued in that second is refused."""
    wait_until(lambda: time.time() >= math.ceil(web.started_at), NEXT_SECOND_WAIT_SECONDS, "the second after the start")
    return f"http://{OWNER_HOST_NAME}:{web.web_port}"


def memory_subjects(project: Path, git_environ: dict[str, str]) -> list[str]:
    """The memory's commit subjects, newest first."""
    return ToolRunner(git_environ).run(["git", "-C", str(project / MEMORY_FOLDER), "log", "--format=%s"]).stdout.splitlines()


def billing_statuses(project: Path) -> list[str]:
    """The status of each billing feature, as memory's roadmap holds it now."""
    return [feature["status"] for feature in json.loads((project / MEMORY_FOLDER / "modules" / "billing" / "roadmap.json").read_text())["features"]]


def unlock_in_browser(page: Page, origin: str, unlocked: CommandResult) -> None:
    """Types the code `harness web unlock` printed at the owner host's unlock screen, and waits until the login holds."""
    code = UNLOCK_CODE.search(unlocked.stdout)
    assert code is not None, unlocked
    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(code.group(1))
    page.get_by_role("button", name="Unlock").click()
    expect(page.locator("#app")).to_contain_text("You are logged in as the owner until", timeout=PAGE_MS)


def test_owner__when_unlocked_in_a_browser__then_a_reply_from_a_record_page_and_one_from_a_waiting_item_are_written_and_each_page_shows_its_record_settled(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=REPLY_MEMORY_FILES)
    web = start_control_plane(project, owner_environ)
    origin = owner_origin(web)
    app = page.locator("#app")
    recorded = page.get_by_role("heading", name="Recorded", exact=True)

    unlock_in_browser(page, origin, run_unlock(project, owner_environ, web.web_port))
    subjects_before = memory_subjects(project, git_environ)
    page.goto(f"{origin}/decisions/{VERDICT_ON}")
    page.get_by_role("button", name="Confirm", exact=True).click()
    page.get_by_role("button", name="Record it").click()
    expect(recorded).to_be_visible(timeout=PAGE_MS)
    expect(page.get_by_text("active", exact=True)).to_be_visible(timeout=PAGE_MS)  # the record's own status, with no reload
    expect(page).to_have_url(f"{origin}/decisions/{VERDICT_ON}")
    subjects_after_verdict = memory_subjects(project, git_environ)
    page.goto(f"{origin}/waiting?open={OWNER_QUESTION}")
    page.get_by_role("button", name="Approve", exact=True).click()
    page.get_by_role("button", name="Record it").click()
    expect(recorded).to_be_visible(timeout=PAGE_MS)
    expect(page.get_by_text("answered", exact=True)).to_be_visible(timeout=PAGE_MS)
    expect(page).to_have_url(f"{origin}/waiting?open={OWNER_QUESTION}")
    page.get_by_role("link", name="Open the decision").click()
    expect(page.get_by_role("heading", name=QUESTION_TEXT)).to_be_visible(timeout=PAGE_MS)
    page.get_by_role("button", name="Lock").click()
    expect(app).to_contain_text("The owner login has ended.", timeout=PAGE_MS)

    subjects_after_answer = memory_subjects(project, git_environ)
    verdict_written = subjects_after_verdict[: len(subjects_after_verdict) - len(subjects_before)]
    answer_written = subjects_after_answer[: len(subjects_after_answer) - len(subjects_after_verdict)]
    assert [f"{VERDICT_ON} verdict" in subject for subject in verdict_written] == [True], verdict_written
    assert [f" {step} — " in subject and OWNER_QUESTION in subject
            for subject, step in zip_longest(answer_written, ANSWER_STEPS, fillvalue="")] == [True] * len(ANSWER_STEPS), answer_written


def test_owner__when_a_phone_shows_a_reply_to_be_confirmed__then_every_value_of_its_rows_has_the_width_to_be_read(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=REPLY_MEMORY_FILES)
    web = start_control_plane(project, owner_environ)
    origin = owner_origin(web)
    page.set_viewport_size(PHONE)
    unlock_in_browser(page, origin, run_unlock(project, owner_environ, web.web_port))
    form = page.get_by_role("region", name="What you are asked")

    page.goto(f"{origin}/waiting?open={OWNER_QUESTION}")
    form.get_by_role("textbox").fill("Wait for the new printer first.")
    form.get_by_role("button", name="Send as note, keep open").click()  # the longest row name a confirm step has
    expect(form.get_by_role("button", name="Record it")).to_be_visible(timeout=PAGE_MS)
    form.get_by_text("Details", exact=True).click()

    widths = {value.inner_text(): value.bounding_box()["width"] for value in form.locator("dd").all()}
    assert {text: width for text, width in widths.items() if width < PHONE["width"] / 2} == {}, widths


def test_owner_screens__when_the_api_refuses_a_code__then_the_unlock_screen_says_why(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    origin = owner_origin(start_control_plane(project, owner_environ))

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(UnlockCodes(ANOTHER_KEY).mint(time.time()))
    page.get_by_role("button", name="Unlock").click()

    expect(page.get_by_role("alert")).to_contain_text("harness web unlock", timeout=PAGE_MS)


def test_board__when_the_unlocked_owner_moves_a_card_by_drag_then_by_keyboard__then_the_real_cli_writes_each_status_and_the_board_shows_and_announces_it(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=REPLY_MEMORY_FILES)
    web = start_control_plane(project, owner_environ)
    origin = owner_origin(web)
    unlock_in_browser(page, origin, run_unlock(project, owner_environ, web.web_port))
    done_column = page.get_by_role("region", name="done", exact=True)
    in_progress_column = page.get_by_role("region", name="in_progress", exact=True)
    announced = page.locator("[aria-live=polite]")

    control = page.get_by_role("button", name=f"Change status of {BILLING_FEATURE}")
    page.goto(f"{origin}/modules/billing/board")
    expect(control).to_be_visible(timeout=PAGE_MS)  # a card takes a drag only once the page has read the login
    # The pane is on loopback, so a move must go on while the browser reports offline: main.ts has to pass the query defaults for that.
    page.evaluate("window.dispatchEvent(new Event('offline'))")
    page.get_by_role("article", name=BILLING_FEATURE).drag_to(done_column)
    expect(announced).to_contain_text(f"{BILLING_FEATURE} moved from in progress to done", timeout=PAGE_MS)
    page.reload()
    expect(done_column.get_by_role("article", name=BILLING_FEATURE)).to_be_visible(timeout=PAGE_MS)
    assert billing_statuses(project) == ["done"]

    # Back from the card's control by keyboard alone: once the move is written, focus is on that control again.
    control.focus()
    page.keyboard.press("Enter")
    expect(page.get_by_role("button", name="pending", exact=True)).to_be_focused(timeout=PAGE_MS)
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="in progress", exact=True)).to_be_focused(timeout=PAGE_MS)
    page.keyboard.press("Enter")
    expect(announced).to_contain_text(f"{BILLING_FEATURE} moved from done to in progress", timeout=PAGE_MS)

    expect(in_progress_column.get_by_role("article", name=BILLING_FEATURE)).to_be_visible(timeout=PAGE_MS)
    expect(control).to_be_focused(timeout=PAGE_MS)
    assert billing_statuses(project) == ["in_progress"]
