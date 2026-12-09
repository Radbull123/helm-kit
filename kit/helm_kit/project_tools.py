"""The tools the kit runs inside a project: uv, for the harness's one Python environment, npm, for the Control Plane's
front end, and the project's own harness command."""

from __future__ import annotations

import os
import re
import shlex
import shutil
import tomllib
from collections.abc import Mapping, Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict, ValidationError

from helm_kit.node_range import NPM_CI_COMMAND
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
# The control plane question judges the environment the packages step built, so uv must not sync one of its own first.
UV_NO_SYNC = {"UV_NO_SYNC": "1"}
# What chooses the environment uv builds and runs in, and so what the question must share with the sync: the project
# environment and the Python (`UV_PROJECT_ENVIRONMENT`, `UV_PYTHON`) and the caches (`UV_CACHE_DIR`, and the XDG folders
# uv falls back to), all `UV_` names but the XDG ones. `XDG_CONFIG_HOME` is already kept by a fresh environment.
UV_SETTING_PREFIX = re.compile("UV_")
UV_XDG_NAMES = frozenset({"XDG_CACHE_HOME", "XDG_DATA_HOME"})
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
PANE_QUESTION_ARGUMENTS = ("web", "check")
PANE_ANSWER = re.compile(r"^control plane: (can serve|cannot serve: (.+))$", re.MULTILINE)
PANE_NO_ANSWER = "harness web check gave no answer: {detail}"
FRONT_END_FOLDER = "control_plane/web"
FRONT_END_LOCK = "package-lock.json"
# npm's own record of what it installed, written by every `npm ci`.
INSTALLED_PACKAGES_FILE = "node_modules/.package-lock.json"
NODE_MODULES = "node_modules"
INSTALLED_PACKAGE_PREFIX = "node_modules/"
NPM_PLAIN_OUTPUT = {"NO_COLOR": "1"}
NPM_ERROR_PREFIX = "npm error"
# What npm reads from the shell to reach a registry: the proxies it honours, in either case, and its own settings,
# `npm_config_*` in any ASCII case. Nothing else of the owner's shell reaches npm.
NPM_PROXY_NAMES = frozenset({"HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy"})
NPM_SETTING_PREFIX = re.compile("npm_config_", re.IGNORECASE | re.ASCII)
NPM_CI_FAILED = "the Control Plane's front end could not be installed: npm ci failed in {web}: {npm_error}"
# npm 11 prints every failed registry download as `npm error … request to <url> failed`, behind a label that varies
# with the cause: `network` for a name that does not resolve, `FetchError:` for a refused connection, none offline.
NPM_DOWNLOAD_FAILURE = re.compile(r"^npm error .*request to \S+ failed", re.MULTILINE)
NPM_DOWNLOAD_FIX = "run the command again once npm can download the packages the release's lock names"
# ENOTCACHED: npm's offline setting, from the shell or an .npmrc, keeps npm to its cache, and would on a second run too.
NPM_NOT_CACHED = re.compile(r"^npm error code ENOTCACHED$", re.MULTILINE)
NPM_NOT_CACHED_FIX = (
    f"turn off npm's offline setting (npm_config_offline in the shell, offline=true in an .npmrc), or {NPM_DOWNLOAD_FIX}"
)
FRONT_END_INSTALLED = f"{{count}} package(s) from {FRONT_END_FOLDER}/{FRONT_END_LOCK}"
NODE_MODULES_NOT_REMOVED = (
    "this release has no front end, but {folder} could not be removed: {error}; "
    "remove it with: rm -rf {folder_in_command}"
)
NO_FRONT_END = "none: this release has no front end"
UNREADABLE_INSTALLED_PACKAGES = (
    "{path} is not the record npm 7 or newer writes after npm ci, so helm-kit cannot tell what it installed; run the "
    "command again with npm 7 or newer"
)


def settings_of(environ: Mapping[str, str], names: frozenset[str], prefix: re.Pattern[str]) -> dict[str, str]:
    """The variables of `environ` that are one of `names` or start with `prefix`, and nothing else of it."""
    return {name: value for name, value in environ.items() if name in names or prefix.match(name)}


def uv_settings(environ: Mapping[str, str]) -> dict[str, str]:
    """The uv variables of `environ` and nothing else of it.

    A tool run in a fresh environment must never pick up the caller's repository or memory, but the question that
    checks what `uv sync` built has to be run as the sync was: the sync took the caller's whole environment, so a
    `UV_PROJECT_ENVIRONMENT` or a `UV_PYTHON` there decided where the environment is and which Python it holds, and a
    question that cannot see them makes uv remove that environment and build another.
    """
    return settings_of(environ, UV_XDG_NAMES, UV_SETTING_PREFIX)


def npm_settings(environ: Mapping[str, str]) -> dict[str, str]:
    """The proxy and npm variables of `environ` and nothing else of it, so a shell's registry setup reaches npm."""
    return settings_of(environ, NPM_PROXY_NAMES, NPM_SETTING_PREFIX)


def first_line_starting(result: CommandResult, prefix: str) -> str:
    """The tool's first stderr line that starts with `prefix`, else the last line the tool said."""
    lines = result.stderr.splitlines()
    return next((line.strip() for line in lines if line.startswith(prefix)), result.detail)


def uv_error_line(result: CommandResult) -> str:
    """uv's own first error line, else the last line the tool said.

    Two messages quote uv's line, the packages step's and the control plane's, and they must quote the same one: uv's
    last lines are `hint:` lines, and its advice there is wrong inside `harness/`.
    """
    return first_line_starting(result, UV_ERROR_PREFIX)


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
        naming it, as for `node_modules`. A dangling link is left as it is, and uv's own error fails the step.
        """
        try:
            reason = removal_failure(self.venv)
            if reason:
                raise StepFailed(VENV_NOT_REMOVED.format(venv=self.venv, error=reason))
            return self.sync()
        except StepFailed as failure:
            raise StepFailed(f"{failure}; {ENVIRONMENT_STILL_UNUSABLE}") from failure


class InstalledPackages(BaseModel):
    """The one key of npm's record of an install the kit reads: the paths it installed, each under `node_modules/`."""

    model_config = ConfigDict(frozen=True, extra="ignore")

    packages: dict[str, object] = {}


class FrontEndPackages:
    """The Control Plane's front-end packages, `harness/control_plane/web/node_modules`, made equal to the release's lock.

    npm runs in a fresh environment that keeps only npm's own settings from the owner's shell, so no other variable,
    the Control Plane's owner key among them, reaches it; a release with no lock gets no `node_modules`, so a move
    away from a front end leaves nothing behind.
    """

    def __init__(self, harness_dir: Path, runner: Runner, caller_environ: Mapping[str, str]) -> None:
        self.folder = harness_dir / FRONT_END_FOLDER
        self.lock_file = self.folder / FRONT_END_LOCK
        self.node_modules = self.folder / NODE_MODULES
        self.runner = runner
        self.npm_environ = {**npm_settings(caller_environ), **NPM_PLAIN_OUTPUT}

    def is_missing(self) -> bool:
        """A lock and nothing at `node_modules`: the one state an upgrade at the installed release repairs.

        A link, a dangling link or a partial folder counts as present, so it is never replaced.
        """
        return self.lock_file.is_file() and not os.path.lexists(self.node_modules)

    def sync(self) -> str:
        if not self.lock_file.is_file():
            self._remove_node_modules()
            return NO_FRONT_END
        installed = self.runner.run(NPM_CI_COMMAND, cwd=self.folder, extra_environ=self.npm_environ, inherit=False)
        if not installed.ok:
            raise StepFailed(NPM_CI_FAILED.format(web=self.folder, npm_error=npm_failure(installed)))
        return FRONT_END_INSTALLED.format(count=self._installed_count())

    def _remove_node_modules(self) -> None:
        """An older release's .gitignore may not ignore node_modules, so one left behind makes the next move refuse."""
        self.remove(NODE_MODULES_NOT_REMOVED)

    def remove(self, failure_message: str) -> None:
        """Takes `node_modules` away; what cannot be removed raises StepFailed carrying `failure_message`.

        The message may use `{folder}`, `{folder_in_command}` (shell-quoted) and `{error}`.
        """
        reason = removal_failure(self.node_modules)
        if reason:
            # The command is pasted into a shell, so its path is quoted; the sentence keeps the plain path.
            raise StepFailed(
                failure_message.format(
                    folder=self.node_modules, folder_in_command=shlex.quote(str(self.node_modules)), error=reason
                )
            )

    def _installed_count(self) -> int:
        record_file = self.folder / INSTALLED_PACKAGES_FILE
        try:
            record = InstalledPackages.model_validate_json(record_file.read_bytes())
        except FileNotFoundError:
            return 0
        except ValidationError as error:
            raise StepFailed(UNREADABLE_INSTALLED_PACKAGES.format(path=record_file)) from error
        return sum(name.startswith(INSTALLED_PACKAGE_PREFIX) for name in record.packages)


def npm_failure(result: CommandResult) -> str:
    """npm's first `npm error` line, which names the code, then the kit's fix when a download failed; npm's later
    lines are the detail and the log's path."""
    if NPM_NOT_CACHED.search(result.stderr):
        fixes = (NPM_NOT_CACHED_FIX,)
    elif NPM_DOWNLOAD_FAILURE.search(result.stderr):
        fixes = (NPM_DOWNLOAD_FIX,)
    else:
        fixes = ()
    return first_line_starting(result, NPM_ERROR_PREFIX) + fix_lines(fixes)


class HarnessCli:
    """The project's own copy of the harness command, pointed at the project's own memory.

    It runs in a fresh environment, so no variable of the owner's shell points it at another memory or folder; only
    the owner's uv variables are passed on, to the one command that goes through uv.
    """

    def __init__(
        self, project: Path, harness_dir: Path, memory_root: Path, runner: Runner, caller_environ: Mapping[str, str]
    ) -> None:
        self.project = project
        self.command = harness_dir / HARNESS_COMMAND_PATH
        self.environ = {
            "CLAUDE_PROJECT_DIR": str(project),
            "HARNESS_MEMORY_ROOT": str(memory_root),
        }
        self.uv_environ = uv_settings(caller_environ)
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

    def pane_problem(self) -> str | None:
        """Why the control plane cannot serve this project, or None when it can.

        The bundle prints one answer line, but a uv that cannot build the environment, or a launcher that cannot find
        the question's module, prints none, and that is also a pane that cannot serve; the reason is then the last
        line the tool said, or uv's own error line.
        """
        asked = self.runner.run(
            [str(self.command), *PANE_QUESTION_ARGUMENTS],
            cwd=self.project,
            extra_environ={**self.uv_environ, **self.environ, **UV_PLAIN_OUTPUT, **UV_NO_SYNC},
            inherit=False,
        )
        answer = PANE_ANSWER.search(asked.stdout)
        if answer is not None and answer.group(2):
            return answer.group(2)
        if answer is not None and asked.ok:
            return None
        return PANE_NO_ANSWER.format(detail=uv_error_line(asked))
