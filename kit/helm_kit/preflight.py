"""Checks that run before the first write: tools, the project root and what already stands in the project."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from helm_kit.folders import lies_in, same_folder
from helm_kit.install_record import InstallRecord
from helm_kit.kit_repo import is_a_checkout
from helm_kit.kit_tree import KitTree, ReleaseProject
from helm_kit.memory_seed import MemorySeed
from helm_kit.module_skeleton import ModuleSeed, module_problems
from helm_kit.node_range import (
    FRONT_END_MANIFEST_PATH,
    NODE_FIX,
    NODE_WANTED_FROM_MANIFEST,
    allows,
    is_readable,
    version_of,
)
from helm_kit.outcome import Refusal
from helm_kit.pinned_python import PINNED_PYTHON, REPORT_VERSION_SCRIPT, pinned_version
from helm_kit.project_layout import (
    CODEX_AGENTS_FILE,
    CONTROL_FOLDER,
    HARNESS_FOLDER,
    INSTALL_RECORD_PATH,
    PROJECT_FILE_PATH,
)
from helm_kit.project_settings_file import ProjectSettingsFile, profile_folder
from helm_kit.project_tools import ENVIRONMENT_PROJECT_FILE, UV_ERROR_PREFIX, UV_PLAIN_OUTPUT, UV_VERSION_MARK
from helm_kit.runner import CommandResult, Runner, git
from helm_kit.wiring import ProjectWiring

# A missing tool is named before any release is read, so that fix cannot quote the range.
NODE_WANTED_BY_ANY_RELEASE = NODE_WANTED_FROM_MANIFEST.format(manifest=f"the release's {FRONT_END_MANIFEST_PATH}")
NODE_FIX_FOR_ANY_RELEASE = NODE_FIX.format(wanted=NODE_WANTED_BY_ANY_RELEASE)
TOOL_FIXES = {
    "git": "install the Xcode command line tools (xcode-select --install) or git from https://git-scm.com",
    "python3": f"install Python {pinned_version()} or newer, for example: brew install python",
    "uv": "install uv: https://docs.astral.sh/uv/getting-started/installation/",
    "jq": "install jq, for example: brew install jq (the hook commands read their input with it)",
    "docker": "install Docker Desktop (https://docs.docker.com/desktop/) or Docker Engine 28 or newer with the compose "
    "plugin (the Control Plane runs in it)",
    "node": f"{NODE_FIX_FOR_ANY_RELEASE} (the Control Plane's front end runs on it)",
    "npm": f"it comes with Node.js: {NODE_FIX_FOR_ANY_RELEASE}",
}
NODE_TOOLS = ("node", "npm")
DOCKER_TOOLS = ("docker",)
# Every report names these; node only a rollback to a release that starts its front end on the host asks about, and
# docker only a release that ships the compose file, both judged from that release's own tree.
REPORTED_TOOLS = tuple(tool for tool in TOOL_FIXES if tool not in NODE_TOOLS)
TOOLS_ANY_RELEASE_NEEDS = tuple(tool for tool in REPORTED_TOOLS if tool not in DOCKER_TOOLS)
DOCKER_COMPOSE_COMMAND = ("docker", "compose", "version")
# This and COMPOSE_MISSING copy the control plane's launch/docker.py, which the kit may not import; change both.
COMPOSE_NOTICE_PREFIX = "time="  # compose's `time=… level=warning` lines, never the error itself
COMPOSE_MISSING = (
    "docker compose is not available ({detail}); install the Docker Compose plugin: https://docs.docker.com/compose/install/"
)
NO_COMPOSE_FILE = (
    "release {tag} starts the Control Plane on the host with Node.js, which this helm-kit no longer sets up; install or "
    "upgrade to a release that runs it in Docker"
)
# Said only when the newest release is another release than the refused one, so the refusal never points at itself.
NEWEST_RELEASE_HINT = ", such as {newest}"
NODE_MODULES_GONE = (
    "release {tag} starts its front end from {folder}, which is gone, and this helm-kit no longer installs it; stay on "
    "{current}, whose Control Plane runs in Docker"
)
# These two and the question that finds them copy mount_refusals in the control plane's launch/compose.py, which the kit may
# not import; change both. The containers mount the memory folder alone, so its repository must lie wholly inside it.
MEMORY_REPOSITORY_QUESTION = ("rev-parse", "--show-toplevel", "--git-common-dir")
MEMORY_INSIDE_ANOTHER_REPOSITORY = (
    "the memory {memory} lies inside the git repository {toplevel} and is not a repository of its own, and the Control "
    "Plane's containers see only the memory folder, without that repository's git folder; make the memory a repository of its own"
)
MEMORY_GIT_FOLDER_OUTSIDE = (
    "the memory {memory} keeps its git folder at {git_folder}, outside the memory folder, and the Control Plane's containers "
    "see only the memory folder; make the memory a repository whose git folder lies inside it, such as its main checkout, "
    "not a linked worktree or a submodule"
)
READ_ONLY_TOOLS = ("git",)
SECRET_SCAN_TOOL = "gitleaks"
SECRET_SCAN_FIX = (
    "install gitleaks 8.20 or newer, for example: brew install gitleaks (every commit to the new memory runs it)"
)
SECRET_SCAN_WARNING = (
    "warning: gitleaks is not on PATH; a memory with the kit's secret scan refuses every commit until it is "
    "installed, for example: brew install gitleaks"
)
# The bare name is deliberate: the installed harness runs `exec python3`, so this asks the same PATH lookup the
# harness will make, not the interpreter helm-kit itself happens to run on.
PYTHON_VERSION_COMMAND = ("python3", "-c", REPORT_VERSION_SCRIPT)
PYTHON_VERSION = re.compile(r"(\d+)\.(\d+)")
# uv checks `required-version` before any project command, writes nothing and needs no interpreter, so asking it for
# its version in a folder that holds only the release's pyproject.toml is the cheapest question it answers about the
# range. Any other failure of the question (a broken uv.toml, UV_FROZEN, a dynamic version) is the sync's to report.
UV_VERSION_COMMAND = ("uv", "version", "--short")
UV_REFUSES_RELEASE = (
    "uv refuses release {tag}: {uv_error}; [tool.uv] required-version, in the release's pyproject.toml or in a "
    "uv.toml of yours, names the uv versions it accepts, so install a uv in that range, or, where the "
    "command takes --to, choose another release, then run the command again; uv self update helps only when this uv "
    "is too old"
)
NODE_VERSION_COMMAND = ("node", "--version")
NODE_REFUSES_RELEASE = "node on PATH is {version}; release {tag} needs node {engines}; {fix}"
RELEASE_RANGE_UNREADABLE = (
    "release {tag} states its node range as {engines}, which helm-kit cannot read; choose another release"
)
# What uv appends after its error, advice that is wrong or not enough inside a project's harness/.
UV_ADVICE_SEPARATOR = ". "
# The check knows that a path of that name stands in the project, not that the project is installed: an owner's own
# `harness/`, a file or a link by that name is refused the same way, and no install record is there to upgrade.
INSTALL_PATHS_TAKEN = (
    "{root} already has {found}, which install writes itself; an installed project is changed with upgrade or "
    "uninstall, and anything else by that name must be moved away first"
)
NOT_A_CLONE = (
    "helm-kit runs from {kit_root}, which is not the top of a helm-kit clone, so it has no releases to read; run "
    "./helm-kit inside a clone, or install the command from one with: uv tool install --editable <clone>"
)


def kit_checkout_refusals(kit_root: Path) -> list[Refusal]:
    """Why the folder this copy runs from holds no releases; checked before the command writes anything.

    A copy installed as a plain package sits in site-packages, where no clone surrounds it, and git would answer
    from whatever repository lies above.
    """
    return [] if is_a_checkout(kit_root) else [Refusal(NOT_A_CLONE.format(kit_root=kit_root))]


# A copy of ToolAnswer.detail in the control plane's launch/docker.py; change both.
def first_thing_said(result: CommandResult) -> str:
    """The first line the tool said, as `harness web` quotes it in the same sentence; the last line of a failure is
    usually advice (`Run 'docker --help'…`), not the cause."""
    said = [
        line.strip()
        for line in (result.stderr or result.stdout).splitlines()
        if line.strip() and not line.startswith(COMPOSE_NOTICE_PREFIX)
    ]
    return said[0] if said else f"exit {result.exit_code}"


class RollbackFrom(BaseModel):
    """What a rollback leaves: the release the project stands on, and the folder an older release's host launch starts from."""

    model_config = ConfigDict(frozen=True)

    current: str
    node_modules: Path


class Preflight:
    def __init__(self, runner: Runner, home: Path, kit_root: Path) -> None:
        self.runner = runner
        self.home = home.resolve()
        self.kit_root = kit_root.resolve()

    def missing_tools(self, tools: Sequence[str] = tuple(TOOL_FIXES)) -> list[Refusal]:
        """Tools that are not on PATH, and a `python3` that is too old to run the harness."""
        refusals = [
            Refusal(f"{tool} is not on PATH; {TOOL_FIXES[tool]}") for tool in tools if self.runner.find(tool) is None
        ]
        if "python3" in tools and self.runner.find("python3") is not None:
            refusals += self._old_python_refusals()
        return refusals

    def found_tools(self, tools: Sequence[str]) -> str:
        """The tools on PATH, named in the order given; `python3` with the version the harness will run on."""
        found = [tool for tool in tools if self.runner.find(tool) is not None]
        if "python3" in found:
            version, _ = self._python3_version()
            found[found.index("python3")] = f"python3 {version}" if version else "python3"
        return ", ".join(found)

    def secret_scan_warnings(self) -> list[str]:
        """Upgrade, rollback and an install onto an existing memory need no gitleaks, but the memory's commits do."""
        return [] if self.runner.find(SECRET_SCAN_TOOL) else [SECRET_SCAN_WARNING]

    def project_root_refusals(self, project: Path, profiles: Sequence[str] = ()) -> list[Refusal]:
        """Why this folder cannot become a helm-kit project."""
        if not project.is_dir():
            return [Refusal(f"{project} is not a folder")]
        root = project.resolve()
        if lies_in(self.home, root):
            return [Refusal(f"{root} is the home folder or lies above it; a project is a folder inside home")]
        # The kit repo's own root is a project like any other: Helm runs over the kit's own development. A folder
        # below it is still refused. The rule was written when a release deleted files inside the kit's own folders,
        # and that reason is gone; it stands until the owner decides whether to keep it.
        if lies_in(root, self.kit_root) and not same_folder(root, self.kit_root):
            return [Refusal(f"{root} lies inside the kit repo; only the kit repo's own root can be a project")]
        refusals = [
            Refusal(f"{root} is the Claude profile folder {profile} or lies inside it; nothing is installed there")
            for profile in profiles
            if lies_in(root, profile_folder(profile, self.home))
        ]
        refusals += [
            Refusal(f"{root} lies inside the installed project {outer_folder}")
            for outer_folder in root.parents
            if (outer_folder / PROJECT_FILE_PATH).exists() or (outer_folder / INSTALL_RECORD_PATH).exists()
        ]
        found = [f"{name}/" for name in (HARNESS_FOLDER, CONTROL_FOLDER) if os.path.lexists(root / name)]
        if found:
            refusals.append(Refusal(INSTALL_PATHS_TAKEN.format(root=root, found=" and ".join(found))))
        return refusals

    def memory_refusals(self, memory: MemorySeed, modules: Sequence[ModuleSeed]) -> list[Refusal]:
        """An existing memory must be its own git repo; module seeds and a missing gitleaks matter for a new one."""
        refusals = [Refusal(problem) for problem in module_problems(modules)]
        if not memory.exists() and self.runner.find(SECRET_SCAN_TOOL) is None:
            refusals.append(Refusal(f"{SECRET_SCAN_TOOL} is not on PATH; {SECRET_SCAN_FIX}"))
        if memory.exists():
            if not memory.is_its_own_repo():
                refusals.append(
                    Refusal(
                        f"{memory.memory_root} exists but is not the top level of its own git repo; "
                        "choose another --memory-dir, or make it a repo of its own first"
                    )
                )
            if modules:
                refusals.append(
                    Refusal(
                        f"--module seeds a new memory only; {memory.memory_root} already exists and is left as it is"
                    )
                )
        return refusals

    def uv_refusals(self, release: ReleaseProject, tag: str) -> list[Refusal]:
        """A uv outside the range the release (or a uv.toml of the owner's) accepts, found before anything is written.

        Only uv's own version mark refuses: uv is the one authority on its range, and any other failure of the question
        would refuse an install the sync accepts.
        """
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / ENVIRONMENT_PROJECT_FILE).write_text(release.text, encoding="utf-8")
            asked = self.runner.run(UV_VERSION_COMMAND, cwd=Path(folder), extra_environ=UV_PLAIN_OUTPUT)
        if asked.ok or UV_VERSION_MARK not in asked.stderr:
            return []
        error_lines = (line for line in asked.stderr.splitlines() if line.startswith(UV_ERROR_PREFIX))
        error_line = next(error_lines, asked.detail)
        uv_error = error_line.removeprefix(UV_ERROR_PREFIX).strip().split(UV_ADVICE_SEPARATOR)[0]
        return [Refusal(UV_REFUSES_RELEASE.format(tag=tag, uv_error=uv_error))]

    def node_refusals(self, engines: str | None, tag: str) -> list[Refusal]:
        """A node outside the Node range the release's front end states, found before anything is written.

        A release with no front end needs neither tool, so it gets no refusal; one with a front end gets a refusal for
        each of node and npm that is missing, and then the range check.
        """
        if engines is None:
            return []
        missing = self.missing_tools(NODE_TOOLS)
        if missing:
            return missing
        if not is_readable(engines):
            return [Refusal(RELEASE_RANGE_UNREADABLE.format(tag=tag, engines=engines))]
        reported = self.runner.run(NODE_VERSION_COMMAND)
        version = version_of(reported.stdout)
        if version and allows(engines, version):
            return []
        found = version or f"unknown ({reported.detail})"
        fix = NODE_FIX.format(wanted=engines)
        return [Refusal(NODE_REFUSES_RELEASE.format(version=found, tag=tag, engines=engines, fix=fix))]

    def docker_refusals(self) -> list[Refusal]:
        """Docker and its compose plugin, which the Control Plane runs in; the daemon is `harness web`'s to ask."""
        missing = self.missing_tools(DOCKER_TOOLS)
        if missing:
            return missing
        composed = self.runner.run(DOCKER_COMPOSE_COMMAND)
        return [] if composed.ok else [Refusal(COMPOSE_MISSING.format(detail=first_thing_said(composed)))]

    def memory_mount_refusals(self, memory_root: Path) -> list[Refusal]:
        """A memory the Control Plane's containers could not read history from, mounted alone; none for a memory still to be
        made, or one git does not answer for, which other checks name."""
        if not memory_root.is_dir():
            return []
        located = git(self.runner, memory_root, *MEMORY_REPOSITORY_QUESTION)
        if not located.ok:
            return []
        toplevel, git_folder = [(memory_root / line).resolve() for line in located.stdout.splitlines()]
        if not same_folder(toplevel, memory_root):
            return [Refusal(MEMORY_INSIDE_ANOTHER_REPOSITORY.format(memory=memory_root, toplevel=toplevel))]
        if not lies_in(git_folder, memory_root):
            return [Refusal(MEMORY_GIT_FOLDER_OUTSIDE.format(memory=memory_root, git_folder=git_folder))]
        return []

    def control_plane_refusals(
        self, tree: KitTree, tag: str, newest: str, memory_root: Path | None, rollback: RollbackFrom | None = None
    ) -> list[Refusal]:
        """What the machine must give the target release's Control Plane, judged from that release's own tree: Docker, and
        a memory it can mount alone, for one that ships the compose file; for one that starts on the host, a refusal of a
        forward move, and on a rollback the node and the `node_modules` its own launch needs."""
        if tree.has_compose_file:
            return self.docker_refusals() + ([] if memory_root is None else self.memory_mount_refusals(memory_root))
        if rollback is None:
            hint = NEWEST_RELEASE_HINT.format(newest=newest) if newest != tag else ""
            return [Refusal(NO_COMPOSE_FILE.format(tag=tag) + hint)]
        refusals = self.node_refusals(tree.front_end_engines, tag)
        if tree.front_end_engines is not None and not os.path.lexists(rollback.node_modules):
            refusals.append(
                Refusal(NODE_MODULES_GONE.format(tag=tag, folder=rollback.node_modules, current=rollback.current))
            )
        return refusals

    def check_install(
        self,
        project: Path,
        settings_file: ProjectSettingsFile,
        wiring: ProjectWiring,
        memory: MemorySeed,
        modules: Sequence[ModuleSeed],
        tree: KitTree,
        tag: str,
        newest: str,
    ) -> list[Refusal]:
        """Every reason to refuse an install, found without writing; the name clashes are all listed at once."""
        refusals = self.project_root_refusals(project, settings_file.profiles)
        if refusals:
            return refusals
        refusals = self.memory_refusals(memory, modules)
        refusals += [
            Refusal(conflict)
            for conflict in wiring.conflicts(tree, InstallRecord(project=project), settings_file.codex, at_install=True)
        ]
        if settings_file.codex and os.path.lexists(project / CODEX_AGENTS_FILE):
            refusals.append(
                Refusal(f"{project / CODEX_AGENTS_FILE} is the project's own file; --codex never overwrites it")
            )
        refusals += self.uv_refusals(tree.release_project, tag)
        # A memory that is not its own repository is memory_refusals' to name; only one that is can still be mounted wrongly.
        mounted_memory = memory.memory_root if memory.exists() and memory.is_its_own_repo() else None
        refusals += self.control_plane_refusals(tree, tag, newest, mounted_memory)
        return refusals

    def _python3_version(self) -> tuple[str | None, str]:
        """`python3`'s major.minor as the harness will see it, or None; with what the question said when it is None."""
        reported = self.runner.run(PYTHON_VERSION_COMMAND)
        version = PYTHON_VERSION.search(reported.stdout)
        return (version.group(0), "") if version else (None, reported.detail)

    def _old_python_refusals(self) -> list[Refusal]:
        version, detail = self._python3_version()
        if version and tuple(int(part) for part in version.split(".")) >= PINNED_PYTHON:
            return []
        found = version or f"unknown ({detail})"
        return [
            Refusal(
                f"python3 on PATH is {found}; the harness needs {pinned_version()} or newer; "
                f"{TOOL_FIXES['python3']}"
            )
        ]
