"""`harness web unlock` as the api container runs it, `python -m harness_control_plane.owner.mint` from a project's copy of
this tree; the stack itself is test_compose_stack.py's."""

from __future__ import annotations

import pytest

from control_plane.tests.control_plane_runs import run_unlock
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES


@pytest.mark.parametrize("key", [None, "k" * (MIN_KEY_BYTES - 1)], ids=["no key", "a key of 31 bytes"])
def test_unlock__when_there_is_no_owner_key__then_it_prints_no_code_but_where_to_add_one(project, owner_environ, key):
    environ = {name: value for name, value in owner_environ.items() if name != KEY_NAME} | ({KEY_NAME: key} if key else {})

    unlocked = run_unlock(project, environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert all(part in unlocked.stderr for part in (KEY_NAME, str(project / ".env"), "start harness web again")), unlocked
    assert key is None or key not in unlocked.stderr
