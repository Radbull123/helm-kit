"""Which Claude login intake's agent runs on. The whole rule is tested through the classifier, in test_classifier_cli.py."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from intake import config, workspace
from kit.tests.hook_runs import project_layout
from kit.tests.intake_runs import MEETING_SOURCE, SOURCE, ScriptedClient, run_intake


def test_intake__when_the_caller_is_on_another_profile__then_its_sessions_run_on_the_projects_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, project = tmp_path / "home", tmp_path / "shop"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude-caller"))
    monkeypatch.setitem(config.SOURCES, SOURCE, MEETING_SOURCE)
    monkeypatch.setattr(workspace.PROFILES, "WORKSPACE_ROOT", project)  # intake serves the folder its harness/ copy lies in
    project_layout(project, profiles=["~/.claude-work", "~/.claude"])
    client = ScriptedClient([])

    run_intake(tmp_path / "run", client)

    assert client.profiles == [str(home / ".claude-work")] * 2, "the status session and the reading one"
    assert json.loads(client.options.settings or "{}") == {"autoMemoryEnabled": False}, "none of that profile's memory"
