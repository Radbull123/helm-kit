"""`harness web unlock` as the api container runs it, `python -m harness_control_plane.owner.mint` from a project's copy of
this tree; the stack itself is test_compose_stack.py's."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, run_unlock
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES


@pytest.mark.parametrize("key", [None, "k" * (MIN_KEY_BYTES - 1)], ids=["no key", "a key of 31 bytes"])
def test_unlock__when_there_is_no_owner_key__then_it_prints_no_code_but_where_to_add_one(project, owner_environ, key):
    environ = {name: value for name, value in owner_environ.items() if name != KEY_NAME} | ({KEY_NAME: key} if key else {})

    unlocked = run_unlock(project, environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert all(part in unlocked.stderr for part in (KEY_NAME, str(project / ".env"), "start harness web again")), unlocked
    assert key is None or key not in unlocked.stderr


def settings_that_hold(text: str, named: str) -> Callable[[Path], str]:
    """Writes `text` as the settings file; `named` is what the refusal of it must name."""
    def written(project: Path) -> str:
        settings_file = project / ".harness" / "state" / "harness-web.json"
        settings_file.parent.mkdir(parents=True, exist_ok=True)
        settings_file.write_text(text)
        return named

    return written


def a_memory_folder_with_no_memory(project: Path) -> str:
    (project / MEMORY_FOLDER / "STANDARD.md").unlink()
    shutil.rmtree(project / MEMORY_FOLDER / "modules")
    return str(project / MEMORY_FOLDER)


@pytest.mark.parametrize("broken", [
    pytest.param(settings_that_hold('[["refresh_seconds", 1]]', "harness-web.json"), id="a settings file that is a JSON list of pairs, not an object"),
    pytest.param(settings_that_hold('{"refresh_seconds": -1}', "refresh_seconds"), id="a settings file with a refused value"),
    pytest.param(a_memory_folder_with_no_memory, id="a memory folder with no memory"),
])
def test_unlock__when_its_project_cannot_be_used__then_it_says_why_in_its_own_words_without_a_traceback(project, owner_environ, broken):
    named = broken(project)

    unlocked = run_unlock(project, owner_environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert unlocked.stderr.startswith("harness web unlock: ") and named in unlocked.stderr, unlocked
    assert "Traceback" not in unlocked.stderr, unlocked


# The first row needs the check; the second needs it to come before the key is read.
@pytest.mark.parametrize("missing", [(), (KEY_NAME,)], ids=["with the owner key", "with no key"])
def test_unlock__when_run_inside_a_claude_session__then_it_refuses_before_reading_the_key(project, owner_environ, missing):
    environ = {name: value for name, value in owner_environ.items() if name not in missing} | {"CLAUDECODE": "1"}

    unlocked = run_unlock(project, environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert "Only the project's owner runs this" in unlocked.stderr, unlocked
