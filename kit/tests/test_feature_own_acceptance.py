"""A feature may carry acceptance items of its own, whose ids its iteration does not hold; doctor and the front-matter
hook flag a feature's item only when its iteration holds that id with other text.

Doctor is entered by the CLI over a real git memory, the hook as Claude Code starts it, through `run_hook`.
"""

from __future__ import annotations

import pytest

from kit.tests.hook_runs import MEMORY_FOLDER, run_hook, tool_call
from kit.tests.roadmap_runs import MODULE, feature, harness_project, memory_files, roadmap, roadmap_text, run_harness

ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"
FRONTMATTER_HOOK = "memory_frontmatter.py"
SENT = "AC-BIL-1: An invoice is sent."
OWN_ITEM = "AC-BIL-9: A reminder is sent."
# Each case: the iteration's items, the feature's items, the id checked, how many lines must name it.
OWN_ITEM_AND_DRIFT_CASES = [
    pytest.param([SENT], [SENT, OWN_ITEM], "AC-BIL-9", 0, id="an item of the feature's own beside a repeated one"),
    pytest.param([SENT], ["AC-BIL-1: An invoice is posted."], "AC-BIL-1", 1, id="a held id with other text"),
    pytest.param([], [OWN_ITEM], "AC-BIL-9", 0, id="an iteration with no acceptance"),
]


def roadmap_holding(iteration_items: list[str], feature_items: list[str]) -> str:
    """billing's roadmap: BIL-001 carries `feature_items`; its iteration carries `iteration_items`, if any."""
    data = roadmap([feature("BIL-001", acceptance=feature_items)])
    if iteration_items:
        data["iterations"][0].update(acceptance=iteration_items, artifact_rev="abc1234")
    return roadmap_text(data)


@pytest.mark.parametrize(("iteration_items", "feature_items", "checked_id", "flagged_lines"), OWN_ITEM_AND_DRIFT_CASES)
def test_doctor__when_a_feature_item_is_checked_against_its_iteration__then_only_a_held_id_with_other_text_is_warned(
    tmp_path, git_environ, iteration_items, feature_items, checked_id, flagged_lines
):
    files = memory_files({ROADMAP_FILE: roadmap_holding(iteration_items, feature_items)})
    project = harness_project(tmp_path, git_environ, files)

    checked = run_harness(project, git_environ, ["doctor"])

    naming = [line for line in checked.stdout.splitlines() if checked_id in line]
    assert len(naming) == flagged_lines and all("BIL-001" in line for line in naming), checked.stdout


@pytest.mark.parametrize(("iteration_items", "feature_items", "checked_id", "flagged_lines"), OWN_ITEM_AND_DRIFT_CASES)
def test_frontmatter_hook__when_a_feature_item_is_checked_against_its_iteration__then_only_a_held_id_with_other_text_is_a_problem(
    hook_project, git_environ, iteration_items, feature_items, checked_id, flagged_lines
):
    path = hook_project / MEMORY_FOLDER / ROADMAP_FILE
    path.write_text(roadmap_holding(iteration_items, feature_items))
    written = {"file_path": str(path), "content": path.read_text()}

    checked = run_hook(hook_project, FRONTMATTER_HOOK, tool_call(hook_project, "Write", written), git_environ)

    context = checked.output.get("hookSpecificOutput", {}).get("additionalContext", "")
    naming = [line for line in context.splitlines() if line.startswith("- ") and checked_id in line]
    assert len(naming) == flagged_lines and all("BIL-001" in line for line in naming), context
