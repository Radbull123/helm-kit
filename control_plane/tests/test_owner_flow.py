"""The owner's screens end to end: in a real, headless browser, through the API and Vite started as their containers start
them and an owner-call relay as `harness web` runs it, the owner unlocks, confirms a verdict that `harness owner` commits as one
record, and locks; and a code the API refuses is explained on screen."""

from __future__ import annotations

import math
import time
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from control_plane.tests.control_plane_runs import (
    MEMORY_FOLDER,
    PAGE_SECONDS,
    STOP_SECONDS,
    TEST_OWNER_KEY,
    control_plane_project,
    wait_until,
)
from control_plane.tests.host_runs import HostPane
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, VERDICT_ON
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes
from helm_kit.runner import ToolRunner

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

OWNER_HOST_NAME = "helm-cp.localhost"
PAGE_MS = PAGE_SECONDS * 1000
ANOTHER_KEY = OwnerKey(b"o" * MIN_KEY_BYTES)  # not the project's key, so a code made with it is forged


def owner_origin(pane: HostPane) -> str:
    """The owner host on the front end's port, once the second the pane answered in has passed: the API refuses a code
    issued in the second it started."""
    served_at = time.time()
    wait_until(lambda: time.time() >= math.ceil(served_at), STOP_SECONDS, "the second after the pane answers")
    return f"http://{OWNER_HOST_NAME}:{pane.web_port}"


def fresh_code() -> str:
    """What `harness web unlock` prints for the project's key; that command asks Docker for the stack, and none runs here."""
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    return UnlockCodes(owner_key).mint(time.time())


def memory_subjects(project: Path, git_environ: dict[str, str]) -> list[str]:
    """The memory's commit subjects, newest first."""
    return ToolRunner(git_environ).run(["git", "-C", str(project / MEMORY_FOLDER), "log", "--format=%s"]).stdout.splitlines()


def test_owner__when_unlocked_in_a_browser__then_a_confirmed_verdict_commits_one_record_through_the_real_cli(
    tmp_path, git_environ, start_host_pane, monkeypatch, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the relay runs harness owner from this process: commit with the test's identity
    origin = owner_origin(start_host_pane(project, relay=True))
    subjects_before = memory_subjects(project, git_environ)
    app = page.locator("#app")

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(fresh_code())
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
    tmp_path, git_environ, start_host_pane, page: Page
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # a key is set, so the code is refused as forged, not for want of one
    origin = owner_origin(start_host_pane(project))

    page.goto(f"{origin}/unlock")
    page.get_by_label("Code").fill(UnlockCodes(ANOTHER_KEY).mint(time.time()))
    page.get_by_role("button", name="Unlock").click()

    expect(page.get_by_role("alert")).to_contain_text("harness web unlock", timeout=PAGE_MS)
