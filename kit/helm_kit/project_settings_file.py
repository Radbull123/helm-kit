"""The project-owned .harness/project.json, which the harness and its hooks read at runtime."""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator

from helm_kit.project_layout import HARNESS_FOLDER, PROJECT_FILE_PATH, SETTINGS_PATH_BY_SCOPE
from helm_kit.validation_reasons import KitRule, reasons_from

SUPPORTED_SCHEMA_VERSION = 1
PROJECT_FILE_INDENT = 2
OWNER_PREFIX = "human:"
HOME_PREFIX = "~/"
PATH_SEPARATORS = {"/", "\\"}
OWNER_EXAMPLE = "human:<name>"
DEFAULT_MEMORY_FOLDER = "helm-memory"
# The harness reads this to know which settings file holds the project's hook entries; it names the file alone.
WIRING_FILE_BY_SCOPE = {scope: path.split("/")[-1] for scope, path in SETTINGS_PATH_BY_SCOPE.items()}
SCOPE_BY_WIRING_FILE = {file_name: scope for scope, file_name in WIRING_FILE_BY_SCOPE.items()}
DEFAULT_SCOPE = "local"
# The hand-off rule asks at the soft limit, a session compacts itself at the compaction point, and the ceiling lets a
# session through without a handoff. The hooks read the same numbers by hand from hooks/project_settings.py.
DEFAULT_SOFT_LIMIT_TOKENS = 600_000
DEFAULT_COMPACTION_POINT_TOKENS = 620_000
DEFAULT_CEILING_TOKENS = 660_000
# Claude Code compacts this far below the window it is given (read in 2.1.329 and 2.1.330, measured live on 2.1.330),
# so the window the kit writes into the settings file is the compaction point plus this.
WINDOW_OFFSET_TOKENS = 33_000
MINIMUM_WINDOW_TOKENS = 100_000

NO_OWNER = 'names no owner; add "owner": "' + OWNER_EXAMPLE + '" to it'
UNREADABLE = "{project_file} cannot be read: {error}"
OTHER_SCHEMA_VERSION = (
    "{project_file} has schema_version {schema_version!r}; this helm-kit reads {supported}, so a newer helm-kit "
    "wrote it and must be the one to change this project"
)
WRONG_TYPES = (
    "owner and memory_dir must be text, profiles and product_deciders lists of text, "
    f"wiring one of {', '.join(WIRING_FILE_BY_SCOPE.values())}, auto_compact an object with only enabled "
    "(true or false) and the whole numbers soft_limit_tokens, compaction_point_tokens and ceiling_tokens"
)
NOT_A_PERSON = "the owner must be a person id like " + OWNER_EXAMPLE + ", not {owner!r}"
DECIDER_NOT_A_PERSON = "a product decider must be a person id like " + OWNER_EXAMPLE + ", not {decider!r}"
OWNER_AS_DECIDER = "product_deciders names the owner {owner}, who decides everything already; remove it"
MEMORY_NOT_A_FOLDER_NAME = "the memory folder must be one folder name inside the project, not {memory_dir!r}"
MEMORY_IS_THE_HARNESS = f"the memory folder cannot be {HARNESS_FOLDER}/, which holds the harness copy"
NO_PROFILE = "at least one --profile <dir> is needed"
PROFILE_NOT_ABSOLUTE = "the profile folder must be absolute or start with " + HOME_PREFIX + ", not {profile!r}"
UNKNOWN_AUTO_COMPACT_KEYS = (
    "auto_compact holds {names}, which it does not read; it takes only enabled, soft_limit_tokens, "
    "compaction_point_tokens and ceiling_tokens"
)
NUMBERS_NOT_IN_ORDER = (
    "auto_compact needs soft_limit_tokens < compaction_point_tokens < ceiling_tokens, not {soft} / {point} / "
    "{ceiling}; set compaction_point_tokens above {soft} and below {ceiling} (at install, "
    "--compaction-point-tokens); to widen the numbers, install at the default, edit auto_compact in "
    ".harness/project.json and run helm-kit upgrade"
)
WINDOW_TOO_SMALL = (
    "auto_compact.compaction_point_tokens must be at least {least}, so that its window is at least {minimum}, the "
    "smallest Claude Code takes, not {point}"
)


class ProjectFileError(Exception):
    """The project file cannot be used by this version of the kit; every reason is kept, in the order found."""

    def __init__(self, *reasons: str) -> None:
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def person_id(owner: str) -> str:
    if not owner.startswith(OWNER_PREFIX) or len(owner) == len(OWNER_PREFIX):
        raise KitRule(NOT_A_PERSON.format(owner=owner))
    return owner


def decider_id(decider: str) -> str:
    if not decider.startswith(OWNER_PREFIX) or len(decider) == len(OWNER_PREFIX):
        raise KitRule(DECIDER_NOT_A_PERSON.format(decider=decider))
    return decider


def one_folder_name(memory_dir: str) -> str:
    holds_a_separator = bool(set(memory_dir) & PATH_SEPARATORS)
    if not memory_dir or memory_dir.startswith(".") or holds_a_separator:
        raise KitRule(MEMORY_NOT_A_FOLDER_NAME.format(memory_dir=memory_dir))
    if memory_dir == HARNESS_FOLDER:
        raise KitRule(MEMORY_IS_THE_HARNESS)
    return memory_dir


def absolute_or_home(profile: str) -> str:
    if not profile.startswith(HOME_PREFIX) and not Path(profile).is_absolute():
        raise KitRule(PROFILE_NOT_ABSOLUTE.format(profile=profile))
    return profile


def at_least_one_profile(profiles: list[str]) -> list[str]:
    if not profiles:
        raise KitRule(NO_PROFILE)
    return profiles


def only_true(value: object) -> bool:
    """`codex` is read by the harness's own rule: on only for `true`, whatever else the file holds."""
    return value is True


def profile_folder(profile: str, home: Path) -> Path:
    """The absolute folder a profile entry names; a relative entry is read from the current folder."""
    if profile.startswith(HOME_PREFIX):
        return home / profile[len(HOME_PREFIX) :]
    return Path(os.path.abspath(profile))


def stored_profile(profile: str, home: Path) -> str:
    """A profile folder as the project file keeps it: with ~ inside the home folder, absolute elsewhere."""
    folder = profile_folder(profile, home)
    if folder.is_relative_to(home) and folder != home:
        return HOME_PREFIX + folder.relative_to(home).as_posix()
    return str(folder)


class AutoCompactSettings(BaseModel):
    """The numbers of the hand-off rule's automatic compaction, and the switch that turns it off.

    The hooks read the same block by hand and apply the same checks; only the kit acts on `enabled`, because the
    window and the gate are written together, by a kit run, or not at all.
    """

    model_config = ConfigDict(frozen=True, strict=True)

    enabled: bool = True
    soft_limit_tokens: int = DEFAULT_SOFT_LIMIT_TOKENS
    compaction_point_tokens: int = DEFAULT_COMPACTION_POINT_TOKENS
    ceiling_tokens: int = DEFAULT_CEILING_TOKENS

    @model_validator(mode="before")
    @classmethod
    def only_known_keys(cls, data: Any) -> Any:
        """A typo such as `enable` must not silently leave the switch on."""
        unknown = sorted(set(data) - set(cls.model_fields)) if isinstance(data, dict) else []
        if unknown:
            raise KitRule(UNKNOWN_AUTO_COMPACT_KEYS.format(names=", ".join(unknown)))
        return data

    @model_validator(mode="after")
    def numbers_are_usable(self) -> AutoCompactSettings:
        if not 0 < self.soft_limit_tokens < self.compaction_point_tokens < self.ceiling_tokens:
            raise KitRule(
                NUMBERS_NOT_IN_ORDER.format(
                    soft=self.soft_limit_tokens, point=self.compaction_point_tokens, ceiling=self.ceiling_tokens
                )
            )
        if self.window_tokens < MINIMUM_WINDOW_TOKENS:
            raise KitRule(
                WINDOW_TOO_SMALL.format(
                    least=MINIMUM_WINDOW_TOKENS - WINDOW_OFFSET_TOKENS,
                    minimum=MINIMUM_WINDOW_TOKENS,
                    point=self.compaction_point_tokens,
                )
            )
        return self

    @property
    def window_tokens(self) -> int:
        """What Claude Code's `autoCompactWindow` must be for a session to compact at the compaction point."""
        return self.compaction_point_tokens + WINDOW_OFFSET_TOKENS


class ProjectSettingsFile(BaseModel):
    """What the project file says, held to the rules the runtime applies to it; the hooks read the same file by hand,
    so its keys and bytes stay as they are."""

    model_config = ConfigDict(frozen=True, strict=True)

    owner: Annotated[str, AfterValidator(person_id)]
    # Install asks for none: with none named, the owner decides product scope and Helm the order of work.
    product_deciders: list[Annotated[str, AfterValidator(decider_id)]] = []
    memory_dir: Annotated[str, AfterValidator(one_folder_name)] = DEFAULT_MEMORY_FOLDER
    profiles: Annotated[list[Annotated[str, AfterValidator(absolute_or_home)]], AfterValidator(at_least_one_profile)]
    wiring: Literal[*WIRING_FILE_BY_SCOPE.values()] = WIRING_FILE_BY_SCOPE[DEFAULT_SCOPE]
    codex: Annotated[bool, BeforeValidator(only_true)] = False
    auto_compact: AutoCompactSettings = Field(default_factory=AutoCompactSettings)

    @model_validator(mode="after")
    def owner_is_no_product_decider(self) -> ProjectSettingsFile:
        if self.owner in self.product_deciders:
            raise KitRule(OWNER_AS_DECIDER.format(owner=self.owner))
        return self

    @property
    def scope(self) -> str:
        return SCOPE_BY_WIRING_FILE[self.wiring]

    @property
    def settings_path(self) -> str:
        """The project-relative settings file this project is wired in."""
        return SETTINGS_PATH_BY_SCOPE[self.scope]

    @classmethod
    def for_install(
        cls,
        owner: str,
        memory_dir: str,
        profiles: Sequence[str],
        codex: bool,
        scope: str,
        compaction_point_tokens: int,
    ) -> ProjectSettingsFile:
        try:
            return cls(
                owner=owner,
                memory_dir=memory_dir,
                profiles=list(profiles),
                codex=codex,
                wiring=WIRING_FILE_BY_SCOPE[scope],
                auto_compact=AutoCompactSettings(compaction_point_tokens=compaction_point_tokens),
            )
        except ValidationError as error:
            raise ProjectFileError(*reasons_from(error, when_malformed=WRONG_TYPES)) from error

    def write(self, project: Path) -> None:
        """Only keys the runtime reads; `codex` is there only when the project asked for the Codex adapter, and the
        `auto_compact` block holds only the keys that were given: install gives the compaction point."""
        document = {
            "schema_version": SUPPORTED_SCHEMA_VERSION,
            **self.model_dump(mode="json", exclude={"auto_compact"} if self.codex else {"auto_compact", "codex"}),
            "auto_compact": self.auto_compact.model_dump(mode="json", exclude_unset=True),
        }
        project_file = project / PROJECT_FILE_PATH
        project_file.parent.mkdir(parents=True, exist_ok=True)
        project_file.write_text(json.dumps(document, indent=PROJECT_FILE_INDENT) + "\n")

    @classmethod
    def read(cls, project: Path) -> ProjectSettingsFile:
        project_file = project / PROJECT_FILE_PATH
        try:
            document = json.loads(project_file.read_text())
        except (OSError, json.JSONDecodeError) as error:
            raise ProjectFileError(UNREADABLE.format(project_file=project_file, error=error)) from error
        schema_version = document.get("schema_version") if isinstance(document, dict) else None
        if schema_version != SUPPORTED_SCHEMA_VERSION:
            raise ProjectFileError(
                OTHER_SCHEMA_VERSION.format(
                    project_file=project_file, schema_version=schema_version, supported=SUPPORTED_SCHEMA_VERSION
                )
            )
        if "owner" not in document:
            raise ProjectFileError(f"{project_file} {NO_OWNER}")
        try:
            return cls.model_validate(document)
        except ValidationError as error:
            reasons = reasons_from(error, when_malformed=WRONG_TYPES)
            raise ProjectFileError(f"{project_file}: " + "; ".join(reasons)) from error
