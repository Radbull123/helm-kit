"""The options of `harness web` and `harness web unlock`, read from the models so their help is written once, on the fields."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError
from pydantic_settings import CliApp, CliSettingsSource

from harness_control_plane.models import FrozenModel

LAUNCH_PROGRAM = "harness web"
UNLOCK_PROGRAM = "harness web unlock"
SETTING_OF_OPTION = {"port": "port", "memory": "memory_root"}
REASON_SEPARATOR = "; "
OPTION_MARK = "--"


class WebOptions(FrozenModel):
    """Options that name a setting of the Control Plane; one left out is not chosen, so the settings' own sources decide it."""

    def chosen(self) -> dict[str, object]:
        return {SETTING_OF_OPTION[option]: value for option, value in self if value is not None}

    def option_for(self, setting: str) -> str | None:
        """The option, as typed, that chose `setting`; None when no option did."""
        return next((OPTION_MARK + option for option, value in self
                     if value is not None and SETTING_OF_OPTION[option] == setting), None)


class LaunchOptions(WebOptions):
    port: int | None = Field(None, description="Pin the Control Plane to this port; it refuses to start when the port is taken.")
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
