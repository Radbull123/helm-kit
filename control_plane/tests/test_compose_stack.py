"""One real stack, looked at from outside and from inside: the page, the app's compiled sources, the published ports, the mounts, the environment, the address unlock prints and the memory's read-only mount."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import (
    LOOPBACK,
    MEMORY_FOLDER,
    MODULE,
    TEST_OWNER_KEY,
    UNLOCK_URL,
    WEB_FOLDER,
    control_plane_project,
    fetch,
    run_unlock,
)
from control_plane.tests.docker_runs import DockerPane, MountFact, docker_environ
from harness_control_plane.owner.keys import KEY_NAME
from kit.tests.helm_kit_runs import isolated_git_environ, project_files, require_docker_compose, require_docker_daemon

pytestmark = pytest.mark.docker

SERVICES = ["api", "web"]
CLAUDE_CONFIG_VARIABLE = "CLAUDE_CONFIG_DIR"
HOST_PACKAGE_ENTRY = Path("node_modules") / "vite" / "bin" / "vite.js"
# What an earlier release's `npm ci` left in the web folder: darwin packages, and a vite that would stop the container at once.
HOST_VITE = "process.exit(1);\n"
# Run as the container's user inside the api container: try to create a file in the memory and to open its lock file for writing.
WRITE_ATTEMPT = """import errno, os, sys
outcomes = []
for name, flags in (("probe.txt", os.O_WRONLY | os.O_CREAT | os.O_EXCL), (".lock", os.O_WRONLY | os.O_CREAT)):
    try:
        os.close(os.open(os.path.join(sys.argv[1], name), flags, 0o600))
        outcomes.append("written")
    except OSError as error:
        outcomes.append(errno.errorcode[error.errno])
print(",".join(outcomes))
"""


@pytest.fixture(scope="module")
def stack(tmp_path_factory: pytest.TempPathFactory, no_stack_left_by_an_earlier_run: None) -> Iterator[DockerPane]:
    """A project as an upgrade leaves it (host packages in the web folder, an owner key in .env), started by the real `harness web`."""
    require_docker_compose()
    require_docker_daemon()
    folder = tmp_path_factory.mktemp("docker-stack")
    home = folder / "home"
    home.mkdir()
    project = control_plane_project(folder, isolated_git_environ(home), link_packages=False)
    (project / WEB_FOLDER / HOST_PACKAGE_ENTRY).parent.mkdir(parents=True)
    (project / WEB_FOLDER / HOST_PACKAGE_ENTRY).write_text(HOST_VITE)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    # A profile folder named in the launching shell: no container may see it.
    environ = {**docker_environ(folder, str(home)), CLAUDE_CONFIG_VARIABLE: str(folder / "profile" / ".claude")}
    pane = DockerPane(project, environ)
    try:
        pane.wait_until_served()
        yield pane
    finally:
        pane.stop()


def test_api_container__when_it_tries_to_write_the_memory__then_the_filesystem_refuses_it(stack):
    memory = stack.project / MEMORY_FOLDER
    before = project_files(memory)
    (identifier,) = stack.container_ids("api")

    ran = stack.docker("exec", identifier, "python", "-I", "-c", WRITE_ATTEMPT, str(memory))

    assert (ran.exit_code, ran.stdout.strip()) == (0, "EROFS,EROFS"), ran
    assert project_files(memory) == before


def test_harness_web__when_the_web_folder_holds_packages_an_earlier_release_installed__then_the_page_shows_the_project_memory(stack):
    host = f"{LOOPBACK}:{stack.web_port}"

    page = fetch(stack.web_port, "/", host)
    memory = fetch(stack.web_port, "/api/memory", host)

    assert (page.status, memory.status) == (200, 200)
    assert MODULE.encode() in memory.body


def test_web_container__when_its_image_holds_only_the_runtime_packages__then_vite_compiles_the_app_s_sources(stack):
    host = f"{LOOPBACK}:{stack.web_port}"

    component, styles = fetch(stack.web_port, "/src/App.vue", host), fetch(stack.web_port, "/src/styles/theme.css", host)

    # Compiled, a component is JavaScript with no <template> left, and the stylesheet holds Tailwind's output, not its @theme rule.
    assert (component.status, component.headers.get("content-type", "").startswith("text/javascript"),
            b"<template>" in component.body) == (200, True, False), component.body
    assert (styles.status, b"--color-bg" in styles.body, b"@theme" in styles.body) == (200, True, False), styles.body


@pytest.mark.parametrize("service", SERVICES)
def test_containers__when_a_port_is_published__then_it_binds_to_loopback_only(stack, service):
    hosts = {binding.host_ip for binding in stack.facts(service).published}

    assert hosts == {LOOPBACK}


def test_containers__when_the_ports_are_given_at_launch__then_those_are_the_published_ports(stack):
    published = {service: [binding.host_port for binding in stack.facts(service).published] for service in SERVICES}

    assert published == {"api": [str(stack.api_port)], "web": [str(stack.web_port)]}


def mounts_of(folders: dict[Path, bool]) -> set[MountFact]:
    """Each folder at its own path, writable or not, which is how the compose file mounts every one."""
    return {MountFact(source=str(path), target=str(path), writable=writable) for path, writable in folders.items()}


@pytest.mark.parametrize("service", SERVICES)
def test_containers__when_they_run__then_each_mounts_exactly_the_folders_its_service_lists_in_the_modes_it_lists(stack, service):
    project = stack.project
    wanted = {
        "api": {project / "harness": False, project / MEMORY_FOLDER: False, project / ".harness" / "state": False,
                project / ".harness" / "state" / "control-pane": True, project / ".harness" / "project.json": False,
                project / ".env": False},
        "web": {},
    }

    assert set(stack.facts(service).mounts) == mounts_of(wanted[service])


@pytest.mark.parametrize("service", SERVICES)
def test_containers__when_the_launching_shell_names_a_profile_folder__then_no_variable_of_theirs_names_it(stack, service):
    named = [variable for variable in stack.facts(service).variables if ".claude" in variable or CLAUDE_CONFIG_VARIABLE in variable]

    assert named == []


@pytest.mark.parametrize("service", SERVICES)
def test_containers__when_the_project_holds_an_owner_key__then_no_variable_of_theirs_holds_it(stack, service):
    named = [variable for variable in stack.facts(service).variables if KEY_NAME in variable or TEST_OWNER_KEY in variable]

    assert named == []


def test_unlock__when_the_pane_runs__then_it_names_the_address_docker_publishes_for_it(stack):
    unlocked = run_unlock(stack.project, stack.environ)

    assert unlocked.exit_code == 0, unlocked
    assert UNLOCK_URL.findall(unlocked.stdout) == [str(stack.web_port)]
