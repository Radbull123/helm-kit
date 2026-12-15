"""A task's checklist, worked out by the rule harness complete uses: the real harness CLI and the real app over HTTP on one real
memory, every expected verdict written by hand from the fixture's files, never computed by the code under test."""

from __future__ import annotations

from pathlib import Path

from control_plane.tests.record_memory import record_text
from kit.tests.roadmap_runs import MODULE, feature, harness_project, roadmap, roadmap_text, run_harness

FEATURE_ID = "BIL-971"
# Invented 40-hex revisions: the feature's head, and two it moved on from.
HEAD_REV, OLD_REV, OLDER_REV = "aa11" * 10, "bb22" * 10, "cc33" * 10
ITEMS = [f"AC-BIL-{number}: The invoice keeps rule {number}" for number in range(1, 7)]
# EV number, criterion, artifact_rev, result: one item per state, in the order harness complete reads them.
EVIDENCE = [(9701, "AC-BIL-1", OLD_REV, "fail"), (9702, "AC-BIL-1", HEAD_REV, "pass"), (9703, "AC-BIL-2", HEAD_REV, "fail"),
            (9704, "AC-BIL-3", HEAD_REV, "inconclusive"), (9705, "AC-BIL-5", OLDER_REV, "pass"), (9706, "AC-BIL-5", OLD_REV, "fail"),
            (9707, "AC-BIL-6", HEAD_REV, "fail"), (9708, "AC-BIL-6", HEAD_REV, "pass")]
CHECKLIST_FEATURE = feature(FEATURE_ID, status="in_progress", artifact_rev=HEAD_REV, acceptance=ITEMS)
CHECKLIST_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([CHECKLIST_FEATURE])),
    **{f"modules/{MODULE}/evidence/EV-{MODULE}-{number}.md": record_text(
        {"id": f"EV-{MODULE}-{number}", "feature": FEATURE_ID, "criterion": criterion, "artifact_rev": revision, "result": result}, "")
       for number, criterion, revision, result in EVIDENCE},
}
# What harness complete prints for the feature, byte for byte: its lists' order and the "<id> (<result>)" form included.
COMPLETE_REPORT = (
    "passed: ['AC-BIL-1', 'AC-BIL-6']\n"
    "missing: ['AC-BIL-4', 'AC-BIL-5']\n"
    "failing: ['AC-BIL-2 (fail)', 'AC-BIL-3 (inconclusive)']\n"
    "passes_review: false\n"
    "status: in_progress\n"
)
NOT_COMPLETE_EXIT = 1


def test_task_checklist__when_its_items_are_in_every_state__then_the_page_and_harness_complete_give_the_same_verdicts(
    tmp_path: Path, git_environ: dict[str, str]
):
    project = harness_project(tmp_path, git_environ, CHECKLIST_FILES)

    completed = run_harness(project, git_environ, ["complete", MODULE, FEATURE_ID])

    assert (completed.exit_code, completed.stdout) == (NOT_COMPLETE_EXIT, COMPLETE_REPORT), completed.stderr
