"""`harness web check`, asked of a copy of this repository as the project's own harness, with a stand-in uv.

The copy is made from the working tree, so an edit not yet committed is tested. Nothing listens and nothing stays
running: the question is answered in the process that asks it.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import FRONT_END_PACKAGES, make_repo, project_files, stand_in_uv, working_tree_copy

PROJECT_FILE = (
    '{"schema_version": 1, "owner": "human:anna", "memory_dir": "helm-memory", "profiles": ["~/.claude"], '
    '"wiring": "settings.local.json"}\n'
)
CAN_SERVE = "control plane: can serve"
CANNOT_SERVE = "control plane: cannot serve: "
FRONT_END_FIX = "npm ci --omit=dev --ignore-scripts"


@pytest.mark.front_end
@pytest.mark.parametrize(
    ("memory_files", "state_file", "front_end_installed", "expected"),
    [
        pytest.param({"STANDARD.md": "# STANDARD\n"}, None, True, None, id="a memory as install makes it"),
        pytest.param(
            {"modules/billing/dossier.md": "x\n"}, None, True, None, id="a memory with modules and no STANDARD.md"
        ),
        pytest.param({"notes.md": "mine\n"}, None, True, "is not a memory folder", id="a folder that is no memory"),
        pytest.param(
            {"STANDARD.md": "# STANDARD\n"}, '{"port": 70000}\n', True, "65535",
            id="a settings file whose port is no port",
        ),
        pytest.param(
            {"STANDARD.md": "# STANDARD\n"}, None, False, "the Control Plane's front end is not installed in",
            id="no front end installed",
        ),
    ],
)
def test_pane_question__when_the_harness_is_asked__then_it_says_whether_the_pane_can_serve(
    tmp_path, git_environ, memory_files, state_file, front_end_installed, expected
):
    project = tmp_path.resolve() / "project"
    working_tree_copy(project / "harness", git_environ)
    if front_end_installed:
        (project / "harness/control_plane/web/node_modules").symlink_to(FRONT_END_PACKAGES, target_is_directory=True)
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    if state_file is not None:
        (project / ".harness" / "state").mkdir()
        (project / ".harness" / "state" / "harness-web.json").write_text(state_file)
    memory = make_repo(project / "helm-memory", git_environ, memory_files)
    stand_in = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv"))
    environment = {"PATH": f"{stand_in}{os.pathsep}{os.environ['PATH']}", "HOME": git_environ["HOME"]}
    memory_before = project_files(memory)

    asked = ToolRunner(environment).run([str(project / "harness/bin/harness"), "web", "check"], cwd=memory)

    assert project_files(memory) == memory_before
    lines = asked.stdout.splitlines()
    if expected is None:
        assert (asked.exit_code, CAN_SERVE in lines) == (0, True), asked
    else:
        assert asked.exit_code == 1, asked
        assert len(lines) == 1, asked
        assert lines[0].startswith(CANNOT_SERVE), asked
        assert expected in lines[0], asked
        if not front_end_installed:
            assert FRONT_END_FIX in lines[0], asked
        elif state_file is None:
            assert str(memory) in lines[0], asked
