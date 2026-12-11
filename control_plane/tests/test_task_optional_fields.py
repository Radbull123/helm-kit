"""The Control Plane's task resource carries its feature's optional labels, severity and retired fields as the roadmap writes them, and null for each a feature leaves out, so a roadmap written before those fields is still read, never refused."""

from __future__ import annotations

import json
from pathlib import Path

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from control_plane.tests.record_memory import FIXED_DATE_ENVIRON, MODULE, RECORD_MEMORY_FILES, RETIRED_MARK, ROADMAP
from kit.tests.helm_kit_runs import make_repo

TASK = ROADMAP["features"][0]
OPTIONAL_FIELDS = {"labels": ["control-plane", "oauth2"], "severity": "major", **RETIRED_MARK,
                   "retired_acceptance": {"AC-billing-1": RETIRED_MARK}}


def task_reply(workspace: Path, environ: dict[str, str], optional_fields: dict[str, object]) -> dict:
    """The record memory's one task as the API answers it, its feature carrying `optional_fields`; the commit date is
    fixed, so two such memories differ only by those fields."""
    feature = {**TASK, **optional_fields}
    files = {**RECORD_MEMORY_FILES, f"modules/{MODULE}/roadmap.json": json.dumps({**ROADMAP, "features": [feature]}) + "\n"}
    memory = make_repo(workspace / MEMORY_FOLDER, {**environ, **FIXED_DATE_ENVIRON}, files)
    reply = api_client(memory_locations(workspace, memory)).get(f"/api/tasks/{TASK['id']}")
    assert reply.status_code == 200, reply.text
    return reply.json()


ABSENT = "(absent)"


def optional_fields_of(reply: dict) -> dict[str, object]:
    return {name: reply["fields"].get(name, ABSENT) for name in OPTIONAL_FIELDS}


def test_task_resource__when_its_feature_carries_its_optional_fields_or_none__then_its_fields_give_them_as_written_else_null(
    tmp_path: Path, git_environ: dict[str, str]
):
    without = task_reply(tmp_path / "without", git_environ, {})
    carrying = task_reply(tmp_path / "with", git_environ, OPTIONAL_FIELDS)

    assert [optional_fields_of(without), carrying] == [
        dict.fromkeys(OPTIONAL_FIELDS), {**without, "fields": {**without["fields"], **OPTIONAL_FIELDS}}]
