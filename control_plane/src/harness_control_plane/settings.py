"""Every per-project value of the control plane, read from HARNESS_WEB_* variables, and the id vocabulary built from them."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BeforeValidator, ConfigDict, DirectoryPath, Field, StringConstraints, ValidationError, field_validator, model_validator
from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, EnvSettingsSource, JsonConfigSettingsSource, NoDecode, PydanticBaseSettingsSource, SettingsConfigDict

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
INIT_ONLY_FIELD = "project"
PullUrlBase = Annotated[str, StringConstraints(pattern=r'^https://[^"<>\s]+/$')]
PrefixText = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,6}$")]
ANY_FEATURE_PREFIX = r"[A-Z]{2,6}"

STANDARD_ID_FAMILIES = r"Q-[a-z0-9][a-z0-9-]*-\d{4,}|D-(?:T|P|CTO|CEO)-\d{4,}|E-\d{4}|EV-[a-z]+-\d{4}|A-[a-z]+-\d{4}"
PR_NUMBER = r"\d+"
NOT_AFTER_WORD_OR_AMPERSAND = r"(?<![\w&])"
ChatSwitch = Literal["on", "off"]
CHAT_ON: ChatSwitch = "on"
CHAT_OFF: ChatSwitch = "off"
CHAT_ON_LINE = '"chat": "on"'
CHAT_OFF_SENTENCE = "the chat is off; add " + CHAT_ON_LINE + " to {settings_file} and start harness web again"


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


def default_settings_file(project: ProjectLocations) -> Path:
    return project.state_dir / SETTINGS_FILE_NAME


class SettingsFileUnreadable(Exception):
    """The settings file is not JSON, or JSON that is no object; the message is the sentence to show, naming the file."""


def require_json_object(settings_file: Path | str | None) -> None:
    """Refuses a settings file whose JSON is not one object, before pydantic-settings reads it: the library would turn a
    list of pairs into settings, and a list of two-letter strings into unknown keys. Empty means no settings, as there."""
    path = None if settings_file is None else Path(settings_file).expanduser()
    if path is None or not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    if text.strip() and not isinstance(json.loads(text), dict):
        raise SettingsFileUnreadable(SETTINGS_FILE_NOT_OBJECT.format(path=settings_file))


class ChatSwitchFile(FrozenModel):
    """The one key the chat reads from the settings file, for the API and the worker alike; every other key there is the pane's."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    chat: ChatSwitch = CHAT_OFF


def chat_switch_file(state_dir: Path) -> Path:
    """The switch lives in the settings file harness web makes in the state folder, wherever HARNESS_WEB_SETTINGS_FILE moves the
    pane's other settings: the worker on the host is given the state folder alone, and both sides must read the one file."""
    return state_dir / SETTINGS_FILE_NAME


def chat_switch_in(settings_file: Path) -> ChatSwitch:
    """A missing file, or one that is not a JSON object holding "chat": "on", leaves the chat off."""
    try:
        return ChatSwitchFile.model_validate_json(settings_file.read_bytes()).chat
    except (OSError, ValidationError):
        return CHAT_OFF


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
    port: int | None = Field(None, ge=1, le=MAX_PORT, description="The port the browser opens, the front end's published port; harness web sets it.")
    refresh_seconds: float = Field(DEFAULT_REFRESH_SECONDS, ge=0, description="How often memory is checked for changes, in seconds; 0 reads it again on every request. The check reads .git/logs/HEAD, so in a memory root whose .git is a file, a commit that changes no source file is seen only when a source file next changes.")
    feature_prefixes: Annotated[tuple[PrefixText, ...], NoDecode, BeforeValidator(split_comma)] = Field(
        (), description="Feature id prefixes; with none set, any 2 to 6 capital letters count. A set list may not be empty.")
    pr_url_base: PullUrlBase | None = Field(None, description="Links PR numbers when set; without it they stay plain text.")
    pr_repo_name: str = "the repository"
    git_timeout_seconds: float = Field(DEFAULT_GIT_TIMEOUT_SECONDS, gt=0)
    chat: ChatSwitch = Field(CHAT_OFF, description='Accepted so the settings file may hold it; the chat reads it from <state>/harness-web.json alone, through chat_switch_in.')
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
            require_json_object(chosen_file)
            file_settings = JsonConfigSettingsSource(settings_cls, json_file=chosen_file)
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

    @classmethod
    def from_settings(cls, settings: WebSettings) -> Self:
        feature_ids = "|".join(settings.feature_prefixes) or ANY_FEATURE_PREFIX
        record_id = re.compile(rf"\b(?:(?:{feature_ids})-\d{{3}}|{STANDARD_ID_FAMILIES})\b")
        repo = re.escape(settings.pr_repo_name)
        pr_reference = re.compile(rf"(?:{repo}#|/pull/|{NOT_AFTER_WORD_OR_AMPERSAND}#)({PR_NUMBER})\b")
        return cls(record_id=record_id, pr_reference=pr_reference)
