"""Every per-project value of the control plane, read from HARNESS_WEB_* variables, and the id vocabulary built from them."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import BeforeValidator, DirectoryPath, Field, StringConstraints, field_validator
from pydantic_settings import BaseSettings, JsonConfigSettingsSource, NoDecode, PydanticBaseSettingsSource, SettingsConfigDict

from harness_control_plane.models import FrozenModel

DEFAULT_PORT = 8765
DEFAULT_REFRESH_SECONDS = 2
DEFAULT_GIT_TIMEOUT_SECONDS = 30
MAX_PORT = 65535
LOOPBACK_HOST = "127.0.0.1"
MODULES_FOLDER = "modules"
STANDARD_FILE = "STANDARD.md"
HARNESS_FOLDER_LEVELS_UP = 3  # harness/control_plane/src/harness_control_plane/settings.py
HARNESS_ROOT = Path(__file__).resolve().parents[HARNESS_FOLDER_LEVELS_UP]
PROFILES_MODULE_FILE = HARNESS_ROOT / "bin" / "project_profiles.py"
PROFILES_MODULE_NAME = "helm_project_profiles"
SETTINGS_FILE_NAME = "harness-web.json"
PullUrlBase = Annotated[str, StringConstraints(pattern=r'^https://[^"<>\s]+/$')]
PrefixText = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,6}$")]
ANY_FEATURE_PREFIX = r"[A-Z]{2,6}"

STANDARD_ID_FAMILIES = r"Q-[a-z]+-\d{4}|D-(?:T|CTO|P)-\d{4}|E-\d{4}|EV-[a-z]+-\d{4}|A-[a-z]+-\d{4}"
PR_NUMBER = r"\d+"
NOT_AFTER_WORD_OR_AMPERSAND = r"(?<![\w&])"


def project_locations(home: Path) -> Any:
    """Memory, workspace and state folder of the project this copy sits in, from its project file or the generic defaults."""
    module_spec = importlib.util.spec_from_file_location(PROFILES_MODULE_NAME, PROFILES_MODULE_FILE)
    if not PROFILES_MODULE_FILE.is_file() or module_spec is None or module_spec.loader is None:
        raise ImportError(f"{PROFILES_MODULE_FILE} is missing: this package needs harness/bin/project_profiles.py next to it")
    profiles_module = importlib.util.module_from_spec(module_spec)
    sys.modules[PROFILES_MODULE_NAME] = profiles_module
    module_spec.loader.exec_module(profiles_module)
    return profiles_module.project_locations(home)


PROJECT_LOCATIONS = project_locations(Path.home())
DEFAULT_SETTINGS_FILE = PROJECT_LOCATIONS.state_dir / SETTINGS_FILE_NAME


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


class WebSettings(BaseSettings):
    """Priority, highest first: init arguments, HARNESS_WEB_* variables, the JSON settings file, the defaults below."""

    model_config = SettingsConfigDict(env_prefix="HARNESS_WEB_", frozen=True)

    memory_root: DirectoryPath = Field(PROJECT_LOCATIONS.memory_dir, validate_default=True)
    workspace_root: DirectoryPath = PROJECT_LOCATIONS.workspace_root
    host: Literal["127.0.0.1"] = LOOPBACK_HOST
    port: int = Field(DEFAULT_PORT, ge=0, le=MAX_PORT)
    refresh_seconds: float = Field(DEFAULT_REFRESH_SECONDS, ge=0, description="How often memory is checked for changes, in seconds; 0 reads it again on every request. The check reads .git/logs/HEAD, so in a memory root whose .git is a file, a commit that changes no source file is seen only when a source file next changes.")
    feature_prefixes: Annotated[tuple[PrefixText, ...], NoDecode, BeforeValidator(split_comma)] = Field(
        (), description="Feature id prefixes; with none set, any 2 to 6 capital letters count. A set list may not be empty.")
    pr_url_base: PullUrlBase | None = Field(None, description="Links PR numbers when set; without it they stay plain text.")
    pr_repo_name: str = "the repository"
    git_timeout_seconds: float = Field(DEFAULT_GIT_TIMEOUT_SECONDS, gt=0)
    settings_file: Path = DEFAULT_SETTINGS_FILE

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """The settings file's own path is a setting too (init, then env, then the default); a missing file is ignored."""
        chosen_file = init_settings().get("settings_file") or env_settings().get("settings_file") or DEFAULT_SETTINGS_FILE
        return init_settings, env_settings, JsonConfigSettingsSource(settings_cls, json_file=chosen_file)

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
