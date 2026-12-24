"""`harness search --any` and `--process`: the searches a lead runs to find questions like its own, not only ones in the same
words, and how a thing was done before.

Entered by the CLI in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

from pathlib import Path

from kit.tests.roadmap_runs import MODULE, OTHER_MODULE, decision_file, harness_project, memory_files, run_writing_nothing

# Four terms; each decision below holds a different number of them.
QUERY = ["invoice", "currency", "rounding", "ledger"]
DECISIONS = {
    "decisions/D-T-0002.md": decision_file("D-T-0002", MODULE, "", "Invoice currency shown on totals"),  # 2 of 4: half
    "decisions/D-T-0003.md": decision_file("D-T-0003", MODULE, "", "Invoice currency rounding goes to the ledger"),  # 4 of 4
    "decisions/D-T-0004.md": decision_file("D-T-0004", MODULE, "", "Invoice dates are ledgered by the calendar"),  # 1 of 4: a longer form counts under --process only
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


def evidence_file(number: int, day: str, why: str, **other_fields: str) -> dict[str, str]:
    evidence_id = f"EV-{MODULE}-{number:04}"
    others = "".join(f'{name}: "{value}"\n' for name, value in other_fields.items())
    return {f"modules/{MODULE}/evidence/{evidence_id}.md": f'---\nid: {evidence_id}\nrecorded_at: {day}T10:00:00Z\ncriterion: AC-BIL-1\nresult: pass\nwhy: "{why}"\n{others}---\n'}


def found_places(printed: str) -> list[str]:
    """The share and place of each result line, in the order printed."""
    return [line.split(" · ")[0] for line in printed.splitlines() if line.startswith("- (")]


def test_search_process__when_passages_hold_some_of_the_words__then_each_kind_lists_those_with_at_least_half_closest_and_newest_first(
    tmp_path: Path, git_environ: dict[str, str]
) -> None:
    progress = (
        "# billing\n\n## 2026-01-05 · Lead\n- Rounding of an invoice.\n\n## 2026-01-06 (late) · Lead\n- Done. The ledger took the invoice.\n- One invoice.\n"
        "- An invoice went out. The ledger is closed.\n- The invoice is paid; the ledger is closed.\n"
        "\n## 2026-01-06 · Lead\n- An invoice joined the ledger.\n"
    )
    evidence = {
        **evidence_file(1, "2026-01-07", "Invoice currency rounding goes to the ledger", bottom_line="Invoice currency rounding goes to the ledger"),
        **evidence_file(2, "2026-01-08", "Invoice dates", bottom_line="The ledger is settled."),
        **evidence_file(3, "2026-01-08", "Invoice currency", ref="the rounding sheet"),
    }
    project = harness_project(tmp_path, git_environ, memory_files({f"modules/{MODULE}/progress.md": progress, **evidence}))
    handoff = project / "tmp" / "billing-lead" / "HANDOFF-billing-lead-2026-01-09.md"
    handoff.parent.mkdir(parents=True)
    handoff.write_bytes(b"\xff\n## Rules\n- Currency rounding of an invoiced sum.\n")
    # Its file's name dates it, not the later day in its heading.
    (handoff.parent / "HANDOFF-ops-2026-01-03.md").write_text("## 2026-01-20\n- Currency rounding of an invoice.\n")

    finished = run_writing_nothing(project, git_environ, ["search", "--process", *QUERY])

    assert found_places(finished.stdout) == [
        f"- (2/4) modules/{MODULE}/progress.md:13", f"- (2/4) modules/{MODULE}/progress.md:7", f"- (2/4) modules/{MODULE}/progress.md:4",
        f"- (4/4) modules/{MODULE}/evidence/EV-{MODULE}-0001.md", f"- (3/4) modules/{MODULE}/evidence/EV-{MODULE}-0003.md",
        f"- (2/4) modules/{MODULE}/evidence/EV-{MODULE}-0002.md",
        "- (3/4) tmp/billing-lead/HANDOFF-billing-lead-2026-01-09.md:3",
        "- (3/4) tmp/billing-lead/HANDOFF-ops-2026-01-03.md:2",
    ], finished
    assert "-0001.md · 2026-01-07 · pass · Invoice currency rounding goes to the ledger · AC-BIL-1\n" in finished.stdout
    assert "-2026-01-09.md:3 · 2026-01-09 · Currency rounding of an invoiced sum.\n" in finished.stdout
    assert "progress.md:7 · 2026-01-06 · The ledger took the invoice.\n" in finished.stdout


def test_search_process__when_more_than_five_of_a_kind_match__then_it_shows_five_and_says_how_many_there_are(tmp_path: Path, git_environ: dict[str, str]) -> None:
    six = {path: text for number in range(1, 7) for path, text in evidence_file(number, f"2026-01-0{number}", "Rounding" + " again" * 60, feature="BIL-001").items()}
    project = harness_project(tmp_path, git_environ, memory_files(six))

    finished = run_writing_nothing(project, git_environ, ["search", "--process", "BIL-001", "rounding"])

    assert found_places(finished.stdout) == [f"- (2/2) modules/{MODULE}/evidence/EV-{MODULE}-000{number}.md" for number in (6, 5, 4, 3, 2)], finished
    assert "Evidence records (6;" in finished.stdout
    assert all(line.endswith(" …") for line in finished.stdout.splitlines() if line.startswith("- (")), finished


def test_search_process__when_a_module_is_named__then_it_shows_that_modules_records_alone(tmp_path: Path, git_environ: dict[str, str]) -> None:
    progress = {f"modules/{module}/progress.md": "## 2026-01-05 · Lead\n- Rounding of an invoice.\n" for module in (MODULE, OTHER_MODULE)}
    others_evidence = {path.replace(MODULE, OTHER_MODULE): text.replace(MODULE, OTHER_MODULE) for path, text in evidence_file(1, "2026-01-05", "Invoice rounding").items()}
    project = harness_project(tmp_path, git_environ, memory_files({**progress, **others_evidence}))
    (project / "tmp").mkdir()
    (project / "tmp" / "HANDOFF-ops-2026-01-09.md").write_text("Rounding of an invoice.\n")

    finished = run_writing_nothing(project, git_environ, ["search", "--process", "invoice", "rounding", "--module", MODULE])

    assert found_places(finished.stdout) == [f"- (2/2) modules/{MODULE}/progress.md:2"], finished


def test_search_process__when_a_handoff_is_a_link__then_it_is_not_read(tmp_path: Path, git_environ: dict[str, str]) -> None:
    project = harness_project(tmp_path, git_environ, memory_files())
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "HANDOFF-other-2026-01-09.md").write_text("Rounding of an invoice.\n")
    (project / "tmp").mkdir()
    (project / "tmp" / "folder").symlink_to(outside)
    (project / "tmp" / "HANDOFF-file-2026-01-09.md").symlink_to(outside / "HANDOFF-other-2026-01-09.md")

    finished = run_writing_nothing(project, git_environ, ["search", "--process", "invoice", "rounding"])

    assert finished.exit_code == 0, finished
    assert found_places(finished.stdout) == []
