import os
import sys
from pathlib import Path

import pytest

from kit.tests.helm_kit_runs import (
    DOCKER_MARKER,
    DOCKER_STAND_IN,
    EXECUTABLE_MODE,
    FIRST_RELEASE,
    FRONT_END_MARKER,
    INSTALL_OPTIONS,
    STAND_IN_NODE,
    STAND_IN_NPM,
    docker_daemon,  # noqa: F401 - a fixture registers by being imported
    docker_prerequisites,  # noqa: F401 - a fixture registers by being imported
    front_end_prerequisites,  # noqa: F401 - a fixture registers by being imported
    isolated_git_environ,
    machine_docker_config,
    make_repo,
    offline_uv_variables,
    release_files,
    run_helm_kit,
    tag_release,
)
from kit.tests.compaction_runs import Conversation
from kit.tests.hook_runs import installed_project

# The kit only looks these two up on PATH and runs neither: jq runs inside a session's hook commands, and gitleaks in
# the memory's pre-commit hook, which the kit's own memory commits skip with --no-verify. A script that does nothing
# stands in for each, so no test depends on the machine having them.
LOOKED_UP_TOOLS = ("jq", "gitleaks")
DOES_NOTHING = "#!/bin/sh\nexit 0\n"
# Node's two tools as preflight finds them; a test marked `front_end` gets the machine's own instead.
NODE_STAND_INS = {"node": STAND_IN_NODE, "npm": STAND_IN_NPM}


@pytest.fixture
def git_environ(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir()
    return isolated_git_environ(home)


@pytest.fixture
def install_environ(
    request: pytest.FixtureRequest, tmp_path: Path, git_environ: dict[str, str]
) -> dict[str, str]:
    """What install finds on PATH before the machine's own: the two looked-up tools, stand-ins for node and npm unless
    the test is `front_end`, and `python3` as the suite's interpreter, so the kit's version check and the harness
    command see that one; a stand-in docker unless the test is `docker`, which gets the machine's own and the folder
    where it keeps its compose plugin; and a uv that stays offline."""
    tools = tmp_path / "tools"
    tools.mkdir()
    scripts = dict.fromkeys(LOOKED_UP_TOOLS, DOES_NOTHING)
    if request.node.get_closest_marker(FRONT_END_MARKER) is None:
        scripts |= NODE_STAND_INS
    is_docker_test = request.node.get_closest_marker(DOCKER_MARKER) is not None
    if not is_docker_test:
        scripts["docker"] = DOCKER_STAND_IN
    for tool, text in scripts.items():
        script = tools / tool
        script.write_text(text)
        script.chmod(EXECUTABLE_MODE)
    (tools / "python3").symlink_to(sys.executable)
    return {
        **git_environ,
        "PATH": os.pathsep.join([str(tools), git_environ["PATH"]]),
        **offline_uv_variables(tmp_path),
        **(machine_docker_config() if is_docker_test else {}),
    }


@pytest.fixture
def released_kit(tmp_path: Path, install_environ: dict[str, str]) -> Path:
    """A kit repository with one release, FIRST_RELEASE; a test tags later ones on it."""
    kit = tmp_path / "release-kit"
    tag_release(kit, install_environ, release_files(), FIRST_RELEASE)
    return kit


@pytest.fixture
def host_project(tmp_path: Path, install_environ: dict[str, str]) -> Path:
    return make_repo(tmp_path / "project", install_environ, {"README.md": "the owner's project\n"})


@pytest.fixture
def installed_host_project(host_project: Path, released_kit: Path, install_environ: dict[str, str]) -> Path:
    """The host project with FIRST_RELEASE installed by the real command, as the later commands find it."""
    options = ["install", "--project", str(host_project), *INSTALL_OPTIONS]
    installed = run_helm_kit(options, install_environ, released_kit)
    assert installed.exit_code == 0, installed.text
    return host_project


@pytest.fixture
def committed_repo(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return make_repo(tmp_path / "kit", git_environ, {"README.md": "kit\n"})


@pytest.fixture
def hook_project(tmp_path: Path) -> Path:
    return installed_project(tmp_path / "project")


@pytest.fixture
def conversation(hook_project: Path, git_environ: dict[str, str]) -> Conversation:
    """A session in a project with the hooks installed and the default numbers."""
    return Conversation(hook_project, git_environ)
