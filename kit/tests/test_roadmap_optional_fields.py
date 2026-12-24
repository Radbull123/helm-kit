"""A feature's optional `labels`, `severity`, `brief`, `bottom_line` and `proposed_acceptance` change only through the CLI, and every reader of
roadmap.json keeps working with or without them.

The hooks are started as Claude Code starts them, through `run_hook`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT
from kit.tests.hook_runs import MEMORY_FOLDER, denial, run_hook, tool_call
from kit.tests.roadmap_runs import MODULE, feature, roadmap, roadmap_text

GUARD_HOOK = "memory_guard.py"
FRONTMATTER_HOOK = "memory_frontmatter.py"
RENDER_SCRIPT = REPOSITORY_ROOT / "bin" / "render_roadmap.py"
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
RATED = feature("BIL-001", labels=["ui"], severity="minor", brief="modules/billing/domain/briefs.md#BIL-001")
BARE = feature("BIL-002", priority=2)
WAITING = [{"item": "AC-BIL-1: A paid invoice is locked", "question": "Q-billing-0001"}]


@pytest.fixture
def labelled_roadmap(hook_project):
    """The memory's roadmap file, committed by nobody: the guard's baseline for an edit is the file as it stands."""
    path = hook_project / MEMORY_FOLDER / ROADMAP_FILE
    path.write_text(roadmap_text(roadmap([RATED, BARE])))
    return path


@pytest.mark.parametrize(
    ("tool_name", "tool_input", "flag", "offence"),
    [
        pytest.param(
            "Edit", {"old_string": '"status": "pending"', "new_string": '"status": "done"'}, "--status",
            "status: 'pending' \u2192 'done'",
            id="an existing feature's status edited",
        ),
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
            "Write", {"content": roadmap_text(roadmap([RATED, BARE, feature("BIL-003", priority=3, labels=["ui"])]))}, "--label",
            "labels ['ui']",
            id="a new feature written with labels",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([RATED, BARE, feature("BIL-003", priority=3, severity="minor")]))}, "--severity",
            "severity 'minor'",
            id="a new feature written with a severity",
        ),
        pytest.param(
            "Edit", {"old_string": '"Title of BIL-002"', "new_string": '"Title of BIL-002", "severity": "minor"'}, "--severity",
            "severity: None \u2192 'minor'",
            id="a severity set by hand on a feature that has none",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([feature("BIL-001", labels=["ui"]), BARE]))}, "--severity",
            "severity: 'minor' \u2192 None",
            id="an existing severity cleared by hand",
        ),
        pytest.param(
            "Edit", {"old_string": '"Title of BIL-002"', "new_string": '"Title of BIL-002", "brief": "modules/billing/domain/briefs.md#BIL-002"'}, "--brief",
            "brief: None \u2192 'modules/billing/domain/briefs.md#BIL-002'",
            id="a brief set by hand on a feature that has none",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([RATED, BARE, feature("BIL-003", priority=3, brief="modules/billing/domain/briefs.md#BIL-003")]))},
            "--brief", "brief 'modules/billing/domain/briefs.md#BIL-003'",
            id="a new feature written with a brief",
        ),
        pytest.param(
            "Edit", {"old_string": '"Title of BIL-002"', "new_string": '"Title of BIL-002", "bottom_line": "Exports ship first."'}, "--bottom-line",
            "bottom_line: None \u2192 'Exports ship first.'",
            id="a bottom line set by hand on a feature that has none",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([RATED, BARE, feature("BIL-003", priority=3, bottom_line="Exports ship first.")]))},
            "--bottom-line", "bottom_line 'Exports ship first.'",
            id="a new feature written with a bottom line",
        ),
        pytest.param(
            "Edit", {"old_string": '"Title of BIL-002"', "new_string": f'"Title of BIL-002", "proposed_acceptance": {json.dumps(WAITING)}'}, "--propose",
            f"proposed_acceptance: None \u2192 {WAITING}",
            id="a waiting checklist item set by hand",
        ),
        pytest.param(
            "Write", {"content": roadmap_text(roadmap([RATED, BARE, feature("BIL-003", priority=3, proposed_acceptance=WAITING)]))}, "harness ask",
            f"proposed_acceptance {WAITING}",
            id="a new feature written with a waiting checklist item",
        ),
    ],
)
def test_roadmap_edit__when_it_sets_a_cli_only_field_of_a_feature__then_it_is_denied_with_the_cli_flag_named(
    hook_project, git_environ, labelled_roadmap, tool_name, tool_input, flag, offence
):
    call = tool_call(hook_project, tool_name, {**tool_input, "file_path": str(labelled_roadmap)})

    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))

    assert reason is not None and flag in reason and offence in reason, reason


# Red when, in a scratch copy, `protected_field_problems` passes over a feature the edit no longer holds.
def test_roadmap_edit__when_it_removes_a_feature__then_it_is_denied_naming_the_feature(hook_project, git_environ, labelled_roadmap):
    without_the_first = {"file_path": str(labelled_roadmap), "content": roadmap_text(roadmap([BARE]))}

    reason = denial(run_hook(hook_project, GUARD_HOOK, tool_call(hook_project, "Write", without_the_first), git_environ))

    assert reason is not None and "removes BIL-001" in reason, reason


def test_roadmap_edit__when_it_sets_no_cli_only_field_on_a_roadmap_whose_features_carry_them__then_it_is_allowed(
    hook_project, git_environ, labelled_roadmap
):
    summary_edit = {
        "file_path": str(labelled_roadmap), "old_string": '"summary": "Invoices."', "new_string": '"summary": "Invoices and credit notes."',
    }

    reason = denial(run_hook(hook_project, GUARD_HOOK, tool_call(hook_project, "Edit", summary_edit), git_environ))

    assert reason is None


@pytest.mark.parametrize(
    "features", [[RATED], [feature("BIL-001", status="retired")]], ids=["with", "retired"]
)
def test_frontmatter_hook__when_features_carry_any_value_the_standard_allows__then_it_reports_no_problem(
    hook_project, git_environ, features
):
    path = hook_project / MEMORY_FOLDER / ROADMAP_FILE
    path.write_text(roadmap_text(roadmap(features)))
    written = {"file_path": str(path), "content": path.read_text()}

    checked = run_hook(hook_project, FRONTMATTER_HOOK, tool_call(hook_project, "Write", written), git_environ)

    assert checked.output == {}


def rendered_page(memory: Path, environ: dict[str, str], features: list[dict]) -> CommandResult:
    module_folder = memory / "modules" / MODULE
    module_folder.mkdir(parents=True)
    (module_folder / "roadmap.json").write_text(roadmap_text(roadmap(features)))
    return ToolRunner(environ).run([sys.executable, str(RENDER_SCRIPT), str(module_folder)], cwd=memory)


def test_roadmap_page__when_features_carry_the_optional_fields__then_it_is_the_page_of_the_roadmap_without_them(
    tmp_path, git_environ
):
    without = rendered_page(tmp_path / "plain", git_environ, [feature("BIL-001")])
    carrying = rendered_page(tmp_path / "carrying", git_environ, [RATED])

    assert (without.exit_code, carrying.exit_code) == (0, 0), (without, carrying)
    assert "BIL-001" in carrying.stdout
    assert carrying.stdout == without.stdout


def test_roadmap_page__when_a_feature_is_retired__then_its_list_counts_and_iteration_state_leave_it_out(tmp_path, git_environ):
    page = rendered_page(tmp_path, git_environ, [feature("BIL-001", status="done"), feature("BIL-002", priority=2, status="retired")])

    assert page.exit_code == 0, page
    assert "BIL-002" not in page.stdout
    assert all(shown in page.stdout for shown in ("<td>1 of 1</td>", "</b>of 1 features done", 'badge done">Done</span></h3>')), page.stdout
