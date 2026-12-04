"""`harness sync-adapters`, which writes outside the memory, and the `progress` word the launcher hands to its own
script: both run as a project runs them, their whole outcome pinned."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kit.tests.harness_runs import ADAPTER_SOURCES, OUTCOMES, PROJECT_FILE, HarnessCase, assert_pinned, assert_unchanged, run_case
from kit.tests.helm_kit_runs import write_files

PINS = OUTCOMES / "adapters_and_progress"
# The wiring value under which sync-adapters itself writes the .claude/skills links, so --codex-only changes which links exist.
SHARED_WIRING = "settings.json"
SYNC_CASES = (
    HarnessCase(case_id="sync-first-run", words=("sync-adapters",), watch_project=True),
    HarnessCase(case_id="sync-rerun", words=("sync-adapters",), setup=(("sync-adapters",),), watch_project=True),
)
SHARED_SYNC_CASES = (
    HarnessCase(case_id="sync-shared-first-run", words=("sync-adapters",), watch_project=True),
    HarnessCase(case_id="sync-shared-codex-only", words=("sync-adapters", "--codex-only"), watch_project=True),
)
PROGRESS_CASES = (
    HarnessCase(case_id="progress-lines", words=("progress", "billing"), watch_project=True),
    HarnessCase(case_id="progress-step-table", words=("progress", "billing", "BIL-002"), watch_project=True),
    HarnessCase(case_id="progress-json", words=("progress", "billing", "--json"), watch_project=True),
)


def with_adapter_sources(project: Path) -> None:
    write_files(project, ADAPTER_SOURCES)


def with_shared_wiring(project: Path) -> None:
    project_file = project / PROJECT_FILE
    settings = json.loads(project_file.read_text())
    project_file.write_text(json.dumps({**settings, "wiring": SHARED_WIRING}))


def with_shared_adapter_sources(project: Path) -> None:
    with_adapter_sources(project)
    with_shared_wiring(project)


@pytest.mark.parametrize("case", SYNC_CASES, ids=lambda case: case.case_id)
def test_sync_adapters__when_run__then_it_writes_the_pinned_project_files_and_prints_one_line_per_change(case, base_project, run_environ):
    assert_pinned(run_case(case, base_project, run_environ, prepare=with_adapter_sources), PINS / case.case_id)


@pytest.mark.parametrize("case", SHARED_SYNC_CASES, ids=lambda case: case.case_id)
def test_sync_adapters__when_wiring_is_shared__then_it_writes_the_pinned_skill_links(case, base_project, run_environ):
    assert_pinned(run_case(case, base_project, run_environ, prepare=with_shared_adapter_sources), PINS / case.case_id)


@pytest.mark.parametrize("case", PROGRESS_CASES, ids=lambda case: case.case_id)
def test_progress__when_a_module_has_features_in_flight__then_it_prints_the_pin_and_writes_nothing(case, base_project, run_environ):
    outcome = run_case(case, base_project, run_environ)
    assert_unchanged(outcome)
    assert_pinned(outcome, PINS / case.case_id)
