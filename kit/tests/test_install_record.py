"""What uninstall refuses of an `.harness/install.json` this kit did not write, or that points out of the project.

Uninstall removes what the record lists, so a record that cannot be trusted stops it before anything is removed.
Every sentence is written out by hand.
"""

from __future__ import annotations

import json

import pytest

from helm_kit.install_record import InstallRecord, InstallRecordError
from kit.tests.helm_kit_runs import project_files, run_helm_kit

NOT_THIS_KIT = "was not written by this helm-kit (it reads schema_version 1); use the helm-kit that wrote it"
OUTSIDE = (
    "which is not a path inside the project; the kit removes nothing through this record until that entry is "
    "corrected"
)
NOT_JSON = "is not valid JSON (Expecting property name enclosed in double quotes: line 1 column 2 (char 1))"


@pytest.mark.parametrize(
    ("record_text", "line"),
    [
        ("{not json", NOT_JSON),
        ("[]", NOT_THIS_KIT),
        ("{}", NOT_THIS_KIT),
        ('{"schema_version": 2}', NOT_THIS_KIT),
        ('{"schema_version": 1, "extra": 1}', NOT_THIS_KIT),
        ('{"schema_version": 1, "project": "/x"}', NOT_THIS_KIT),
        ('{"schema_version": 1, "extra": 1, "codex_paths": ["../x"]}', NOT_THIS_KIT),
        ('{"schema_version": 1, "codex_paths": ["../x"]}', f"lists '../x' under codex_paths, {OUTSIDE}"),
        ('{"schema_version": 1, "created_folders": ["/x"]}', f"lists '/x' under created_folders, {OUTSIDE}"),
        ('{"schema_version": 1, "codex_paths": [5]}', f"lists 5 under codex_paths, {OUTSIDE}"),
        # Today's check walks what it is given: the letters of a string, the keys of an object.
        ('{"schema_version": 1, "codex_paths": "../x"}', f"lists '/' under codex_paths, {OUTSIDE}"),
        ('{"schema_version": 1, "codex_paths": {"../x": 1}}', f"lists '../x' under codex_paths, {OUTSIDE}"),
        (
            '{"schema_version": 1, "installed_tag": 5, "codex_paths": ["../x"]}',
            f"lists '../x' under codex_paths, {OUTSIDE}",
        ),
        # A value of the wrong type is refused as a record this kit did not write, before anything uses it.
        ('{"schema_version": 1, "installed_tag": 5}', NOT_THIS_KIT),
        ('{"schema_version": 1, "created_settings_file": "false"}', NOT_THIS_KIT),
        ('{"schema_version": 1, "codex_paths": "AGENTS.md"}', NOT_THIS_KIT),
        ('{"schema_version": 1, "codex_paths": {"AGENTS.md": 1}}', NOT_THIS_KIT),
        ('{"schema_version": 1, "codex_paths": 5}', NOT_THIS_KIT),
        (
            '{"schema_version": 1, "codex_paths": 5, "created_folders": ["../x"]}',
            f"lists '../x' under created_folders, {OUTSIDE}",
        ),
        ('{"schema_version": 1, "settings_entries": {"hooks": {"Stop": 5}}}', NOT_THIS_KIT),
    ],
    ids=[
        "not JSON",
        "not an object",
        "no schema version",
        "another schema version",
        "an unknown key",
        "the project as a key",
        "an unknown key before a path outside",
        "a codex path that climbs out",
        "a created folder that is absolute",
        "a path that is not text",
        "a string for a list",
        "an object for a list",
        "a tag that is not text",
        "a tag that is a number",
        "a flag that is text",
        "a string for a list, inside the project",
        "an object for a list, inside the project",
        "a number for a list",
        "a number for a list beside a path outside",
        "an event that is not a list",
    ],
)
def test_uninstall__when_the_record_is_not_one_this_kit_wrote__then_refused_and_nothing_changes(
    tmp_path, git_environ, committed_repo, record_text, line
):
    project = tmp_path / "record-project"
    (project / ".harness").mkdir(parents=True)
    project = project.resolve()
    record = project / ".harness" / "install.json"
    record.write_text(record_text)
    before = project_files(project)
    outcome = run_helm_kit(["uninstall", "--project", str(project)], git_environ, committed_repo)
    assert outcome == (2, f"refused:\n- {record} {line}")
    assert project_files(project) == before


def write_record(project, record):
    (project / ".harness").mkdir(parents=True, exist_ok=True)
    (project / ".harness" / "install.json").write_text(json.dumps({"schema_version": 1, **record}))


@pytest.mark.parametrize(
    ("settings_file", "line"),
    [
        (".claude/settings.json", None),
        (
            "../outside.json",
            "names '../outside.json' as its settings file, which is not one the kit writes "
            "(.claude/settings.local.json, .claude/settings.json); the kit removes nothing through this record until "
            "that entry is corrected",
        ),
    ],
    ids=["the other settings file the kit writes", "a file outside the project"],
)
def test_load__when_the_record_names_a_settings_file__then_only_one_the_kit_writes_loads(
    tmp_path, settings_file, line
):
    project = tmp_path / "project"
    write_record(project, {"settings_file": settings_file})
    if line is None:
        assert InstallRecord.load(project).settings_file == settings_file
    else:
        with pytest.raises(InstallRecordError) as refused:
            InstallRecord.load(project)
        assert str(refused.value) == f"{project / '.harness' / 'install.json'} {line}"


FOLDER = "folder"
FILE = "file"
# What install writes with --codex: the harness links each skill by its absolute, resolved path.
CODEX_INSTALL_ON_DISK = {
    "project/.claude": FOLDER,
    "project/AGENTS.md": FILE,
    "project/.agents/skills/x": "project/harness/core/skills/x",
}
CODEX_INSTALL_RECORD = {
    "created_folders": [".claude", ".agents", ".agents/skills"],
    "codex_paths": ["AGENTS.md", ".agents/skills/x"],
}
LEADS_OUT = (
    "whose folder resolves through a link to {outside}, outside the project; the kit removes nothing through this "
    "record until that entry or that link is corrected"
)


@pytest.mark.parametrize(
    ("on_disk", "record", "loaded_from", "line"),
    [
        (
            {"project/shared": "outside"},
            {"created_folders": ["shared/state"]},
            "project",
            f"lists 'shared/state' under created_folders, {LEADS_OUT}",
        ),
        (
            {"project/.claude": "outside"},
            {"settings_file": ".claude/settings.json"},
            "project",
            f"lists '.claude/settings.json' under settings_file, {LEADS_OUT}",
        ),
        (CODEX_INSTALL_ON_DISK, CODEX_INSTALL_RECORD, "project", None),
        (
            {"project/.agents/skills": FOLDER, "project/.agents/skills/x": "old-place/harness/core/skills/x"},
            {"codex_paths": [".agents/skills/x"]},
            "project",
            None,
        ),
        (
            {},
            {"created_folders": [".claude", ".agents/skills"], "codex_paths": [".agents/skills/gone"]},
            "project",
            None,
        ),
        ({**CODEX_INSTALL_ON_DISK, "via-link": "project"}, CODEX_INSTALL_RECORD, "via-link", None),
        (
            {"project/.claude": "outside"},
            {},
            "project",
            f"lists '.claude/settings.local.json' under settings_file, {LEADS_OUT}",
        ),
        (
            {"project/loop-a": "project/loop-b", "project/loop-b": "project/loop-a"},
            {"created_folders": ["loop-a/x"]},
            "project",
            None,
        ),
    ],
    ids=[
        "a created folder under a link that leads out",
        "the settings file under a .claude link that leads out",
        "a record install writes with --codex",
        "a skill link whose target left with the project's old folder",
        "paths that are gone",
        "the project reached through a link",
        "no settings file named, under a .claude link that leads out",
        "a loop of links on the way",
    ],
)
def test_load__when_the_record_lists_paths__then_it_loads_only_when_each_path_s_folder_resolves_inside_the_project(
    tmp_path, on_disk, record, loaded_from, line
):
    (tmp_path / "project" / "harness" / "core" / "skills" / "x").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    for path, kind in on_disk.items():
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        if kind == FOLDER:
            (tmp_path / path).mkdir(exist_ok=True)
        elif kind == FILE:
            (tmp_path / path).write_text("")
        else:
            (tmp_path / path).symlink_to(tmp_path / kind)
    write_record(tmp_path / "project", record)
    project = tmp_path / loaded_from
    if line is None:
        assert InstallRecord.load(project).model_dump(include=set(record)) == record
    else:
        with pytest.raises(InstallRecordError) as refused:
            InstallRecord.load(project)
        outside = (tmp_path / "outside").resolve()
        assert str(refused.value) == f"{project / '.harness' / 'install.json'} {line.format(outside=outside)}"
