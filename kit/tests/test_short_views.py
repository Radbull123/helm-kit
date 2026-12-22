"""The short views of the memory: a decision shown by its title cut to 350 characters in `harness status` and in
decisions/INDEX.md, what doctor makes of that index, and `harness status --quiet`, the counts Helm's tick reads.

Each rule is entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kit.tests.helm_kit_runs import git_lines
from kit.tests.roadmap_runs import (
    MEMORY_FOLDER, MODULE, OTHER_MODULE, OWNER, decision_file, feature, harness_project, memory_files, question_file, roadmap,
    roadmap_text, run_harness,
)

HELM_MODULE = "helm"
# 350 characters, one of them a pipe the table escapes: kept whole.
KEPT_TITLE = "Invoices | kept whole " + "k" * 328
KEPT_TITLE_CELL = "Invoices \\| kept whole " + "k" * 328
# 349 characters, then two more: the view keeps the 349 and ends them with an ellipsis.
CUT_KEPT_PART = "Credit notes are cut " + "c" * 328
CUT_TITLE = CUT_KEPT_PART + "XY"
TITLE_LIMIT = 350
assert len(KEPT_TITLE) == TITLE_LIMIT and len(CUT_TITLE) == TITLE_LIMIT + 1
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
    "--supersedes", "D-T-0001", "--why", "the owner reworded the rule", "--bottom-line", "A credit note's title is never cut in a view.",
]
INDEX_HEADER = (
    "# Decisions index\n\n"
    "Written by the CLI. One row per decision, sorted by prefix (D-T, D-CTO, D-CEO), then by number. Never edit by hand.\n\n"
    "| Id | Date | Modules | Category | Status | Decision in one line |\n"
    "|---|---|---|---|---|---|\n"
)
QUIET_FILES = {
    f"modules/{MODULE}/roadmap.json": roadmap_text(roadmap([
        feature("BIL-001"), feature("BIL-002", status="in_progress"), feature("BIL-003", status="done"), feature("BIL-004", status="retired"),
    ])),
    # Q-billing-0001 from memory_files is open; this one is partial, as the CLI leaves a held default in processing/, and
    # holds the default until the owner's ok.
    "inbox/helm/processing/Q-billing-0002.md": question_file("Q-billing-0002", MODULE, "").replace(
        "status: open\n", "status: partial\nheld_until: owner-ok\nlead_answer: D-T-0001\n"
    ),
    "inbox/helm/archive/Q-billing-0003.md": question_file("Q-billing-0003", MODULE, "").replace("status: open", "status: answered"),
    # Three more open questions: five in all, a count none of the other lines shares.
    **{
        f"inbox/helm/Q-billing-{number:04d}.md": question_file(f"Q-billing-{number:04d}", MODULE, "")
        for number in (11, 12, 13)
    },
    # Outbox: four unfiled answers (three answered, one corrected), a filed answer and a filed correction, and a held note
    # that is no answer.
    f"outbox/{MODULE}/Q-billing-0004.answered.md": "---\nquestion: Q-billing-0004\n---\nThe count starts in 2020.\n",
    f"outbox/{MODULE}/Q-billing-0005.answered.md": "---\nquestion: Q-billing-0005\n---\nThe count starts in 2021.\n",
    f"outbox/{MODULE}/Q-billing-0009.answered.md": "---\nquestion: Q-billing-0009\n---\nThe count starts in 2022.\n",
    f"outbox/{MODULE}/Q-billing-0010.answered.md": "---\nquestion: Q-billing-0010\n---\nThe count starts in 2023.\n",
    f"outbox/{MODULE}/D-T-0008.corrected.md": "---\ndecision: D-T-0012\nreplaces: D-T-0008\n---\nThe decision names the right year.\n",
    f"outbox/{MODULE}/D-T-0007.corrected.md": "---\ndecision: D-T-0011\nreplaces: D-T-0007\n---\nThe decision names the right month.\n",
    f"outbox/{MODULE}/Q-billing-0006.held.md": "---\nquestion: Q-billing-0006\n---\nHeld until the owner's ok.\n",
    f"modules/{MODULE}/qa.md": (
        f"# {MODULE} Q&A\n\n## Q-billing-0005 · 2026-01-10\n- **Question:** Which year starts the count?\n"
        "\n## D-T-0007 · 2026-01-11\n- **Question:** Which month starts the count?\n"
    ),
    f"modules/{MODULE}/actions/A-billing-0001.md": "---\nid: A-billing-0001\nkind: deploy\ntarget: staging\nstatus: requested\n---\n",
    f"modules/{MODULE}/actions/A-billing-0002.md": "---\nid: A-billing-0002\nkind: deploy\ntarget: production\nstatus: uncertain\n---\n",
    f"modules/{MODULE}/actions/A-billing-0003.md": "---\nid: A-billing-0003\nkind: notify\ntarget: finance\nstatus: requested\n---\n",
    f"modules/{MODULE}/actions/A-billing-0004.md": (
        "---\nid: A-billing-0004\nkind: notify\ntarget: finance\nstatus: succeeded\noutcome_of: A-billing-0003\n---\n"
    ),
    # A requested action whose outcome is uncertain: the outcome is open and the request is not. Three requested and two
    # uncertain actions are open in all.
    f"modules/{MODULE}/actions/A-billing-0005.md": "---\nid: A-billing-0005\nkind: deploy\ntarget: staging\nstatus: requested\n---\n",
    f"modules/{MODULE}/actions/A-billing-0006.md": "---\nid: A-billing-0006\nkind: notify\ntarget: sales\nstatus: requested\n---\n",
    f"modules/{MODULE}/actions/A-billing-0007.md": (
        "---\nid: A-billing-0007\nkind: deploy\ntarget: staging\nstatus: uncertain\noutcome_of: A-billing-0005\n---\n"
    ),
    f"modules/{MODULE}/actions/A-billing-0008.md": "---\nid: A-billing-0008\nkind: notify\ntarget: support\nstatus: requested\n---\n",
    # Helm's own module lists every team's held defaults.
    f"modules/{HELM_MODULE}/roadmap.json": roadmap_text(roadmap([feature("HLM-001")], HELM_MODULE, "HLM")),
}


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


def commit_index(project: Path, environ: dict[str, str], index_text: str) -> None:
    """A hand edit of the index, committed, so doctor finds no uncommitted change to report instead."""
    index_path(project).write_text(index_text)
    git_lines(project / MEMORY_FOLDER, environ, "commit", "--quiet", "-m", "a hand edit of the index", "--", "decisions/INDEX.md")


def index_findings(doctor_output: str) -> list[str]:
    """Doctor's PROBLEM and WARNING lines that name the decisions index."""
    return [line for line in doctor_output.splitlines() if line.startswith(("PROBLEM", "WARNING")) and "decisions/INDEX.md" in line]


def test_doctor__when_a_write_command_just_wrote_the_index__then_it_reports_nothing_about_the_index(decided_project, git_environ):
    checked = run_harness(decided_project, git_environ, ["doctor"])

    assert checked.stdout.splitlines()[-1].endswith("problem(s)"), checked
    assert index_findings(checked.stdout) == [], checked.stdout


def test_doctor__when_an_index_rows_status_disagrees_with_its_decision_file__then_it_reports_a_problem_naming_the_index(
    decided_project, git_environ
):
    commit_index(decided_project, git_environ, index_path(decided_project).read_text().replace("| active |", "| revoked |"))

    checked = run_harness(decided_project, git_environ, ["doctor"])

    assert [finding.split(" ", 1)[0] for finding in index_findings(checked.stdout)] == ["PROBLEM"], checked.stdout


def test_doctor__when_the_index_differs_from_the_rendering_only_in_its_last_column__then_it_warns_naming_the_fix_and_counts_no_problem(
    decided_project, git_environ
):
    fresh = run_harness(decided_project, git_environ, ["doctor"])
    commit_index(decided_project, git_environ, INDEX_HEADER + (
        f"| D-T-0001 |  | {MODULE} |  | superseded | {CUT_STATEMENT} Superseded by D-T-0002. |\n"
        f"| D-T-0002 | {decided_on(decided_project)} | {MODULE} | domain | active | {NEW_STATEMENT} |\n"
    ))

    stale = run_harness(decided_project, git_environ, ["doctor"])

    findings = index_findings(stale.stdout)
    assert len(findings) == 1 and findings[0].startswith("WARNING") and "decide" in findings[0], stale.stdout
    assert stale.stdout.splitlines()[-1] == fresh.stdout.splitlines()[-1], (fresh.stdout, stale.stdout)


@pytest.mark.parametrize(
    ("module", "counts"),
    [
        pytest.param(MODULE, ["1 pending, 1 in_progress, 0 blocked", "5", "4", "1", "3", "2"], id="open and settled items of each kind, no two counts alike"),
        pytest.param(OTHER_MODULE, ["1 pending, 0 in_progress, 0 blocked", "0", "0", "0", "0", "0"], id="another module with no outbox, qa.md, actions or held default of its own"),
        pytest.param(HELM_MODULE, ["1 pending, 0 in_progress, 0 blocked", "0", "0", "1", "0", "0"], id="helm, whose view lists every team's held default"),
    ],
)
def test_status_quiet__when_a_module_holds_open_and_settled_items__then_it_prints_only_the_counts_of_what_is_open(
    tmp_path, git_environ, module, counts
):
    project = harness_project(tmp_path, git_environ, memory_files(QUIET_FILES))

    shown = run_harness(project, git_environ, ["status", module, "--quiet"])

    features, questions, unfiled, held, requested, uncertain = counts
    assert (shown.exit_code, shown.stdout) == (0, "\n".join([
        f"# Module: {module} (quiet)",
        f"Open features: {features}",
        f"Open questions: {questions}",
        f"Outbox answers not filed in qa.md: {unfiled}",
        f"Held defaults awaiting Anna's ok: {held}",
        f"Actions not settled (requested): {requested}",
        f"Uncertain actions: {uncertain}",
        f"Full view: harness status {module}",
    ]) + "\n"), shown
