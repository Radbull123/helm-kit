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
from helm_kit.runner import ToolRunner

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

OWNER_HOST_NAME = "helm-cp.localhost"
PAGE_MS = PAGE_SECONDS * 1000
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


def test_owner__when_unlocked_in_a_browser__then_a_reply_confirmed_on_a_record_page_and_one_on_a_waiting_item_are_written_through_the_real_cli(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=REPLY_MEMORY_FILES)
    web = start_control_plane(project, owner_environ)
    origin = owner_origin(web)
    unlocked = run_unlock(project, owner_environ, web.web_port)
    code = UNLOCK_CODE.search(unlocked.stdout)
    assert code is not None, unlocked
    subjects_before = memory_subjects(project, git_environ)
    app = page.locator("#app")
    written_heading = page.get_by_role("heading", name="Written", exact=True)

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(code.group(1))
    page.get_by_role("button", name="Unlock").click()
    expect(app).to_contain_text("You are logged in as the owner until", timeout=PAGE_MS)
    page.goto(f"{origin}/decisions/{VERDICT_ON}")
    page.get_by_role("button", name="Confirm", exact=True).click()
    page.get_by_role("button", name="Write it").click()
    expect(written_heading).to_be_visible(timeout=PAGE_MS)
    expect(page).to_have_url(f"{origin}/decisions/{VERDICT_ON}")
    subjects_after_verdict = memory_subjects(project, git_environ)
    page.goto(f"{origin}/waiting?open={OWNER_QUESTION}")
    page.get_by_role("button", name="Approve", exact=True).click()
    page.get_by_role("button", name="Write it").click()
    expect(written_heading).to_be_visible(timeout=PAGE_MS)
    expect(page).to_have_url(f"{origin}/waiting?open={OWNER_QUESTION}")
    page.get_by_role("button", name="Lock").click()
    expect(app).to_contain_text("The owner login has ended.", timeout=PAGE_MS)

    subjects_after_answer = memory_subjects(project, git_environ)
    verdict_written = subjects_after_verdict[: len(subjects_after_verdict) - len(subjects_before)]
    answer_written = subjects_after_answer[: len(subjects_after_answer) - len(subjects_after_verdict)]
    assert [f"{VERDICT_ON} verdict" in subject for subject in verdict_written] == [True], verdict_written
    assert [f" {step} — " in subject and OWNER_QUESTION in subject
            for subject, step in zip_longest(answer_written, ANSWER_STEPS, fillvalue="")] == [True] * len(ANSWER_STEPS), answer_written


def test_owner_screens__when_the_api_refuses_a_code__then_the_unlock_screen_says_why(
    tmp_path, git_environ, owner_environ, start_control_plane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    origin = owner_origin(start_control_plane(project, owner_environ))

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(UnlockCodes(ANOTHER_KEY).mint(time.time()))
    page.get_by_role("button", name="Unlock").click()

    expect(page.get_by_role("alert")).to_contain_text("harness web unlock", timeout=PAGE_MS)
