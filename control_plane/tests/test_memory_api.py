"""What the API says about the memory read it serves, and how PR numbers link: the frame and the record screen read both."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import (LOOPBACK, MEMORY_FOLDER, PUBLIC_PORT, api_client, checked_by_hand, opened,
                                                   run_the_refreshers_check)
from control_plane.tests.record_memory import RECORD_MEMORY_FILES
from harness_control_plane.main import LaunchSlot

QUESTION_FILE = "inbox/helm/archive/Q-billing-9001.md"
ROADMAP_FILE = "modules/billing/roadmap.json"
PR_BASE = "https://example.invalid/acme/pull/"
PR_REPO = "acme/app"


def a_question_made_a_folder(memory: Path) -> Callable[[], None]:
    """Breaks one question as a half-written move would; the repair changes the question's title."""
    (memory / QUESTION_FILE).unlink()
    (memory / QUESTION_FILE).mkdir()

    def repair() -> None:
        (memory / QUESTION_FILE).rmdir()
        (memory / QUESTION_FILE).write_text(RECORD_MEMORY_FILES[QUESTION_FILE].replace("numbered?", "numbered now?"))

    return repair


def a_roadmap_whose_features_is_a_number(memory: Path) -> Callable[[], None]:
    """Breaks the roadmap as a hand edit could; the repair changes the task's status."""
    (memory / ROADMAP_FILE).write_text('{"module": "billing", "features": 5}\n')

    def repair() -> None:
        (memory / ROADMAP_FILE).write_text(RECORD_MEMORY_FILES[ROADMAP_FILE].replace("in_progress", "done"))

    return repair


@pytest.mark.parametrize(("break_memory", "error", "path", "field", "before", "after"), [
    (a_question_made_a_folder, "IsADirectoryError", "/api/questions/Q-billing-9001", "title",
     "How are invoices numbered?", "How are invoices numbered now?"),
    (a_roadmap_whose_features_is_a_number, "TypeError", "/api/tasks/BIL-901", "status", "in_progress", "done"),
], ids=["a question path made a folder", "a roadmap whose features is a number"])
def test_memory_resource__when_memory_cannot_be_read_again__then_the_last_good_read_is_served_and_named(
    record_project, break_memory, error, path, field, before, after
):
    # The error names come from the file system and the parser, not the code under test; a chmod would change no stamp.
    slot = LaunchSlot()
    client = opened(TestClient(checked_by_hand(record_project, slot), base_url=f"http://{LOOPBACK}:{PUBLIC_PORT}"))
    good = client.get("/api/memory").json()
    repair = break_memory(record_project.memory_dir)
    run_the_refreshers_check(client, slot)
    failed, kept = client.get("/api/memory").json(), client.get(path).json()
    repair()
    run_the_refreshers_check(client, slot)
    healed, fresh = client.get("/api/memory").json(), client.get(path).json()
    assert (failed["name"], failed["modules"], failed["reload_failure"]["error"]) == (MEMORY_FOLDER, ["billing"], error)
    assert kept[field] == before
    assert failed["loaded_at"] == good["loaded_at"]
    assert datetime.fromisoformat(healed["loaded_at"]) > datetime.fromisoformat(good["loaded_at"])
    assert (healed["reload_failure"], fresh[field]) == (None, after)


def test_settings_resource__when_asked__then_it_names_how_pr_numbers_link(memory_project):
    reply = api_client(memory_project, pr_url_base=PR_BASE, pr_repo_name=PR_REPO).get("/api/settings")
    assert reply.json() == {"pr_url_base": PR_BASE, "pr_repo_name": PR_REPO}
