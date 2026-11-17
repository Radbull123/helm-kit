"""The shapes the classifier reads and writes, defined once so the schema sent to the model cannot drift from them.

`Triage.model_json_schema()` and `Research.model_json_schema()` are what the model is asked to fill in; there is no
second, hand-written schema. What each field means is defined once, in `instructions/`.
`extra="forbid"` is what renders `additionalProperties: false` in it.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

# What every piece of prose in this package has to be. `strip_whitespace` and `min_length` are pydantic's own form
# of "say something", so no hand-written validator repeats them; the sentence a person reads is in FIELD_FIXES
# with every other refusal, which keeps one table answering "what do I do about it".
NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class InputRefused(Exception):
    """The brief is incomplete or malformed, found before a token is spent on it."""


class Model(StrEnum):
    HAIKU = "haiku"
    SONNET = "sonnet"
    OPUS = "opus"
    FABLE = "fable"


class Effort(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"


class Zone(StrEnum):
    NONE = "none"
    SECURITY = "security"
    IRREVERSIBLE_DATA = "irreversible-data"
    GUARDS = "guards"
    HOOKS = "hooks"
    INSTALLS = "installs"
    AUTH = "auth"

    @classmethod
    def _missing_(cls, value: object) -> Zone | None:
        """Match case-insensitively, so a capital letter never disables the one rule that must not fail."""
        if isinstance(value, str):
            for zone in cls:
                if zone.value == value.strip().lower():
                    return zone
        return None


INPUT_FIELDS = "task, risk_zone and acceptance"
ZONE_NAMES_HINT = ", ".join(zone.value for zone in Zone if zone is not Zone.NONE) + f" or {Zone.NONE.value}"
FIELD_FIXES = {
    "missing": f"is missing; give all of {INPUT_FIELDS}",
    "extra_forbidden": f"is not part of the input; give only {INPUT_FIELDS}",
    "enum": f"is not a known zone; use one of {ZONE_NAMES_HINT}",
    "string_type": "is not text; give a string",
    "string_too_short": "is empty; say what the work is and what would make it accepted",
}


def describe(error: ValidationError) -> str:
    """One clause per field, named and then told what to do about it; pydantic's own wording where no fix is written."""
    return "; ".join(
        f"{'.'.join(str(part) for part in problem['loc'])} {FIELD_FIXES.get(problem['type'], problem['msg'])}"
        for problem in error.errors()
    )


class _Shape(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Task(_Shape):
    task: NonEmptyText
    risk_zone: Zone
    acceptance: NonEmptyText


# The questions are defined once, in `instructions/`. A description here travels to the model inside
# `model_json_schema()`, so it names the question in a line and leaves the definition to the instructions.
class Triage(_Shape):
    """Answered from the brief alone; `instructions/triage.md` defines both fields."""

    judgement_needed: bool = Field(description="Does this work need judgement at all?")
    effort: Effort = Field(description="The first effort rung that fits, in the instructions' order.")


class Precedent(StrEnum):
    """What the project already holds for the work; `instructions/research.md` defines each value."""

    SHAPE = "shape"
    ANSWER = "answer"
    NOTHING = "nothing"
    UNCLEAR = "unclear"


class Research(_Shape):
    """Concluded from a read-only search of the project; `instructions/research.md` defines every field."""

    precedent: Precedent = Field(description="What the project already holds for this work.")
    findings: list[str] = Field(description="What decided it, each as '<path>: <what it is>'.")
    searches: list[str] = Field(description="Every search run, including the ones that found nothing.")


class Verdict(_Shape):
    model: Model
    effort: Effort


def read_task(raw: Mapping[str, object]) -> Task:
    """Turn a raw mapping into a Task, so no caller learns which validation library is underneath."""
    try:
        return Task.model_validate(raw)
    except ValidationError as error:
        raise InputRefused(f"the task input cannot be used: {describe(error)}.") from error
