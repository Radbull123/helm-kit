"""How the Control Plane reads a front-matter value written in double quotes, entered over HTTP through the real app on a
real memory folder; every written and expected value is spelled out by hand."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from control_plane.tests.record_memory import RECORD_MEMORY_FILES, record_text
from kit.tests.helm_kit_runs import make_repo


def fields_of_decision(workspace: Path, environ: dict[str, str], written: Mapping[str, str]) -> dict[str, object]:
    """The record memory with its decision's front matter holding `written`, as the API gives that decision's fields."""
    decision = record_text({"id": "D-T-9001", "status": "active", **written}, "# D-T-9001 · Invoices are numbered per year\n")
    files = {**RECORD_MEMORY_FILES, "decisions/D-T-9001.md": decision}
    memory = make_repo(workspace / MEMORY_FOLDER, environ, files)
    reply = api_client(memory_locations(workspace, memory)).get("/api/decisions/D-T-9001")
    assert reply.status_code == 200, reply.text
    return reply.json()["fields"]


def test_front_matter_value__when_in_double_quotes__then_it_is_given_as_the_text_its_json_escapes_stand_for(
    tmp_path: Path, git_environ: dict[str, str]
):
    written = {"bottom_line": r'"Ship \"v2\" from C:\\builds today."', "why": r'"The owner said \"per year\"."'}

    fields = fields_of_decision(tmp_path / "project", git_environ, written)

    assert {name: fields[name] for name in written} == {
        "bottom_line": r'Ship "v2" from C:\builds today.', "why": 'The owner said "per year".'}


@pytest.mark.parametrize(("name", "written", "shown"), [
    pytest.param("source", r'"C:\path"', r"C:\path", id="an escape JSON does not have"),
    pytest.param("why", r'"\ud800 kept"', r"\ud800 kept", id="a lone surrogate, which no reply can render"),
])
def test_front_matter_value__when_its_double_quotes_decode_to_no_text__then_it_is_given_as_written_between_them(
    tmp_path: Path, git_environ: dict[str, str], name: str, written: str, shown: str
):
    assert fields_of_decision(tmp_path / "project", git_environ, {name: written})[name] == shown
