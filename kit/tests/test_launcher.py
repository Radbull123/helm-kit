"""The launcher, started as a real process in a temporary clone, because what it does happens before any module is read.

Each test copies `helm-kit` and the package into `<tmp>/clone` and starts that copy, never the repository's own file:
helm-kit refuses inside a Claude Code session, and the launcher decides which interpreter runs the tool. The
environments are real ones made with `python -m venv --without-pip`, or links to the environment running the suite.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import NamedTuple

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE, REPOSITORY_ROOT

LAUNCHER = "helm-kit"
PACKAGE = Path("kit") / "helm_kit"
ENVIRONMENT = ".venv"
# The environment running the suite, linked into a clone instead of the repository's own `.venv`.
SUITE_ENVIRONMENT = Path(sys.prefix)
RELAUNCH_MARKER = "HELM_KIT_RELAUNCHED"
EXIT_REFUSED = 2
OLD_ENVIRONMENT_FILE = "home = /usr/bin\nversion_info = 3.9\n"
OLD_PYTHON_REFUSAL = "helm-kit needs Python 3.12 or newer; this is 3.9"
MISSING = "which is missing or has no bin/python that can be started"
NO_LIBRARIES = "which cannot import pydantic"
NO_VERSION = "whose pyvenv.cfg names no Python version"
USAGE = "usage: helm-kit"
# A module of the package that the launcher imports, so a clone without it must show a traceback, not a refusal.
MISSING_MODULE = "report"
RESTARTED_ONCE_PARTS = (
    "is not running on this clone's own Python environment",
    f"although {RELAUNCH_MARKER} says",
    "unset",
)
CURRENT_VERSION_FILE = "home = /usr/bin\nversion_info = 3.12\n"
EXIT_RUNAWAY = 99
# An environment whose python starts some other Python, so the launcher never lands in the environment. It records
# each start, and stops a launcher that restarts again and again: a second start leaves a mark, a third exits at once.
# Only builtins of /bin/sh, so it behaves the same where /bin/sh is dash.
RUNAWAY_STOP = """#!/bin/sh
echo started >> "{starts}"
if [ -e "{second}" ]; then exit {runaway}; fi
if [ -e "{first}" ]; then : > "{second}"; fi
: > "{first}"
exec "{python}" "$@"
"""
# Loaded by every interpreter the test starts, and run at exit only by the one that ends up running the tool: a restart
# replaces the first process without running its exit handlers.
OBSERVER = """import atexit, os, sys

atexit.register(lambda: sys.stderr.write("marker=%s\\n" % os.environ.get("{marker}")))
""".format(marker=RELAUNCH_MARKER)
OBSERVER_FOLDER = "observer"


class Started(NamedTuple):
    result: CommandResult
    clone: Path
    files_before: list[str]


def make_clone(tmp_path: Path) -> Path:
    clone = tmp_path / "clone"
    clone.mkdir()
    shutil.copy2(REPOSITORY_ROOT / LAUNCHER, clone / LAUNCHER)
    shutil.copytree(REPOSITORY_ROOT / PACKAGE, clone / PACKAGE, ignore=shutil.ignore_patterns("__pycache__"))
    return clone.resolve()


def make_bare_environment(tmp_path: Path, folder: Path) -> Path:
    """An environment with no packages: its interpreter runs, but cannot import pydantic."""
    made = ToolRunner({"PATH": os.environ["PATH"], "HOME": str(tmp_path)}).run(
        [sys.executable, "-m", "venv", "--without-pip", str(folder)]
    )
    assert made.ok, made.stderr
    return folder / "bin" / "python"


def link_environment(clone: Path) -> None:
    (clone / ENVIRONMENT).symlink_to(SUITE_ENVIRONMENT)


def link_interpreter_alone(clone: Path) -> None:
    """A `bin/python` that runs, in a folder that is not an environment: it has no pyvenv.cfg."""
    (clone / ENVIRONMENT / "bin").mkdir(parents=True)
    (clone / ENVIRONMENT / "bin" / "python").symlink_to(sys.executable)


def files_of(clone: Path) -> list[str]:
    return sorted(str(path.relative_to(clone)) for path in clone.rglob("*") if ENVIRONMENT not in path.parts)


def start(tmp_path: Path, clone: Path, python: Path | str, **extra: str) -> CommandResult:
    runner = ToolRunner({"PATH": os.environ["PATH"], "HOME": str(tmp_path), **extra})
    return runner.run([str(python), str(clone / LAUNCHER), "--help"])


def build_none(tmp_path: Path, clone: Path) -> None:
    """Nothing: the clone has no environment."""


def build_bare(tmp_path: Path, clone: Path) -> None:
    make_bare_environment(tmp_path, clone / ENVIRONMENT)


def build_without_pyvenv(tmp_path: Path, clone: Path) -> None:
    link_interpreter_alone(clone)


def build_old_libraries(tmp_path: Path, clone: Path) -> None:
    """A pydantic without the names the tool imports, as an environment synced before a raised floor has."""
    make_bare_environment(tmp_path, clone / ENVIRONMENT)
    package = next((clone / ENVIRONMENT / "lib").glob("python*/site-packages")) / "pydantic"
    package.mkdir()
    (package / "__init__.py").write_text("")


@pytest.mark.parametrize(
    ("build", "problem"),
    [
        (build_none, MISSING),
        (build_bare, NO_LIBRARIES),
        (build_without_pyvenv, NO_VERSION),
        (build_old_libraries, NO_LIBRARIES),
    ],
    ids=["no-environment", "no-libraries", "no-pyvenv-cfg", "old-libraries"],
)
def test_launcher__when_its_environment_is_missing_or_unreadable__then_refused_naming_the_sync(
    tmp_path, build, problem
):
    clone = make_clone(tmp_path)
    build(tmp_path, clone)
    before = files_of(clone)

    ran = start(tmp_path, clone, sys.executable)

    assert ran.exit_code == EXIT_REFUSED
    assert ran.stdout == ""
    assert problem in ran.stderr
    assert f"uv sync --group dev --project {clone}" in ran.stderr
    assert files_of(clone) == before


@pytest.mark.parametrize("starter", ["suite", "other", "clone"])
def test_launcher__when_its_environment_stands__then_it_runs_the_tool_whatever_started_it(tmp_path, starter):
    clone = make_clone(tmp_path)
    link_environment(clone)
    python = {
        "suite": sys.executable,
        "other": make_bare_environment(tmp_path, tmp_path / "other"),
        "clone": clone / ENVIRONMENT / "bin" / "python",
    }[starter]

    ran = start(tmp_path, clone, python)

    assert ran.exit_code == 0, ran.stderr
    assert ran.stdout.startswith(USAGE)


def test_launcher__when_its_environment_is_an_older_python__then_todays_version_refusal(tmp_path):
    clone = make_clone(tmp_path)
    link_interpreter_alone(clone)
    (clone / ENVIRONMENT / "pyvenv.cfg").write_text(OLD_ENVIRONMENT_FILE)

    ran = start(tmp_path, clone, sys.executable)

    assert (ran.exit_code, ran.stderr.strip()) == (1, OLD_PYTHON_REFUSAL)
    assert ran.stdout == ""


def test_launcher__when_it_restarted_into_its_environment__then_the_tool_runs_without_the_marker(tmp_path):
    clone = make_clone(tmp_path)
    link_environment(clone)
    other = make_bare_environment(tmp_path, tmp_path / "other")
    (tmp_path / OBSERVER_FOLDER).mkdir()
    (tmp_path / OBSERVER_FOLDER / "sitecustomize.py").write_text(OBSERVER)

    ran = start(tmp_path, clone, other, PYTHONPATH=str(tmp_path / OBSERVER_FOLDER))

    assert ran.exit_code == 0
    assert ran.stdout.startswith(USAGE)
    assert ran.stderr.endswith("marker=None\n")


def marker_set_by_the_shell(tmp_path: Path, clone: Path) -> tuple[Path | str, dict[str, str]]:
    link_environment(clone)
    return make_bare_environment(tmp_path, tmp_path / "other"), {RELAUNCH_MARKER: "1"}


def environment_python_starts_another_python(tmp_path: Path, clone: Path) -> tuple[Path | str, dict[str, str]]:
    """No marker from outside: the launcher's own marker has to be what stops the second restart."""
    (clone / ENVIRONMENT / "bin").mkdir(parents=True)
    (clone / ENVIRONMENT / "pyvenv.cfg").write_text(CURRENT_VERSION_FILE)
    wrapper = clone / ENVIRONMENT / "bin" / "python"
    wrapper.write_text(
        RUNAWAY_STOP.format(
            starts=tmp_path / "starts",
            first=tmp_path / "first",
            second=tmp_path / "second",
            runaway=EXIT_RUNAWAY,
            python=sys.executable,
        )
    )
    wrapper.chmod(EXECUTABLE_MODE)
    return sys.executable, {}


@pytest.mark.parametrize(
    ("build", "starts"),
    [(marker_set_by_the_shell, 0), (environment_python_starts_another_python, 1)],
    ids=["marker-from-the-shell", "environment-python-lands-elsewhere"],
)
def test_launcher__when_it_was_already_restarted__then_it_refuses_instead_of_restarting_again(
    tmp_path, build, starts
):
    clone = make_clone(tmp_path)
    python, extra = build(tmp_path, clone)

    ran = start(tmp_path, clone, python, **extra)

    assert ran.exit_code == EXIT_REFUSED
    assert ran.stdout == ""
    assert all(part in ran.stderr for part in RESTARTED_ONCE_PARTS)
    assert f"uv sync --group dev --project {clone}" in ran.stderr
    recorded = tmp_path / "starts"
    assert (len(recorded.read_text().splitlines()) if recorded.exists() else 0) == starts


def test_launcher__when_the_tool_itself_lacks_a_module__then_the_error_is_shown_as_it_is(tmp_path):
    clone = make_clone(tmp_path)
    link_environment(clone)
    (clone / PACKAGE / f"{MISSING_MODULE}.py").unlink()

    ran = start(tmp_path, clone, sys.executable)

    assert ran.exit_code == 1
    assert ran.stdout == ""
    assert f"ModuleNotFoundError: No module named 'helm_kit.{MISSING_MODULE}'" in ran.stderr
    assert "uv sync" not in ran.stderr
