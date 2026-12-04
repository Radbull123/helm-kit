"""The owner's screens end to end: in a real, headless browser, through the real launcher, Vite, API and `harness owner`, the
owner unlocks, confirms a verdict that commits one record and locks, and a code the API refuses is explained on screen."""

from __future__ import annotations

import math
import time
from datetime import datetime
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import (
    MEMORY_FOLDER,
    PAGE_SECONDS,
    TEST_OWNER_KEY,
    UNLOCK_CODE,
    HarnessWeb,
    control_plane_project,
    run_unlock,
    wait_until,
)
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, VERDICT_ON
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes
from helm_kit.runner import ToolRunner

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

OWNER_HOST_NAME = "helm-cp.localhost"
PAGE_MS = PAGE_SECONDS * 1000
NEXT_SECOND_WAIT_SECONDS = 2  # the wait is under one second; the rest is slack for a loaded machine
ANOTHER_KEY = OwnerKey(b"o" * MIN_KEY_BYTES)  # not the project's key, so a code made with it is forged


def owner_origin(web: HarnessWeb) -> str:
    """The owner host on the Control Plane's port, once the second it started in has passed: a code issued in that second is refused."""
    port = web.port()  # waits for the URL line, after which the run record exists; record() reads it without waiting
    started = datetime.fromisoformat(str(web.record()["started_at"])).timestamp()
    wait_until(lambda: time.time() >= math.ceil(started), NEXT_SECOND_WAIT_SECONDS, "the second after the start")
    return f"http://{OWNER_HOST_NAME}:{port}"


def memory_subjects(project: Path, git_environ: dict[str, str]) -> list[str]:
    """The memory's commit subjects, newest first."""
    return ToolRunner(git_environ).run(["git", "-C", str(project / MEMORY_FOLDER), "log", "--format=%s"]).stdout.splitlines()


def test_owner__when_unlocked_in_a_browser__then_a_confirmed_verdict_commits_one_record_through_the_real_cli(
    tmp_path, git_environ, owner_environ, start_harness_web, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    origin = owner_origin(start_harness_web(project, owner_environ))
    unlocked = run_unlock(project, owner_environ)
    code = UNLOCK_CODE.search(unlocked.stdout)
    assert code is not None, unlocked
    subjects_before = memory_subjects(project, git_environ)
    app = page.locator("#app")

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(code.group(1))
    page.get_by_role("button", name="Unlock").click()
    expect(app).to_contain_text("You are logged in as the owner until", timeout=PAGE_MS)
    page.goto(f"{origin}/reply/{VERDICT_ON}")
    page.get_by_role("button", name="Confirm", exact=True).click()
    page.get_by_role("button", name="Write it").click()
    expect(page.get_by_role("heading", name="Written", exact=True)).to_be_visible(timeout=PAGE_MS)
    page.get_by_role("button", name="Lock").click()
    expect(app).to_contain_text("The owner login has ended.", timeout=PAGE_MS)

    subjects_after = memory_subjects(project, git_environ)
    written = subjects_after[: len(subjects_after) - len(subjects_before)]
    assert [f"{VERDICT_ON} verdict" in subject for subject in written] == [True], written


def test_owner_screens__when_the_api_refuses_a_code__then_the_unlock_screen_says_why(
    tmp_path, git_environ, owner_environ, start_harness_web, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    origin = owner_origin(start_harness_web(project, owner_environ))

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(UnlockCodes(ANOTHER_KEY).mint(time.time()))
    page.get_by_role("button", name="Unlock").click()

    expect(page.get_by_role("alert")).to_contain_text("harness web unlock", timeout=PAGE_MS)
