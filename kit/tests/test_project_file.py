"""What status refuses of a `.harness/project.json` the kit cannot use, and reads of one it can.

The file belongs to the project and is read at runtime by the hooks, so every refusal here names the file and the
fault, and every sentence is written out by hand.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from helm_kit.project_settings_file import ProjectSettingsFile
from kit.tests.helm_kit_runs import make_repo, run_helm_kit

VALID = {
    "schema_version": 1,
    "owner": "human:anna",
    "memory_dir": "helm-memory",
    "profiles": ["~/.claude"],
    "wiring": "settings.local.json",
}
INSTALL_RECORD = '{"schema_version": 1}\n'
# enabled, soft limit, compaction point, ceiling and window of a file with no auto_compact block, by hand
DEFAULT_AUTO_COMPACT = (True, 600_000, 620_000, 660_000, 653_000)
WRONG_TYPES = (
    ": owner and memory_dir must be text, profiles and product_deciders lists of text, wiring one of "
    "settings.local.json, settings.json, auto_compact an object with only enabled (true or false) and the whole "
    "numbers soft_limit_tokens, compaction_point_tokens and ceiling_tokens"
)
NEWER_KIT = "; this helm-kit reads 1, so a newer helm-kit wrote it and must be the one to change this project"
NOT_JSON_ERROR = "Expecting property name enclosed in double quotes: line 1 column 2 (char 1)"
OWNER_AS_DECIDER = ": product_deciders names the owner human:anna, who decides everything already; remove it"
OWNER_NOT_A_PERSON = ": the owner must be a person id like human:<name>, not 'anna'"
MEMORY_OUTSIDE = ": the memory folder must be one folder name inside the project, not '../x'"
TWO_FAULTS = (
    ": the owner must be a person id like human:<name>, not 'anna'; the memory folder must be one folder name "
    "inside the project, not '../x'"
)


def project_with_files(tmp_path: Path, environ: dict[str, str], project_file_text: str | None) -> Path:
    """What status reads of an installed project, written by hand: the kit's record, the project file as given (none
    when `None`), and a harness clone."""
    project = tmp_path / "project"
    control = project / ".harness"
    control.mkdir(parents=True)
    (control / "install.json").write_text(INSTALL_RECORD)
    if project_file_text is not None:
        (control / "project.json").write_text(project_file_text)
    make_repo(project / "harness", environ, {"README.md": "a release\n"})
    return project


HOOKS_KEYS = {"state_dir": ".harness/state", "guarded_projects": ["/elsewhere"], "memory_env_fallback": False}


def changed(**changes: object) -> str:
    return json.dumps({**VALID, **changes})


def without(key: str) -> str:
    return json.dumps({name: value for name, value in VALID.items() if name != key})


@pytest.mark.parametrize(
    "document",
    [{**VALID, **HOOKS_KEYS}, {key: VALID[key] for key in ("schema_version", "owner", "profiles")}],
    ids=["with the keys the hooks read", "with only the keys that have no default"],
)
def test_status__when_the_project_file_is_valid__then_it_is_read(
    tmp_path, git_environ, committed_repo, document
):
    project = project_with_files(tmp_path, git_environ, json.dumps(document))
    outcome = run_helm_kit(["status", "--project", str(project)], git_environ, committed_repo)
    assert outcome.exit_code == 0, outcome.text
    lines = outcome.text.splitlines()
    root = project.resolve()
    # The keys a minimal file leaves out read as their defaults: the memory folder and the local settings file.
    assert "profile: ~/.claude" in lines
    assert f"memory: {root}/helm-memory" in lines
    assert f"plugin registered in: {root}/.claude/settings.local.json" in lines
    block = ProjectSettingsFile.read(project).auto_compact
    numbers = (block.soft_limit_tokens, block.compaction_point_tokens, block.ceiling_tokens, block.window_tokens)
    assert (block.enabled, *numbers) == DEFAULT_AUTO_COMPACT


@pytest.mark.parametrize(
    ("project_file_text", "after_the_path"),
    [
        ("{not json", f" cannot be read: {NOT_JSON_ERROR}"),
        (None, " cannot be read: [Errno 2] No such file or directory: '{file}'"),
        ("[]", f" has schema_version None{NEWER_KIT}"),
        (without("schema_version"), f" has schema_version None{NEWER_KIT}"),
        (changed(schema_version=2), f" has schema_version 2{NEWER_KIT}"),
        (changed(profiles="~/.claude"), WRONG_TYPES),
        (changed(auto_compact={"enabled": "yes"}), WRONG_TYPES),
        (changed(auto_compact=None), WRONG_TYPES),
        (changed(memory_dir="../x"), MEMORY_OUTSIDE),
        (without("owner"), ' names no owner; add "owner": "human:<name>" to it'),
        (changed(owner="anna"), OWNER_NOT_A_PERSON),
        (changed(product_deciders=["bea"]), ": a product decider must be a person id like human:<name>, not 'bea'"),
        (changed(product_deciders=["human:anna"]), OWNER_AS_DECIDER),
        (changed(profiles=[]), ": at least one --profile <dir> is needed"),
        (changed(profiles=["rel"]), ": the profile folder must be absolute or start with ~/, not 'rel'"),
        (changed(owner="anna", memory_dir="../x"), TWO_FAULTS),
    ],
    ids=[
        "not JSON",
        "no file",
        "not an object",
        "no schema version",
        "a newer schema",
        "profiles as text",
        "an auto_compact switch that is text",
        "an auto_compact block that is null",
        "a memory folder outside the project",
        "no owner",
        "an owner that is not a person",
        "a product decider that is not a person",
        "the owner as a product decider",
        "no profile",
        "a relative profile",
        "two faults",
    ],
)
def test_status__when_the_project_file_cannot_be_used__then_refused_naming_the_file_and_the_fault(
    tmp_path, git_environ, committed_repo, project_file_text, after_the_path
):
    project = project_with_files(tmp_path, git_environ, project_file_text)
    project_file = project / ".harness" / "project.json"
    outcome = run_helm_kit(["status", "--project", str(project)], git_environ, committed_repo)
    assert outcome == (2, f"refused:\n- {project_file}{after_the_path.replace('{file}', str(project_file))}")
