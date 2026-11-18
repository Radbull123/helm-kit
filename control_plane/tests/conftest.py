import functools
import os
import shutil
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from control_plane.tests.control_plane_runs import (
    MEMORY_FILES,
    MEMORY_FOLDER,
    TEST_OWNER_KEY,
    HarnessWeb,
    control_plane_project,
)
from control_plane.tests.list_memory import list_memory_locations
from control_plane.tests.read_memory import READ_MEMORY_FILES, read_memory_locations
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.owner.keys import KEY_NAME
from kit.tests.helm_kit_runs import (
    front_end_prerequisites,  # noqa: F401 - a fixture registers by being imported
    isolated_git_environ,
    make_repo,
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
    return ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")


@pytest.fixture
def read_memory_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    return read_memory_locations(tmp_path, git_environ)


@pytest.fixture
def list_memory_project(tmp_path: Path, git_environ: dict[str, str]) -> ProjectLocations:
    return list_memory_locations(tmp_path, git_environ)


@pytest.fixture
def project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return control_plane_project(tmp_path, git_environ)


@pytest.fixture
def read_project(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    return control_plane_project(tmp_path, git_environ, memory_files=READ_MEMORY_FILES)


@pytest.fixture
def owner_environ(tmp_path: Path, git_environ: dict[str, str]) -> dict[str, str]:
    """What the owner's terminal holds: the stand-in uv first on PATH, a home of its own, and the owner key exported."""
    uv_folder = stand_in_uv(tmp_path / "uv-bin", shutil.which("uv"))
    return {"PATH": f"{uv_folder}{os.pathsep}{os.environ['PATH']}", "HOME": git_environ["HOME"], KEY_NAME: TEST_OWNER_KEY}


@pytest.fixture
def start_harness_web() -> Iterator[Callable[..., HarnessWeb]]:
    started: list[HarnessWeb] = []

    def start(project: Path, environ: Mapping[str, str], *arguments: str) -> HarnessWeb:
        started.append(HarnessWeb(project, environ, *arguments))
        return started[-1]

    yield start
    for web in started:
        web.stop()
