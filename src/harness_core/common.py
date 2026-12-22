"""What every other module of the harness command stands on: which project this copy serves, the people who decide in it, and the
small text helpers and the refusal every area shares. It imports no other module of the package."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

HARNESS_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = HARNESS_ROOT.parent
MEMORY_ROOT_ENV = "HARNESS_MEMORY_ROOT"
GENERIC_MEMORY_FOLDER_NAME = "helm-memory"
GENERIC_OWNER = "human:owner"
CONTROL_FOLDER = ".harness"
PROJECT_FILE_PARTS = (CONTROL_FOLDER, "project.json")
SETTINGS_MODULE_FILE = "project_settings.py"
SETTINGS_MODULE_DIRS = (HARNESS_ROOT / "hooks", WORKSPACE_ROOT / ".claude" / "hooks")
SETTINGS_MODULE_NAME = "helm_project_settings"
SHARED_WIRING_FILE = "settings.json"


@dataclass(frozen=True)
class ProjectIdentity:
    """Who owns this project, who else decides product priority and scope, and where its memory folder is; a problem
    makes every command refuse."""

    owner: str
    memory_folder: str
    product_deciders: tuple[str, ...] = ()
    problem: str | None = None
    in_project: bool = False
    codex: bool = False
    memory_env_fallback: str | None = None
    shared_wiring: bool = False
    auto_compact: object = None  # the project's AutoCompact numbers; None outside a project
    state_dir: Path | None = None


def load_hook_module(file_name: str, module_name: str) -> object | None:
    """A module of this copy's hooks folder, loaded by path with that folder on sys.path while it loads, because it
    imports its siblings; None when neither hooks folder holds the file."""
    hooks_dir = next((folder for folder in SETTINGS_MODULE_DIRS if (folder / file_name).is_file()), None)
    if hooks_dir is None:
        return None
    sys.path.insert(0, str(hooks_dir))
    try:
        module_spec = importlib.util.spec_from_file_location(module_name, hooks_dir / file_name)
        module = importlib.util.module_from_spec(module_spec)
        sys.modules[module_name] = module  # @dataclass looks its module up here on Python < 3.13
        module_spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(hooks_dir))
    return module


def project_identity() -> ProjectIdentity:
    """Read from this copy's own project (WORKSPACE_ROOT), never from an env var, so the owner cannot be steered."""
    generic = ProjectIdentity(owner=GENERIC_OWNER, memory_folder=GENERIC_MEMORY_FOLDER_NAME)
    project_file = WORKSPACE_ROOT.joinpath(*PROJECT_FILE_PARTS)
    has_project_file = os.path.lexists(project_file)
    if not has_project_file and not os.path.lexists(WORKSPACE_ROOT / CONTROL_FOLDER):
        return generic
    try:
        settings_module = load_hook_module(SETTINGS_MODULE_FILE, SETTINGS_MODULE_NAME)
        if settings_module is None:
            searched = " or ".join(str(folder) for folder in SETTINGS_MODULE_DIRS)
            return replace(generic, problem=f"{project_file if has_project_file else project_file.parent} exists, but {SETTINGS_MODULE_FILE} is in neither {searched}, so the owner cannot be read")
        if not has_project_file:
            settings_module.check_control_folder(WORKSPACE_ROOT)
            return generic
        settings = settings_module.load_project_settings({"CLAUDE_PROJECT_DIR": str(WORKSPACE_ROOT)}, Path.home())
    except Exception as error:  # noqa: BLE001 - any failure to read the owner refuses every command, never guesses
        return replace(generic, problem=f"this project's helm-kit settings cannot be read: {type(error).__name__}: {error}")
    return ProjectIdentity(owner=settings.owner, memory_folder=settings.memory_folder, product_deciders=settings.product_deciders, in_project=True,
                           codex=settings.codex, memory_env_fallback=settings.memory_env_fallback,
                           shared_wiring=settings.wiring == SHARED_WIRING_FILE, auto_compact=settings.auto_compact,
                           state_dir=settings.state_dir)


PROJECT = project_identity()
MEMORY_FOLDER_NAME = PROJECT.memory_folder
# The hooks read the same variables in the same order, so one variable points both at a dry-run clone.
MEMORY_DIR_ENV = MEMORY_ROOT_ENV
MEMORY_ENV_NAMES = (MEMORY_ROOT_ENV, PROJECT.memory_env_fallback) if PROJECT.memory_env_fallback else (MEMORY_ROOT_ENV,)
STANDARD_VERSION = "1.0"
OWNER_AUTHOR_PREFIX = "human:"
# The one person who decides as owner, and the product deciders the project names (both project settings).
OWNER = PROJECT.owner
PRODUCT_DECIDERS = PROJECT.product_deciders
PRODUCT_CATEGORIES = ("product", "priority")


def person_name(author: str) -> str:
    """A person's name as a message writes it: their author id without the human: prefix, in title case."""
    return author.removeprefix(OWNER_AUTHOR_PREFIX).replace("_", " ").replace("-", " ").title()


# Messages name the people this project configured, so a refusal stays true wherever the harness is installed.
OWNER_NAME = person_name(OWNER)
DECIDING_PEOPLE = (OWNER, *PRODUCT_DECIDERS)
PRODUCT_DECIDERS_PHRASE = " or ".join(PRODUCT_DECIDERS) or "nobody (product_deciders in .harness/project.json is empty)"
WHO_DECIDES = (
    f"only {OWNER} decides as owner, and {' and '.join(PRODUCT_DECIDERS)} {'decides' if len(PRODUCT_DECIDERS) == 1 else 'decide'} product priority and scope"
    if PRODUCT_DECIDERS else f"only {OWNER} decides, product priority and scope included, because product_deciders in .harness/project.json is empty; the owner lists a person there to let them decide product priority and scope"
)
DECIDED_BY_HELP = f"{OWNER} makes a D-T; " + (
    f"{PRODUCT_DECIDERS_PHRASE} a D-P (category {' or '.join(PRODUCT_CATEGORIES)} only); "
    if PRODUCT_DECIDERS else "no D-P is possible until product_deciders in .harness/project.json names someone; "
) + "a session a D-CTO"
# A person named without human: would be recorded as a session; the CLI refuses it.
PERSON_NAMES = tuple(person.removeprefix(OWNER_AUTHOR_PREFIX) for person in DECIDING_PEOPLE)
BARE_PERSON_NAME = re.compile(rf"\s*({'|'.join(map(re.escape, PERSON_NAMES))})\b", re.IGNORECASE)


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def comma_list(raw: str | None) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()] if raw else []


def as_list(value: object) -> list[str]:
    if value in (None, ""):
        return []
    return [str(item) for item in value] if isinstance(value, list) else [str(value)]


def one_line(text: str) -> str:
    return " ".join(text.split())


def table_row(*cells: object) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def table_cell(text: str) -> str:
    """Keep a markdown table row on one line and its columns intact."""
    return one_line(text).replace("|", "\\|")


def refuse(message: str) -> SystemExit:
    return SystemExit(f"refused: {message}")
