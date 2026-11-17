from pathlib import Path

import pytest

from harness_control_plane.layout import ProjectLocations
from harness_control_plane.settings import WebSettings


def test_a_stray_project_variable_does_not_stop_the_settings_building(memory_project: ProjectLocations, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_WEB_PROJECT", "junk that is not a project")

    settings = WebSettings(project=memory_project)

    assert settings.memory_root == Path(memory_project.memory_dir)
