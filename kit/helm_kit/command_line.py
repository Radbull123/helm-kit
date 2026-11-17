"""Turn the flags that were given into a checked command, applying the rules each command model states.

The rules for a missing input live on the models, as `Unanswered` beside the field, and not in the code that reads the
command line: install's questions ask for what no flag answered through the same metadata, so there is one place to change.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, get_args

from pydantic import BaseModel, ConfigDict, ValidationError
from pydantic_settings import CliSettingsSource, SettingsError

from helm_kit.commands import Ask, Command, CommandLine, Unanswered
from helm_kit.outcome import Refusal, Refused
from helm_kit.validation_reasons import KitRule, reasons_from

NO_COMMAND = "the following arguments are required: command"
UNUSABLE_VALUE = (
    "helm-kit {command} was given a value it cannot use; helm-kit {command} --help says what each option takes"
)
EMPTY_VALUES = ("", None)


class GivenFlags(BaseModel):
    """The command the owner named and the options that were given to it, by field name."""

    model_config = ConfigDict(frozen=True)

    command: str
    given: dict[str, Any]


def parse(argv: Sequence[str]) -> GivenFlags:
    """The command named and the options given to it, read before any value is validated.

    The settings source is called directly because building `CommandLine` would validate at once and fill every
    option the flags left out with its default, so a missing input could not be told from one given its default's
    value. The source returns only what the flags answered, which is what `complete` needs to refuse or ask. That
    return is not documented for this use, so `test_command_line.py` pins its shape.
    """
    source = CliSettingsSource(CommandLine)
    try:
        answered = source(args=list(argv))()
    except SettingsError as error:
        source.root_parser.error(str(error))
    chosen = [command for command, options in answered.items() if options is not None]
    if not chosen:
        source.root_parser.error(NO_COMMAND)
    (command,) = chosen
    return GivenFlags(command=command, given=answered[command])


def command_model(command: str) -> type[BaseModel]:
    """The model of one command: the one `BaseModel` in the type of the `CommandLine` field of that name."""
    annotation = CommandLine.model_fields[command].annotation
    models = [
        argument
        for argument in get_args(annotation)
        if isinstance(argument, type) and issubclass(argument, BaseModel)
    ]
    if len(models) != 1:
        raise TypeError(f"CommandLine.{command} must hold exactly one command model, not {models}")
    return models[0]


def without_empty_entries(value: Any) -> Any:
    """A list option's entries without the empty ones: `--profile a,,b` has two entries, not three."""
    if isinstance(value, list):
        return [entry for entry in value if entry not in EMPTY_VALUES]
    return value


def is_empty(value: Any) -> bool:
    """An empty value answers nothing: `""`, None, or a list left with no entry."""
    return value in EMPTY_VALUES or value == []


def refusal_of(marker: Unanswered, command: str) -> Refusal:
    return Refusal(marker.refusal.format(command=command))


def complete(flags: GivenFlags, ask: Ask | None, environ: Mapping[str, str]) -> Command:
    """The command the flags describe, in six steps: (1) a value given as None and (2) an empty value are no answer,
    for every field that carries `Unanswered` -- the rule's one statement, so `--profile ""` is not the current folder;
    (3) every missing input with no question is refused first, before anything is asked; (4) the default of each other
    one is found, in field order, and a default that refuses (`KitRule`) or, without a terminal, a missing input
    with neither default nor question is collected as a refusal; (5) the collected refusals are raised together,
    before anything is asked; (6) the missing inputs are asked on a terminal, and the command is validated."""
    model = command_model(flags.command)
    answers = {name: without_empty_entries(value) for name, value in flags.given.items() if value is not None}
    unanswered: dict[str, Unanswered] = {}
    for name, field in model.model_fields.items():
        marker = next((item for item in field.metadata if isinstance(item, Unanswered)), None)
        if marker is not None and is_empty(answers.get(name)):
            answers.pop(name, None)
            unanswered[name] = marker
    refusals = [refusal_of(marker, flags.command) for marker in unanswered.values() if marker.question is None]
    if refusals:
        raise Refused(refusals)
    defaults: dict[str, object] = {}
    for name, marker in unanswered.items():
        field = model.model_fields[name]
        try:
            if marker.default is not None:
                defaults[name] = marker.default(environ)
            else:
                defaults[name] = None if field.is_required() else field.get_default(call_default_factory=True)
        except KitRule as error:
            refusals.append(Refusal(str(error)))
            continue
        if ask is None and marker.default is not None:
            answers[name] = defaults[name]
        elif ask is None and marker.refusal is not None:
            refusals.append(refusal_of(marker, flags.command))
    if refusals:
        raise Refused(refusals)
    if ask is not None:
        for name, marker in unanswered.items():
            answers[name] = marker.question(ask, defaults[name])
    try:
        return model.model_validate(answers)
    except ValidationError as error:
        reasons = reasons_from(error, when_malformed=UNUSABLE_VALUE.format(command=flags.command))
        raise Refused([Refusal(reason) for reason in reasons]) from error
