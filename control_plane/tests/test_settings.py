from pathlib import Path

import pytest

from harness_control_plane.layout import ProjectLocations
from harness_control_plane.settings import WebSettings


def test_a_stray_project_variable_does_not_stop_the_settings_building(memory_project: ProjectLocations, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_WEB_PROJECT", "junk that is not a project")

    settings = WebSettings(project=memory_project)

    assert settings.memory_root == Path(memory_project.memory_dir)


def test_a_project_key_in_the_settings_file_does_not_stop_the_settings_building(memory_project: ProjectLocations) -> None:
    settings_file = memory_project.state_dir / "harness-web.json"
    settings_file.parent.mkdir(parents=True)
    settings_file.write_text('{"project": "junk that is not a project"}')

    settings = WebSettings(project=memory_project)

    assert settings.memory_root == Path(memory_project.memory_dir)
