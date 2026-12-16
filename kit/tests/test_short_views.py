"""The short views of the memory: a decision shown by its title cut to 350 characters in `harness status` and in
decisions/INDEX.md, what doctor makes of that index, and `harness status --quiet`, the counts Helm's tick reads.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kit.tests.roadmap_runs import MEMORY_FOLDER, MODULE, OWNER, decision_file, harness_project, memory_files, run_harness

# 350 characters, one of them a pipe the table escapes: kept whole.
KEPT_TITLE = "Invoices | kept whole " + "k" * 328
KEPT_TITLE_CELL = "Invoices \\| kept whole " + "k" * 328
# 349 characters, then two more: the view keeps the 349 and ends them with an ellipsis.
CUT_KEPT_PART = "Credit notes are cut " + "c" * 328
CUT_TITLE = CUT_KEPT_PART + "XY"
SHORTENED_TITLE = CUT_KEPT_PART + "…"
CUT_STATEMENT = "Credit notes are cut at the edge of the column."
STATUS_DECISIONS = {
    "decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", KEPT_TITLE, "Every invoice keeps its whole title in the view."),
    "decisions/D-T-0003.md": decision_file("D-T-0003", MODULE, "", CUT_TITLE, CUT_STATEMENT).replace("status: active", "status: pending-review"),
}

NEW_TITLE = "Credit notes keep their whole title"
NEW_STATEMENT = "Credit notes show their whole title."
DECIDE_SUPERSEDING = [
    "decide", MODULE, "--decided-by", OWNER, "--category", "domain", "--title", NEW_TITLE, "--statement", NEW_STATEMENT,
    "--supersedes", "D-T-0001", "--why", "the owner reworded the rule",
]
INDEX_HEADER = (
    "# Decisions index\n\n"
    "Written by the CLI. One row per decision, sorted by prefix (D-T, D-CTO, D-CEO), then by number. Never edit by hand.\n\n"
    "| Id | Date | Modules | Category | Status | Decision in one line |\n"
    "|---|---|---|---|---|---|\n"
)


def section(view: str, heading: str) -> str:
    """`view` from the line starting `heading` up to the next `## ` heading."""
    start = view.index(heading)
    return view[start:view.index("\n## ", start) + 1]


def index_path(project: Path) -> Path:
    return project / MEMORY_FOLDER / "decisions" / "INDEX.md"


def decided_on(project: Path) -> str:
    """The date the CLI stamped on D-T-0002, which its index row repeats."""
    record = (project / MEMORY_FOLDER / "decisions" / "D-T-0002.md").read_text()
    return re.search(r'^recorded_at: "?(\d{4}-\d{2}-\d{2})', record, re.MULTILINE).group(1)


@pytest.fixture
def decided_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    """D-T-0001, whose title is 351 characters, superseded by the owner's D-T-0002 through the CLI."""
    first = {"decisions/D-T-0001.md": decision_file("D-T-0001", MODULE, "", CUT_TITLE, CUT_STATEMENT)}
    project = harness_project(tmp_path, git_environ, memory_files(first))
    decided = run_harness(project, git_environ, DECIDE_SUPERSEDING)
    assert decided.exit_code == 0, decided
    return project


def test_status__when_decisions_are_in_force__then_each_row_holds_its_title_cut_to_350_characters_never_its_statement(
    tmp_path, git_environ
):
    project = harness_project(tmp_path, git_environ, memory_files(STATUS_DECISIONS))

    shown = run_harness(project, git_environ, ["status", MODULE])

    assert shown.exit_code == 0, shown
    assert section(shown.stdout, "## Decisions in force") == "\n".join([
        "## Decisions in force (3)",
        "",
        "| Id | Status | Title | By |",
        "|---|---|---|---|",
        f"| D-T-0001 | active | BIL-001 is labelled by area | {OWNER} |",
        f"| D-T-0002 | active | {KEPT_TITLE_CELL} | {OWNER} |",
        f"| D-T-0003 | pending-review | {SHORTENED_TITLE} | {OWNER} |",
        "",
        "",
    ])


def test_decide__when_it_writes_the_index__then_each_row_holds_the_cut_title_with_a_superseded_rows_successor_after_it(
    decided_project
):
    assert index_path(decided_project).read_text() == INDEX_HEADER + (
        f"| D-T-0001 |  | {MODULE} |  | superseded | {SHORTENED_TITLE} Superseded by D-T-0002. |\n"
        f"| D-T-0002 | {decided_on(decided_project)} | {MODULE} | domain | active | {NEW_TITLE} |\n"
    )
