import contextlib
import functools
import os
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from control_plane.tests.control_plane_runs import (
    MEMORY_FILES,
    MEMORY_FOLDER,
    OPEN_CLIENTS,
    TEST_OWNER_KEY,
    ControlPlaneServers,
    control_plane_project,
    memory_locations,
)
from control_plane.tests.list_memory import (BILLING_ROADMAP, FIRST_DAY_ENVIRON, LATER_DAY_ENVIRON, LATER_DAY_TASK,
                                             LIST_MEMORY_FILES, UNCOMMITTED_TASK, billing_roadmap)
from control_plane.tests.record_memory import FIXED_DATE_ENVIRON, RECORD_MEMORY_FILES, SCRUB_MEMORY_FILES, SECRET
from control_plane.tests.waiting_memory import QUESTIONS, WAITING_MEMORY_FILES
from control_plane.tests.waiting_ticket_memory import TICKET_MEMORY_FILES
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.owner.keys import KEY_NAME
from kit.tests.helm_kit_runs import (
    front_end_prerequisites,  # noqa: F401 - a fixture registers by being imported
    git_lines,
    isolated_git_environ,
    make_repo,
    write_files,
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


@pytest.fixture(autouse=True)
def open_clients() -> Iterator[None]:
    """Every client a helper opens runs its app's launch, and ends it when its test ends."""
    with contextlib.ExitStack() as clients:
        token = OPEN_CLIENTS.set(clients)
        try:
            yield
        finally:
            OPEN_CLIENTS.reset(token)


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
def list_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    """The list memory as three days left it: most tasks committed on the first, one on a later day, one never committed."""
    workspace = tmp_path / "project"
    first_day = {**LIST_MEMORY_FILES, BILLING_ROADMAP: billing_roadmap(frozenset({LATER_DAY_TASK, UNCOMMITTED_TASK}))}
    memory = make_repo(workspace / MEMORY_FOLDER, {**git_environ, **FIRST_DAY_ENVIRON}, first_day)
    (memory / BILLING_ROADMAP).write_text(billing_roadmap(frozenset({UNCOMMITTED_TASK})))
    git_lines(memory, {**git_environ, **LATER_DAY_ENVIRON}, "commit", "--quiet", "--all", "-m", "later day")
    (memory / BILLING_ROADMAP).write_text(LIST_MEMORY_FILES[BILLING_ROADMAP])
    return memory_locations(workspace, memory)


@pytest.fixture
def waiting_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    """The waiting memory with its questions not committed yet, so each waits since the time its own file records."""
    workspace = tmp_path / "project"
    committed = {path: text for path, text in WAITING_MEMORY_FILES.items() if not path.startswith(QUESTIONS)}
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, committed)
    write_files(memory, WAITING_MEMORY_FILES)
    return memory_locations(workspace, memory)


@pytest.fixture
def ticket_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    workspace = tmp_path / "project"
    memory = make_repo(workspace / MEMORY_FOLDER, git_environ, TICKET_MEMORY_FILES)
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
def owner_environ(git_environ: dict[str, str]) -> dict[str, str]:
    """The api container's environment as these tests model it: this machine's PATH, a home of its own, and the owner key
    env_file puts there."""
    return {"PATH": os.environ["PATH"], "HOME": git_environ["HOME"], KEY_NAME: TEST_OWNER_KEY}


@pytest.fixture
def start_control_plane() -> Iterator[Callable[[Path, Mapping[str, str]], ControlPlaneServers]]:
    started: list[ControlPlaneServers] = []

    def start(project: Path, environ: Mapping[str, str]) -> ControlPlaneServers:
        started.append(ControlPlaneServers(project, environ))
        started[-1].wait_until_serving()
        return started[-1]

    yield start
    for servers in started:
        servers.stop()
