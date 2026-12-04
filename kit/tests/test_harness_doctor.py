"""`harness doctor`, pinned whole: every line of its report in order, the count line and the exit code, on the base
memory, on a memory holding one finding of each doctor check, and on the findings that exclude every other."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from kit.tests.harness_runs import MEMORY_FOLDER, OUTCOMES, RunWindow, assert_pinned, copied_project, run_harness

PINS = OUTCOMES / "doctor"
DOCTOR = ("doctor",)


def remove_memory(memory: Path) -> None:
    shutil.rmtree(memory)


def remove_memory_repository(memory: Path) -> None:
    shutil.rmtree(memory / ".git")


# Each finding here stops doctor from reading the memory at all, so it cannot share the every-kind fixture.
EXCLUSIVE_FINDINGS: dict[str, Callable[[Path], None]] = {
    "memory-missing": remove_memory,
    "memory-not-a-repository": remove_memory_repository,
}


def test_doctor__when_the_memory_is_the_base_memory__then_it_exits_0_with_the_pinned_report(base_project, run_environ):
    assert_pinned(run_harness(base_project, run_environ, DOCTOR, RunWindow.opened()), PINS / "base-memory")


def test_doctor__when_the_memory_holds_one_of_every_finding_kind__then_it_prints_the_pinned_report_in_order_the_count_line_and_exits_1(
    doctor_project_source, tmp_path, run_environ
):
    project = copied_project(doctor_project_source, tmp_path)
    assert_pinned(run_harness(project, run_environ, DOCTOR, RunWindow.opened()), PINS / "every-kind")


@pytest.mark.parametrize("case_id", sorted(EXCLUSIVE_FINDINGS))
def test_doctor__when_a_finding_excludes_the_others__then_it_prints_that_findings_pinned_report(case_id, base_project, run_environ):
    window = RunWindow.opened()
    EXCLUSIVE_FINDINGS[case_id](base_project / MEMORY_FOLDER)
    assert_pinned(run_harness(base_project, run_environ, DOCTOR, window), PINS / case_id)
