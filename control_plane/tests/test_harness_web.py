"""`harness web unlock` as the api container runs it, `python -m harness_control_plane.owner.mint` from a project's copy of
this tree; the stack itself is test_compose_stack.py's."""

from __future__ import annotations

import shutil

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


@pytest.mark.parametrize(("settings_text", "named"), [("{not json", "harness-web.json"), ('[["refresh_seconds", 1]]', "harness-web.json"),
                                                      ('{"refresh_seconds": -1}', "refresh_seconds")],
                         ids=["not JSON", "a JSON list of pairs, not an object", "a refused value"])
def test_unlock__when_the_settings_file_cannot_be_used__then_it_says_why_in_its_own_words_without_a_traceback(
    project, owner_environ, settings_text, named
):
    settings_file = project / ".harness" / "state" / "harness-web.json"
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(settings_text)

    unlocked = run_unlock(project, owner_environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert unlocked.stderr.startswith("harness web unlock: ") and named in unlocked.stderr, unlocked
    assert "Traceback" not in unlocked.stderr, unlocked


def test_unlock__when_the_memory_folder_holds_no_memory__then_it_says_so_naming_the_folder_without_a_traceback(project, owner_environ):
    memory = project / MEMORY_FOLDER
    (memory / "STANDARD.md").unlink()
    shutil.rmtree(memory / "modules")

    unlocked = run_unlock(project, owner_environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert unlocked.stderr.startswith("harness web unlock: "), unlocked
    assert "memory_root" in unlocked.stderr and str(memory) in unlocked.stderr, unlocked
    assert "Traceback" not in unlocked.stderr, unlocked
