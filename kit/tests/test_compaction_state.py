"""The compaction state module's own rule for the forced-compaction log: it names the reasons a line may carry.

The gate and `harness doctor` both use those names; a reason the module does not name is a typo in one of them, and it
is refused where the line would be written, so no line the doctor cannot read ever reaches the log.
"""

from __future__ import annotations

import importlib
import sys
from datetime import datetime, timezone

import pytest

from kit.tests.hook_runs import HOOKS_SOURCE

# The hooks import each other by bare name, so they are loaded with their folder on the path and dropped after.
HOOK_MODULES = ("compaction_state", "handoff_core", "helm_common", "project_settings")


@pytest.fixture
def compaction_state(monkeypatch):
    monkeypatch.syspath_prepend(str(HOOKS_SOURCE))
    yield importlib.import_module("compaction_state")
    for name in HOOK_MODULES:
        sys.modules.pop(name, None)


# Red when, in a scratch copy, `log_forced` writes whatever reason it is given.
def test_log_forced__when_the_reason_is_not_one_the_module_names__then_refused_and_nothing_is_written(
    compaction_state, tmp_path
):
    with pytest.raises(ValueError, match="nearlimit"):
        compaction_state.log_forced(tmp_path, "session-1", 590_000, 660_000, "nearlimit", datetime.now(timezone.utc))
    assert list(tmp_path.iterdir()) == []
