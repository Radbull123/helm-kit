"""Every per-project value of the control plane, read from HARNESS_WEB_* variables, and the id vocabulary built from them."""

from __future__ import annotations

import errno
import json
import os
import re
import stat
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BeforeValidator, DirectoryPath, Field, StringConstraints, field_validator, model_validator
from pydantic.fields import FieldInfo
from pydantic_core import ErrorDetails
from pydantic_settings import BaseSettings, EnvSettingsSource, InitSettingsSource, NoDecode, PydanticBaseSettingsSource, SettingsConfigDict

from harness_control_plane.folder_walk import NotAFolderOnTheWay, open_existing_folder_under
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.models import FrozenModel

DEFAULT_REFRESH_SECONDS = 2
DEFAULT_GIT_TIMEOUT_SECONDS = 30
MAX_PORT = 65535
LOOPBACK_HOST = "127.0.0.1"
MODULES_FOLDER = "modules"
STANDARD_FILE = "STANDARD.md"
SETTINGS_FILE_NAME = "harness-web.json"
ENV_PREFIX = "HARNESS_WEB_"
SETTINGS_FILE_NOT_JSON = "the settings file {path} is not JSON ({reason}); correct it, or remove it to use the defaults"
SETTINGS_FILE_NOT_OBJECT = "the settings file {path} is not a JSON object; correct it, or remove it to use the defaults"
SETTINGS_FILE_NOT_REGULAR = (
    "the settings file {path} is not a regular file (a link, a folder or another kind of file), and it lies where the "
    "Control Plane's api container can write, so it is not followed; replace it with a regular file, or remove it to use "
    "the defaults"
)
SETTINGS_FOLDER_NOT_A_FOLDER = (
    "the settings file {path} is reached through {folder}, which is not a folder (a link or a file), and it lies where the "
    "Control Plane's api container can write, so it is not followed; put the file in a real folder, or remove it to use "
    "the defaults"
)
SETTINGS_FILE_CHOOSES_FOLDER = (
    "the settings file {path} names {keys}, but it lies where the Control Plane's api container can write, so it cannot "
    "choose a folder; remove {keys} from it, and give --memory or HARNESS_WEB_MEMORY_ROOT for the memory, or "
    "HARNESS_WEB_WORKSPACE_ROOT for the workspace"
)
SETTINGS_FILE_NO_ACCESS = (
    "the settings file {path} cannot be read ({reason}); give your user read access to it and to the folders it lies in, or "
    "remove it to use the defaults"
)
SETTINGS_FILE_FAILED = "the settings file {path} cannot be read ({reason}); deal with that, or remove the file to use the defaults"
SETTINGS_FILE_TOO_LARGE = (
    "the settings file {path} is larger than {limit} bytes, and it lies where the Control Plane's api container can write, "
    "so it is not read; shorten it, or remove it to use the defaults"
)
SETTINGS_FILE_BYTE_LIMIT = 2**20  # the file holds a handful of short settings; it may lie where the api container writes, so the host reads no more
FOLDER_KEYS = ("memory_root", "workspace_root")  # the settings that choose what the next start mounts
LINK_ERRNOS = frozenset({errno.ELOOP, errno.ENOTDIR})  # what O_NOFOLLOW answers at a link
SETTINGS_FILE_OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # a link is refused, and a FIFO never blocks the host
INIT_ONLY_FIELD = "project"
VALUE_ERROR_PREFIX = "Value error, "  # what pydantic puts before a validator's own sentence
PullUrlBase = Annotated[str, StringConstraints(pattern=r'^https://[^"<>\s]+/$')]
PrefixText = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,6}$")]
ANY_FEATURE_PREFIX = r"[A-Z]{2,6}"

STANDARD_ID_FAMILIES = r"Q-[a-z]+-\d{4}|D-(?:T|CTO|P)-\d{4}|E-\d{4}|EV-[a-z]+-\d{4}|A-[a-z]+-\d{4}"
PR_NUMBER = r"\d+"
NOT_AFTER_WORD_OR_AMPERSAND = r"(?<![\w&])"


def shown_from_home(path: Path) -> str:
    """A path as people read it in messages: the home folder shown as ~."""
    try:
        return f"~/{path.relative_to(Path.home())}"
    except ValueError:
        return str(path)


def split_comma(raw: Any) -> Any:
    """HARNESS_WEB_FEATURE_PREFIXES=ABC,XY is plain text, not JSON; a list from the JSON file passes through.

    A list someone sets may not be empty; only the default (no list at all) means any prefix.
    """
    if isinstance(raw, str):
        raw = tuple(part.strip() for part in raw.split(",") if part.strip())
        if not raw:
            raise ValueError("feature_prefixes, when set, needs at least one prefix")
    elif isinstance(raw, list) and not raw:
        raise ValueError("feature_prefixes, when set, needs at least one prefix")
    return raw


def setting_reason(detail: ErrorDetails) -> str:
    """Why a setting was refused, in its validator's own sentence when it raised one."""
    return detail["msg"].removeprefix(VALUE_ERROR_PREFIX)


def default_settings_file(project: ProjectLocations) -> Path:
    return project.state_dir / SETTINGS_FILE_NAME


class SettingsFileUnreadable(Exception):
    """The settings file is not JSON, or JSON that is no object; the message is the sentence to show, naming the file."""


def read_settings_file(settings_file: Path, state_dir: Path | None) -> str | None:
    """The file's text, None when there is no file. The api container can write below the state folder, so the host reaches the
    file through its folder's descriptor, never follows a link, and refuses anything but a regular file."""
    path = settings_file.expanduser()
    anchor = state_dir if state_dir is not None and path.parent.is_relative_to(state_dir) else path.parent
    try:
        folder_fd = open_existing_folder_under(anchor, path.parent)
        if folder_fd is None:
            return None
        try:
            file_fd = os.open(path.name, SETTINGS_FILE_OPEN_FLAGS, dir_fd=folder_fd)
        finally:
            os.close(folder_fd)
    except NotAFolderOnTheWay as error:
        raise SettingsFileUnreadable(SETTINGS_FOLDER_NOT_A_FOLDER.format(path=settings_file, folder=error.folder)) from error
    except FileNotFoundError:
        return None
    except PermissionError as error:
        raise SettingsFileUnreadable(SETTINGS_FILE_NO_ACCESS.format(path=settings_file, reason=error.strerror)) from error
    except OSError as error:
        if error.errno in LINK_ERRNOS:  # a link at the file's name: O_NOFOLLOW refuses it
            raise SettingsFileUnreadable(SETTINGS_FILE_NOT_REGULAR.format(path=settings_file)) from error
        raise SettingsFileUnreadable(SETTINGS_FILE_FAILED.format(path=settings_file, reason=error.strerror)) from error
    if not stat.S_ISREG(os.fstat(file_fd).st_mode):
        os.close(file_fd)
        raise SettingsFileUnreadable(SETTINGS_FILE_NOT_REGULAR.format(path=settings_file))
    with os.fdopen(file_fd, "rb") as opened:
        content = opened.read(SETTINGS_FILE_BYTE_LIMIT + 1)  # a read cap, not the size fstat reported: the file may grow meanwhile
    if len(content) > SETTINGS_FILE_BYTE_LIMIT:
        raise SettingsFileUnreadable(SETTINGS_FILE_TOO_LARGE.format(path=settings_file, limit=SETTINGS_FILE_BYTE_LIMIT))
    return content.decode("utf-8")


def settings_file_source(
    settings_cls: type[BaseSettings], settings_file: Path | str | None, state_dir: Path | None
) -> InitSettingsSource:
    """The settings the file gives, refused when it is no JSON object (the library would turn a list of pairs into
    settings, and a list of two-letter strings into unknown keys) or when it chooses a folder the containers will mount.
    The library says which settings the file chooses, whatever the case of its keys. An empty file means no settings."""
    text = None if settings_file is None else read_settings_file(Path(settings_file), state_dir)
    values = json.loads(text) if text is not None and text.strip() else {}
    if not isinstance(values, dict):
        raise SettingsFileUnreadable(SETTINGS_FILE_NOT_OBJECT.format(path=settings_file))
    source = InitSettingsSource(settings_cls, values)
    if folder_keys := [name for name in FOLDER_KEYS if name in source()]:
        raise SettingsFileUnreadable(SETTINGS_FILE_CHOOSES_FOLDER.format(path=settings_file, keys=" and ".join(folder_keys)))
    return source


class EnvWithoutProject(EnvSettingsSource):
    """The project comes from the caller, not from a variable; init arguments already outrank the settings file, so only the variable needs this."""

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        if field_name == INIT_ONLY_FIELD:
            return None, field_name, False
        return super().get_field_value(field, field_name)


class WebSettings(BaseSettings):
    """Priority, highest first: init arguments, HARNESS_WEB_* variables, the JSON settings file, the project's locations, the defaults below."""

    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, frozen=True)

    project: ProjectLocations = Field(exclude=True)
    memory_root: DirectoryPath
    workspace_root: DirectoryPath
    host: Literal["127.0.0.1"] = LOOPBACK_HOST
    refresh_seconds: float = Field(DEFAULT_REFRESH_SECONDS, ge=0, description="How often memory is checked for changes, in seconds; 0 reads it again on every request. The check reads .git/logs/HEAD, so in a memory root whose .git is a file, a commit that changes no source file is seen only when a source file next changes.")
    feature_prefixes: Annotated[tuple[PrefixText, ...], NoDecode, BeforeValidator(split_comma)] = Field(
        (), description="Feature id prefixes; with none set, any 2 to 6 capital letters count. A set list may not be empty.")
    pr_url_base: PullUrlBase | None = Field(None, description="Links PR numbers when set; without it they stay plain text.")
    pr_repo_name: str = "the repository"
    git_timeout_seconds: float = Field(DEFAULT_GIT_TIMEOUT_SECONDS, gt=0)
    settings_file: Path

    @classmethod
    def for_copy(cls, layout: HarnessLayout, home: Path, **chosen: object) -> Self:
        """The settings of the project this copy of the harness sits in."""
        return cls(project=ProjectLocations.of(layout, home), **chosen)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """The settings file's own path is a setting too (init, then env, then the project's state folder); a missing file is ignored."""
        init_values = init_settings()
        env_source = EnvWithoutProject(settings_cls)
        project = init_values.get(INIT_ONLY_FIELD)
        chosen_file = init_values.get("settings_file") or env_source().get("settings_file") or (default_settings_file(project) if project else None)
        try:
            file_settings = settings_file_source(settings_cls, chosen_file, project.state_dir if project else None)
        except (json.JSONDecodeError, UnicodeDecodeError) as error:
            raise SettingsFileUnreadable(SETTINGS_FILE_NOT_JSON.format(path=chosen_file, reason=error)) from error
        return init_settings, env_source, file_settings

    @model_validator(mode="before")
    @classmethod
    def project_defaults(cls, chosen: Any) -> Any:
        """The project's own folders count only where no init argument, variable or settings file chose one."""
        if isinstance(chosen, dict) and isinstance(project := chosen.get("project"), ProjectLocations):
            project_folders = {"memory_root": project.memory_dir, "workspace_root": project.workspace_root, "settings_file": default_settings_file(project)}
            return project_folders | chosen
        return chosen

    @field_validator("memory_root")
    @classmethod
    def must_be_a_memory(cls, folder: Path) -> Path:
        if not ((folder / MODULES_FOLDER).is_dir() or (folder / STANDARD_FILE).is_file()):
            raise ValueError(f"{folder} is not a memory folder (no {MODULES_FOLDER}/ and no {STANDARD_FILE} inside)")
        return folder


class IdVocabulary(FrozenModel):
    """The patterns that recognise this project's record ids and PR references in text."""

    record_id: re.Pattern[str]
    pr_reference: re.Pattern[str]
    token: re.Pattern[str]

    @classmethod
    def from_settings(cls, settings: WebSettings) -> Self:
        feature_ids = "|".join(settings.feature_prefixes) or ANY_FEATURE_PREFIX
        record_id = re.compile(rf"\b(?:(?:{feature_ids})-\d{{3}}|{STANDARD_ID_FAMILIES})\b")
        repo = re.escape(settings.pr_repo_name)
        pr_reference = re.compile(rf"(?:{repo}#|/pull/|{NOT_AFTER_WORD_OR_AMPERSAND}#)({PR_NUMBER})\b")
        token = re.compile(rf"(?P<id>{record_id.pattern})|(?:(?<={repo})|{NOT_AFTER_WORD_OR_AMPERSAND})#(?P<pr>{PR_NUMBER})\b")
        return cls(record_id=record_id, pr_reference=pr_reference, token=token)
