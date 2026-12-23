"""The day's Summary, which `digest build --bottom-line` writes into the digest file and no later write drops."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult
from kit.tests.digest_runs import dated_project, decision_text, memory_state
from kit.tests.roadmap_runs import MEMORY_FOLDER, run_harness

DAY = "2026-11-06"
SUMMARY = "Invoices go out by email."
WRITTEN = f"## Summary\n{SUMMARY}\n\n## Decisions pending review\n"


def pending_project(tmp_path: Path, environ: Mapping[str, str]) -> Path:
    decision = decision_text("D-CTO-0001", f"{DAY}T10:00:00Z")
    return dated_project(tmp_path, environ, f"{DAY}T12:00:00Z", {"decisions/D-CTO-0001.md": decision})


def build(project: Path, environ: Mapping[str, str], *flags: str) -> CommandResult:
    return run_harness(project, environ, ["digest", "build", "--date", DAY, *flags])


def digest_file(project: Path) -> Path:
    return project / MEMORY_FOLDER / "digest" / f"{DAY}.md"


def test_digest_build__when_the_summary_fits__then_the_file_holds_it_on_one_line_before_the_decisions(tmp_path, git_environ):
    project = pending_project(tmp_path, git_environ)
    built = build(project, git_environ, "--bottom-line", "  Invoices go out\nby email.  ")
    assert built.ok, built.stderr
    assert WRITTEN in digest_file(project).read_text()


@pytest.mark.parametrize(
    ("text", "fault"),
    [("One. Two. Three. Four.", "--bottom-line has 4 sentences"), ("", "--bottom-line is empty")],
    ids=["too-many-sentences", "empty"],
)
def test_digest_build__when_the_summary_breaks_the_rule__then_it_is_refused_and_nothing_is_written(tmp_path, git_environ, text, fault):
    project = pending_project(tmp_path, git_environ)
    state_before = memory_state(project, git_environ)
    refused = build(project, git_environ, "--bottom-line", text)
    assert refused.exit_code == 1 and fault in refused.stderr
    assert not digest_file(project).exists() and memory_state(project, git_environ) == state_before


def test_digest_build__when_it_is_run_again_without_the_flag__then_the_summary_stays(tmp_path, git_environ):
    project = pending_project(tmp_path, git_environ)
    assert build(project, git_environ).ok
    assert "## Summary" not in digest_file(project).read_text()
    assert build(project, git_environ, "--bottom-line", SUMMARY).ok
    assert build(project, git_environ).ok
    assert WRITTEN in digest_file(project).read_text()


def test_verdict__when_it_rewrites_the_digest_file__then_the_summary_stays(tmp_path, git_environ):
    project = pending_project(tmp_path, git_environ)
    assert build(project, git_environ, "--bottom-line", SUMMARY).ok
    ruled = run_harness(project, git_environ, ["verdict", "D-CTO-0001", "ok", "--source", "chat"])
    assert ruled.ok, ruled.stderr
    text = digest_file(project).read_text()
    assert WRITTEN in text and "| ok |" in text
