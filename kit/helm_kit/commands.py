"""Each command's options, stated once, so the installer takes a checked command and not a bag of arguments."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, Field
from pydantic_settings import (
    BaseSettings,
    CliSubCommand,
    CliToggleFlag,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from helm_kit.auto_compact import DEFAULT_CEILING_TOKENS, DEFAULT_COMPACTION_POINT_TOKENS, DEFAULT_SOFT_LIMIT_TOKENS
from helm_kit.project_layout import SETTINGS_PATH_BY_SCOPE
from helm_kit.project_settings_file import DEFAULT_MEMORY_FOLDER, HOME_PREFIX, OWNER_PREFIX
from helm_kit.validation_reasons import KitRule

Scope = Literal[*SETTINGS_PATH_BY_SCOPE]
Ask = Callable[[str], str]
# Asks through `ask`, showing the default it is given (or None), and returns the field's value.
Question = Callable[[Ask, object], object]
CLAUDE_CONFIG_DIR_VARIABLE = "CLAUDE_CONFIG_DIR"
DEFAULT_PROFILE = "~/.claude"
UNKNOWN_HOME = (
    "{path} starts with ~ and a user name this machine does not know, so it names no folder; write the path in "
    "full, or start it with ~/ for your own home folder"
)


def expanded(path: Path) -> Path:
    """`~` in a path the owner typed, which no shell expanded; an unknown user's home is a refusal, not a traceback."""
    try:
        return path.expanduser()
    except RuntimeError as error:
        raise KitRule(UNKNOWN_HOME.format(path=path)) from error


ExpandedPath = Annotated[Path, AfterValidator(expanded)]


@dataclass(frozen=True)
class Unanswered:
    """What an input no flag answered becomes: asked on a terminal, else its default, else refused.

    `refusal` is the sentence when nothing can ask and no default exists; it may hold `{command}`. `default` is read
    from the environment; without it, the field's own default is the default. It sits on the field, beside the type,
    so that what a missing input does is stated where the input is declared.
    """

    refusal: str | None = None
    question: Question | None = None
    default: Callable[[Mapping[str, str]], object] | None = None


# The two files an install may register the plugin in. There is no user scope: the plugin points at this
# project's harness folder, so it belongs to this project and to no other.
SCOPE_CHOICES = tuple(SETTINGS_PATH_BY_SCOPE)
SCOPE_SUMMARIES = {
    "local": "this machine only; git does not track the file",
    "project": "committed with the project, so everyone who clones it gets Helm",
}
NO_SCOPE_REFUSAL = (
    "helm-kit install needs --scope " + "|".join(SCOPE_CHOICES) + ": which settings file registers the Helm "
    "plugin. " + ". ".join(
        f"--scope {scope} writes {SETTINGS_PATH_BY_SCOPE[scope]}, {why}" for scope, why in SCOPE_SUMMARIES.items()
    ) + ". install asks when it has a terminal, and this run has none, so it stopped before writing anything"
)
OWNER_NEEDED = "helm-kit install needs --owner human:<name>: the person who owns the project's decisions"
MEMORY_QUESTION = (
    "Helm needs a memory: a folder in this project that keeps decisions and questions.\n"
    "Memory folder name [{default}]: "
)
OWNER_QUESTION = "Who owns this project? (a short name, e.g. anna): "
PROFILE_QUESTION = "Claude profile folder [{default}]: "
PROFILE_RETRY = "a profile folder typed here must be absolute or start with ~/, not {answer!r}"
OWNER_RETRY = "an owner typed here is a short name, or the full id as human:<name>, not {answer!r}"
NO_PROFILE_FOLDER = (
    "CLAUDE_CONFIG_DIR is {value!r}, which is neither an absolute path nor one starting with ~/, so it names no "
    "profile folder; set it to the folder's full path, or pass --profile <dir>"
)
SCOPE_QUESTION = "Where should helm-kit register the Helm plugin?"
COMPACTION_POINT_HELP = (
    f"tokens at which a session compacts itself, above the {DEFAULT_SOFT_LIMIT_TOKENS:,} where the handoff is asked "
    f"for and below the {DEFAULT_CEILING_TOKENS:,} ceiling; asked on a terminal"
)
COMPACTION_QUESTION = (
    f"A session compacts itself when its context reaches this many tokens; the handoff is asked for at "
    f"{DEFAULT_SOFT_LIMIT_TOKENS:,}, so the number must be above that and below the {DEFAULT_CEILING_TOKENS:,} ceiling.\n"
    "Compaction point in tokens [{default:,}]: "
)
COMPACTION_RETRY = "a compaction point typed here is a whole number of tokens, not {answer!r}"
PROJECT_NEEDED = "helm-kit {command} needs --project <path>; the project is never taken from the current folder"
UNKNOWN_SCOPE = "--scope must be one of {choices}, not {value!r}"
# The two words an option may be given to say it was not: the library's own sentinel for None, named once here.
NOT_GIVEN = "not given"
ProjectRoot = Annotated[
    ExpandedPath, Unanswered(refusal=PROJECT_NEEDED), Field(description="project root; never guessed")
]
ReleaseTag = Annotated[str | None, Field(description="release tag; the newest when not given")]
ExpectedCommit = Annotated[str | None, Field(description="refuse unless the release's commit is this hash")]


def known_scope(value: object) -> object:
    """Name the values on offer when `--scope` is none of them; the parser shows the choices but does not check them."""
    if value not in SCOPE_CHOICES:
        raise KitRule(UNKNOWN_SCOPE.format(choices=", ".join(SCOPE_CHOICES), value=value))
    return value


def ask_for_memory_folder(ask: Ask, default: object) -> str:
    """The memory folder the owner names, or the default when the answer is empty."""
    return ask(MEMORY_QUESTION.format(default=default)).strip() or str(default)


def one_spelling_of_owner(value: object) -> object:
    """Every record is signed with the owner exactly as the project file holds it, and the harness compares the two
    letter for letter, so `Anna`, `anna` and `Anna  Doe` are reduced to one spelling: lowercase, no spaces
    around it, and one dash for each run of spaces inside it."""
    if not isinstance(value, str):
        return value
    owner = value.strip().lower()
    prefix = OWNER_PREFIX if owner.startswith(OWNER_PREFIX) else ""
    return prefix + "-".join(owner[len(prefix) :].split())


def ask_for_owner(ask: Ask, default: object) -> str:
    """The owner as a person id: a short name gets `human:` in front, and anything else with a colon is asked again."""
    prompt = OWNER_QUESTION
    while True:
        answer = ask(prompt).strip()
        if answer.startswith(OWNER_PREFIX):
            return answer
        if answer and ":" not in answer:
            return OWNER_PREFIX + answer
        prompt = OWNER_QUESTION if not answer else OWNER_RETRY.format(answer=answer) + "\n" + OWNER_QUESTION


def names_a_folder(profile: str) -> bool:
    """Whether a profile folder, typed or from the environment, is read from no shell and no current folder."""
    return Path(profile).is_absolute() or profile.startswith(HOME_PREFIX)


def ask_for_profile(ask: Ask, default: object) -> list[str]:
    """The profile typed at the question; it shows every entry of the default list, which an empty answer takes."""
    shown = ", ".join(default)
    prompt = PROFILE_QUESTION.format(default=shown)
    while True:
        answer = ask(prompt).strip()
        if not answer:
            return default
        if names_a_folder(answer):
            return [answer]
        prompt = PROFILE_RETRY.format(answer=answer) + "\n" + PROFILE_QUESTION.format(default=shown)


def profile_from_environment(environ: Mapping[str, str]) -> list[str]:
    """The profile an install uses when none is given: `$CLAUDE_CONFIG_DIR`, else `~/.claude`; empty is no value.

    A value that is not an absolute path or `~/...` is a refusal and not a guess: it would be read from the current
    folder, and a silent fall back to `~/.claude` would register Helm under a profile the owner did not mean.
    """
    value = environ.get(CLAUDE_CONFIG_DIR_VARIABLE) or DEFAULT_PROFILE
    if not names_a_folder(value):
        raise KitRule(NO_PROFILE_FOLDER.format(value=value))
    return [value]


def without_digit_separators(value: object) -> object:
    """`640,000` and `640_000` read as 640000, on the flag and at the question alike; anything but text passes as it is."""
    return value.strip().replace(",", "").replace("_", "") if isinstance(value, str) else value


def ask_for_compaction_point(ask: Ask, default: object) -> object:
    """The compaction point typed at the question, left for the model to read; the default when the answer is empty,
    and asked again until it is a whole number: a range miss is the model's refusal, once every answer is in."""
    question = COMPACTION_QUESTION.format(default=default)
    prompt = question
    while True:
        answer = ask(prompt).strip()
        if not answer:
            return default
        digits = str(without_digit_separators(answer))
        if digits.isascii() and digits.isdecimal():  # int validation of the model reads ASCII digits only
            return answer
        prompt = COMPACTION_RETRY.format(answer=answer) + "\n" + question


def ask_for_scope(ask: Ask, default: object) -> str:
    """The scope the owner picks, asked again until the answer is a number or a name on offer."""
    lines = [SCOPE_QUESTION] + [
        f"  {number}) {SETTINGS_PATH_BY_SCOPE[name]} — {SCOPE_SUMMARIES[name]}"
        for number, name in enumerate(SCOPE_CHOICES, start=1)
    ]
    numbers = "/".join(str(number) for number in range(1, len(SCOPE_CHOICES) + 1))
    while True:
        answer = ask("\n".join([*lines, f"choose {numbers}: "])).strip()
        if answer.isdigit() and 1 <= int(answer) <= len(SCOPE_CHOICES):
            return SCOPE_CHOICES[int(answer) - 1]
        if answer in SCOPE_CHOICES:
            return answer


class ReleaseCommand(BaseModel):
    """tag the current commit as the next release"""


class InstallCommand(BaseModel):
    """clone the newest release into a project and wire it"""

    project: Annotated[ExpandedPath | None, Field(description="project root; the current folder when not given")] = None
    memory_dir: Annotated[
        str,
        Field(description="memory folder name inside the project; asked on a terminal"),
        Unanswered(question=ask_for_memory_folder),
    ] = DEFAULT_MEMORY_FOLDER
    owner: Annotated[
        str,
        BeforeValidator(one_spelling_of_owner),
        Field(description="the person who owns the project's decisions, as human:<name>; asked on a terminal"),
        Unanswered(refusal=OWNER_NEEDED, question=ask_for_owner),
    ]
    profile: Annotated[
        list[str] | None,
        Field(
            description="Claude profile folder of this project; asked on a terminal, "
            "else $CLAUDE_CONFIG_DIR, else ~/.claude"
        ),
        Unanswered(question=ask_for_profile, default=profile_from_environment),
    ] = None
    module: Annotated[list[str], Field(description="seed an empty module, like billing=BIL")] = []
    codex: Annotated[
        CliToggleFlag[bool], Field(description="also write the Codex adapter (AGENTS.md, .agents/)")
    ] = False
    scope: Annotated[
        Scope,
        BeforeValidator(known_scope),
        Field(description="which settings file registers the Helm plugin; asked on a terminal, otherwise"),
        Unanswered(refusal=NO_SCOPE_REFUSAL, question=ask_for_scope),
    ]
    compaction_point_tokens: Annotated[
        int,
        BeforeValidator(without_digit_separators),
        Field(description=COMPACTION_POINT_HELP),
        Unanswered(question=ask_for_compaction_point),
    ] = DEFAULT_COMPACTION_POINT_TOKENS
    to: ReleaseTag = None
    expect: ExpectedCommit = None


class UpgradeCommand(BaseModel):
    """move a project to the newest release"""

    to: ReleaseTag = None
    expect: ExpectedCommit = None
    project: ProjectRoot


class RollbackCommand(BaseModel):
    """return a project to the release before its last upgrade"""

    project: ProjectRoot


class UninstallCommand(BaseModel):
    """remove the kit from a project; the memory stays"""

    project: ProjectRoot


class StatusCommand(BaseModel):
    """show a project's release, edited files and profile"""

    project: ProjectRoot


Command = ReleaseCommand | InstallCommand | UpgradeCommand | RollbackCommand | UninstallCommand | StatusCommand


class CommandLine(BaseSettings):
    """Release the harness and install it into projects."""

    model_config = SettingsConfigDict(
        cli_prog_name="helm-kit",
        cli_kebab_case=True,
        cli_avoid_json=True,
        cli_hide_none_type=True,
        cli_use_class_docs_for_groups=True,
        cli_enforce_required=False,
        cli_exit_on_error=True,
        cli_parse_none_str=NOT_GIVEN,
    )

    release: CliSubCommand[ReleaseCommand]
    install: CliSubCommand[InstallCommand]
    upgrade: CliSubCommand[UpgradeCommand]
    rollback: CliSubCommand[RollbackCommand]
    uninstall: CliSubCommand[UninstallCommand]
    status: CliSubCommand[StatusCommand]

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Only what the command line passes in: a variable named `SCOPE` must never answer `--scope`."""
        return (init_settings,)
