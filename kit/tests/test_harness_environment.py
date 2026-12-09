"""The harness's one Python environment: real uv on a release folder that needs nothing from the network, and a
scripted Runner only for what a script alone can produce, a download that fails."""

from __future__ import annotations

import os
import shlex
from pathlib import Path

import pytest

from helm_kit.outcome import StepFailed
from helm_kit.project_tools import FRONT_END_FOLDER, FRONT_END_LOCK, NODE_MODULES, FrontEndPackages, HarnessEnvironment
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import LOCKED_FOLDER_MODE, UNLOCKED_FOLDER_MODE, offline_uv_variables

PROJECT_TABLE = '[project]\nname = "release"\nversion = "0.0.0"\nrequires-python = ">=3.12"\ndependencies = []\n\n'
LISTED_GROUPS = '[tool.uv]\ndefault-groups = ["intake", "control-pane"]\n\n'
DEFINED_GROUPS = '[dependency-groups]\ncontrol-pane = []\nintake = []\ndocs = []\ndev = []\n'
UV_ERROR_LINE = "error: Failed to download `claude-agent-sdk==0.2.182`"
FAILED_DOWNLOAD = CommandResult(  # uv 0.13.3's own stderr for a download it could not make (probe)
    2,
    "",
    "Resolved 43 packages in 3ms\n"
    f"{UV_ERROR_LINE}\n"
    "  cause: Failed to fetch: https://files.pythonhosted.org/packages/2a/97/claude_agent_sdk-0.2.182-py3-none-macosx_11_0_arm64.whl\n"
    "  cause: Connection refused (os error 61)\n"
    "hint: `claude-agent-sdk` (v0.2.182) was included because `helm-kit:intake` (v0.0.0) depends on `claude-agent-sdk`\n",
)


class ScriptedRunner:
    """uv as the kit sees it: one scripted answer, and a record of each command and the folder it ran in."""

    def __init__(self, result: CommandResult) -> None:
        self.result = result
        self.calls: list[tuple[tuple[str, ...], Path | None]] = []

    def find(self, tool: str) -> str | None:
        return None

    def run(self, command, cwd=None, extra_environ=None, inherit=True, echo=None) -> CommandResult:
        self.calls.append((tuple(command), cwd))
        return self.result


@pytest.fixture
def offline_uv(tmp_path: Path) -> dict[str, str]:
    """A uv that cannot reach the network, a Python download, or the owner's cache and config."""
    home = tmp_path / "home"
    home.mkdir()
    return {"PATH": os.environ["PATH"], "HOME": str(home), **offline_uv_variables(tmp_path)}


def release_folder(tmp_path: Path, tables: str | None) -> Path:
    harness = tmp_path / "project" / "harness"
    harness.mkdir(parents=True)
    if tables is not None:
        (harness / "pyproject.toml").write_text(PROJECT_TABLE + tables)
    return harness


def locked_release(tmp_path: Path, environ: dict[str, str]) -> Path:
    harness = release_folder(tmp_path, LISTED_GROUPS + DEFINED_GROUPS)
    locked = ToolRunner(environ).run(["uv", "lock"], cwd=harness)
    assert locked.ok, locked.stderr
    return harness


def test_groups__when_the_release_lists_default_groups__then_those_names_in_order(tmp_path):
    harness = release_folder(tmp_path, LISTED_GROUPS + DEFINED_GROUPS)
    assert HarnessEnvironment(harness, ScriptedRunner(FAILED_DOWNLOAD)).groups() == ("intake", "control-pane")


@pytest.mark.parametrize(
    "tables",
    [None, DEFINED_GROUPS, '[tool.uv]\ndefault-groups = "all"\n\n' + DEFINED_GROUPS],
    ids=["no pyproject.toml", "no default-groups", "every group"],
)
def test_sync__when_the_release_names_no_group_list__then_it_fails_before_uv_runs(tmp_path, tables):
    harness = release_folder(tmp_path, tables)
    runner = ScriptedRunner(FAILED_DOWNLOAD)
    with pytest.raises(StepFailed) as failure:
        HarnessEnvironment(harness, runner).sync()
    assert str(harness / "pyproject.toml") in str(failure.value)
    assert str(failure.value).count(str(harness / "pyproject.toml")) == 1
    assert runner.calls == []


def test_sync__when_the_release_is_locked__then_uv_makes_the_environment_inside_harness(tmp_path, offline_uv):
    harness = locked_release(tmp_path, offline_uv)
    HarnessEnvironment(harness, ToolRunner(offline_uv)).sync()
    assert (harness / ".venv" / "pyvenv.cfg").is_file()
    assert [entry.name for entry in harness.parent.iterdir()] == ["harness"]


@pytest.mark.parametrize(
    ("edit", "shell", "kit_fix"),
    [
        (
            lambda text: text.replace('["intake", "control-pane"]', '["intake"]'),
            {"FORCE_COLOR": "1"},
            "do not run uv lock in harness/",
        ),
        (
            lambda text: text.replace("[tool.uv]\n", '[tool.uv]\nrequired-version = ">=99"\n'),
            {},
            "install a uv in that range",
        ),
    ],
    ids=["lock does not match, in a shell that forces colour", "uv outside required-version"],
)
def test_sync__when_uv_refuses_with_advice_that_is_wrong_in_harness__then_the_failure_gives_the_kit_s_fix(
    tmp_path, offline_uv, edit, shell, kit_fix
):
    harness = locked_release(tmp_path, offline_uv)
    pyproject = harness / "pyproject.toml"
    pyproject.write_text(edit(pyproject.read_text()))
    with pytest.raises(StepFailed) as failure:
        HarnessEnvironment(harness, ToolRunner({**offline_uv, **shell})).sync()
    message = str(failure.value)
    assert str(harness) in message
    assert "error:" in message
    assert kit_fix in message
    assert "hint:" not in message


def test_sync__when_uv_fails__then_the_failure_carries_what_a_person_needs_to_act(tmp_path):
    harness = release_folder(tmp_path, LISTED_GROUPS + DEFINED_GROUPS)
    runner = ScriptedRunner(FAILED_DOWNLOAD)
    with pytest.raises(StepFailed) as failure:
        HarnessEnvironment(harness, runner).sync()
    message = str(failure.value)
    assert runner.calls == [(("uv", "sync", "--locked"), harness)]
    assert str(harness) in message
    assert "intake, control-pane" in message
    assert UV_ERROR_LINE in message
    assert (
        "uv could not download a package the release needs: Connection refused (os error 61); run the command "
        "again once that download can succeed" in message
    )
    assert "could not reach its package index" not in message


@pytest.mark.skipif(os.geteuid() == 0, reason="root removes a folder whatever its mode, so nothing is unremovable")
def test_front_end_packages__when_a_leftover_node_modules_cannot_be_removed__then_the_step_fails_naming_the_folder(tmp_path):
    # A release with no front end has no lock; the old release's node_modules must go, or the next move refuses.
    web = tmp_path / "my project" / "harness" / "control_plane" / "web"
    (web / "node_modules" / "left-over").mkdir(parents=True)
    web.chmod(LOCKED_FOLDER_MODE)  # a folder that cannot lose an entry cannot lose node_modules
    try:
        with pytest.raises(StepFailed) as failed:
            FrontEndPackages(tmp_path / "my project" / "harness", ToolRunner({}), {}).sync()
    finally:
        web.chmod(UNLOCKED_FOLDER_MODE)
    assert str(web / "node_modules") in str(failed.value)
    advice = str(failed.value).split("remove it with: ")[1]
    assert shlex.split(advice) == ["rm", "-rf", str(web / "node_modules")]


def test_front_end_packages__when_a_leftover_node_modules_is_a_link__then_the_step_fails_naming_the_reason(tmp_path):
    # shutil.rmtree refuses a link and gives no errno text, so the message must still say why.
    web = tmp_path / "harness" / "control_plane" / "web"
    web.mkdir(parents=True)
    (web / "node_modules").symlink_to(tmp_path)
    with pytest.raises(StepFailed) as failed:
        FrontEndPackages(tmp_path / "harness", ToolRunner({}), {}).sync()
    assert "symbolic link" in str(failed.value)
    assert "None" not in str(failed.value)


def test_front_end_packages__when_node_modules_is_a_dangling_link__then_it_is_not_missing(tmp_path):
    # A link is the owner's own arrangement, so the repair must never replace it, even when it leads nowhere.
    web = tmp_path / "harness" / FRONT_END_FOLDER
    web.mkdir(parents=True)
    (web / FRONT_END_LOCK).write_text("{}\n")
    (web / NODE_MODULES).symlink_to(tmp_path / "gone")

    assert FrontEndPackages(tmp_path / "harness", ToolRunner({}), {}).is_missing() is False


def test_rebuild__when_venv_is_a_link__then_it_fails_naming_it_and_removes_nothing(tmp_path):
    # shutil.rmtree refuses a link and gives no errno text; the link is the owner's own arrangement.
    harness = release_folder(tmp_path, LISTED_GROUPS + DEFINED_GROUPS)
    (harness / ".venv").symlink_to(tmp_path)
    runner = ScriptedRunner(FAILED_DOWNLOAD)
    with pytest.raises(StepFailed) as failure:
        HarnessEnvironment(harness, runner).rebuild()
    message = str(failure.value)
    assert str(harness / ".venv") in message
    assert "harness/.venv is still unusable" in message
    assert "None" not in message
    assert (harness / ".venv").is_symlink()
    assert runner.calls == []
