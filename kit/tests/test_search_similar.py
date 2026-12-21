"""`harness search --any`: the search a lead runs to find questions like its own, not only ones in the same words.

Entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

from kit.tests.roadmap_runs import MODULE, decision_file, harness_project, memory_files, run_writing_nothing

# Four terms; each decision below holds a different number of them.
QUERY = ["invoice", "currency", "rounding", "ledger"]
DECISIONS = {
    "decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", "Invoice currency shown on totals"),  # 2 of 4: half
    "decisions/D-T-0003.md": decision_file("D-T-0003", MODULE, "", "Invoice currency rounding goes to the ledger"),  # 4 of 4
    "decisions/D-T-0004.md": decision_file("D-T-0004", MODULE, "", "Invoice dates follow the calendar"),  # 1 of 4
}


def test_search_any__when_records_hold_some_of_the_terms__then_it_lists_those_with_at_least_half_closest_first(
    tmp_path: Path, git_environ: dict[str, str]
) -> None:
    project = harness_project(tmp_path, git_environ, memory_files(DECISIONS))

    finished = run_writing_nothing(project, git_environ, ["search", *QUERY, "--any"])

    assert finished.exit_code == 0, finished
    decision_lines = [line for line in finished.stdout.splitlines() if " D-T-" in line]
    assert [line.split("]")[0].split("[")[0].strip() for line in decision_lines] == ["- (4/4) D-T-0003", "- (2/4) D-T-0002"]
    assert "D-T-0004" not in finished.stdout
