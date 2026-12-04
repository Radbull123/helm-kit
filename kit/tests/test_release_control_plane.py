"""A project moved across the release that runs the Control Plane in Docker, in either direction: what the kit asks of the machine, and of the release, before it writes."""

from __future__ import annotations

import json
import os
import shlex
import shutil
from collections.abc import Mapping
from pathlib import Path

import pytest

from helm_kit.project_layout import FRONT_END_FOLDER
from kit.tests.helm_kit_runs import (
    FIRST_RELEASE,
    HARNESS_COMMAND,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    THIRD_RELEASE,
    VITE_ENGINES,
    DOCKER_CONFIG,
    DockerAnswers,
    NodeAnswers,
    front_end_manifest,
    git_lines,
    install,
    logging_node_tools,
    make_repo,
    project_files,
    release_files,
    run_helm_kit,
    stand_on_tag,
    tag_release,
)

WEB = Path("harness") / "control_plane" / "web"
# The one thing that made the old kit run npm. npm 11 accepts it and exits 0, so a test watches for the start itself.
EMPTY_LOCK = {f"{FRONT_END_FOLDER}/package-lock.json": "{}\n"}
HOST_LAUNCH_RELEASE = FIRST_RELEASE  # starts its front end on the host: no compose file, a front end stating its Node range
DOCKER_RELEASE = NEXT_RELEASE  # ships the compose file
LEFT_BY_THE_UPGRADE = "left-by-the-upgrade"
MEMORY_FOLDER = "helm-memory"
# What the refusal of a memory whose git folder lies outside it must carry: the rule, and a fix true for a worktree and a submodule.
GIT_FOLDER_OUTSIDE_FRAGMENTS = ("keeps its git folder at", "outside the memory folder", "not a linked worktree or a submodule")
RANGE_FIX = f"install Node.js {VITE_ENGINES}, for example: brew install node"
MISSING_NODE_FIX = "install Node.js in the range the release's control_plane/web/package.json states"
NO_RELEASE_FIX = "choose another release"
# Where the compose plugin is found is the one Docker variable the kit passes on; the engine's own selection is not its
# business, since its Docker calls need no daemon.
DOCKER_CONFIG_FOLDER = "/docker-config-folder"
OTHER_DOCKER_VARIABLES = {
    "DOCKER_HOST": "unix:///colima.sock",
    "DOCKER_CONTEXT": "colima",
    "DOCKER_CERT_PATH": "/docker-certs",
    "DOCKER_TLS_VERIFY": "1",
    "DOCKER_BUILDKIT": "0",
}


def installed_tag(project: Path) -> str:
    return json.loads((project / ".harness" / "install.json").read_text())["installed_tag"]


def with_logging_node_tools(environ: Mapping[str, str], folder: Path, log: Path) -> dict[str, str]:
    """`environ` with a node and an npm first on PATH that append each start, with its arguments, to `log`."""
    return {**environ, "PATH": os.pathsep.join([str(logging_node_tools(folder, log)), environ["PATH"]])}


def project_before_a_rollback(
    tmp_path: Path,
    project: Path,
    environ: dict[str, str],
    engines: object = None,
    packages: bool = True,
    front_end: bool = True,
) -> Path:
    """A project on the release that runs in Docker, upgraded to it from one that starts its front end on the host, with
    the packages that release's launch needs still in harness/ (`packages=False`: someone removed them). That release
    ships a front end and its lock, the one thing that made the old kit run npm (`front_end=False`: one from before
    there was a front end). The release that runs in Docker still ships a front-end manifest, a valid one, as the real
    one does. Returns the kit."""
    kit = tmp_path / "host-launch-kit"
    host_launch_files = release_files(compose=False)
    if front_end:
        host_launch_files = {**host_launch_files, **front_end_manifest(engines), **EMPTY_LOCK}
    tag_release(kit, environ, host_launch_files, HOST_LAUNCH_RELEASE)
    tag_release(kit, environ, {**release_files(standard="# STANDARD 2\n"), **front_end_manifest()}, DOCKER_RELEASE)
    assert install(project, environ, kit, *INSTALL_OPTIONS, "--to", DOCKER_RELEASE).exit_code == 0
    stand_on_tag(project, kit, environ, HOST_LAUNCH_RELEASE)
    upgraded = run_helm_kit(["upgrade", "--project", str(project)], environ, kit)
    assert upgraded.exit_code == 0, upgraded.text
    if packages:
        (project / WEB / "node_modules").mkdir(parents=True)
        (project / WEB / "node_modules" / LEFT_BY_THE_UPGRADE).write_text("")
    return kit


@pytest.mark.parametrize(
    ("docker", "expected"),
    [
        ({"present": False}, ("docker is not on PATH", "install Docker Desktop", "Docker Engine 28 or newer")),
        (
            {"compose_works": False},
            ("docker compose is not available (docker: unknown command: docker compose)", "docs.docker.com/compose/install"),
        ),
    ],
    ids=["docker absent", "the compose plugin fails"],
)
@pytest.mark.parametrize("command", ["install", "upgrade"])
def test_command__when_the_release_runs_in_docker_and_docker_or_its_compose_plugin_is_missing__then_it_refuses_before_writing(
    command, docker, expected, host_project, released_kit, install_environ
):
    if command == "upgrade":
        assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
        tag_release(released_kit, install_environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
    arguments = ["install", "--project", str(host_project), *INSTALL_OPTIONS] if command == "install" else [command, "--project", str(host_project)]
    before = project_files(host_project)

    outcome = run_helm_kit(arguments, install_environ, released_kit, runner=DockerAnswers(install_environ, **docker))

    assert outcome.exit_code == 2, outcome.text
    assert all(fragment in outcome.text for fragment in expected), outcome.text
    assert project_files(host_project) == before


def memory_as_a_linked_worktree(project: Path, main_checkout: Path, environ: dict[str, str]) -> None:
    """The project's memory folder made a linked worktree of the repository at `main_checkout`, whose git folder it is not."""
    git_lines(main_checkout, environ, "worktree", "add", "--quiet", "--detach", str(project / MEMORY_FOLDER), "HEAD")


@pytest.mark.parametrize("command", ["install", "upgrade"])
def test_command__when_the_memory_keeps_its_git_folder_outside_it__then_it_refuses_before_writing_naming_both(
    command, tmp_path, host_project, released_kit, install_environ
):
    main_checkout = tmp_path / "memory main checkout"
    if command == "upgrade":
        assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
        tag_release(released_kit, install_environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
        (host_project / MEMORY_FOLDER).rename(main_checkout)
    else:
        make_repo(main_checkout, install_environ, {"STANDARD.md": "# STANDARD\n"})
    memory_as_a_linked_worktree(host_project, main_checkout, install_environ)
    arguments = ["install", "--project", str(host_project), *INSTALL_OPTIONS] if command == "install" else [command, "--project", str(host_project)]
    before = project_files(host_project)

    outcome = run_helm_kit(arguments, install_environ, released_kit)

    assert outcome.exit_code == 2, outcome.text
    assert all(fragment in outcome.text for fragment in (str(host_project / MEMORY_FOLDER), *GIT_FOLDER_OUTSIDE_FRAGMENTS)), outcome.text
    assert project_files(host_project) == before


def test_upgrade__when_the_memory_has_become_a_folder_of_the_host_repository__then_it_refuses_before_writing_naming_that_repository(
    host_project, released_kit, install_environ
):
    assert install(host_project, install_environ, released_kit, *INSTALL_OPTIONS).exit_code == 0
    tag_release(released_kit, install_environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
    shutil.rmtree(host_project / MEMORY_FOLDER / ".git")  # git now answers for the memory from the host project's repository
    before = project_files(host_project)

    outcome = run_helm_kit(["upgrade", "--project", str(host_project)], install_environ, released_kit)

    assert outcome.exit_code == 2, outcome.text
    assert all(fragment in outcome.text for fragment in (str(host_project / MEMORY_FOLDER), str(host_project.resolve()),
                                                         "is not a repository of its own")), outcome.text
    assert project_files(host_project) == before


@pytest.mark.parametrize("command", ["install", "upgrade"])
def test_command__when_the_release_asked_for_has_no_compose_file__then_it_refuses_before_writing_naming_the_newest_release(
    command, tmp_path, host_project, install_environ
):
    kit = tmp_path / "old-kit"
    tag_release(kit, install_environ, release_files(compose=False), FIRST_RELEASE)
    tag_release(kit, install_environ, release_files(compose=False, standard="# STANDARD 2\n"), NEXT_RELEASE)
    tag_release(kit, install_environ, release_files(standard="# STANDARD 3\n"), THIRD_RELEASE)
    if command == "install":
        asked, arguments = FIRST_RELEASE, ["install", "--project", str(host_project), *INSTALL_OPTIONS, "--to", FIRST_RELEASE]
    else:
        assert install(host_project, install_environ, kit, *INSTALL_OPTIONS, "--to", THIRD_RELEASE).exit_code == 0
        stand_on_tag(host_project, kit, install_environ, FIRST_RELEASE)
        asked, arguments = NEXT_RELEASE, ["upgrade", "--project", str(host_project), "--to", NEXT_RELEASE]
    before = project_files(host_project)

    outcome = run_helm_kit(arguments, install_environ, kit)

    assert outcome.exit_code == 2, outcome.text
    assert f"release {asked} starts the Control Plane on the host with Node.js" in outcome.text
    assert f"install or upgrade to a release that runs it in Docker, such as {THIRD_RELEASE}" in outcome.text
    assert project_files(host_project) == before


def test_install__when_no_release_runs_in_docker__then_the_refusal_names_no_release_to_move_to(
    tmp_path, host_project, install_environ
):
    kit = tmp_path / "host-only-kit"
    tag_release(kit, install_environ, release_files(compose=False), FIRST_RELEASE)
    before = project_files(host_project)

    outcome = run_helm_kit(["install", "--project", str(host_project), *INSTALL_OPTIONS], install_environ, kit)

    assert outcome.exit_code == 2, outcome.text
    assert f"release {FIRST_RELEASE} starts the Control Plane on the host with Node.js" in outcome.text
    assert "such as" not in outcome.text
    assert project_files(host_project) == before


@pytest.mark.parametrize(
    ("node", "npm_present", "engines", "expected"),
    [
        (None, True, None, ("node is not on PATH", MISSING_NODE_FIX)),
        (
            "20.18.9",
            True,
            None,
            ("node on PATH is 20.18.9", f"release {HOST_LAUNCH_RELEASE} needs node {VITE_ENGINES}", RANGE_FIX),
        ),
        ("21.0.0", True, None, ("node on PATH is 21.0.0", RANGE_FIX)),
        ("22.11.0", True, None, ("node on PATH is 22.11.0", RANGE_FIX)),
        ("22.12.0-rc.1", True, None, ("node on PATH is 22.12.0-rc.1", RANGE_FIX)),
        ("23.0.0-rc.1", True, None, ("node on PATH is 23.0.0-rc.1", RANGE_FIX)),
        (
            "22.12.0",
            True,
            {"node": ">=20 <23"},
            (f"release {HOST_LAUNCH_RELEASE} states its node range as >=20 <23, which helm-kit cannot read", NO_RELEASE_FIX),
        ),
        (
            "22.12.0",
            True,
            "node 22",
            ('control_plane/web/package.json holds no text at "engines"."node"', NO_RELEASE_FIX),
        ),
    ],
    ids=[
        "node missing",
        "20.18.9",
        "21.0.0, the first release past the caret term's major",
        "22.11.0",
        "a pre-release of the lowest release in range",
        "a pre-release above the range's floor",
        "engines.node outside the grammar",
        "engines not an object",
    ],
)
def test_rollback__when_node_cannot_start_the_front_end_of_the_release_it_returns_to__then_it_refuses_before_writing(
    tmp_path, host_project, install_environ, node, npm_present, engines, expected
):
    kit = project_before_a_rollback(tmp_path, host_project, install_environ, engines)
    before = project_files(host_project)

    outcome = run_helm_kit(
        ["rollback", "--project", str(host_project)], install_environ, kit, runner=NodeAnswers(install_environ, node, npm_present)
    )

    assert outcome.exit_code == 2, outcome.text
    assert all(fragment in outcome.text for fragment in expected), outcome.text
    assert project_files(host_project) == before
    assert installed_tag(host_project) == DOCKER_RELEASE


def test_rollback__when_the_packages_the_release_starts_from_are_gone__then_it_refuses_before_writing_naming_the_folder(
    tmp_path, host_project, install_environ
):
    kit = project_before_a_rollback(tmp_path, host_project, install_environ, packages=False)
    before = project_files(host_project)

    outcome = run_helm_kit(
        ["rollback", "--project", str(host_project)], install_environ, kit, runner=NodeAnswers(install_environ, "22.12.0")
    )

    assert outcome.exit_code == 2, outcome.text
    assert f"starts its front end from {host_project / WEB / 'node_modules'}, which is gone" in outcome.text
    # The release the project stands on is named, and nothing is claimed about how it runs.
    assert outcome.text.rstrip().endswith(f"stay on {DOCKER_RELEASE}"), outcome.text
    assert project_files(host_project) == before
    assert installed_tag(host_project) == DOCKER_RELEASE


# That release's launch runs node on the packages that stand and never npm, so a host without npm can still run it.
@pytest.mark.parametrize(
    ("node", "npm_present"), [("20.19.0", True), ("22.12.0", True), ("22.12.0", False)],
    ids=["the lowest 20", "the lowest 22", "no npm on PATH"],
)
def test_rollback__when_node_is_inside_the_range_and_the_packages_stand__then_it_returns_to_the_release_before(
    tmp_path, host_project, install_environ, node, npm_present
):
    kit = project_before_a_rollback(tmp_path, host_project, install_environ)

    outcome = run_helm_kit(
        ["rollback", "--project", str(host_project)], install_environ, kit, runner=NodeAnswers(install_environ, node, npm_present)
    )

    assert outcome.exit_code == 0, outcome.text
    assert installed_tag(host_project) == HOST_LAUNCH_RELEASE


def test_rollback__when_it_returns_to_a_release_that_starts_on_the_host__then_the_kit_asks_node_its_version_and_runs_nothing_from_npm(
    tmp_path, host_project, install_environ
):
    kit = project_before_a_rollback(tmp_path, host_project, install_environ)
    starts = tmp_path / "node-and-npm-starts"
    environ = with_logging_node_tools(install_environ, tmp_path / "logging-bin", starts)

    outcome = run_helm_kit(["rollback", "--project", str(host_project)], environ, kit)

    assert outcome.exit_code == 0, outcome.text
    assert starts.read_text().splitlines() == ["node --version"]
    assert installed_tag(host_project) == HOST_LAUNCH_RELEASE
    assert (host_project / WEB / "node_modules" / LEFT_BY_THE_UPGRADE).exists()


def test_install__when_the_shell_sets_docker_variables__then_the_control_plane_check_sees_docker_config_and_no_other(
    tmp_path, host_project, install_environ
):
    seen = tmp_path / "docker-variables-the-check-saw"
    recording_harness = release_files()[HARNESS_COMMAND].replace(
        "web)\n", f'web)\n  env | grep "^DOCKER_" | sort > {shlex.quote(str(seen))}\n', 1
    )
    kit = tmp_path / "recording-kit"
    tag_release(kit, install_environ, {**release_files(), HARNESS_COMMAND: recording_harness}, FIRST_RELEASE)
    environ = {**install_environ, DOCKER_CONFIG: DOCKER_CONFIG_FOLDER, **OTHER_DOCKER_VARIABLES}

    outcome = install(host_project, environ, kit, *INSTALL_OPTIONS)

    assert outcome.exit_code == 0, outcome.text
    assert seen.read_text().splitlines() == [f"{DOCKER_CONFIG}={DOCKER_CONFIG_FOLDER}"]


def test_rollback__when_the_release_before_has_no_front_end_and_no_compose_file__then_it_goes_ahead_on_a_host_with_no_node_or_npm(
    tmp_path, host_project, install_environ
):
    """A release from before there was a front end serves its pane from Python alone, so it asks nothing of the host and
    its packages folder is not the kit's to touch."""
    kit = project_before_a_rollback(tmp_path, host_project, install_environ, front_end=False)
    no_node = NodeAnswers(install_environ, node_version=None, npm_present=False)

    outcome = run_helm_kit(["rollback", "--project", str(host_project)], install_environ, kit, runner=no_node)

    assert outcome.exit_code == 0, outcome.text
    assert installed_tag(host_project) == HOST_LAUNCH_RELEASE
    assert (host_project / WEB / "node_modules" / LEFT_BY_THE_UPGRADE).exists()


def release_with_a_front_end(standard: str) -> dict[str, str]:
    """A release that runs in Docker and whose web folder still holds a front end and its lock: nothing of node or npm has any part in installing it."""
    return {**release_files(standard=standard), **front_end_manifest(), **EMPTY_LOCK}


@pytest.mark.parametrize("command", ["install", "upgrade", "rollback"])
def test_command__when_the_releases_ship_the_compose_file__then_it_installs_no_front_end(
    command, tmp_path, host_project, install_environ
):
    starts = tmp_path / "node-and-npm-starts"
    watched_environ = with_logging_node_tools(install_environ, tmp_path / "logging-bin", starts)
    kit = tmp_path / "docker-kit"
    tag_release(kit, install_environ, release_with_a_front_end("# STANDARD 1\n"), FIRST_RELEASE)
    no_node = NodeAnswers(watched_environ, node_version=None, npm_present=False)
    install_arguments = ["install", "--project", str(host_project), *INSTALL_OPTIONS]
    if command == "install":
        outcome = run_helm_kit(install_arguments, watched_environ, kit, runner=no_node)
    else:
        assert run_helm_kit(install_arguments, watched_environ, kit, runner=no_node).exit_code == 0
        tag_release(kit, install_environ, release_with_a_front_end("# STANDARD 2\n"), NEXT_RELEASE)
        if command == "rollback":
            upgraded = run_helm_kit(["upgrade", "--project", str(host_project)], watched_environ, kit, runner=no_node)
            assert upgraded.exit_code == 0, upgraded.text
        outcome = run_helm_kit([command, "--project", str(host_project)], watched_environ, kit, runner=no_node)

    assert outcome.exit_code == 0, outcome.text
    assert not (host_project / WEB / "node_modules").exists()
    assert not starts.exists(), starts.read_text()


def test_move__when_a_project_is_upgraded_and_rolled_back__then_node_modules_is_exactly_as_it_was(
    tmp_path, host_project, install_environ
):
    kit = tmp_path / "docker-kit"
    tag_release(kit, install_environ, release_with_a_front_end("# STANDARD 1\n"), FIRST_RELEASE)
    no_node = NodeAnswers(install_environ, node_version=None, npm_present=False)
    install_arguments = ["install", "--project", str(host_project), *INSTALL_OPTIONS]
    assert run_helm_kit(install_arguments, install_environ, kit, runner=no_node).exit_code == 0
    packages = host_project / WEB / "node_modules"
    packages.mkdir()
    (packages / LEFT_BY_THE_UPGRADE).write_text("")
    before = project_files(packages)
    tag_release(kit, install_environ, release_with_a_front_end("# STANDARD 2\n"), NEXT_RELEASE)

    upgraded = run_helm_kit(["upgrade", "--project", str(host_project)], install_environ, kit, runner=no_node)
    after_the_upgrade = project_files(packages)
    rolled_back = run_helm_kit(["rollback", "--project", str(host_project)], install_environ, kit, runner=no_node)

    assert (upgraded.exit_code, rolled_back.exit_code) == (0, 0), (upgraded.text, rolled_back.text)
    assert after_the_upgrade == before
    assert project_files(packages) == before


class NoDockerNoNode(NodeAnswers):
    """A host with none of the tools a Control Plane ever ran on: no docker, no node and no npm on PATH."""

    def __init__(self, environ: Mapping[str, str]) -> None:
        super().__init__(environ, node_version=None, npm_present=False)

    def find(self, tool: str) -> str | None:
        return None if tool == "docker" else super().find(tool)


def test_upgrade__when_the_project_stands_at_the_release_asked_for__then_nothing_changes_and_docker_and_node_are_not_asked(
    tmp_path, host_project, install_environ
):
    kit = tmp_path / "docker-kit"
    tag_release(kit, install_environ, release_files(), FIRST_RELEASE)
    assert install(host_project, install_environ, kit, *INSTALL_OPTIONS).exit_code == 0
    tag_release(kit, install_environ, release_with_a_front_end("# STANDARD 2\n"), NEXT_RELEASE)
    stand_on_tag(host_project, kit, install_environ, NEXT_RELEASE)  # a front end with a lock and no node_modules
    before = project_files(host_project)

    outcome = run_helm_kit(
        ["upgrade", "--project", str(host_project)], install_environ, kit, runner=NoDockerNoNode(install_environ)
    )

    assert outcome.exit_code == 0, outcome.text
    assert f"is already at {NEXT_RELEASE}" in outcome.text
    assert project_files(host_project) == before
