import functools
import os
import shutil
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from control_plane.tests.control_plane_runs import MEMORY_FILES, MEMORY_FOLDER, control_plane_project, memory_locations
from control_plane.tests.docker_runs import LEFT_BEHIND, DockerPane, docker_environ, running_stacks_under
from control_plane.tests.door_runs import HarnessWeb, StandInDocker
from control_plane.tests.host_runs import HostPane, free_ports
from control_plane.tests.record_memory import FIXED_DATE_ENVIRON, RECORD_MEMORY_FILES, SCRUB_MEMORY_FILES, SECRET
from harness_control_plane.layout import ProjectLocations
from kit.tests.helm_kit_runs import (
    docker_daemon,  # noqa: F401 - a fixture registers by being imported
    docker_prerequisites,  # noqa: F401 - a fixture registers by being imported
    front_end_prerequisites,  # noqa: F401 - a fixture registers by being imported
    isolated_git_environ,
    make_repo,
    require_docker_daemon,
    stand_in_uv,
)


E2E_MARKER = "e2e"
BROWSER_MISSING = "the Playwright browser is missing; run: uv run playwright install chromium"


@functools.cache
def chromium_is_installed() -> bool:
    with sync_playwright() as playwright:
        return Path(playwright.chromium.executable_path).is_file()


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item: pytest.Item) -> None:
    """An e2e test fails, never skips, without its browser; this runs before pytest-playwright's session fixtures launch it."""
    if item.get_closest_marker(E2E_MARKER) is not None and not chromium_is_installed():
        pytest.fail(BROWSER_MISSING)


@pytest.fixture(scope="session")
def browser_type_launch_args(browser_type_launch_args: dict[str, object]) -> dict[str, object]:
    """Headless always, the owner's rule: no test opens a window, on a laptop or in CI, whatever --headed says."""
    return {**browser_type_launch_args, "headless": True}


@pytest.fixture
def git_environ(tmp_path: Path) -> dict[str, str]:
    home = tmp_path / "home"
    home.mkdir()
    return isolated_git_environ(home)


@pytest.fixture
def memory_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, MEMORY_FILES)
    return memory_locations(workspace, memory)


@pytest.fixture
def record_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, {**git_environ, **FIXED_DATE_ENVIRON}, RECORD_MEMORY_FILES)
    return memory_locations(workspace, memory)


@pytest.fixture
def scrub_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    """The scrub memory in a folder named by the secret, so the folder's name is one more planting place."""
    workspace = tmp_path / "project"
    memory = make_repo(workspace / SECRET, git_environ, SCRUB_MEMORY_FILES)
    return memory_locations(workspace, memory)


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return control_plane_project(tmp_path, git_environ)


@pytest.fixture
def start_host_pane(git_environ: dict[str, str]) -> Iterator[Callable[..., HostPane]]:
    """Starts a project's API and Vite as the containers start them, waits until the page answers, stops both at teardown."""
    started: list[HostPane] = []

    def start(project: Path, relay: bool = False) -> HostPane:
        started.append(HostPane(project, git_environ["HOME"], relay=relay))
        started[-1].wait_until_served()
        return started[-1]

    yield start
    for pane in started:
        pane.stop()


@pytest.fixture
def stand_in_docker(tmp_path: Path) -> StandInDocker:
    return StandInDocker(tmp_path)


@pytest.fixture
def web_environ(tmp_path: Path, git_environ: dict[str, str], stand_in_docker: StandInDocker) -> dict[str, str]:
    """What the owner's terminal holds: the stand-in docker and the stand-in uv first on PATH, a home of its own, two free
    ports given at launch, and no owner key (the key comes from <project>/.env only)."""
    uv_folder = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv"))
    web_port, api_port = free_ports(2)
    path = os.pathsep.join([str(stand_in_docker.folder), str(uv_folder), os.environ["PATH"]])
    return {"PATH": path, "HOME": git_environ["HOME"], "HELM_WEB_PORT": str(web_port), "HELM_API_PORT": str(api_port),
            **stand_in_docker.environ()}


@pytest.fixture
def start_door() -> Iterator[Callable[..., HarnessWeb]]:
    started: list[HarnessWeb] = []

    def start(project: Path, environ: dict[str, str], *arguments: str) -> HarnessWeb:
        started.append(HarnessWeb(project, environ, *arguments))
        return started[-1]

    yield start
    for door in started:
        door.stop()


@pytest.fixture
def docker_pane_environ(tmp_path: Path, git_environ: dict[str, str]) -> dict[str, str]:
    return docker_environ(tmp_path, git_environ["HOME"])


@pytest.fixture(scope="session")
def no_stack_left_by_an_earlier_run(tmp_path_factory: pytest.TempPathFactory) -> None:
    """Fails before anything is built while a stack an earlier run started still runs: a run that was killed cannot stop its own,
    and only the run that started a stack may remove it. A stack counts when its project folder lies under pytest's temporary root."""
    require_docker_daemon()
    left = running_stacks_under(tmp_path_factory.getbasetemp().parent, dict(os.environ))
    if left:
        pytest.fail("\n".join(LEFT_BEHIND.format(name=name, folder=folder) for name, folder in left.items()))


@pytest.fixture
def start_docker_pane(docker_daemon: None, no_stack_left_by_an_earlier_run: None) -> Iterator[Callable[..., DockerPane]]:
    """Starts `harness web` for real, waits until the page shows the memory, and stops and removes the stack at teardown."""
    with ExitStack() as stopping:  # every pane is stopped even when an earlier stop fails

        def start(project: Path, environ: dict[str, str]) -> DockerPane:
            pane = DockerPane(project, environ)
            stopping.callback(pane.stop)
            pane.wait_until_served()
            return pane

        yield start
