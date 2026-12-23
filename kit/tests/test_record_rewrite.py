"""A record is rewritten whole when a command changes one of its fields, so every field the command does not name must come
back as it was: the hooks and git's history read the file itself, not the command's answer."""

from __future__ import annotations

from kit.tests.roadmap_runs import MEMORY_FOLDER, MODULE, OWNER, harness_project, memory_files, run_harness

OLD_DECISION = "D-T-0001"
OLD_DECISION_TEXT = f"""---
id: {OLD_DECISION}
status: active
superseded_by: []
modules: [{MODULE}]
decided_by: {OWNER}
category: architecture
tags: [target:D-T-0009]
imported_from: {{sheet: 7, rows: [3, 4], checked: true}}
ticket: "0042"
rounds: 2
revisit_when: null
why: "Two words: a colon, and a # sign"
---
# {OLD_DECISION} · Count from January

## Decision
Count from January.
"""


def test_decide__when_it_supersedes_a_decision__then_only_the_fields_it_changes_differ_in_the_old_file(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files({f"decisions/{OLD_DECISION}.md": OLD_DECISION_TEXT}))

    decided = run_harness(project, git_environ, [
        "decide", MODULE, "--statement", "Count from April.", "--decided-by", OWNER, "--category", "architecture",
        "--supersedes", OLD_DECISION, "--source", "a test", "--why", "the year starts in April",
        "--bottom-line", "The count starts in April.",
    ])

    assert (decided.exit_code, decided.stdout.strip()) == (0, "D-T-0002"), decided
    assert (project / MEMORY_FOLDER / "decisions" / f"{OLD_DECISION}.md").read_text() == OLD_DECISION_TEXT.replace(
        "status: active", "status: superseded"
    ).replace("superseded_by: []", "superseded_by: [D-T-0002]")
