"""The options of `harness web` and `harness web unlock`, read from the models so their help is written once, on the fields."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import TextIO

from pydantic import BaseModel, Field, ValidationError
from pydantic_core import ErrorDetails
from pydantic_settings import CliApp, CliSettingsSource

from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import ENV_PREFIX, SettingsFileUnreadable, WebSettings, setting_reason

LAUNCH_PROGRAM = "harness web"
UNLOCK_PROGRAM = "harness web unlock"
SETTING_OF_OPTION = {"memory": "memory_root"}
REASON_SEPARATOR = "; "
OPTION_MARK = "--"
LOCATION_SEPARATOR = "."
INVALID_SETTING = "{setting}: {reason}; {program} --help says what each option takes"
EXTRA_FORBIDDEN = "extra_forbidden"  # pydantic's error type for a key the settings model does not have
LEGACY_PORT_LOCATION = ("port",)
LEGACY_PORT_IN_FILE = (
    "port in the settings file is no longer read: the Control Plane's ports are HELM_WEB_PORT and HELM_API_PORT, given at "
    "launch; remove it from that file"
)


class WebOptions(FrozenModel):
    """Options that name a setting of the Control Plane; one left out is not chosen, so the settings' own sources decide it."""

    def chosen(self) -> dict[str, object]:
        return {SETTING_OF_OPTION[option]: value for option, value in self if value is not None}

    def option_for(self, setting: str) -> str | None:
        """The option, as typed, that chose `setting`; None when no option did."""
        return next((OPTION_MARK + option for option, value in self
                     if value is not None and SETTING_OF_OPTION[option] == setting), None)


class LaunchOptions(WebOptions):
    memory: Path | None = Field(None, description="Show this memory folder, for example a copy, instead of the project's own.")


class UnlockOptions(WebOptions):
    memory: Path | None = Field(None, description="The memory folder the Control Plane was started with, when it is not the project's own.")


def read_options[Options: BaseModel](model: type[Options], argv: Sequence[str], program: str) -> Options:
    """A value the model refuses ends like an unknown option: argparse's usage line and exit 2."""
    source = CliSettingsSource(model, cli_prog_name=program)
    try:
        return CliApp.run(model, cli_args=list(argv), cli_settings_source=source)
    except ValidationError as error:
        source.root_parser.error(REASON_SEPARATOR.join(f"--{detail['loc'][0]}: {detail['msg']}" for detail in error.errors()))


def typed_as(setting: str, options: WebOptions, environ: Mapping[str, str]) -> str | None:
    """The option or variable that chose `setting`, as the owner typed it; None when neither did."""
    variable = ENV_PREFIX + setting.upper()
    # pydantic-settings reads variables whatever their case.
    return options.option_for(setting) or next((variable for name in environ if name.upper() == variable), None)


def is_legacy_port_in_file(detail: ErrorDetails) -> bool:
    """The old `port` key, left in the settings file, which the settings no longer have."""
    return detail["type"] == EXTRA_FORBIDDEN and detail["loc"] == LEGACY_PORT_LOCATION


def invalid_settings(error: ValidationError, options: WebOptions, environ: Mapping[str, str], program: str) -> list[str]:
    """One line per refused setting, named as the owner typed it, else as the settings file names it."""
    return [LEGACY_PORT_IN_FILE if is_legacy_port_in_file(detail)
            else INVALID_SETTING.format(
                setting=typed_as(str(detail["loc"][0]), options, environ)
                or LOCATION_SEPARATOR.join(str(part) for part in detail["loc"]),
                reason=setting_reason(detail), program=program)
            for detail in error.errors()]


def say_errors(messages: Iterable[str], err: TextIO, program: str) -> None:
    """One line per message on the error stream, each led by the program that refuses."""
    for message in messages:
        print(f"{program}: {message}", file=err, flush=True)


def settings_from_options(options: WebOptions, layout: HarnessLayout, environ: Mapping[str, str], err: TextIO,
                          program: str) -> WebSettings | None:
    """The settings of this copy's project with the options applied; None once a refused setting or an unreadable
    settings file has been said, one line each."""
    try:
        return WebSettings.for_copy(layout, Path.home(), **options.chosen())
    except ValidationError as error:
        say_errors(invalid_settings(error, options, environ, program), err, program)
    except SettingsFileUnreadable as error:
        say_errors([str(error)], err, program)
    return None
