"""Helpers the kit's tests share: a command run through `cli.main`, and git repositories made through the kit's Runner.

The commands under test clone, check out and sync releases, so the fixture builds real ones: a kit repository whose
annotated tags name commits that real uv has locked, with a stand-in only for the release's own harness command.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import NamedTuple, TextIO

import pytest

from helm_kit.cli import main
from helm_kit.report import Report
from helm_kit.runner import CommandResult, Runner, ToolRunner, git_output

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
# What a test copies of this repository to make a `harness/` that runs: the launcher and scripts, the hooks,
# `harness_core`, which the command imports, and `helm_kit`, which the hooks' settings reader imports.
HARNESS_FOLDERS = ("bin", "hooks", "src", "kit/helm_kit")
# This checkout's own front-end packages, which a developer and CI install with `npm ci --ignore-scripts`.
FRONT_END_PACKAGES = REPOSITORY_ROOT / "control_plane" / "web" / "node_modules"
FRONT_END_MARKER = "front_end"
FRONT_END_TOOLS = ("node", "npm")  # what a front_end test runs
VITE_ENTRY = "vite/bin/vite.js"
NODE_NOT_ON_PATH = (
    "node or npm is not on PATH; install Node.js in the range control_plane/web/package.json states as engines.node, "
    "for example: brew install node"
)
FRONT_END_PACKAGES_MISSING = (
    "the front end's packages are missing; run: cd control_plane/web && npm ci --ignore-scripts"
)

FIRST_RELEASE = "v2026.01.01.1"
NEXT_RELEASE = "v2026.01.01.2"
THIRD_RELEASE = "v2026.01.01.3"
# The version the default release's seed STANDARD.md names. Chosen by hand, not read from this repository's own seed,
# so a constant held in the kit cannot satisfy a test; "3.10" also shows a version is kept as text, not read as 3.1.
SEED_STANDARD_VERSION = "3.10"
SEED_STANDARD = f'---\nschema_version: "{SEED_STANDARD_VERSION}"\nstatus: approved\n---\n# STANDARD 1\n'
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
RULES_FILE = Path(".claude", "rules", "helm-kit.md")
# What a test release ships as Helm's rules, and what a later one ships when its words changed.
RULES_TEXT = "# Rules\n\nThe test release's one rule.\n"
CHANGED_RULES_TEXT = "# Rules\n\nThe next release's rule.\n"
INSTALL_OPTIONS = ("--profile", "~/.claude-test", "--owner", "human:anna", "--scope", "local")
# The last line of a completed install and of a completed upgrade to a newer release.
CHAT_LINE = (
    "the Control Plane has a chat with Claude: open a question, escalation or decision there and press Start in the "
    "Chat panel; it uses your Claude plan only between Start and Finish"
)
# The refusals of the two inputs install cannot default, written out by hand.
OWNER_NEEDED = "helm-kit install needs --owner human:<name>: the person who owns the project's decisions"
NO_SCOPE = (
    "helm-kit install needs --scope local|project: which settings file registers the Helm plugin. --scope local "
    "writes .claude/settings.local.json, this machine only; git does not track the file. --scope project writes "
    ".claude/settings.json, committed with the project, so everyone who clones it gets Helm. install asks when it "
    "has a terminal, and this run has none, so it stopped before writing anything"
)
# The empty Stop event is there so the install record shows that an event with no groups reaches nothing.
RELEASE_HOOKS = {"SessionStart": [{"hooks": [{"type": "command", "command": "echo helm-start"}]}], "Stop": []}
# What a release that ships the auto-compact gate adds to its template: the one PreCompact group the unit wires.
GATE_COMMAND = 'python3 "$CLAUDE_PROJECT_DIR"/harness/hooks/compaction_gate.py'
GATE_GROUP = {"matcher": "auto", "hooks": [{"type": "command", "command": GATE_COMMAND}]}
AUTO_COMPACT_UNIT = {"hooks": {"PreCompact": [GATE_GROUP]}}
# What a test release asks about: two of the shipped rules, so every install, upgrade and uninstall test carries some.
ASK_RULES = ("Bash(sh -*)", "Bash(eval *)")
DENY_RULES = ("Bash(*launch*codes*)",)
TEMPLATE_INDENT = 2
PLUGIN_MANIFEST = '{"name": "helm"}\n'
HARNESS_COMMAND = "bin/harness"
EXECUTABLE_MODE = 0o755
# What uv leaves as `harness/.venv/bin/python`, seen from outside: something that starts and runs the suite's
# interpreter.
RUNS_SUITE_PYTHON = f'#!/bin/sh\nexec "{sys.executable}" "$@"\n'
HARNESS_STAND_IN = """#!/bin/sh
# A stand-in for the harness command, answering only what the kit asks of it; B27 crosses the real one. Like the real
# one it runs on the release's own environment, so it answers nothing when harness/.venv cannot start. Only `doctor`
# runs the interpreter.
python="$(dirname "$0")/../.venv/bin/python"
if [ ! -x "$python" ]; then
  echo "refused: $python is missing or cannot be started" >&2
  exit 1
fi
case "$1" in
doctor) "$python" -c 'import sys; print(sys.argv[1] + " problem(s)")' {doctor_problems} ;;
sync-adapters) : > "$CLAUDE_PROJECT_DIR/AGENTS.md" ;;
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
RELEASE_GITIGNORE = ".venv/\n"
RELEASE_TAG_MESSAGE = "release {tag}"
UV_SYNC = ("uv", "sync")
# uv 0.13.3's own answer to a command in a project whose release or whose owner's uv.toml names a range it is outside.
UV_OUTSIDE_RANGE = CommandResult(
    2,
    "",
    "error: Required uv version `>=99` does not match the running version `0.13.3`. "
    "Update `uv` by running `uv self update`.\n",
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


class ExcludeFileIsAFolder(ToolRunner):
    """git names the project's own folder where the exclude file should be, so the last write of the hooks step cannot
    open it, after the settings file and the install record were written."""

    def run(self, command, *arguments, **options):
        if "info/exclude" in [str(word) for word in command]:
            return CommandResult(0, ".\n", "")
        return super().run(command, *arguments, **options)


def copy_harness(project: Path, extra: Sequence[str | Path] = ()) -> None:
    """This repository's HARNESS_FOLDERS, and any `extra` folders, copied into `project`'s `harness/`; a folder already
    there is filled in, not refused."""
    for folder in (*HARNESS_FOLDERS, *extra):
        shutil.copytree(
            REPOSITORY_ROOT / folder,
            project / "harness" / folder,
            ignore=shutil.ignore_patterns("__pycache__"),
            dirs_exist_ok=True,
        )


@pytest.fixture(autouse=True)
def front_end_prerequisites(request: pytest.FixtureRequest) -> None:
    """A `front_end` test fails, never skips, when what it runs is missing: a skipped one would read as a pass."""
    if request.node.get_closest_marker(FRONT_END_MARKER) is None:
        return
    if any(shutil.which(tool) is None for tool in FRONT_END_TOOLS):
        pytest.fail(NODE_NOT_ON_PATH)
    if not (FRONT_END_PACKAGES / VITE_ENTRY).is_file():
        pytest.fail(FRONT_END_PACKAGES_MISSING)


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
    standard: str = SEED_STANDARD,
    hooks: Mapping[str, list[object]] = RELEASE_HOOKS,
    auto_compact: Mapping[str, object] | None = None,
    ask_rules: Sequence[str] = ASK_RULES,
    deny_rules: Sequence[str] = DENY_RULES,
    rules: str | None = RULES_TEXT,
) -> dict[str, str]:
    """The files a release needs for install to take it: the plugin's two manifests, the wiring template, a memory seed,
    the harness command, and a Python project with no dependency, so uv locks and syncs it offline.
    `auto_compact` is the template's auto-compact unit, for a release that ships the gate; empty `ask_rules` makes a
    release that wires none of that list; `deny_rules` likewise. `rules=None` is a release cut before the rules file
    existed."""
    template = {
        "hooks": hooks,
        **({} if auto_compact is None else {"auto_compact": auto_compact}),
        **({"ask_rules": list(ask_rules)} if ask_rules else {}),
        **({"deny_rules": list(deny_rules)} if deny_rules else {}),
    }
    return {
        ".claude-plugin/plugin.json": PLUGIN_MANIFEST,
        ".claude-plugin/marketplace.json": PLUGIN_MANIFEST,
        "kit/wiring.template.json": json.dumps(template, indent=TEMPLATE_INDENT) + "\n",
        "kit/memory-seed/STANDARD.md": standard,
        HARNESS_COMMAND: HARNESS_STAND_IN.format(doctor_problems=doctor_problems),
        "pyproject.toml": RELEASE_PYPROJECT,
        ".gitignore": RELEASE_GITIGNORE,
        **({} if rules is None else {"core/rules/helm-kit.md": rules}),
    }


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


def stand_on_release(project: Path, kit: Path, environ: Mapping[str, str], files: Mapping[str, str], tag: str) -> str:
    """Tags `files` as `tag` and leaves the project standing on it as an older helm-kit would have: checked out in
    `harness/` and written into the install record, with no upgrade run. Returns the release's commit."""
    commit = tag_release(kit, environ, files, tag)
    runner = ToolRunner(dict(environ))
    git_output(runner, project / "harness", "fetch", "--quiet", "--tags", str(kit))
    git_output(runner, project / "harness", "checkout", "--quiet", commit)
    record_file = project / ".harness" / "install.json"
    record = json.loads(record_file.read_text())
    record["installed_tag"], record["installed_commit"] = tag, commit
    record_file.write_text(json.dumps(record, indent=2) + "\n")
    return commit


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

    The Control Plane's tests run the tree as it is, uncommitted edits included; B27 installs from `HEAD`.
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
\"\"\"A stand-in for uv in the test that installs this repository: the project's real environment takes a network to
build, so uv sync answers success without building it, leaving a `.venv/bin/python` that runs the suite's
interpreter so the release's launcher can start; anything else goes to the real uv. It does NOT prove that a project's
real environment holds the release's packages.
\"\"\"
import os, sys
from pathlib import Path

arguments = sys.argv[1:]
if arguments[:1] == ["sync"]:
    python = Path(".venv/bin/python")
    python.parent.mkdir(parents=True, exist_ok=True)
    # It runs the suite's own environment because the release's CLI needs its packages, and a real sync needs the network.
    if not os.path.lexists(python):  # never written through a link to another interpreter
        python.write_text({runs_suite_python!r})
        python.chmod({executable_mode})
    sys.exit(0)
os.execv({real_uv!r}, [{real_uv!r}, *arguments])
"""


def stand_in_uv(folder: Path, real_uv: str) -> Path:
    """`folder / "uv"`, the script above; `real_uv` is the uv everything else is passed to. Returns `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    script = folder / "uv"
    script.write_text(STAND_IN_UV.format(executable=sys.executable, real_uv=real_uv, runs_suite_python=RUNS_SUITE_PYTHON, executable_mode=EXECUTABLE_MODE))
    script.chmod(EXECUTABLE_MODE)
    return folder

