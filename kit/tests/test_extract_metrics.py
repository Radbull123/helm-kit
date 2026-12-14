"""The weekly metrics name a feature's status at week end in the CLI's own words, so a status the CLI writes is never
read as `other`; the script is loaded from its file, since `bin/` is no package."""

from __future__ import annotations

import importlib.util
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "bin" / "extract_metrics.py"
# The script puts its own folder on the path and imports its neighbour by bare name; both are dropped after the test.
BIN_MODULES = ("extract_metrics", "project_profiles")
WEEK = "2026-W10"
CHANGED_AT = datetime(2026, 3, 4, 9, 0, tzinfo=UTC)  # the Wednesday of that week


@pytest.fixture
def extract_metrics(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPT.parent))
    spec = importlib.util.spec_from_file_location(BIN_MODULES[0], SCRIPT)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass looks its own module up here
    spec.loader.exec_module(module)
    yield module
    for name in BIN_MODULES:
        sys.modules.pop(name, None)


@pytest.mark.parametrize(("status", "reported"), [("retired", "retired"), ("parked", "other")])
def test_status_at_week_end__when_a_feature_ends_the_week_in_a_status__then_it_is_reported_as_itself_only_if_the_cli_writes_it(
    extract_metrics, status, reported
):
    revisions = [(CHANGED_AT, {"id": "BIL-001", "status": status})]

    summary = extract_metrics.summarise_step("BIL-001", revisions, extract_metrics.week_window(WEEK), extract_metrics.OutputIds())

    assert summary.record["status_at_week_end"] == reported
