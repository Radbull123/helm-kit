"""The Control Plane's own rules on its settings, read through WebSettings over a real memory: not pydantic-settings' precedence."""

import json
from enum import Enum
from pathlib import Path

import pytest
from pydantic import ValidationError

from harness_control_plane.layout import ProjectLocations
from harness_control_plane.owner.keys import KEY_NAME
from harness_control_plane.settings import SETTINGS_FILE_NAME, WebSettings

PREFIXES_VARIABLE = "HARNESS_WEB_FEATURE_PREFIXES"
REFUSED = "refused"
PULL_URL_BASE = "https://github.com/other-org/other-repo/pull/"


class Source(Enum):
    VARIABLE = "the variable"
    FILE = "the settings file"


def write_settings_file(project: ProjectLocations, values: dict[str, object] | str) -> None:
    project.state_dir.mkdir(parents=True, exist_ok=True)
    (project.state_dir / SETTINGS_FILE_NAME).write_text(values if isinstance(values, str) else json.dumps(values))


def settings_or_refusal(project: ProjectLocations) -> WebSettings | ValidationError:
    try:
        return WebSettings(project=project)
    except ValidationError as error:
        return error


def test_settings__when_a_stray_project_variable_is_set__then_the_project_argument_still_decides(memory_project: ProjectLocations, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HARNESS_WEB_PROJECT", "junk that is not a project")

    settings = WebSettings(project=memory_project)

    assert settings.memory_root == Path(memory_project.memory_dir)


@pytest.mark.parametrize(
    ("source", "value", "expected"),
    [
        (Source.VARIABLE, " PAY , XY ", ("PAY", "XY")),
        (Source.VARIABLE, "", REFUSED),
        (Source.VARIABLE, " , ", REFUSED),
        (Source.FILE, [], REFUSED),
        (Source.VARIABLE, "PAY,pay", REFUSED),
        (Source.VARIABLE, "P", REFUSED),
        (Source.VARIABLE, "SIXCAP", ("SIXCAP",)),
        (Source.VARIABLE, "TOOLONG", REFUSED),
        (Source.VARIABLE, "PAY1", REFUSED),
    ],
    ids=["a comma list with spaces", "an empty variable", "only commas", "an empty list in the file", "lower case",
         "one capital", "six capitals", "seven capitals", "a digit"],
)
def test_feature_prefixes__when_set__then_only_a_list_of_two_to_six_capitals_is_taken(memory_project, monkeypatch, source, value, expected):
    if source is Source.VARIABLE:
        monkeypatch.setenv(PREFIXES_VARIABLE, value)
    else:
        write_settings_file(memory_project, {"feature_prefixes": value})

    read = settings_or_refusal(memory_project)

    assert (read.feature_prefixes if isinstance(read, WebSettings) else REFUSED) == expected


@pytest.mark.parametrize(
    ("file_values", "refused_key"),
    [({}, None), ("", None), (" \n\t\n", None), (None, None), ({"feature_prefix": ["ABC"]}, "feature_prefix"),
     ({"allowed_host_names": ["attacker.example"]}, "allowed_host_names"), ({KEY_NAME: "k" * 32}, KEY_NAME),
     ({"chat": "On"}, None)],
    ids=["an object with no keys", "an empty file", "a whitespace-only file", "no file", "a typo", "a host list that would widen the gate", "the owner key",
         "an earlier release's chat line, whatever it says"],
)
def test_settings_file__when_it_holds_a_key_that_is_no_setting__then_it_is_refused_naming_the_key(
    memory_project, file_values, refused_key
):
    if file_values is not None:
        write_settings_file(memory_project, file_values)

    read = settings_or_refusal(memory_project)

    refused = [detail["loc"] for detail in read.errors()] if isinstance(read, ValidationError) else []
    assert refused == ([] if refused_key is None else [(refused_key,)])


@pytest.mark.parametrize(
    ("pr_url_base", "expected"),
    [
        (PULL_URL_BASE, PULL_URL_BASE),
        ('https://x.example/"><script>alert(1)</script>/', REFUSED),
        ("http://github.com/pull/", REFUSED),
        ("javascript:alert(1)//", REFUSED),
        ("https://a b.example/", REFUSED),
        ("https://x.example/pull", REFUSED),
    ],
    ids=["a pull base", "markup", "plain http", "a script URL", "a space", "no closing slash"],
)
def test_pr_url_base__when_read_from_the_settings_file__then_only_a_plain_https_base_ending_in_a_slash_is_taken(
    memory_project, pr_url_base, expected
):
    write_settings_file(memory_project, {"pr_url_base": pr_url_base})

    read = settings_or_refusal(memory_project)

    assert (read.pr_url_base if isinstance(read, WebSettings) else REFUSED) == expected
