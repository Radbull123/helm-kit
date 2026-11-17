"""Where this project keeps its files and which Claude profile folders its sessions run under, read from the project's
helm-kit settings, else the generic defaults.

The project is the folder that holds this copy of harness/ (never an env var). Standard library only.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

HARNESS_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = HARNESS_ROOT.parent
CONTROL_FOLDER = ".harness"
PROJECT_FILE_PARTS = (CONTROL_FOLDER, "project.json")
SETTINGS_MODULE_FILE = "project_settings.py"
SETTINGS_MODULE_DIRS = (HARNESS_ROOT / "hooks", WORKSPACE_ROOT / ".claude" / "hooks")
GENERIC_MEMORY_FOLDER = "helm-memory"
GENERIC_STATE_PARTS = (".harness", "state")
GENERIC_PROFILE_FOLDERS = (".claude",)
SETTINGS_MODULE_NAME = "helm_project_settings"


class ProfilesUnavailable(Exception):
    """The project has a settings file, but it cannot be read."""


@dataclass(frozen=True)
class ProjectLocations:
    workspace_root: Path
    memory_dir: Path
    state_dir: Path
    profile_dirs: tuple[Path, ...]


def project_locations(home: Path) -> ProjectLocations:
    settings = project_settings(home)
    if settings is None:
        return ProjectLocations(
            workspace_root=WORKSPACE_ROOT,
            memory_dir=WORKSPACE_ROOT / GENERIC_MEMORY_FOLDER,
            state_dir=WORKSPACE_ROOT.joinpath(*GENERIC_STATE_PARTS),
            profile_dirs=tuple(home / folder for folder in GENERIC_PROFILE_FOLDERS),
        )
    return ProjectLocations(
        workspace_root=settings.root,
        memory_dir=settings.committed_memory_dir,
        state_dir=settings.state_dir,
        profile_dirs=tuple(settings.profile_dirs),
    )


def profile_dirs(home: Path) -> list[Path]:
    return list(project_locations(home).profile_dirs)


def project_settings(home: Path) -> Any | None:
    """The project's settings object, or None when the workspace has no project file and no `.harness/` that lost one."""
    project_file = WORKSPACE_ROOT.joinpath(*PROJECT_FILE_PARTS)
    has_project_file = os.path.lexists(project_file)
    if not has_project_file and not os.path.lexists(WORKSPACE_ROOT / CONTROL_FOLDER):
        return None
    module_file = next((folder / SETTINGS_MODULE_FILE for folder in SETTINGS_MODULE_DIRS if (folder / SETTINGS_MODULE_FILE).is_file()), None)
    if module_file is None:
        raise ProfilesUnavailable(f"{project_file if has_project_file else project_file.parent} exists, but {SETTINGS_MODULE_FILE} was not found next to the harness")
    try:
        module_spec = importlib.util.spec_from_file_location(SETTINGS_MODULE_NAME, module_file)
        settings_module = importlib.util.module_from_spec(module_spec)
        sys.modules[SETTINGS_MODULE_NAME] = settings_module  # @dataclass looks its module up here on Python < 3.13
        module_spec.loader.exec_module(settings_module)
        if not has_project_file:
            settings_module.check_control_folder(WORKSPACE_ROOT)
            return None
        return settings_module.load_project_settings({"CLAUDE_PROJECT_DIR": str(WORKSPACE_ROOT)}, home)
    except Exception as error:  # noqa: BLE001 - any failure is reported as unavailable settings, never as defaults
        raise ProfilesUnavailable(f"{type(error).__name__}: {error}") from error
