"""An owner preview through the real `harness owner --dry-run` the pane signs for: it answers while another holder has the
memory lock, and it leaves the memory's files and history as it found them."""

from __future__ import annotations

import fcntl
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, TEST_OWNER_KEY, control_plane_project
from control_plane.tests.loop_runs import in_own_loop
from control_plane.tests.owner_memory import DIGEST_DAY, OWNER_MEMORY_FILES, SHOWN_TAG, VERDICT_ON
from harness_control_plane.owner.forms import VerdictAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import CliRunner
from kit.tests.helm_kit_runs import git_lines

LOCK_FILE = ".lock"  # the CLI's LOCK_FILE_NAME in src/harness_core/memory/repository.py: every memory write flocks it
PREVIEW_LIMIT_SECONDS = 20  # bounds only a preview that waits on the lock; one that does not ends well inside it
UNKNOWN_TAG = "rec:00000000"  # no fixture text has this tag, so the CLI refuses it and names the current one
APPROVED = VerdictAction(kind="verdict", decision_id=VERDICT_ON, verdict="ok", rec_tag=SHOWN_TAG)
STALE = APPROVED.model_copy(update={"rec_tag": UNKNOWN_TAG})
# Worked out by hand from the fixture: an ok rewrites the decision, the decisions index and the open digest's verdict cell.
APPROVED_FILES = [f"decisions/{VERDICT_ON}.md", "decisions/INDEX.md", f"digest/{DIGEST_DAY}.md"]


@pytest.fixture
def owner_runner(tmp_path: Path, git_environ: dict[str, str], monkeypatch: pytest.MonkeyPatch) -> CliRunner:
    """The pane's runner on a memory with no .gitignore, as an unseeded memory has, so a stray lock file shows in git status."""
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git runs with the test's identity, never the developer's
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    return CliRunner(owner_key, project / MEMORY_FOLDER, harness_py=project / "harness" / "bin" / "harness.py",
                     timeout_seconds=PREVIEW_LIMIT_SECONDS)


@pytest.mark.parametrize(("action", "expected"), [(APPROVED, ("preview", APPROVED_FILES, "")), (STALE, ("refused", [], SHOWN_TAG))],
                         ids=["ok", "a stale tag"])
def test_owner_preview__when_the_memory_lock_is_held__then_it_answers_without_waiting(owner_runner, action, expected):
    with open(owner_runner.memory_root / LOCK_FILE, "w") as lock_handle:
        fcntl.flock(lock_handle, fcntl.LOCK_EX)  # as a write in another process holds it; a preview that waits runs out its limit
        result = in_own_loop(owner_runner.run(action, dry_run=True))

    assert (result.status, result.preview.files if result.preview else [], result.current_rec_tag) == expected


def memory_state(memory: Path, git_environ: dict[str, str]) -> list[str]:
    return [*git_lines(memory, git_environ, "status", "--porcelain", "--ignored", "--untracked-files=all"),
            *git_lines(memory, git_environ, "rev-parse", "HEAD")]


@pytest.mark.parametrize(("action", "status"), [(APPROVED, "preview"), (STALE, "refused")], ids=["ok", "a stale tag"])
def test_owner_preview__when_run_on_an_unseeded_memory__then_git_status_and_head_are_unchanged(owner_runner, git_environ, action, status):
    before = memory_state(owner_runner.memory_root, git_environ)

    result = in_own_loop(owner_runner.run(action, dry_run=True))

    assert (result.status, memory_state(owner_runner.memory_root, git_environ)) == (status, before)


def test_owner_preview__when_the_text_changed_after_the_page_showed_it__then_the_refusal_has_the_words_the_page_knows_it_by(owner_runner):
    refused = in_own_loop(owner_runner.run(STALE, dry_run=True))

    # TEXT_CHANGED_MARK in web/src/owner/ownerSentences.ts is a part of this sentence: when the CLI's words change, change the mark and its tests too.
    assert refused.reason == f"{VERDICT_ON} changed after the page showed it: you saw {UNKNOWN_TAG}; it is now {SHOWN_TAG}. Reload and read it again"
