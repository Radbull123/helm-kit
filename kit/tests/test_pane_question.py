"""`harness web check`, asked of a copy of this repository as the project's own harness, with a stand-in uv.

The copy is made from the working tree, so an edit not yet committed is tested. Nothing listens and nothing stays
running: the question is answered in the process that asks it, and compose is only asked to render its file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import make_repo, project_files, stand_in_uv, working_tree_copy

PROJECT_FILE = (
    '{"schema_version": 1, "owner": "human:anna", "memory_dir": "helm-memory", "profiles": ["~/.claude"], '
    '"wiring": "settings.local.json"}\n'
)
MEMORY_FOLDER = "helm-memory"
INSTALLED_MEMORY = {"STANDARD.md": "# STANDARD\n"}
CAN_SERVE = "control plane: can serve"
CANNOT_SERVE = "control plane: cannot serve: "
DOCKER_CONFIG = "DOCKER_CONFIG"
# The Docker CLI's own selection of its config, host, context and TLS, passed on as the machine sets it.
DOCKER_SELECTION = (DOCKER_CONFIG, "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY")
# The check quotes compose's own first error line between the brackets, never only the exit code.
COMPOSE_ERROR = re.compile(r"the compose file does not render for this project \((?P<detail>.+)\); run docker compose config in ")
EXIT_CODE_ONLY = "exit "
# A settings file that cannot be read is named in a plain sentence, with no exception's type before it.
SETTINGS_FILE_SENTENCE = CANNOT_SERVE + "the settings file "


def harness_project(tmp_path: Path, git_environ: dict[str, str], memory_files: dict[str, str]) -> Path:
    """A project whose harness is a copy of this working tree, so an edit not yet committed is what is asked."""
    project = tmp_path.resolve() / "project"
    working_tree_copy(project / "harness", git_environ)
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    make_repo(project / MEMORY_FOLDER, git_environ, memory_files)
    return project


def question_environment(tmp_path: Path, git_environ: dict[str, str]) -> dict[str, str]:
    """A stand-in uv first on PATH, the test's own HOME, and Docker selected as the machine selects it."""
    stand_in = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv"))
    docker_variables = {name: os.environ[name] for name in DOCKER_SELECTION if name in os.environ}
    # The test's HOME hides the machine's ~/.docker, where Docker Desktop keeps its compose plugin and context.
    docker_variables.setdefault(DOCKER_CONFIG, str(Path.home() / ".docker"))
    return {"PATH": f"{stand_in}{os.pathsep}{os.environ['PATH']}", "HOME": git_environ["HOME"], **docker_variables}


def ask(project: Path, environment: dict[str, str]) -> CommandResult:
    return ToolRunner(environment).run(
        [str(project / "harness/bin/harness"), "web", "check"], cwd=project / MEMORY_FOLDER
    )


@pytest.mark.docker
@pytest.mark.parametrize(
    ("memory_files", "state_file", "expected"),
    [
        pytest.param(INSTALLED_MEMORY, None, None, id="a memory as install makes it"),
        pytest.param({"modules/billing/dossier.md": "x\n"}, None, None, id="a memory with modules and no STANDARD.md"),
        pytest.param({"notes.md": "mine\n"}, None, "is not a memory folder", id="a folder that is no memory"),
        pytest.param(INSTALLED_MEMORY, '{"port": 70000}\n', "port in the settings file is no longer read",
                     id="a settings file that still has the old port"),
        pytest.param(INSTALLED_MEMORY, '{"memory_root": "/"}\n', "cannot choose a folder", id="a settings file that names the memory"),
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
    environment = question_environment(tmp_path, git_environ)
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


@pytest.mark.docker
def test_pane_question__when_the_compose_file_does_not_render__then_it_cannot_serve_naming_composes_error(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, INSTALLED_MEMORY)
    (project / "harness" / "control_plane" / "compose.yaml").write_text("services: [\n")

    asked = ask(project, question_environment(tmp_path, git_environ))

    lines = asked.stdout.splitlines()
    assert (asked.exit_code, len(lines)) == (1, 1), asked
    assert lines[0].startswith(CANNOT_SERVE), asked
    said_by_compose = COMPOSE_ERROR.search(lines[0])
    assert said_by_compose is not None, asked
    assert not said_by_compose["detail"].startswith(EXIT_CODE_ONLY), asked


def test_pane_question__when_the_state_folder_lies_inside_the_memory__then_it_cannot_serve_naming_both(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, INSTALLED_MEMORY)
    project_file = project / ".harness" / "project.json"
    project_file.write_text(json.dumps({**json.loads(project_file.read_text()), "state_dir": f"{MEMORY_FOLDER}/state"}))

    asked = ask(project, question_environment(tmp_path, git_environ))

    lines = asked.stdout.splitlines()
    assert (asked.exit_code, len(lines)) == (1, 1), asked
    assert lines[0].startswith(CANNOT_SERVE), asked
    assert "lie one inside the other" in lines[0], asked
