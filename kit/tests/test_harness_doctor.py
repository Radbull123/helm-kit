"""`harness doctor`, pinned whole: every line of its report in order, the count line and the exit code."""

from __future__ import annotations

from kit.tests.harness_runs import OUTCOMES, RunWindow, assert_pinned, run_harness

PINS = OUTCOMES / "doctor"
DOCTOR = ("doctor",)


def test_doctor__when_the_memory_is_the_base_memory__then_it_exits_0_with_the_pinned_report(base_project, run_environ):
    assert_pinned(run_harness(base_project, run_environ, DOCTOR, RunWindow.opened()), PINS / "base-memory")
