"""`harness web check`, asked of a copy of this repository as the project's own harness, with a stand-in uv.

The copy is made from the working tree, so an edit not yet committed is tested. Nothing listens and nothing stays
running: the question is answered in the process that asks it.
"""

from __future__ import annotations

import os
import shutil
from enum import Enum
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import (
    EXECUTABLE_MODE,
    FRONT_END_PACKAGES,
    STAND_IN_NODE,
    VITE_ENGINES,
    make_repo,
    project_files,
    stand_in_uv,
    working_tree_copy,
)

PROJECT_FILE = (
    '{"schema_version": 1, "owner": "human:anna", "memory_dir": "helm-memory", "profiles": ["~/.claude"], '
    '"wiring": "settings.local.json"}\n'
)
MEMORY_FOLDER = "helm-memory"
INSTALLED_MEMORY = {"STANDARD.md": "# STANDARD\n"}
WEB_PACKAGES = "harness/control_plane/web/node_modules"
WEB_MANIFEST = "harness/control_plane/web/package.json"
CAN_SERVE = "control plane: can serve"
CANNOT_SERVE = "control plane: cannot serve: "
VITE_CACHE = ".vite-temp"
FRONT_END_FIX = "npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts"
NODE_FIX = f"install Node.js {VITE_ENGINES}, for example: brew install node"
UPGRADE_FIX = "helm-kit upgrade --to <tag>, or helm-kit rollback"
# The shell builtins aside, all `harness web check` runs before Python is `dirname` and uv, so a PATH of these two
# folders holds no node.
PATH_TOOLS = ("dirname",)
# A node that answers `--version` with `v<version>` and runs nothing else.
VERSION_ONLY_NODE = '#!/bin/sh\nif [ "$1" = --version ]; then echo v{version}; fi\nexit 0\n'
SILENT_NODE = "#!/bin/sh\nexit 0\n"
# How the front end's package.json is quoted in a refusal: from the harness copy's root, as its own docs name it.
QUOTED_MANIFEST = "cannot serve: control_plane/web/package.json "
# A settings file that cannot be read is named in a plain sentence, with no exception's type before it.
SETTINGS_FILE_SENTENCE = CANNOT_SERVE + "the settings file "


class NodeOnPath(Enum):
    """The node a case puts on PATH, when it is not a script of the case's own."""

    MACHINE = "this machine's node"
    NONE = "no node"


class Manifest(Enum):
    """The front end's package.json, when a case does not write its own text."""

    AS_COPIED = "as copied"
    ABSENT = "absent"


def harness_project(tmp_path: Path, git_environ: dict[str, str], memory_files: dict[str, str]) -> Path:
    """A project whose harness is a copy of this working tree, with the front end's packages linked in.

    Through that link Vite writes its temp config into this working tree's git-ignored control_plane/web/node_modules/.vite-temp,
    outside tmp_path, and deletes the file once it has imported it.
    """
    project = tmp_path.resolve() / "project"
    working_tree_copy(project / "harness", git_environ)
    (project / WEB_PACKAGES).symlink_to(FRONT_END_PACKAGES, target_is_directory=True)
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    make_repo(project / MEMORY_FOLDER, git_environ, memory_files)
    return project


def node_modules_without(packages: Path, left_out: str, folder: Path) -> Path:
    """A node_modules of links to every package in `packages` but `left_out` (`@scope/name`), as an install that lost it.

    Vite's `.vite-temp` cache is not linked: through the link Vite would write the config into the real packages' folder,
    where the left-out package is found beside it.
    """
    scope, _, name = left_out.partition("/")
    folder.mkdir()
    for entry in packages.iterdir():
        if entry.name not in (scope, VITE_CACHE):
            (folder / entry.name).symlink_to(entry, target_is_directory=entry.is_dir())
    (folder / scope).mkdir()
    for entry in (packages / scope).iterdir():
        if entry.name != name:
            (folder / scope / entry.name).symlink_to(entry, target_is_directory=True)
    return folder


def ask(project: Path, environment: dict[str, str]) -> CommandResult:
    return ToolRunner(environment).run(
        [str(project / "harness/bin/harness"), "web", "check"], cwd=project / MEMORY_FOLDER
    )


def tool_folder(folder: Path, scripts: dict[str, str]) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in scripts.items():
        (folder / name).write_text(text)
        (folder / name).chmod(EXECUTABLE_MODE)
    return folder


@pytest.mark.front_end
@pytest.mark.parametrize(
    ("memory_files", "state_file", "expected"),
    [
        pytest.param(INSTALLED_MEMORY, None, None, id="a memory as install makes it"),
        pytest.param({"modules/billing/dossier.md": "x\n"}, None, None, id="a memory with modules and no STANDARD.md"),
        pytest.param({"notes.md": "mine\n"}, None, "is not a memory folder", id="a folder that is no memory"),
        pytest.param(INSTALLED_MEMORY, '{"port": 70000}\n', "65535", id="a settings file whose port is no port"),
        pytest.param(INSTALLED_MEMORY, '{"port": 18000,}\n', SETTINGS_FILE_SENTENCE, id="a settings file that is not JSON"),
        pytest.param(INSTALLED_MEMORY, "[1]\n", SETTINGS_FILE_SENTENCE, id="a settings file that is a JSON list"),
        pytest.param(INSTALLED_MEMORY, '[["port", 18000]]\n', SETTINGS_FILE_SENTENCE, id="a settings file that is a list of pairs"),
    ],
)
def test_pane_question__when_the_harness_is_asked__then_it_says_whether_the_pane_can_serve(
    tmp_path, git_environ, memory_files, state_file, expected
):
    project = harness_project(tmp_path, git_environ, memory_files)
    if state_file is not None:
        (project / ".harness" / "state").mkdir()
        (project / ".harness" / "state" / "harness-web.json").write_text(state_file)
    memory = project / MEMORY_FOLDER
    stand_in = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv"))
    environment = {"PATH": f"{stand_in}{os.pathsep}{os.environ['PATH']}", "HOME": git_environ["HOME"]}
    memory_before = project_files(memory)

    asked = ask(project, environment)

    assert project_files(memory) == memory_before
    lines = asked.stdout.splitlines()
    if expected is None:
        assert (asked.exit_code, CAN_SERVE in lines) == (0, True), asked
    else:
        assert asked.exit_code == 1, asked
        assert len(lines) == 1, asked
        assert lines[0].startswith(CANNOT_SERVE), asked
        assert expected in lines[0], asked
        if state_file is None:
            assert str(memory) in lines[0], asked


@pytest.mark.front_end
@pytest.mark.parametrize(
    ("front_end_installed", "node", "manifest", "expected", "packages_without"),
    [
        pytest.param(
            False, NodeOnPath.MACHINE, Manifest.AS_COPIED, ("the Control Plane's front end is not installed in", FRONT_END_FIX),
            None, id="no front end installed",
        ),
        pytest.param(True, NodeOnPath.NONE, Manifest.AS_COPIED, ("node is not on PATH", NODE_FIX), None, id="no node on PATH"),
        pytest.param(
            True, VERSION_ONLY_NODE.format(version="18.20.0"), Manifest.AS_COPIED,
            ("node on PATH is 18.20.0", f"needs node {VITE_ENGINES}", NODE_FIX), None, id="node 18",
        ),
        pytest.param(
            True, SILENT_NODE, Manifest.AS_COPIED, ("node on PATH reported no version", NODE_FIX), None, id="a node that names no version"
        ),
        pytest.param(
            True, NodeOnPath.MACHINE, '{"engines": {"node": "~22"}}\n',
            (f"{QUOTED_MANIFEST}states its node range as ~22, which harness web cannot read", UPGRADE_FIX),
            None, id="a range outside the grammar",
        ),
        pytest.param(
            True, NodeOnPath.MACHINE, Manifest.ABSENT, (f"{QUOTED_MANIFEST}holds no text at", UPGRADE_FIX),
            None, id="no package.json",
        ),
        pytest.param(
            True, STAND_IN_NODE, Manifest.AS_COPIED, ("its configuration did not load", FRONT_END_FIX), None,
            id="a node that cannot load the configuration",
        ),
        pytest.param(
            True, NodeOnPath.MACHINE, Manifest.AS_COPIED, ("its configuration did not load", FRONT_END_FIX),
            "@vitejs/plugin-vue", id="runtime packages without @vitejs/plugin-vue",
        ),
    ],
)
def test_pane_question__when_the_front_end_cannot_run__then_it_cannot_serve_naming_the_fix(
    tmp_path, git_environ, front_end_installed, node, manifest, expected, packages_without
):
    project = harness_project(tmp_path, git_environ, INSTALLED_MEMORY)
    if not front_end_installed:
        (project / WEB_PACKAGES).unlink()
    if packages_without is not None:
        (project / WEB_PACKAGES).unlink()
        (project / WEB_PACKAGES).symlink_to(
            node_modules_without(FRONT_END_PACKAGES, packages_without, tmp_path / "node_modules"), target_is_directory=True
        )
    if manifest is Manifest.ABSENT:
        (project / WEB_MANIFEST).unlink()
    elif manifest is not Manifest.AS_COPIED:
        (project / WEB_MANIFEST).write_text(manifest)
    stand_in = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv"))
    if node is NodeOnPath.NONE:
        tools = tool_folder(tmp_path / "tools", {})
        for tool in PATH_TOOLS:
            (tools / tool).symlink_to(shutil.which(tool))
        search_path = [stand_in, tools]
    elif node is NodeOnPath.MACHINE:
        search_path = [stand_in, os.environ["PATH"]]
    else:
        search_path = [stand_in, tool_folder(tmp_path / "node-bin", {"node": node}), os.environ["PATH"]]
    environment = {"PATH": os.pathsep.join(map(str, search_path)), "HOME": git_environ["HOME"]}

    asked = ask(project, environment)

    lines = asked.stdout.splitlines()
    assert (asked.exit_code, len(lines)) == (1, 1), asked
    assert lines[0].startswith(CANNOT_SERVE), asked
    assert all(fragment in lines[0] for fragment in expected), asked
