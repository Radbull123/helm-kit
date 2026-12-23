"""Which project a hook serves, and that project's helm-kit settings. Runs on Python 3.9+, standard library only.

A project is the nearest folder at or above CLAUDE_PROJECT_DIR (set by Claude Code, not by a Bash command) that holds
a regular file `.harness/project.json`. A session outside any project gets the settings of the workspace these hooks
belong to: the folder that holds their `harness/`, with its own project file when it has one, else the generic
defaults below. A project file that cannot be read or fails a check is an error, never a silent fall-back; so is a
workspace's `.harness/` folder that lost its project file (only the generic `state/` folder may stand alone there).
The optional `auto_compact` block holds the hand-off rule's numbers; a block that fails a check is an error like any
other field.
"""

from __future__ import annotations

import json
import os
import re
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

PROJECT_DIR_ENV = "CLAUDE_PROJECT_DIR"
MEMORY_ENV = "HARNESS_MEMORY_ROOT"
PROFILE_ENV = "CLAUDE_CONFIG_DIR"
CONTROL_FOLDER = ".harness"
PROJECT_FILE_NAME = "project.json"
STATE_FOLDER = "state"
HELM_SESSION_FILE_NAME = "helm-session-id"
SUPPORTED_SCHEMA_VERSION = 1
PROJECT_FILE_BYTE_LIMIT = 64 * 1024
WORKSPACE_LEVELS_UP = 2  # <workspace>/harness/hooks/project_settings.py, or <workspace>/.claude/hooks/ before the move

# The hand-off rule asks at the soft limit, compacts at the point, and lets a session through at the ceiling. Claude
# Code compacts WINDOW_OFFSET_TOKENS below the window it is given (measured on 2.1.330), so window = point + offset.
DEFAULT_SOFT_LIMIT_TOKENS = 600_000
DEFAULT_COMPACTION_POINT_TOKENS = 620_000
DEFAULT_CEILING_TOKENS = 660_000
WINDOW_OFFSET_TOKENS = 33_000
MINIMUM_WINDOW_TOKENS = 100_000
AUTO_COMPACT_NUMBER_DEFAULTS = {
    "soft_limit_tokens": DEFAULT_SOFT_LIMIT_TOKENS,
    "compaction_point_tokens": DEFAULT_COMPACTION_POINT_TOKENS,
    "ceiling_tokens": DEFAULT_CEILING_TOKENS,
}
AUTO_COMPACT_KEYS = ("enabled", *AUTO_COMPACT_NUMBER_DEFAULTS)

DEFAULT_OWNER = "human:owner"
DEFAULT_MEMORY_FOLDER = "helm-memory"
DEFAULT_STATE_DIR = f"{CONTROL_FOLDER}/{STATE_FOLDER}"
DEFAULT_PROFILE_FOLDERS = (".claude",)
SHARED_WIRING = "settings.json"
LOCAL_WIRING = "settings.local.json"
WIRING_FILES = (LOCAL_WIRING, SHARED_WIRING)
OWNER_PREFIX = "human:"
HOME_PREFIX = "~/"
ENV_NAME = re.compile(r"[A-Z][A-Z0-9_]{0,63}")
# Names the OS, the shell or Claude Code always set; as a memory fallback they would move the memory guard silently.
ALWAYS_SET_ENV_NAMES = frozenset({
    "HOME", "PATH", "PWD", "OLDPWD", "SHELL", "USER", "LOGNAME", "TMPDIR", "LANG", "TERM", "SHLVL", "_",
    "__CF_USER_TEXT_ENCODING", "SSH_AUTH_SOCK", "XPC_SERVICE_NAME", "XPC_FLAGS",
})
ALWAYS_SET_ENV_PREFIXES = ("CLAUDE", "LC_")


def own_workspace_root() -> Path:
    """The folder that holds this copy of harness/, found from this file's resolved path."""
    return Path(__file__).resolve().parents[WORKSPACE_LEVELS_UP]


class ProjectSettingsError(Exception):
    """The project file exists but cannot be trusted; guards must fail closed on it."""


@dataclass(frozen=True)
class AutoCompact:
    """The numbers of the hand-off rule's automatic compaction; `enabled` is read by the kit and doctor, no hook."""

    enabled: bool = True
    soft_limit_tokens: int = DEFAULT_SOFT_LIMIT_TOKENS
    compaction_point_tokens: int = DEFAULT_COMPACTION_POINT_TOKENS
    ceiling_tokens: int = DEFAULT_CEILING_TOKENS

    @property
    def window_tokens(self) -> int:
        return self.compaction_point_tokens + WINDOW_OFFSET_TOKENS


@dataclass(frozen=True)
class ProjectSettings:
    root: Path
    memory_folder: str
    owner: str
    profile_dirs: tuple[Path, ...]
    from_project_file: bool
    product_deciders: tuple[str, ...] = ()
    codex: bool = False
    state_folder: str = DEFAULT_STATE_DIR
    memory_env_fallback: str | None = None
    wiring: str = LOCAL_WIRING
    guarded_roots: tuple[Path, ...] = ()
    auto_compact: AutoCompact = AutoCompact()

    @property
    def committed_memory_dir(self) -> Path:
        """The project's own memory; approval checks read only this one, never an env override."""
        return self.root / self.memory_folder

    def memory_dir(self, environ: dict[str, str] | None = None) -> Path:
        """Where records are read and written; HARNESS_MEMORY_ROOT (then the project's older name, if any) points at a clone."""
        environment = os.environ if environ is None else environ
        override = next((environment.get(name) for name in self.memory_env_names if environment.get(name)), None)
        return Path(override) if override else self.committed_memory_dir

    @property
    def memory_env_names(self) -> tuple[str, ...]:
        """The variables that name another memory, first wins: HARNESS_MEMORY_ROOT, then a read-only older name."""
        return (MEMORY_ENV, self.memory_env_fallback) if self.memory_env_fallback else (MEMORY_ENV,)

    @property
    def state_dir(self) -> Path:
        return self.root.joinpath(*PurePosixPath(self.state_folder).parts)

    @property
    def helm_session_file(self) -> Path:
        return self.state_dir / HELM_SESSION_FILE_NAME

    def first_profile_folder(self, home_dir: Path) -> Path | None:
        """The folder CLAUDE_CONFIG_DIR must name for the project's first profile. None for the default folder: on macOS
        Claude Code finds a plain `claude` login only while the variable is not set."""
        first_profile = self.profile_dirs[0]
        return None if first_profile == home_dir / DEFAULT_PROFILE_FOLDERS[0] else first_profile

    def use_first_profile(self, home_dir: Path) -> None:
        """Puts this process, and every agent it starts, on the project's first profile."""
        folder = self.first_profile_folder(home_dir)
        if folder is None:
            os.environ.pop(PROFILE_ENV, None)
        else:
            os.environ[PROFILE_ENV] = str(folder)


def load_project_settings(environ: dict[str, str] | None = None, home: Path | None = None) -> ProjectSettings:
    environment = os.environ if environ is None else environ
    home_dir = Path.home() if home is None else home
    project_file = find_project_file(environment.get(PROJECT_DIR_ENV), home_dir)
    if project_file is not None:
        return settings_from_file(project_file, home_dir)
    return workspace_settings(own_workspace_root(), home_dir)


def workspace_settings(workspace_root: Path, home_dir: Path) -> ProjectSettings:
    """The settings of one known workspace: its own project file, else the generic defaults."""
    project_file = workspace_root / CONTROL_FOLDER / PROJECT_FILE_NAME
    if os.path.lexists(project_file):
        return settings_from_file(project_file, home_dir)
    check_control_folder(workspace_root)
    return generic_settings(workspace_root, home_dir)


def own_workspace_settings(home_dir: Path) -> ProjectSettings:
    """The settings of the workspace these hooks belong to; its guards hold for a session in any project."""
    return workspace_settings(own_workspace_root(), home_dir)


def check_control_folder(workspace_root: Path) -> None:
    """A `.harness/` folder without its project file was a project; anything but the generic state folder alone is an error."""
    control_folder = workspace_root / CONTROL_FOLDER
    if not os.path.lexists(control_folder):
        return
    try:
        entries = set(os.listdir(control_folder))
    except OSError as error:
        raise ProjectSettingsError(f"{control_folder}: cannot list ({error.strerror or error})") from error
    if entries != {STATE_FOLDER}:
        raise ProjectSettingsError(
            f"{control_folder / PROJECT_FILE_NAME} is missing, but {control_folder} exists; restore the project file"
        )


def generic_settings(workspace_root: Path, home_dir: Path) -> ProjectSettings:
    return ProjectSettings(
        root=workspace_root,
        memory_folder=DEFAULT_MEMORY_FOLDER,
        owner=DEFAULT_OWNER,
        profile_dirs=tuple(home_dir / folder for folder in DEFAULT_PROFILE_FOLDERS),
        from_project_file=False,
    )


def guarded_project_settings(settings: ProjectSettings, home_dir: Path) -> list[ProjectSettings]:
    """The other projects whose memory and Helm role file this project's guards also protect."""
    return [workspace_settings(root, home_dir) for root in settings.guarded_roots]


def find_project_file(project_dir: str | None, home_dir: Path) -> Path | None:
    """The nearest project file; the home folder and its ancestors are never a project."""
    if not project_dir or not os.path.isabs(project_dir):
        return None
    start = Path(os.path.normpath(project_dir))
    for folder in (start, *start.parents):
        if is_home_or_above(folder, home_dir):
            return None
        candidate = folder / CONTROL_FOLDER / PROJECT_FILE_NAME
        if os.path.lexists(candidate):
            return candidate
    return None


def is_home_or_above(folder: Path, home_dir: Path) -> bool:
    """Compared normalised and without letter case, as the macOS volume resolves names."""
    folder_key = os.path.normpath(str(folder)).casefold()
    home_key = os.path.normpath(str(home_dir)).casefold()
    return home_key == folder_key or home_key.startswith(folder_key.rstrip(os.sep) + os.sep)


def settings_from_file(project_file: Path, home_dir: Path) -> ProjectSettings:
    document = parse_project_document(read_project_bytes(project_file), project_file)
    if document.get("schema_version") != SUPPORTED_SCHEMA_VERSION:
        raise ProjectSettingsError(f"{project_file}: schema_version must be {SUPPORTED_SCHEMA_VERSION}")
    owner = checked_owner(document.get("owner", DEFAULT_OWNER), project_file)
    return ProjectSettings(
        root=project_file.parent.parent,
        memory_folder=checked_memory_folder(document.get("memory_dir", DEFAULT_MEMORY_FOLDER), project_file),
        owner=owner,
        profile_dirs=checked_profiles(document.get("profiles"), project_file, home_dir),
        from_project_file=True,
        product_deciders=checked_product_deciders(document.get("product_deciders", []), owner, project_file),
        codex=checked_codex(document.get("codex", False), project_file),
        state_folder=checked_state_folder(document.get("state_dir", DEFAULT_STATE_DIR), project_file),
        memory_env_fallback=checked_memory_env_fallback(document.get("memory_env_fallback"), project_file),
        wiring=checked_wiring(document.get("wiring", LOCAL_WIRING), project_file),
        guarded_roots=checked_guarded_projects(document.get("guarded_projects", []), project_file, home_dir),
        auto_compact=(
            checked_auto_compact(document["auto_compact"], project_file) if "auto_compact" in document else AutoCompact()
        ),
    )


def read_project_bytes(project_file: Path) -> bytes:
    """A regular file opened without blocking, so a FIFO or device planted in its place can never hang a hook."""
    try:
        descriptor = os.open(project_file, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    except OSError as error:
        raise ProjectSettingsError(f"{project_file}: cannot open ({error.strerror or error})") from error
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise ProjectSettingsError(f"{project_file}: not a regular file")
        content = os.read(descriptor, PROJECT_FILE_BYTE_LIMIT + 1)
    finally:
        os.close(descriptor)
    if len(content) > PROJECT_FILE_BYTE_LIMIT:
        raise ProjectSettingsError(f"{project_file}: larger than {PROJECT_FILE_BYTE_LIMIT} bytes")
    return content


def parse_project_document(content: bytes, project_file: Path) -> dict:
    try:
        document = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ProjectSettingsError(f"{project_file}: not valid JSON ({error})") from error
    if not isinstance(document, dict):
        raise ProjectSettingsError(f"{project_file}: must hold one JSON object")
    return document


def checked_memory_folder(memory_folder: object, project_file: Path) -> str:
    is_plain_folder_name = (
        isinstance(memory_folder, str)
        and memory_folder
        and not memory_folder.startswith(".")
        and "/" not in memory_folder
        and "\\" not in memory_folder
    )
    if not is_plain_folder_name:
        raise ProjectSettingsError(
            f"{project_file}: memory_dir must be one folder name inside the project, not {memory_folder!r}"
        )
    return memory_folder


def checked_owner(owner: object, project_file: Path) -> str:
    if not isinstance(owner, str) or not owner.startswith(OWNER_PREFIX) or len(owner) == len(OWNER_PREFIX):
        raise ProjectSettingsError(
            f"{project_file}: owner must be a person id like {DEFAULT_OWNER!r}, not {owner!r}"
        )
    return owner


def checked_product_deciders(product_deciders: object, owner: str, project_file: Path) -> tuple[str, ...]:
    """The people besides the owner who decide product priority and scope; none named, the owner decides scope and Helm the order of work."""
    if not isinstance(product_deciders, list):
        raise ProjectSettingsError(f"{project_file}: product_deciders must be a list of person ids like {DEFAULT_OWNER!r}")
    for decider in product_deciders:
        if not isinstance(decider, str) or not decider.startswith(OWNER_PREFIX) or len(decider) == len(OWNER_PREFIX):
            raise ProjectSettingsError(f"{project_file}: a product decider must be a person id like {DEFAULT_OWNER!r}, not {decider!r}")
        if decider == owner:
            raise ProjectSettingsError(f"{project_file}: product_deciders names the owner {owner}, who decides everything already; remove it")
    return tuple(product_deciders)


def checked_profiles(profiles: object, project_file: Path, home_dir: Path) -> tuple[Path, ...]:
    if not isinstance(profiles, list) or not profiles or not all(isinstance(entry, str) for entry in profiles):
        raise ProjectSettingsError(f"{project_file}: profiles must be a non-empty list of profile folders")
    profile_dirs = tuple(expand_home(entry, home_dir) for entry in profiles)
    relative = [str(profile) for profile in profile_dirs if not profile.is_absolute()]
    if relative:
        raise ProjectSettingsError(
            f"{project_file}: profiles must be absolute or start with {HOME_PREFIX} ({', '.join(relative)})"
        )
    return profile_dirs


def checked_codex(codex: object, project_file: Path) -> bool:
    if not isinstance(codex, bool):
        raise ProjectSettingsError(f"{project_file}: codex must be true or false")
    return codex


def checked_state_folder(state_folder: object, project_file: Path) -> str:
    parts = PurePosixPath(state_folder).parts if isinstance(state_folder, str) else ()
    stays_inside = bool(parts) and not state_folder.startswith(("/", "~")) and ".." not in parts and "\\" not in state_folder
    if not stays_inside:
        raise ProjectSettingsError(f"{project_file}: state_dir must be a folder inside the project, not {state_folder!r}")
    return state_folder


def checked_memory_env_fallback(memory_env_fallback: object, project_file: Path) -> str | None:
    """An older variable name read after HARNESS_MEMORY_ROOT, kept while old scripts still set it."""
    if memory_env_fallback is None:
        return None
    is_own_name = (
        isinstance(memory_env_fallback, str)
        and ENV_NAME.fullmatch(memory_env_fallback)
        and memory_env_fallback != MEMORY_ENV
        and memory_env_fallback not in ALWAYS_SET_ENV_NAMES
        and not memory_env_fallback.startswith(ALWAYS_SET_ENV_PREFIXES)
    )
    if not is_own_name:
        raise ProjectSettingsError(
            f"{project_file}: memory_env_fallback must be an upper-case variable name other than {MEMORY_ENV} "
            f"and not one the system always sets, not {memory_env_fallback!r}"
        )
    return memory_env_fallback


def checked_wiring(wiring: object, project_file: Path) -> str:
    if wiring not in WIRING_FILES:
        raise ProjectSettingsError(f"{project_file}: wiring must be one of {', '.join(WIRING_FILES)}, not {wiring!r}")
    return wiring


def checked_guarded_projects(guarded_projects: object, project_file: Path, home_dir: Path) -> tuple[Path, ...]:
    if not isinstance(guarded_projects, list) or not all(isinstance(entry, str) for entry in guarded_projects):
        raise ProjectSettingsError(f"{project_file}: guarded_projects must be a list of project folders")
    guarded_roots = tuple(expand_home(entry, home_dir) for entry in guarded_projects)
    relative = [str(root) for root in guarded_roots if not root.is_absolute()]
    if relative:
        raise ProjectSettingsError(
            f"{project_file}: guarded_projects must be absolute or start with {HOME_PREFIX} ({', '.join(relative)})"
        )
    return guarded_roots


def checked_auto_compact(auto_compact: object, project_file: Path) -> AutoCompact:
    """The `auto_compact` block when the file holds one (a null is no object); anything the kit would refuse is refused here."""
    keys = ", ".join(AUTO_COMPACT_KEYS)
    if not isinstance(auto_compact, dict):
        raise ProjectSettingsError(f"{project_file}: auto_compact must be an object holding {keys}")
    unknown = sorted(set(auto_compact) - set(AUTO_COMPACT_KEYS))
    if unknown:
        raise ProjectSettingsError(
            f"{project_file}: auto_compact holds {', '.join(unknown)}, which it does not read; it takes only {keys}"
        )
    enabled = auto_compact.get("enabled", True)
    if not isinstance(enabled, bool):
        raise ProjectSettingsError(f"{project_file}: auto_compact.enabled must be true or false, not {enabled!r}")
    numbers = {key: auto_compact.get(key, default) for key, default in AUTO_COMPACT_NUMBER_DEFAULTS.items()}
    for key, value in numbers.items():
        if isinstance(value, bool) or not isinstance(value, int):
            raise ProjectSettingsError(f"{project_file}: auto_compact.{key} must be a whole number of tokens, not {value!r}")
    checked = AutoCompact(enabled=enabled, **numbers)
    soft, point, ceiling = checked.soft_limit_tokens, checked.compaction_point_tokens, checked.ceiling_tokens
    if not 0 < soft < point < ceiling:
        raise ProjectSettingsError(
            f"{project_file}: auto_compact needs soft_limit_tokens < compaction_point_tokens < ceiling_tokens, not "
            f"{soft} / {point} / {ceiling}; set compaction_point_tokens above {soft} and below {ceiling}, or move the other two"
        )
    if checked.window_tokens < MINIMUM_WINDOW_TOKENS:
        raise ProjectSettingsError(
            f"{project_file}: auto_compact.compaction_point_tokens must be at least "
            f"{MINIMUM_WINDOW_TOKENS - WINDOW_OFFSET_TOKENS}, because Claude Code takes no window below "
            f"{MINIMUM_WINDOW_TOKENS}; it is {point}"
        )
    return checked


def shown_with_tilde(path: Path, home_dir: Path) -> str:
    """A path as people read it in messages: the home folder shown as ~."""
    try:
        return HOME_PREFIX + str(path.relative_to(home_dir))
    except ValueError:
        return str(path)


def expand_home(entry: str, home_dir: Path) -> Path:
    if entry == "~":
        return home_dir
    if entry.startswith(HOME_PREFIX):
        return home_dir / entry[len(HOME_PREFIX):]
    return Path(entry)
