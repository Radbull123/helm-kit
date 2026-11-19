"""The slice's owner e2e: in a real browser, headless, through the real launcher and the real `harness owner`, the owner unlocks,
gives a verdict on a waiting decision, sees it written, and locks."""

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
    run_unlock,
    wait_until,
)
from harness_control_plane.owner.keys import KEY_NAME
from helm_kit.runner import ToolRunner

pytestmark = [pytest.mark.front_end, pytest.mark.e2e]

OWNER_HOST_NAME = "helm-cp.localhost"
# D-CTO-0007 is pending review, listed in read_memory.py's open digest, with a decision text to approve: its Confirm writes it.
VERDICT_ON = "D-CTO-0007"
PAGE_MS = PAGE_SECONDS * 1000
NEXT_SECOND_WAIT_SECONDS = 2  # the wait is under one second; the rest is slack for a loaded machine


def memory_subjects(project: Path, git_environ: dict[str, str]) -> list[str]:
    """The memory's commit subjects, newest first."""
    return ToolRunner(git_environ).run(["git", "-C", str(project / MEMORY_FOLDER), "log", "--format=%s"]).stdout.splitlines()


def test_owner__when_unlocked_in_a_browser__then_a_confirmed_verdict_commits_one_record_through_the_real_cli(
    read_project, owner_environ, git_environ, start_harness_web, page: Page
):
    (read_project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    web = start_harness_web(read_project, owner_environ)
    owner_url = f"http://{OWNER_HOST_NAME}:{web.port()}"
    started = datetime.fromisoformat(web.record()["started_at"]).timestamp()
    # The server refuses a code issued in the second it started, as it would one from before a restart.
    wait_until(lambda: time.time() >= math.ceil(started), NEXT_SECOND_WAIT_SECONDS, "the second after the start")
    unlocked = run_unlock(read_project, owner_environ)
    code = UNLOCK_CODE.search(unlocked.stdout)
    assert code is not None, unlocked
    subjects_before = memory_subjects(read_project, git_environ)
    app = page.locator("#app")

    page.goto(f"{owner_url}/owner/unlock")
    page.get_by_label("Code").fill(code.group(1))
    page.get_by_role("button", name="Unlock").click()
    expect(app).to_contain_text("You are logged in as the owner until", timeout=PAGE_MS)
    page.goto(f"{owner_url}/waiting?open={VERDICT_ON}")
    page.get_by_role("button", name="Confirm", exact=True).click()
    page.get_by_role("button", name="Write it").click()
    expect(page.get_by_role("heading", name="Written", exact=True)).to_be_visible(timeout=PAGE_MS)
    page.get_by_role("button", name="Next item").click()
    expect(page.locator(f"#r-{VERDICT_ON}")).to_have_count(0, timeout=PAGE_MS)
    page.get_by_role("button", name="Lock").click()
    expect(app).to_contain_text("Read-only. Run harness web unlock in your terminal", timeout=PAGE_MS)

    subjects_after = memory_subjects(read_project, git_environ)
    written = subjects_after[: len(subjects_after) - len(subjects_before)]
    assert [f"{VERDICT_ON} verdict" in subject for subject in written] == [True], written
