"""Helpers the kit's tests share: a command run through `cli.main`, and git repositories made through the kit's Runner.

The commands under test clone, check out and sync releases, so the fixture builds real ones: a kit repository whose
annotated tags name commits that real uv has locked, with a stand-in only for the release's own harness command.
"""

from __future__ import annotations

import abc
import io
import json
import os
import shlex
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple, TextIO

import pytest

from helm_kit.cli import main
from helm_kit.preflight import NODE_TOOLS
from helm_kit.project_tools import FRONT_END_FOLDER, INSTALLED_PACKAGES_FILE, NODE_MODULES
from helm_kit.report import Report
from helm_kit.runner import CommandResult, Runner, ToolRunner, git_output

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# This checkout's own front-end packages, which a developer and CI install with `npm ci --ignore-scripts`.
FRONT_END_PACKAGES = REPOSITORY_ROOT / "control_plane" / "web" / "node_modules"
FRONT_END_MARKER = "front_end"
VITE_ENTRY = "vite/bin/vite.js"
NODE_NOT_ON_PATH = (
    "node or npm is not on PATH; install Node.js in the range control_plane/web/package.json states as engines.node, "
    "for example: brew install node"
)
FRONT_END_PACKAGES_MISSING = (
    "the front end's packages are missing; run: cd control_plane/web && npm ci --ignore-scripts"
)
DOCKER_MARKER = "docker"
DOCKER_COMPOSE_MISSING = (
    "docker compose v2 is not available; install Docker Desktop (https://docs.docker.com/desktop/) or Docker Engine "
    "with the compose plugin"
)
DOCKER_DAEMON_DOWN = "the docker daemon does not answer; start Docker Desktop or the docker service"
DOCKER_CONFIG = "DOCKER_CONFIG"
# The Docker CLI's own selection of its config, host, context and TLS, passed on as the machine sets it.
DOCKER_SELECTION = (DOCKER_CONFIG, "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY")

FIRST_RELEASE = "v2026.01.01.1"
NEXT_RELEASE = "v2026.01.01.2"
THIRD_RELEASE = "v2026.01.01.3"
TEST_GIT_CONFIG = """[user]
\tname = helm-kit tests
\temail = tests@example.invalid
[commit]
\tgpgSign = false
[tag]
\tgpgSign = false
[init]
\tdefaultBranch = main
[maintenance]
\tauto = false
[gc]
\tauto = 0
"""
INSTALL_OPTIONS = ("--profile", "~/.claude-test", "--owner", "human:anna", "--scope", "local")
# The empty Stop event is there so the install record shows that an event with no groups reaches nothing.
RELEASE_HOOKS = {"SessionStart": [{"hooks": [{"type": "command", "command": "echo helm-start"}]}], "Stop": []}
# What a release that ships the auto-compact gate adds to its template: the one PreCompact group the unit wires.
GATE_COMMAND = 'python3 "$CLAUDE_PROJECT_DIR"/harness/hooks/compaction_gate.py'
GATE_GROUP = {"matcher": "auto", "hooks": [{"type": "command", "command": GATE_COMMAND}]}
AUTO_COMPACT_UNIT = {"hooks": {"PreCompact": [GATE_GROUP]}}
TEMPLATE_INDENT = 2
PLUGIN_MANIFEST = '{"name": "helm"}\n'
HARNESS_COMMAND = "bin/harness"
PANE_QUESTION_FILE = "control_plane/src/harness_control_plane/serve_check.py"
EXECUTABLE_MODE = 0o755
HARNESS_STAND_IN = """#!/bin/sh
# A stand-in for the harness command, answering only what the kit asks of it; B27 crosses the real one.
case "$1" in
doctor) echo "{doctor_problems} problem(s)" ;;
sync-adapters) : > "$CLAUDE_PROJECT_DIR/AGENTS.md" ;;
web)
  if [ "$2" != check ]; then echo "the stand-in harness does not answer web $2" >&2; exit 2; fi
  if [ -e "$CLAUDE_PROJECT_DIR/pane-says-nothing" ]; then
    echo "error: the stand-in was told to say nothing" >&2
    exit 1
  fi
  if [ {pane_serves} = yes ] && [ ! -e "$CLAUDE_PROJECT_DIR/pane-cannot-serve" ]; then
    echo "control plane: can serve"
  else
    echo "control plane: cannot serve: the stand-in was told it cannot"
    exit 1
  fi ;;
*) echo "the stand-in harness does not answer $1" >&2; exit 2 ;;
esac
"""
# A release declares itself a uv workspace root, as this repository's pyproject.toml does, so that no uv workspace of a
# host project can take its copy in harness/ as a member.
WORKSPACE_TABLE = "\n[tool.uv.workspace]\n"
RELEASE_PYPROJECT = """[project]
name = "release"
version = "0.0.0"
requires-python = ">=3.12"
dependencies = []

[tool.uv]
default-groups = ["pane"]

[dependency-groups]
pane = []
""" + WORKSPACE_TABLE
RELEASE_GITIGNORE = ".venv/\nnode_modules/\n"
RELEASE_TAG_MESSAGE = "release {tag}"
UV_SYNC = ("uv", "sync")
# uv 0.13.3's own answer to a command in a project whose release or whose owner's uv.toml names a range it is outside.
UV_OUTSIDE_RANGE = CommandResult(
    2,
    "",
    "error: Required uv version `>=99` does not match the running version `0.13.3`. "
    "Update `uv` by running `uv self update`.\n",
)
# What install finds as Node when a test is not `front_end`: a node inside the release's range that answers only
# `--version`, and an npm that runs nothing, so no kit test that is not `front_end` needs the machine's Node.
STAND_IN_NODE_VERSION = "22.12.0"
STAND_IN_NODE = (
    '#!/bin/sh\nif [ "$1" = --version ]; then echo v'
    + STAND_IN_NODE_VERSION
    + '; exit 0; fi\necho "the stand-in node answers only --version" >&2\nexit 1\n'
)
STAND_IN_NPM = '#!/bin/sh\necho "the stand-in npm runs nothing: $*" >&2\nexit 1\n'
# What install finds as docker when a test is not `docker`: it answers only the compose plugin's version, so no kit test
# needs Docker on the machine.
DOCKER_STAND_IN = (
    '#!/bin/sh\nif [ "$1" = compose ] && [ "$2" = version ]; then echo "Docker Compose version v2.40.0"; exit 0; fi\n'
    'echo "the stand-in docker answers only compose version" >&2\nexit 1\n'
)
DOCKER_COMPOSE_QUESTION = ("docker", "compose", "version")
COMPOSE_FILE = "control_plane/compose.yaml"
COMPOSE_FILE_STUB = "services: {}\n"  # the kit only asks whether the release carries the file
# A node that answers its version and an npm that refuses everything, each logging its start, so a test can see what the
# kit started.
LOGGING_NODE = (
    '#!/bin/sh\necho "node $*" >> {log}\nif [ "$1" = --version ]; then echo v' + STAND_IN_NODE_VERSION + "; exit 0; fi\nexit 1\n"
)
LOGGING_NPM = '#!/bin/sh\necho "npm $*" >> {log}\nexit 1\n'
# The Node range Vite 8 states, which the release's front end inherits.
VITE_ENGINES = "^20.19.0 || >=22.12.0"
FRONT_END_MANIFEST_FILE = f"{FRONT_END_FOLDER}/package.json"
NODE_VERSION_QUESTION = ("node", "--version")
# A release front end whose two packages are folders of its own, one a dependency and one a devDependency, so npm locks
# and installs them with no network and a dropped --omit=dev shows.
DEFAULT_FRONT_END_PACKAGE = "local-thing"
DEV_FRONT_END_PACKAGE = "local-dev-tool"
# The runtime package's install script, which leaves its marker only if npm runs package scripts.
POSTINSTALL_MARKER = "postinstall-ran"
RUNTIME_PACKAGE_SCRIPTS = {"postinstall": f"node -e \"require('fs').writeFileSync('{POSTINSTALL_MARKER}', '')\""}


def front_end_files(package: str = DEFAULT_FRONT_END_PACKAGE) -> dict[str, str]:
    """A release front end whose dependency is the folder `package` and whose devDependency is a second folder."""
    return {
        FRONT_END_MANIFEST_FILE: json.dumps(
            {
                "name": "release-web",
                "private": True,
                "engines": {"node": VITE_ENGINES},
                "dependencies": {package: f"file:vendor/{package}"},
                "devDependencies": {DEV_FRONT_END_PACKAGE: f"file:vendor/{DEV_FRONT_END_PACKAGE}"},
            }
        )
        + "\n",
        f"{FRONT_END_FOLDER}/vendor/{package}/package.json": json.dumps(
            {"name": package, "version": "1.0.0", "scripts": RUNTIME_PACKAGE_SCRIPTS}
        )
        + "\n",
        f"{FRONT_END_FOLDER}/vendor/{DEV_FRONT_END_PACKAGE}/package.json": json.dumps({"name": DEV_FRONT_END_PACKAGE, "version": "1.0.0"})
        + "\n",
        ".gitignore": ".venv/\nnode_modules/\n",
    }


NPM_LOCK_COMMAND = ("npm", "install", "--package-lock-only", "--ignore-scripts", "--offline", "--no-audit", "--no-fund")
NPM_CI = ("npm", "ci")
# npm 11.20's answers to the kit's `npm ci` (--prefer-offline) when a package is not cached and the registry's name
# does not resolve, or its port refuses the connection; the first lines npm prints, the URL made the registry's and
# the refused address and npm's stack left as placeholders.
NPM_CI_NO_DNS = CommandResult(
    1,
    "",
    "npm error code ENOTFOUND\nnpm error syscall getaddrinfo\nnpm error errno ENOTFOUND\nnpm error network request "
    "to https://registry.npmjs.org/vite/-/vite-8.3.5.tgz failed, reason: getaddrinfo ENOTFOUND registry.npmjs.org\n"
    "npm error network This is a problem related to network connectivity.\n",
)
NPM_CI_CONNECTION_REFUSED = CommandResult(
    1,
    "",
    "npm error code ECONNREFUSED\nnpm error syscall connect\nnpm error errno ECONNREFUSED\nnpm error FetchError: "
    "request to https://registry.npmjs.org/vite/-/vite-8.3.5.tgz failed, reason: connect ECONNREFUSED "
    "<address>:<port>\nnpm error     at <npm's stack>\n",
)
# npm 11's answer when its offline setting, from the shell or an .npmrc, keeps it to a cache that lacks a package.
NPM_CI_NOT_CACHED = CommandResult(
    1,
    "",
    "npm error code ENOTCACHED\nnpm error request to https://registry.npmjs.org/vite failed: cache mode is "
    "'only-if-cached' but no cached response is available.\n",
)
# npm 11's answer to `npm ci` when the lock disagrees with package.json; no download failed.
NPM_CI_OUT_OF_SYNC = CommandResult(
    1,
    "",
    "npm error code EUSAGE\nnpm error\nnpm error `npm ci` can only install packages when your package.json and "
    "package-lock.json or npm-shrinkwrap.json are in sync. Please update your lock file with `npm install` before "
    "continuing.\n",
)
OWN_GIT_FOLDER = ".git"
# Install writes its block into the host repository's exclude file, so that one file of `.git/` is compared too.
KEPT_GIT_FILE = ".git/info/exclude"
FOLDER_MARK = b"<folder>"
LINK_MARK = b"<link>"


class CommandOutcome(NamedTuple):
    exit_code: int
    text: str


class TerminalStream(io.StringIO):
    """A stream that says it is a terminal, so install asks its question through `input()` as it would on one."""

    def isatty(self) -> bool:
        return True


class SyncRefused(ToolRunner):
    """Every tool runs for real but `uv sync`, which is answered as uv answers outside its range.

    The kit now refuses a uv outside the release's range before it writes, so a test needs a script to make a sync fail
    for that reason during an undo. The real uv's wording is pinned by `test_harness_environment.py`'s real-uv case.
    """

    answer = UV_OUTSIDE_RANGE

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
        stdin_text: str | None = None,
    ) -> CommandResult:
        if tuple(str(word) for word in command[: len(UV_SYNC)]) == UV_SYNC:
            return self.answer
        return super().run(command, cwd, extra_environ, inherit, echo, stdin_text)


class InterruptedAt(ToolRunner):
    """Every tool runs for real, but the `occurrence`-th command holding `words` in order is stopped as Ctrl-C stops it.

    A test can reach a cancel at any step a command takes; whatever runs after the interrupt, the undo's own commands
    included, runs for real.
    """

    def __init__(self, environ: Mapping[str, str], words: Sequence[str], occurrence: int = 1) -> None:
        super().__init__(dict(environ))
        self.words = tuple(words)
        self.occurrence = occurrence
        self.seen = 0
        self.interrupted = False

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
        stdin_text: str | None = None,
    ) -> CommandResult:
        if not self.interrupted and self._holds_the_words(command):
            self.seen += 1
            if self.seen == self.occurrence:
                self.interrupted = True
                raise KeyboardInterrupt
        return super().run(command, cwd, extra_environ, inherit, echo, stdin_text)

    def _holds_the_words(self, command: Sequence[str]) -> bool:
        remaining = iter(str(word) for word in command)
        return all(word in remaining for word in self.words)


class NodeAnswers(ToolRunner):
    """Every tool runs for real but Node's: `node --version` answers `node_version`, and either tool can be off PATH.

    The version is scripted because a test cannot choose the machine's Node; `None` hides node, and `npm_present=False`
    hides npm.
    """

    def __init__(self, environ: Mapping[str, str], node_version: str | None, npm_present: bool = True) -> None:
        super().__init__(dict(environ))
        self.node_version = node_version
        self.npm_present = npm_present

    def find(self, tool: str) -> str | None:
        if (tool == "node" and self.node_version is None) or (tool == "npm" and not self.npm_present):
            return None
        return super().find(tool)

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
        stdin_text: str | None = None,
    ) -> CommandResult:
        if tuple(str(word) for word in command) == NODE_VERSION_QUESTION:
            return CommandResult(0, f"v{self.node_version}\n", "")
        return super().run(command, cwd, extra_environ, inherit, echo, stdin_text)


class DockerAnswers(ToolRunner):
    """Every tool runs for real but Docker's: `present=False` hides docker, and `compose_works=False` answers
    `docker compose version` as a docker without the compose plugin does."""

    def __init__(self, environ: Mapping[str, str], present: bool = True, compose_works: bool = True) -> None:
        super().__init__(dict(environ))
        self.present = present
        self.compose_works = compose_works

    def find(self, tool: str) -> str | None:
        return None if tool == "docker" and not self.present else super().find(tool)

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
        stdin_text: str | None = None,
    ) -> CommandResult:
        if tuple(str(word) for word in command) == DOCKER_COMPOSE_QUESTION and not self.compose_works:
            return CommandResult(1, "", "docker: 'compose' is not a docker command.\n")
        return super().run(command, cwd, extra_environ, inherit, echo, stdin_text)


class ScriptedNpmCi(ToolRunner, abc.ABC):
    """Every tool runs for real but `npm ci`, which `answer_npm_ci` answers in the folder npm was run in."""

    @abc.abstractmethod
    def answer_npm_ci(self, web: Path) -> CommandResult: ...

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
        stdin_text: str | None = None,
    ) -> CommandResult:
        if tuple(str(word) for word in command[: len(NPM_CI)]) == NPM_CI and cwd is not None:
            return self.answer_npm_ci(cwd)
        return super().run(command, cwd, extra_environ, inherit, echo, stdin_text)


class NpmCiFails(ScriptedNpmCi):
    """`npm ci` fails with `answer`, by default as npm fails when it cannot download a package.

    A real failure would need the network to be cut, so the answer is scripted; the install of a release with a lock
    crosses the real `npm ci`.
    """

    def __init__(self, environ: Mapping[str, str], answer: CommandResult = NPM_CI_NO_DNS) -> None:
        super().__init__(dict(environ))
        self.answer = answer

    def answer_npm_ci(self, web: Path) -> CommandResult:
        return self.answer


class NpmCiLeavesRecord(ScriptedNpmCi):
    """`npm ci` succeeds and leaves `record_bytes` as npm's record of what it installed, so a test can hand the kit a
    record no real npm writes."""

    def __init__(self, environ: Mapping[str, str], record_bytes: bytes) -> None:
        super().__init__(dict(environ))
        self.record_bytes = record_bytes

    def answer_npm_ci(self, web: Path) -> CommandResult:
        record = web / INSTALLED_PACKAGES_FILE
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_bytes(self.record_bytes)
        return CommandResult(0, "", "")


LOCKED_FOLDER_MODE = 0o500  # a folder with entries in it that no unlink can empty
UNLOCKED_FOLDER_MODE = 0o700  # what a test puts back so the temporary folder can be cleaned up
UNREMOVABLE_FOLDER = "left-over"  # the folder the front-end removal meets, set to LOCKED_FOLDER_MODE


class NpmCiFailsAfterWriting(ScriptedNpmCi):
    """`npm ci` leaves part of `node_modules` and then fails as npm does with no network (`NPM_CI_NO_DNS`).

    Npm fails partway in practice, so a script that wrote nothing would leave the folder absent whether or not an undo
    ran. `unremovable` also takes the folder's write permission, so no unlink can empty it afterwards.
    """

    def __init__(self, environ: Mapping[str, str], unremovable: bool = False) -> None:
        super().__init__(dict(environ))
        self.unremovable = unremovable

    def answer_npm_ci(self, web: Path) -> CommandResult:
        partial = web / NODE_MODULES / UNREMOVABLE_FOLDER
        partial.mkdir(parents=True)
        (partial / "held").write_text("")
        if self.unremovable:
            partial.chmod(LOCKED_FOLDER_MODE)
        return NPM_CI_NO_DNS


class ExcludeFileIsAFolder(ToolRunner):
    """git names the project's own folder where the exclude file should be, so the last write of the hooks step cannot
    open it, after the settings file and the install record were written."""

    def run(self, command, *arguments, **options):
        if "info/exclude" in [str(word) for word in command]:
            return CommandResult(0, ".\n", "")
        return super().run(command, *arguments, **options)


@pytest.fixture(autouse=True)
def front_end_prerequisites(request: pytest.FixtureRequest) -> None:
    """A `front_end` test fails, never skips, when what it runs is missing: a skipped one would read as a pass."""
    if request.node.get_closest_marker(FRONT_END_MARKER) is None:
        return
    if any(shutil.which(tool) is None for tool in NODE_TOOLS):
        pytest.fail(NODE_NOT_ON_PATH)
    if not (FRONT_END_PACKAGES / VITE_ENTRY).is_file():
        pytest.fail(FRONT_END_PACKAGES_MISSING)


def require_docker_compose() -> None:
    """A `docker` test fails, never skips, without the Docker CLI and compose: a skipped one would read as a pass."""
    if not ToolRunner(dict(os.environ)).run(["docker", "compose", "version"]).ok:
        pytest.fail(DOCKER_COMPOSE_MISSING)


def require_docker_daemon() -> None:
    """A daemon that does not answer fails the test that starts containers, never skips it."""
    if not ToolRunner(dict(os.environ)).run(["docker", "info"]).ok:
        pytest.fail(DOCKER_DAEMON_DOWN)


@pytest.fixture(autouse=True)
def docker_prerequisites(request: pytest.FixtureRequest) -> None:
    """A `docker` test fails, never skips, without compose: a skipped one would read as a pass."""
    if request.node.get_closest_marker(DOCKER_MARKER) is not None:
        require_docker_compose()


@pytest.fixture
def docker_daemon() -> None:
    """The tests that start containers ask for this."""
    require_docker_daemon()


def machine_docker_selection() -> dict[str, str]:
    """Docker as the machine selects it, for a test whose own HOME hides the machine's ~/.docker, where Docker Desktop
    keeps its compose plugin and context."""
    selection = {name: os.environ[name] for name in DOCKER_SELECTION if name in os.environ}
    selection.setdefault(DOCKER_CONFIG, str(Path.home() / ".docker"))
    return selection


def run_helm_kit(
    argv: Sequence[str],
    environ: Mapping[str, str],
    kit_root: Path,
    runner: Runner | None = None,
    report: Report | None = None,
) -> CommandOutcome:
    """One command as the owner would run it. `environ` never holds CLAUDECODE, so the session refusal stays quiet."""
    lines: list[str] = []
    tools = ToolRunner(dict(environ)) if runner is None else runner
    exit_code = main(
        list(argv),
        environ=dict(environ),
        runner=tools,
        kit_root=kit_root,
        out=lines.append,
        report=report,
    )
    return CommandOutcome(exit_code, "\n".join(lines))


def install(project: Path, environ: Mapping[str, str], kit: Path, *options: str) -> CommandOutcome:
    return run_helm_kit(["install", "--project", str(project), *options], environ, kit)


def git_lines(repo: Path, environ: Mapping[str, str], *arguments: str) -> list[str]:
    return git_output(ToolRunner(dict(environ)), repo, *arguments).splitlines()


def commit_of(kit: Path, environ: Mapping[str, str], tag: str) -> str:
    """The commit a release tag names."""
    return git_lines(kit, environ, "rev-parse", f"{tag}^{{commit}}")[0]


def make_repo(folder: Path, environ: Mapping[str, str], files: Mapping[str, str]) -> Path:
    """A repository with one commit holding `files`, each a relative path and its text."""
    folder.mkdir(parents=True)
    runner = ToolRunner(dict(environ))
    git_output(runner, folder, "init", "--quiet")
    write_files(folder, files)
    git_output(runner, folder, "add", "--all")
    git_output(runner, folder, "commit", "--quiet", "-m", "first")
    return folder


def write_files(folder: Path, files: Mapping[str, str]) -> None:
    for relative_path, text in files.items():
        written = folder / relative_path
        written.parent.mkdir(parents=True, exist_ok=True)
        written.write_text(text)


def release_files(
    doctor_problems: int = 0,
    standard: str = "# STANDARD 1\n",
    hooks: Mapping[str, list[object]] = RELEASE_HOOKS,
    pane_serves: bool = True,
    auto_compact: Mapping[str, object] | None = None,
    compose: bool = True,
) -> dict[str, str]:
    """The files a release needs for install to take it: the plugin's two manifests, the wiring template, a memory seed,
    the harness command, the file that marks the control plane question as answered, a Python project with no
    dependency, so uv locks and syncs it offline, and the compose file the Control Plane runs from (`compose=False` is a
    release from before it, which starts its front end on the host). `pane_serves=False` makes the harness command say
    the pane cannot. `auto_compact` is the template's auto-compact unit, for a release that ships the gate."""
    template = {"hooks": hooks, **({} if auto_compact is None else {"auto_compact": auto_compact})}
    files = {
        ".claude-plugin/plugin.json": PLUGIN_MANIFEST,
        ".claude-plugin/marketplace.json": PLUGIN_MANIFEST,
        "kit/wiring.template.json": json.dumps(template, indent=TEMPLATE_INDENT) + "\n",
        "kit/memory-seed/STANDARD.md": standard,
        HARNESS_COMMAND: HARNESS_STAND_IN.format(
            doctor_problems=doctor_problems, pane_serves="yes" if pane_serves else "no"
        ),
        PANE_QUESTION_FILE: (
            "# The fixture's bin/harness answers the pane question; this file marks that the release has one.\n"
        ),
        "pyproject.toml": RELEASE_PYPROJECT,
        ".gitignore": RELEASE_GITIGNORE,
    }
    return {**files, COMPOSE_FILE: COMPOSE_FILE_STUB} if compose else files


def front_end_manifest(engines: object = None) -> dict[str, str]:
    """A release's front-end manifest, stating Vite's Node range unless `engines` replaces the whole `engines` value."""
    stated = {"node": VITE_ENGINES} if engines is None else engines
    manifest = {"name": "release-web", "private": True, "engines": stated}
    return {FRONT_END_MANIFEST_FILE: json.dumps(manifest) + "\n"}


def commit_and_tag(folder: Path, environ: Mapping[str, str], tag: str, message: str | None = None) -> str:
    """What is in `folder` committed (as `message`, else as the tag) and tagged as a release; returns the commit."""
    runner = ToolRunner(dict(environ))
    if not (folder / OWN_GIT_FOLDER).exists():
        git_output(runner, folder, "init", "--quiet")
    git_output(runner, folder, "add", "--all")
    git_output(runner, folder, "commit", "--quiet", "-m", tag if message is None else message)
    git_output(runner, folder, "tag", "-a", tag, "-m", RELEASE_TAG_MESSAGE.format(tag=tag))
    return git_output(runner, folder, "rev-parse", "HEAD")


def tag_release(
    kit: Path, environ: Mapping[str, str], files: Mapping[str, str], tag: str, lock: bool = True
) -> str:
    """`files` written into the kit, locked by real uv, committed and tagged; returns the tagged commit.

    `lock=False` skips uv, so a test can tag a release that has no `pyproject.toml` or no `uv.lock` once it has
    removed them from the kit's working tree."""
    kit.mkdir(parents=True, exist_ok=True)
    write_files(kit, files)
    (kit / HARNESS_COMMAND).chmod(EXECUTABLE_MODE)
    if lock:
        locked = ToolRunner(dict(environ)).run(["uv", "lock"], cwd=kit)
        assert locked.ok, locked.stderr
    return commit_and_tag(kit, environ, tag)


def tag_front_end_release(
    kit: Path, environ: Mapping[str, str], tag: str, package: str = DEFAULT_FRONT_END_PACKAGE, **release_options: object
) -> str:
    """A release whose front end depends on the folder `package` (see `front_end_files`), its `package-lock.json` made by real npm offline; returns the tagged commit."""
    kit.mkdir(parents=True, exist_ok=True)
    write_files(kit, release_files(**release_options))
    write_files(kit, front_end_files(package))
    locked = ToolRunner(dict(environ)).run(NPM_LOCK_COMMAND, cwd=kit / FRONT_END_FOLDER)
    assert locked.ok, locked.stderr
    return tag_release(kit, environ, {}, tag)


def stand_on_tag(project: Path, kit: Path, environ: Mapping[str, str], tag: str) -> str:
    """Leaves the project standing on `tag` of the kit as an older helm-kit would have: checked out in `harness/` and
    written into the install record, with no upgrade run. Returns the release's commit."""
    commit = commit_of(kit, environ, tag)
    runner = ToolRunner(dict(environ))
    git_output(runner, project / "harness", "fetch", "--quiet", "--tags", str(kit))
    git_output(runner, project / "harness", "checkout", "--quiet", commit)
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text())
    record["installed_tag"], record["installed_commit"] = tag, commit
    record_file.write_text(json.dumps(record, indent=2) + "\n")
    return commit


def stand_on_release(project: Path, kit: Path, environ: Mapping[str, str], files: Mapping[str, str], tag: str) -> str:
    """Tags `files` as `tag` and leaves the project standing on it, with no upgrade run. Returns the release's commit."""
    tag_release(kit, environ, files, tag)
    return stand_on_tag(project, kit, environ, tag)


def isolated_git_environ(home: Path) -> dict[str, str]:
    """A git that reads only this config: an identity, no signing, no background maintenance, nothing of the
    machine's own. Maintenance would rewrite a repository's `.git/objects` behind a test that compares it."""
    config = home / ".gitconfig"
    config.write_text(TEST_GIT_CONFIG)
    return {"PATH": os.environ["PATH"], "HOME": str(home), "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}


def offline_uv_variables(folder: Path) -> dict[str, str]:
    """A uv that cannot reach the network, a Python download, or the owner's cache."""
    return {
        "UV_CACHE_DIR": str(folder / "uv-cache"),
        "UV_OFFLINE": "1",
        "UV_PYTHON": sys.executable,
        "UV_PYTHON_DOWNLOADS": "never",
    }


def project_files(project: Path) -> dict[str, bytes]:
    """Every path under `project`, sorted, with what it holds: a file its bytes, a folder a mark, a link its target.

    The project's own `.git/` is left out but for its exclude file: git rewrites its other files as it pleases.
    """
    entries = {}
    for folder, folder_names, file_names in os.walk(project):
        here = Path(folder)
        if here == project and OWN_GIT_FOLDER in folder_names:
            folder_names.remove(OWN_GIT_FOLDER)
        for name in [*folder_names, *file_names]:
            entries[(here / name).relative_to(project).as_posix()] = held_by(here / name)
    if os.path.lexists(project / KEPT_GIT_FILE):
        entries[KEPT_GIT_FILE] = held_by(project / KEPT_GIT_FILE)
    return dict(sorted(entries.items()))


def held_by(path: Path) -> bytes:
    if path.is_symlink():
        return LINK_MARK + os.readlink(path).encode()
    if path.is_dir():
        return FOLDER_MARK
    return path.read_bytes()


def working_tree_copy(destination: Path, environ: Mapping[str, str]) -> Path:
    """Every file git lists in this repository, as it is on disk now, copied into `destination`.

    The pane question is tested on the tree as it is, uncommitted edits included; B27 installs from `HEAD`.
    """
    listed = ToolRunner(dict(environ)).run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=REPOSITORY_ROOT
    )
    assert listed.ok, listed.stderr
    for relative_path in filter(None, listed.stdout.split("\0")):
        source = REPOSITORY_ROOT / relative_path
        if not source.is_file():  # a deletion not yet staged
            continue
        (destination / relative_path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination / relative_path)
    return destination


STAND_IN_UV = """#!{executable}
\"\"\"A stand-in for uv in the tests that run the harness command of a copy of this repository.

It exists because the project's real environment, `harness/.venv`, takes a network to build. It answers `uv sync` with
success, and turns `uv run --project <harness> ... python ... -m <module>` into running that module from that
harness copy, with the arguments after it, on the suite's own interpreter; anything else goes to the real uv. It does NOT prove that a project's
real environment holds the pane's libraries: only a real `uv sync` proves that, and the owner's checklist covers it.
It never checks `--locked`, so a lock that disagrees with `pyproject.toml` passes. And the suite's own environment stays
on `sys.path`, with its editable install pointing at the checkout the suite runs from: a package that the copy's
`pyproject.toml` does not list is found in that checkout instead of failing. It never does what real uv does before a
run: it neither syncs nor writes into `.venv`, never builds, removes or recreates an environment, and never fails
offline for a missing package. So the environment a question runs in, which real uv picks from `UV_PROJECT_ENVIRONMENT`,
`UV_PYTHON` and the cache, is never exercised here.
When it is given a record file, it appends one line per `uv run` of a module, the values of the variables that choose
that environment as it received them, so a test can see what the kit's question was run with.
\"\"\"
import os, runpy, sys, tomllib
from pathlib import Path

RECORD = {record!r}
RECORDED_NAMES = ("UV_NO_SYNC", "UV_PROJECT_ENVIRONMENT", "XDG_CACHE_HOME")
arguments = sys.argv[1:]
if arguments[:1] == ["sync"]:
    sys.exit(0)
if arguments[:1] == ["run"] and "python" in arguments:
    if RECORD:
        with open(RECORD, "a") as record:
            record.write(" ".join("%s=%s" % (name, os.environ.get(name, "")) for name in RECORDED_NAMES) + "\\n")
    harness = Path(arguments[arguments.index("--project") + 1])
    module = arguments[arguments.index("-m") + 1]
    wheel = tomllib.loads((harness / "pyproject.toml").read_text())["tool"]["hatch"]["build"]["targets"]["wheel"]
    # `python -I` puts neither this script's folder nor PYTHONPATH on sys.path: only the packages' own roots are found.
    ignored = os.environ.get("PYTHONPATH", "").split(os.pathsep)
    sys.path[:] = [str((harness / package).parent) for package in wheel["packages"]] + [
        entry for entry in sys.path[1:] if entry not in ignored
    ]
    sys.argv = [module, *arguments[arguments.index("-m") + 2:]]
    runpy.run_module(module, run_name="__main__", alter_sys=True)
    sys.exit(0)
os.execv({real_uv!r}, [{real_uv!r}, *arguments])
"""


def stand_in_uv(folder: Path, real_uv: str, record: Path | None = None) -> Path:
    """`folder / "uv"`, the script above; `real_uv` is the uv everything else is passed to; `record` is the file it
    appends a line to for each module run, if any. Returns `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "uv"
    script.write_text(STAND_IN_UV.format(executable=sys.executable, real_uv=real_uv, record=str(record or "")))
    script.chmod(EXECUTABLE_MODE)
    return folder


LINKING_NPM = """#!/bin/sh
# Answers npm ci by linking packages already installed, because a real one downloads; passes the rest to the real npm.
if [ "$1" = ci ]; then exec ln -s {packages} node_modules; fi
exec {real_npm} "$@"
"""


RECORDING_NPM = """#!/bin/sh
# Writes the environment it was started with to a file, then runs the real npm with the same arguments.
env > {record}
exec {real_npm} "$@"
"""


def linking_npm(folder: Path, real_npm: str, packages: Path) -> Path:
    """`folder / "npm"`, the LINKING_NPM script, linking `packages` and passing everything else to `real_npm`. Returns
    `folder`."""
    return npm_script(folder, LINKING_NPM.format(packages=shlex.quote(str(packages)), real_npm=shlex.quote(real_npm)))


def recording_npm(folder: Path, real_npm: str, record: Path) -> Path:
    """`folder / "npm"`, the RECORDING_NPM script, writing its environment to `record` before it runs `real_npm`.
    Returns `folder`."""
    return npm_script(folder, RECORDING_NPM.format(record=shlex.quote(str(record)), real_npm=shlex.quote(real_npm)))


def npm_script(folder: Path, script_text: str) -> Path:
    """`script_text` written as `folder / "npm"`, executable, so a PATH that starts with `folder` runs it as npm."""
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "npm"
    script.write_text(script_text)
    script.chmod(EXECUTABLE_MODE)
    return folder


def logging_node_tools(folder: Path, log: Path) -> Path:
    """`folder` holding a node and an npm that append each start, with its arguments, to `log`. Returns `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    for tool, text in (("node", LOGGING_NODE), ("npm", LOGGING_NPM)):
        script = folder / tool
        script.write_text(text.format(log=shlex.quote(str(log))))
        script.chmod(EXECUTABLE_MODE)
    return folder
