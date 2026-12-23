"""Which project this copy of the harness serves: its folders, its owner, the people who decide in it, and whether Helm or a lead runs
the command. The owner is read from the copy's own place on disk and never from an environment variable, so nobody can steer who it is."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from contextlib import suppress
from itertools import dropwhile
from pathlib import Path

from pydantic import BaseModel, ConfigDict

HARNESS_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = HARNESS_ROOT.parent
MEMORY_ROOT_ENV = "HARNESS_MEMORY_ROOT"
CONTROL_FOLDER = ".harness"
SETTINGS_MODULE_FILE = "project_settings.py"
SETTINGS_MODULE_DIRS = (HARNESS_ROOT / "hooks", WORKSPACE_ROOT / ".claude" / "hooks")
SETTINGS_MODULE_NAME = "helm_project_settings"
SHARED_WIRING_FILE = "settings.json"
# The owner of a project that names none, and what STANDARD and its templates call the owner of any project.
GENERIC_OWNER = "human:owner"


class ProjectIdentity(BaseModel):
    """Who owns this project, who else decides product priority and scope, and where its memory folder is; a problem
    makes every command refuse."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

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
    generic = ProjectIdentity(owner=GENERIC_OWNER, memory_folder="helm-memory")
    project_file = WORKSPACE_ROOT / CONTROL_FOLDER / "project.json"
    has_project_file = os.path.lexists(project_file)
    if not has_project_file and not os.path.lexists(WORKSPACE_ROOT / CONTROL_FOLDER):
        return generic
    try:
        settings_module = load_hook_module(SETTINGS_MODULE_FILE, SETTINGS_MODULE_NAME)
        if settings_module is None:
            searched = " or ".join(str(folder) for folder in SETTINGS_MODULE_DIRS)
            return generic.model_copy(update={"problem": f"{project_file if has_project_file else project_file.parent} exists, but {SETTINGS_MODULE_FILE} is in neither {searched}, so the owner cannot be read"})
        if not has_project_file:
            settings_module.check_control_folder(WORKSPACE_ROOT)
            return generic
        settings = settings_module.load_project_settings({"CLAUDE_PROJECT_DIR": str(WORKSPACE_ROOT)}, Path.home())
    except Exception as error:  # noqa: BLE001 - any failure to read the owner refuses every command, never guesses
        return generic.model_copy(update={"problem": f"this project's helm-kit settings cannot be read: {type(error).__name__}: {error}"})
    return ProjectIdentity(owner=settings.owner, memory_folder=settings.memory_folder, product_deciders=settings.product_deciders, in_project=True,
                           codex=settings.codex, memory_env_fallback=settings.memory_env_fallback,
                           shared_wiring=settings.wiring == SHARED_WIRING_FILE, auto_compact=settings.auto_compact,
                           state_dir=settings.state_dir)


PROJECT = project_identity()
MEMORY_FOLDER_NAME = PROJECT.memory_folder
# The hooks read the same variables in the same order, so one variable points both at a dry-run clone.
MEMORY_ENV_NAMES = (MEMORY_ROOT_ENV, PROJECT.memory_env_fallback) if PROJECT.memory_env_fallback else (MEMORY_ROOT_ENV,)
OWNER_AUTHOR_PREFIX = "human:"
# The one person who decides as owner, and the product deciders the project names (both project settings).
OWNER = PROJECT.owner
PRODUCT_DECIDERS = PROJECT.product_deciders
PRODUCT_CATEGORIES = ("product", "priority")


def person_name(author: str) -> str:
    """A person's name as a message writes it: their author id without the human: prefix, in title case."""
    return author.removeprefix(OWNER_AUTHOR_PREFIX).replace("_", " ").replace("-", " ").title()


def typed_author(author: str) -> str:
    """The author a record stores for the one typed: human:owner, word for word, is this project's owner, and nothing else is changed."""
    return OWNER if author == GENERIC_OWNER else author


# Messages name the people this project configured, so a refusal stays true wherever the harness is installed.
OWNER_NAME = person_name(OWNER)
DECIDING_PEOPLE = (OWNER, *PRODUCT_DECIDERS)
PRODUCT_DECIDERS_PHRASE = " or ".join(PRODUCT_DECIDERS) or "nobody (product_deciders in .harness/project.json is empty)"
WHO_DECIDES = (
    f"only {OWNER} decides as owner, and {' and '.join(PRODUCT_DECIDERS)} {'decides' if len(PRODUCT_DECIDERS) == 1 else 'decide'} product priority and scope"
    if PRODUCT_DECIDERS else f"only {OWNER} decides, product priority and scope included, because product_deciders in .harness/project.json is empty; the owner lists a person there to let them decide product priority and scope"
)
# A person named without human: would be recorded as a session; the CLI refuses it.
PERSON_NAMES = tuple(person.removeprefix(OWNER_AUTHOR_PREFIX) for person in DECIDING_PEOPLE)
BARE_PERSON_NAME = re.compile(rf"\s*({'|'.join(map(re.escape, PERSON_NAMES))})\b", re.IGNORECASE)
SESSION_ID_ENV = "CLAUDE_CODE_SESSION_ID"
CLAUDE_SESSION_MARK = "CLAUDECODE"
OWNER_KEY_NAME = "HELM_CONTROL_PLANE_ENCRYPTION_KEY"
OWNER_PROOF_ENV = "HARNESS_OWNER_PROOF"
OWNER_VARIABLES = (OWNER_KEY_NAME, OWNER_PROOF_ENV)


def helm_session_file() -> Path | None:
    """The file that holds Helm's session id, in this project's state folder; None outside a project."""
    if not PROJECT.state_dir:
        return None
    return PROJECT.state_dir / load_hook_module(SETTINGS_MODULE_FILE, SETTINGS_MODULE_NAME).HELM_SESSION_FILE_NAME


def is_helm_session(session_id: str) -> bool:
    """Whether this is the session whose full id the project's role file holds, the rule the hooks know Helm by."""
    id_file = helm_session_file() if session_id else None
    if id_file is None:
        return False
    try:
        return id_file.read_text().strip() == session_id
    except (OSError, ValueError):
        return False


def lead_session() -> str | None:
    """The id of the Claude session that runs this command when it is not Helm's; None for Helm and outside a Claude session."""
    session_id = os.environ.get(SESSION_ID_ENV, "")
    if not (session_id or os.environ.get(CLAUDE_SESSION_MARK)):
        return None
    helm_session_id = ""
    id_file = helm_session_file()
    if id_file:
        with suppress(OSError, UnicodeDecodeError):
            helm_session_id = id_file.read_text(encoding="utf-8").strip()
    return None if session_id and session_id == helm_session_id else session_id or "unknown"


def stale_helm_id_hint() -> str:
    """What a refusal adds for Helm itself, whose session gets a new id on /clear."""
    id_file = helm_session_file()
    shown_id_file = id_file.relative_to(WORKSPACE_ROOT) if id_file else "<state>/helm-session-id"
    return f"if this is Helm's session, its id is not the one in {shown_id_file}"


def session_refusal(arguments: list[str]) -> str | None:
    """Why the Claude session that runs `harness <arguments>` may not run it; None when it may, and outside a Claude session.

    The role guard reads the same lists, but only in the shell forms it can parse; here the command has already arrived.
    """
    in_session, other_session = os.environ.get(CLAUDE_SESSION_MARK), lead_session()
    if PROJECT.problem or not (in_session or other_session):
        return None  # a broken project file already refuses every command
    settings_module = load_hook_module(SETTINGS_MODULE_FILE, SETTINGS_MODULE_NAME)
    words = tuple(dropwhile(lambda word: word.startswith("-"), arguments))
    owner_call = next((call for call in settings_module.OWNER_ONLY_CALLS if words[: len(call)] == call), None)
    if in_session and owner_call:
        return settings_module.OWNER_ONLY_MESSAGE.format(call=" ".join(owner_call))
    if other_session and words and words[0] in settings_module.HELM_ONLY_COMMANDS:
        return f"{settings_module.HELM_ONLY_MESSAGE.format(command=words[0])}; {stale_helm_id_hint()}"
    return None
