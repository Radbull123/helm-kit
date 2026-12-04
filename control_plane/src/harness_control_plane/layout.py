"""The folders this copy runs from are named once, here, and the project's own locations are read by the entry point that starts, never when a module is imported."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Self

from harness_control_plane.models import FrozenModel

HARNESS_FOLDER_LEVELS_UP = 3  # harness/control_plane/src/harness_control_plane/layout.py
PROFILES_MODULE_NAME = "helm_project_profiles"
PROJECT_FILE_PARTS = (".harness", "project.json")


class HarnessLayout(FrozenModel):
    """Where one copy of the harness lives, and the files of it the Control Plane uses."""

    root: Path

    @classmethod
    def of_this_copy(cls) -> Self:
        return cls(root=Path(__file__).resolve().parents[HARNESS_FOLDER_LEVELS_UP])

    @property
    def project_root(self) -> Path:
        return self.root.parent

    @property
    def project_file(self) -> Path:
        return self.project_root.joinpath(*PROJECT_FILE_PARTS)

    @property
    def harness_py(self) -> Path:
        return self.root / "bin" / "harness.py"

    @property
    def profiles_module(self) -> Path:
        return self.root / "bin" / "project_profiles.py"

    @property
    def control_plane_folder(self) -> Path:
        return self.root / "control_plane"

    @property
    def web_folder(self) -> Path:
        return self.control_plane_folder / "web"

    @property
    def package_json(self) -> Path:
        return self.web_folder / "package.json"

    @property
    def vite_entry(self) -> Path:
        return self.web_folder / "node_modules" / "vite" / "bin" / "vite.js"


class ProjectLocations(FrozenModel):
    """Memory, workspace and state folder of the project this copy sits in, from its project file or the generic defaults."""

    workspace_root: Path
    memory_dir: Path
    state_dir: Path

    @classmethod
    def of(cls, layout: HarnessLayout, home: Path) -> Self:
        """bin/project_profiles.py is the one reader of the project file; it is loaded from this copy, not from the package path."""
        profiles_file = layout.profiles_module
        module_spec = importlib.util.spec_from_file_location(PROFILES_MODULE_NAME, profiles_file)
        if not profiles_file.is_file() or module_spec is None or module_spec.loader is None:
            raise ImportError(f"{profiles_file} is missing: this package needs harness/bin/project_profiles.py next to it")
        profiles_module = importlib.util.module_from_spec(module_spec)
        sys.modules[PROFILES_MODULE_NAME] = profiles_module
        module_spec.loader.exec_module(profiles_module)
        locations = profiles_module.project_locations(home)
        return cls(workspace_root=locations.workspace_root, memory_dir=locations.memory_dir, state_dir=locations.state_dir)
