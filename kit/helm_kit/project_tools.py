"""The tools the kit runs inside a project: uv, for the harness's one Python environment, and the project's own
harness command."""

from __future__ import annotations

import os
import re
import shutil
import tomllib
from collections.abc import Sequence
from pathlib import Path

from helm_kit.outcome import StepFailed
from helm_kit.project_layout import HARNESS_COMMAND_PATH
from helm_kit.runner import CommandResult, Runner

ENVIRONMENT_PROJECT_FILE = "pyproject.toml"
UV_TABLE_PATH = ("tool", "uv")
DEFAULT_GROUPS_KEY = "default-groups"
UV_SYNC_COMMAND = ("uv", "sync", "--locked")
VENV_FOLDER = ".venv"
VENV_PYTHON_PATH = f"{VENV_FOLDER}/bin/python"
# Starts the interpreter and reads nothing, so it fails only when the interpreter itself cannot start.
PYTHON_STARTS_ARGUMENTS = ("-I", "-c", "")
ENVIRONMENT_STILL_UNUSABLE = "harness/.venv is still unusable"
VENV_NOT_REMOVED = (
    "{venv} could not be removed: {error}; remove it yourself (a link: remove the link, or point it at an environment "
    "that starts), then run helm-kit upgrade again"
)
# A shell that forces colour (FORCE_COLOR, CLICOLOR_FORCE) makes uv colour its prefixes, so no line starts with
# `error:` and its last line, a `hint:`, would stand in for the error. NO_COLOR beats both in uv 0.13.3.
UV_PLAIN_OUTPUT = {"NO_COLOR": "1"}
UV_ERROR_PREFIX = "error:"
UNREADABLE_PROJECT_FILE = "{path} cannot be read, so this release declares no Python environment: {error}"
NO_GROUP_LIST = (
    "{path} names no list of groups in [tool.uv] default-groups (it holds {found}), so helm-kit cannot tell which "
    "packages a project gets; the release must list them there by name"
)
NOTHING_THERE = "nothing"
SYNC_FAILED = "{command} failed in {folder}, installing the groups {groups}: {uv_error}"
NO_GROUPS = "none"
FIX_LINE_START = "\n- "
FIX_JOINER = "; "
# uv's own advice for the first two is wrong inside harness/: the lock is the release's, and `uv self update` only
# moves uv forward. For the third, uv's error line names a package or the harness's own build, and the cause is in the
# `cause:` lines the message leaves out, so the fix quotes the last, the innermost; it names no network, because
# `Failed to fetch` also comes with a 404 from an index that answered. The fragments are uv 0.13.3's wording; the
# real-uv tests go red if uv changes the first two.
LOCKED_REFUSAL_MARK = "but `--locked` was provided"
LOCKED_REFUSAL_FIX = (
    "uv found no lock that matches: this release's uv.lock is missing or disagrees with its pyproject.toml, or a uv "
    "workspace in a folder above harness/ claims it as a member",
    "do not run uv lock in harness/, whatever uv suggests, because the lock belongs to the release, and under a "
    "claiming workspace it would install the harness into that workspace's environment",
    "add exclude = [\"harness\"] to that workspace's [tool.uv.workspace], or choose another release",
)
UV_VERSION_MARK = "Required uv version"
UV_VERSION_FIX = (
    "this uv is outside the versions the release accepts, which {pyproject} names in [tool.uv] required-version",
    "install a uv in that range and run the command again; uv self update helps only when this uv is too old",
)
NETWORK_MARK = "Failed to fetch"
NETWORK_FIX = (
    "uv could not download a package the release needs: {cause}; run the command again once that download can succeed",
)
CAUSE_PREFIX = "cause:"
DOCTOR_PROBLEM_COUNT = re.compile(r"^(\d+) problem\(s\)$", re.MULTILINE)
CODEX_ADAPTER_ARGUMENTS = ("sync-adapters", "--codex-only")


def uv_error_line(result: CommandResult) -> str:
    """uv's own first error line, else the last line the tool said: uv's last lines are `hint:` lines, and its advice
    there is wrong inside `harness/`."""
    lines = result.stderr.splitlines()
    return next((line.strip() for line in lines if line.startswith(UV_ERROR_PREFIX)), result.detail)


def uv_failure(result: CommandResult, pyproject: Path) -> str:
    """What a failed uv says: its own error line, then the kit's fix where uv's advice would mislead or its cause is
    in a line left out.

    uv's `hint:` lines never reach the message, because the one that matters, run `uv lock` after a refused lock, is
    wrong inside the project's harness folder.
    """
    error_line = uv_error_line(result)
    fixes: tuple[str, ...] = ()
    if LOCKED_REFUSAL_MARK in result.stderr:
        fixes = LOCKED_REFUSAL_FIX
    elif UV_VERSION_MARK in result.stderr:
        fixes = tuple(fix.format(pyproject=pyproject) for fix in UV_VERSION_FIX)
    elif NETWORK_MARK in result.stderr:
        causes = [line.lstrip() for line in result.stderr.splitlines() if line.lstrip().startswith(CAUSE_PREFIX)]
        cause = causes[-1].removeprefix(CAUSE_PREFIX).lstrip() if causes else error_line
        fixes = tuple(fix.format(cause=cause) for fix in NETWORK_FIX)
    return error_line.removesuffix(".") + fix_lines(fixes)


def fix_lines(fixes: Sequence[str]) -> str:
    """The kit's fixes, each on a line of its own after the tool's error line."""
    return "".join(FIX_LINE_START + fix for fix in fixes)


def failure_on_one_line(failure: str) -> str:
    """A failure's fix lines joined into its sentence, for a note that quotes the failure inside its own."""
    return failure.replace(FIX_LINE_START, FIX_JOINER)


def declared_groups(project_text: str, origin: str) -> tuple[str, ...]:
    """The names a release's `pyproject.toml` lists in [tool.uv] default-groups, in its order.

    It takes text, so the kit reads a release the same way from a tag's tree before writing and from the folder
    after, and refuses a release that names no list in one sentence from either place.
    """
    try:
        document = tomllib.loads(project_text)
    except tomllib.TOMLDecodeError as error:
        raise StepFailed(UNREADABLE_PROJECT_FILE.format(path=origin, error=error)) from error
    table = document
    for key in UV_TABLE_PATH:
        child = table.get(key)
        table = child if isinstance(child, dict) else {}
    listed = table.get(DEFAULT_GROUPS_KEY)
    if not isinstance(listed, list) or not all(isinstance(name, str) for name in listed):
        found = NOTHING_THERE if listed is None else repr(listed)
        raise StepFailed(NO_GROUP_LIST.format(path=origin, found=found))
    return tuple(listed)


def removal_failure(folder: Path) -> str | None:
    """Removes `folder` and returns None, also when it is already gone; otherwise the reason it stays.

    rmtree refuses a link with a bare message in `args` and no system reason in `strerror`.
    """
    try:
        shutil.rmtree(folder)
    except FileNotFoundError:
        return None
    except OSError as error:
        return error.strerror or error.args[0]
    return None


class HarnessEnvironment:
    """The one Python environment of a project, `harness/.venv`, made from the release's own project files.

    Which dependency groups it holds is the release's `default-groups`, so the kit names no group. A release without
    that list is stopped before uv runs: uv's own default would be the `dev` group, or, with no `pyproject.toml`
    here, a walk up into the host project.
    """

    def __init__(self, harness_dir: Path, runner: Runner) -> None:
        self.folder = harness_dir
        self.project_file = harness_dir / ENVIRONMENT_PROJECT_FILE
        self.venv = harness_dir / VENV_FOLDER
        self.python = harness_dir / VENV_PYTHON_PATH
        self.runner = runner

    def groups(self) -> tuple[str, ...]:
        """The names the release lists in [tool.uv] default-groups, in its order; no list, no environment."""
        try:
            text = self.project_file.read_text()
        except OSError as error:
            raise StepFailed(
                UNREADABLE_PROJECT_FILE.format(path=self.project_file, error=error.strerror)
            ) from error
        except UnicodeDecodeError as error:
            raise StepFailed(UNREADABLE_PROJECT_FILE.format(path=self.project_file, error=error)) from error
        return declared_groups(text, str(self.project_file))

    def sync(self) -> tuple[str, ...]:
        """Installs exactly the locked packages of the listed groups and returns them; a release that gives no list
        never reaches uv."""
        groups = self.groups()
        synced = self.runner.run(UV_SYNC_COMMAND, cwd=self.folder, extra_environ=UV_PLAIN_OUTPUT)
        if not synced.ok:
            raise StepFailed(
                SYNC_FAILED.format(
                    command=" ".join(UV_SYNC_COMMAND),
                    folder=self.folder,
                    groups=", ".join(groups) or NO_GROUPS,
                    uv_error=uv_failure(synced, self.project_file),
                )
            )
        return groups

    def is_unusable(self) -> bool:
        """True when `.venv/bin/python` is not an executable file (missing, or a link whose base Python is gone) or
        does not start. `uv sync --check` cannot say: it exits 0 in all three cases."""
        if not (self.python.is_file() and os.access(self.python, os.X_OK)):
            return True
        return not self.runner.run([str(self.python), *PYTHON_STARTS_ARGUMENTS], inherit=False).ok

    def rebuild(self) -> tuple[str, ...]:
        """Takes `.venv` away and syncs it again, and returns the groups installed.

        uv recreates a missing environment, or one whose python is a dangling link, but fails on an interpreter that is
        there and does not start, so the folder goes first. A `.venv` that is a live link is not removed: the step fails
        naming it. A dangling link is left as it is, and uv's own error fails the step.
        """
        try:
            reason = removal_failure(self.venv)
            if reason:
                raise StepFailed(VENV_NOT_REMOVED.format(venv=self.venv, error=reason))
            return self.sync()
        except StepFailed as failure:
            raise StepFailed(f"{failure}; {ENVIRONMENT_STILL_UNUSABLE}") from failure


class HarnessCli:
    """The project's own copy of the harness command, pointed at the project's own memory. It runs in a fresh
    environment, so no variable of the owner's shell points it at another memory or folder."""

    def __init__(self, project: Path, harness_dir: Path, memory_root: Path, runner: Runner) -> None:
        self.project = project
        self.command = harness_dir / HARNESS_COMMAND_PATH
        self.environ = {
            "CLAUDE_PROJECT_DIR": str(project),
            "HARNESS_MEMORY_ROOT": str(memory_root),
        }
        self.runner = runner

    def doctor_problem_count(self) -> int:
        checked = self.runner.run(
            [str(self.command), "doctor"], cwd=self.project, extra_environ=self.environ, inherit=False
        )
        counted = DOCTOR_PROBLEM_COUNT.search(checked.stdout)
        if counted is None:
            raise StepFailed(f"harness doctor gave no problem count: {checked.detail}")
        return int(counted.group(1))

    def sync_codex_adapter(self) -> None:
        synced = self.runner.run(
            [str(self.command), *CODEX_ADAPTER_ARGUMENTS], cwd=self.project, extra_environ=self.environ, inherit=False
        )
        if not synced.ok:
            raise StepFailed(f"harness {' '.join(CODEX_ADAPTER_ARGUMENTS)} failed: {synced.detail}")
