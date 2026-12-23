"""Where intake keeps files outside a run folder: the root of the project this copy sits in (the folder holding harness/)."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

HARNESS_FOLDER_LEVELS_UP = 5  # harness/core/skills/intake/src/intake/workspace.py
HARNESS_ROOT = Path(__file__).resolve().parents[HARNESS_FOLDER_LEVELS_UP]
PROFILES_MODULE_FILE = HARNESS_ROOT / "bin" / "project_profiles.py"
PROFILES_MODULE_NAME = "helm_project_profiles"
HOME_SHORTHAND = "~"


def load_project_profiles() -> Any:
    module_spec = importlib.util.spec_from_file_location(PROFILES_MODULE_NAME, PROFILES_MODULE_FILE)
    if not PROFILES_MODULE_FILE.is_file() or module_spec is None or module_spec.loader is None:
        raise ImportError(f"{PROFILES_MODULE_FILE} is missing: this package needs harness/bin/project_profiles.py next to it")
    profiles_module = importlib.util.module_from_spec(module_spec)
    sys.modules[PROFILES_MODULE_NAME] = profiles_module
    module_spec.loader.exec_module(profiles_module)
    return profiles_module


def shown_with_tilde(path: Path, home: Path) -> str:
    """A path as people read it: the home folder as ~."""
    try:
        return str(Path(HOME_SHORTHAND) / path.relative_to(home))
    except ValueError:
        return str(path)


PROFILES = load_project_profiles()
WORKSPACE_ROOT = PROFILES.project_locations(Path.home()).workspace_root
