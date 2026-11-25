"""The command line's seam: what `parse` learns from the flags before anything is validated.

`parse` calls pydantic-settings' command-line source directly, which the library documents for another use. What it
returns is observed behaviour, so this file is where an upgrade of the library shows up first: stage 4 asks its
questions through the same call, and needs to know which options no flag answered.
"""

from __future__ import annotations

import pytest

from pydantic import ValidationError

from helm_kit.command_line import GivenFlags, complete, parse
from helm_kit.commands import CommandLine


@pytest.mark.parametrize(
    ("argv", "expected"),
    [
        (
            ["install", "--scope", "local", "--profile", "/p"],
            GivenFlags(command="install", given={"scope": "local", "profile": ["/p"]}),
        ),
        (["status"], GivenFlags(command="status", given={})),
        (["install", "--owner", "human:a"], GivenFlags(command="install", given={"owner": "human:a"})),
        (
            ["install", "--owner", "not given", "--profile", "not given"],
            GivenFlags(command="install", given={"owner": None, "profile": [None]}),
        ),
    ],
    ids=["two options given", "no option given", "one option, so an absent list stays absent", "the words not given"],
)
def test_parse__when_some_options_are_given__then_only_those_are_answered(argv, expected):
    assert parse(argv) == expected


@pytest.mark.parametrize(
    ("options", "profile", "module"),
    [
        (["--profile", "", "--profile", "~/p"], ["~/p"], []),
        (["--profile", "~/a,,~/b"], ["~/a", "~/b"], []),
        (["--profile", ",~/a"], ["~/a"], []),
        (["--profile", "~/a,"], ["~/a"], []),
        (["--profile", "~/p", "--module", ""], ["~/p"], []),
        (["--profile", "~/p", "--module", "", "--module", "a=B"], ["~/p"], ["a=B"]),
        (["--profile", "~/p", "--module", "a=B,,c=D"], ["~/p"], ["a=B", "c=D"]),
        (["--profile", ""], ["~/.claude"], []),
        (["--profile", ","], ["~/.claude"], []),
    ],
    ids=[
        "an empty profile before a real one",
        "an empty entry between two profiles",
        "a leading empty entry",
        "a trailing empty entry",
        "an empty module alone",
        "an empty module before a real one",
        "an empty entry between two modules",
        "an empty profile alone, so the default is taken",
        "a profile list of only empty entries, so the default is taken",
    ],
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
    [
        ("human:Anna", None, "human:anna"),
        (" human:Anna   Doe ", None, "human:anna-doe"),
        ("HUMAN:anna doe", None, "human:anna-doe"),
        (None, "Anna", "human:anna"),
        (None, "  Anna  \t Doe  ", "human:anna-doe"),
        (None, "human:ANNA DOE", "human:anna-doe"),
    ],
    ids=[
        "a capital in the flag",
        "spaces around and inside the flag",
        "a capital prefix in the flag",
        "a capital typed",
        "spaces around and inside the typed name",
        "the full id typed in capitals",
    ],
)
def test_complete__when_the_owner_has_capitals_or_spaces__then_it_is_lowercase_with_one_dash_between_words(
    owner_flag, typed, expected
):
    owner = ["--owner", owner_flag] if owner_flag else []
    flags = parse(["install", "--scope", "local", "--profile", "~/p", "--compaction-point-tokens", "620000", *owner])
    command = complete(flags, (lambda prompt: typed) if typed else None, {})
    assert command.owner == expected
