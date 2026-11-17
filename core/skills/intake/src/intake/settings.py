"""Optional run settings from the environment, read with pydantic-settings.

INTAKE_MAX_SINCE_DAYS=7 refuses a --since window longer than that many days; unset means no limit, because the right
ceiling is the project's own usage budget, not the tool's.
Values come from the process environment first, then from the project root's .env.
A source's scope (the channels, folders or mailboxes it is limited to) is not here: it is the `scope` of the source in the
skill's profile.md.
"""

from collections.abc import Mapping
from datetime import timedelta

from pydantic import PositiveInt, field_validator
from pydantic_settings import (
    BaseSettings,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)

from intake.workspace import WORKSPACE_ROOT

ENV_PREFIX = "INTAKE_"
DEFAULT_ENV_FILE = WORKSPACE_ROOT / ".env"


class IntakeEnvironment(BaseSettings):
    model_config = SettingsConfigDict(env_prefix=ENV_PREFIX, env_file=DEFAULT_ENV_FILE, extra="ignore")

    max_since_days: PositiveInt | None = None
    # Read only to refuse it: left unread, an old limit would be dropped without a word and the run would widen.
    slack_channels: str | None = None

    @field_validator("slack_channels")
    @classmethod
    def refuse_retired_setting(cls, channels: str | None) -> str | None:
        if channels and channels.strip():
            raise ValueError(
                f"{ENV_PREFIX}SLACK_CHANNELS is no longer read: give the source in the skill's profile.md a scope "
                f'attribute instead, such as scope="{channels}", and remove the variable'
            )
        return channels

    @property
    def max_since_window(self) -> timedelta | None:
        return None if self.max_since_days is None else timedelta(days=self.max_since_days)


class MappingEnvironment(IntakeEnvironment):
    """Takes its values only from keyword arguments; os.environ and .env files are not read."""

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        return (init_settings,)


def load_environment(environ: Mapping[str, str]) -> IntakeEnvironment:
    """Validate an explicit mapping (the CLI's environ seam) with the same rules as the real environment."""
    prefixed_values = {
        name.removeprefix(ENV_PREFIX).lower(): value for name, value in environ.items() if name.startswith(ENV_PREFIX)
    }
    return MappingEnvironment(_env_file=None, **prefixed_values)
