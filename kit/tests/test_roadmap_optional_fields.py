"""A feature's optional `labels` and `severity` change only through the CLI, and every reader of roadmap.json keeps working
with or without them.

The hooks are started as Claude Code starts them, through `run_hook`.
"""

from __future__ import annotations

import pytest

from kit.tests.hook_runs import MEMORY_FOLDER, denial, run_hook, tool_call
from kit.tests.roadmap_runs import MODULE, feature, roadmap, roadmap_text

GUARD_HOOK = "memory_guard.py"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
RATED = feature("BIL-001", labels=["ui"], severity="minor")


@pytest.fixture
def labelled_roadmap(hook_project):
    """The memory's roadmap file, committed by nobody: the guard's baseline for an edit is the file as it stands."""
    path = hook_project / MEMORY_FOLDER / ROADMAP_FILE
    path.write_text(roadmap_text(roadmap([RATED])))
    return path


@pytest.mark.parametrize(
    ("tool_name", "tool_input", "flag", "offence"),
    [
        pytest.param(
            "Edit", {"old_string": '"severity": "minor"', "new_string": '"severity": "major"'}, "--severity",
            "severity: 'minor' \u2192 'major'",
            id="an existing feature's severity edited",
        ),
        pytest.param(
            "Edit", {"old_string": '"ui"', "new_string": '"ux"'}, "--label",
            "labels: ['ui'] \u2192 ['ux']",
            id="an existing feature's labels edited",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([RATED, feature("BIL-002", priority=2, labels=["ui"])]))}, "--label",
            "labels ['ui']",
            id="a new feature written with labels",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([RATED, feature("BIL-002", priority=2, severity="minor")]))}, "--severity",
            "severity 'minor'",
            id="a new feature written with a severity",
        ),
    ],
)
def test_roadmap_edit__when_it_sets_a_cli_only_field_of_a_feature__then_it_is_denied_with_the_cli_flag_named(
    hook_project, git_environ, labelled_roadmap, tool_name, tool_input, flag, offence
):
    call = tool_call(hook_project, tool_name, {**tool_input, "file_path": str(labelled_roadmap)})

    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))

    assert reason is not None and flag in reason and offence in reason, reason


def test_roadmap_edit__when_it_sets_no_cli_only_field_on_a_roadmap_whose_features_carry_them__then_it_is_allowed(
    hook_project, git_environ, labelled_roadmap
):
    summary_edit = {
        "file_path": str(labelled_roadmap), "old_string": '"summary": "Invoices."', "new_string": '"summary": "Invoices and credit notes."',
    }

    reason = denial(run_hook(hook_project, GUARD_HOOK, tool_call(hook_project, "Edit", summary_edit), git_environ))

    assert reason is None
