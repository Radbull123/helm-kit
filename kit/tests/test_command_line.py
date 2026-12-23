"""What `complete` makes of the flags `parse` read: a list option's empty entries and the owner's one spelling."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from helm_kit.command_line import complete, parse
from helm_kit.commands import CommandLine


@pytest.mark.parametrize(
    ("options", "profile", "module"),
    [
        (["--profile", "~/p", "--module", "a=B,,c=D"], ["~/p"], ["a=B", "c=D"]),
        (["--profile", ""], ["~/.claude"], []),
    ],
    ids=["an empty entry between two modules", "an empty profile alone, so the default is taken"],
)
def test_complete__when_a_list_option_has_an_empty_entry__then_only_the_real_entries_are_kept(
    options, profile, module
):
    flags = parse(["install", "--owner", "human:anna", "--scope", "local", *options])
    command = complete(flags, None, {})
    assert (command.profile, command.module) == (profile, module)


def test_command_line__when_a_variable_is_named_like_a_command__then_the_environment_never_answers_an_option(
    tmp_path, monkeypatch
):
    """The counterpart of B15 for the model built through its constructor, which `parse` never does."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("STATUS", '{"project": "/from-the-environment"}')
    with pytest.raises(ValidationError) as refused:
        CommandLine(_cli_parse_args=["status"])
    assert [error["loc"] for error in refused.value.errors()] == [("status", "project")]


@pytest.mark.parametrize(
    ("owner_flag", "typed", "expected"),
    [(" human:Anna   Doe ", None, "human:anna-doe"), (None, "  Anna  \t Doe  ", "human:anna-doe")],
    ids=["spaces around and inside the flag", "spaces around and inside the typed name"],
)
def test_complete__when_the_owner_has_capitals_or_spaces__then_it_is_lowercase_with_one_dash_between_words(
    owner_flag, typed, expected
):
    owner = ["--owner", owner_flag] if owner_flag else []
    flags = parse(["install", "--scope", "local", "--profile", "~/p", "--compaction-point-tokens", "620000", *owner])
    command = complete(flags, (lambda prompt: typed) if typed else None, {})
    assert command.owner == expected
