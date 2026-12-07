"""Runs the harness command as a project runs it, in a project laid out as install leaves one, and reads back everything
one run can change: its exit code and two streams, each memory file whose bytes changed, and each memory commit it made.

The expected outcomes are plain text under `pinned/`, captured once from the release this suite protects. Nothing here
writes them, so a later change can alter a pin only by a hand edit that shows in review.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shlex
import shutil
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from harness_control_plane.memory.rectag import own_tag_of
from harness_control_plane.owner.forms import AnswerAction, VerdictAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, ENV_FILE_NAME, KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import CliRunner, owner_proof, owner_tokens

from helm_kit.kit_tree import WIRING_TEMPLATE_PATH, WiringTemplate, WiringTree, parse_wiring_template
from helm_kit.memory_seed import IGNORE_FILE, IGNORED_IN_MEMORY
from helm_kit.project_settings_file import (
    DEFAULT_COMPACTION_POINT_TOKENS,
    DEFAULT_SCOPE,
    AutoCompactSettings,
    ProjectSettingsFile,
)
from helm_kit.runner import CommandResult, ToolRunner, git_output
from helm_kit.wiring import ProjectWiring
from kit.tests.helm_kit_runs import (
    EXECUTABLE_MODE,
    FOLDER_MARK,
    REPOSITORY_ROOT,
    isolated_git_environ,
    make_repo,
    project_files,
    write_files,
)

# The one place the interpreter that runs a project's harness scripts is named; a move of the launcher changes it here.
PROJECT_PYTHON: tuple[str, ...] = (sys.executable, "-S")
OWNER = "human:anna"
# What the write cases name as the place a statement came from.
SOURCE = "chat 2026-01-16"
MEMORY_FOLDER = "helm-memory"
BUNDLE_FOLDERS = ("bin", "hooks")
DEFAULT_PROFILES = ("~/.claude",)
PROJECT_FILE = ".harness/project.json"
WIRED_SETTINGS_FILE = ".claude/settings.local.json"
WIRING_INDENT = 2
LOCK_FILE = ".lock"
LAUNCHER = "harness/bin/harness"
# The launcher's own shebang names this shell. Each test starts a fresh copy's launcher, and a new executable file's first
# start costs about 0.3 s on macOS; handed to the shell, the file is read instead of started.
LAUNCHER_SHELL = "sh"
PINNED = Path(__file__).resolve().parent / "pinned"
BASE_MEMORY = PINNED / "memory"
DOCTOR_MEMORY = PINNED / "doctor-memory"
DOCTOR_HISTORY = PINNED / "doctor-history.json"
OUTCOMES = PINNED / "outcomes"
# Every commit a fixture builder makes carries this date as author and committer, so history-based output is literal.
FIXTURE_COMMIT_DATE = "2026-01-20T09:00:00Z"
FIXTURE_COMMIT_MESSAGE = "fixture memory"
# What `gh` answers inside these tests: the progress view would call it only for a PR link, and none may go out.
GH_GUARD = '#!/bin/sh\necho "gh is not reachable from the harness tests" >&2\nexit 1\n'
TOOLS_FOLDER = "tools"
HOME_FOLDER = "home"
# One memory commit as a pin holds it: the author line, then the raw message.
COMMIT_FORMAT = "author: %an <%ae>%n%B%x1e"
COMMIT_SEPARATOR = "\x1e"
PINNED_COMMIT_SEPARATOR = "-- commit --\n"
SHORTEST_HASH_PREFIX = 7
LONGEST_HASH = 40
INSTANT = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?P<seconds>:\d{2})?(?P<offset>Z|\+00:00)")
MINUTE_PRECISION = "min"
SECOND_PRECISION = "sec"
DAY = re.compile(r"(?<![0-9])\d{4}-\d{2}-\d{2}(?![0-9T])")
HEX_WORD = re.compile(rf"(?<![0-9a-f])[0-9a-f]{{{SHORTEST_HASH_PREFIX},{LONGEST_HASH}}}(?![0-9a-f])")
# What one pinned case folder holds: the streams and exit code, the commits, and the memory and project files that changed.
EXIT_CODE_FILE = "exit_code"
STDOUT_FILE = "stdout"
STDERR_FILE = "stderr"
COMMITS_FILE = "commits"
FILES_FOLDER = "files"
REMOVED_FILE = "removed"
PROJECT_FILES_FOLDER = "project"
# Where a case's root holds the project it builds, and the copy of it a case makes.
BUILT_PROJECT_FOLDER = "project"
# Bytecode a run may leave beside the harness scripts: an interpreter started with -I or -E ignores
# PYTHONDONTWRITEBYTECODE, so no snapshot holds it.
BYTECODE_FOLDER = "__pycache__"
PRE_COMMIT_HOOK = ".git/hooks/pre-commit"
# What sync-adapters copies and links: the entry file and two invented skills, so a skill added to core/ moves no pin.
ADAPTER_SOURCES = {
    "harness/ENTRY.md": "# Entry\n\nRead the memory before you write to it.\n",
    "harness/core/skills/invoice-check/SKILL.md": "---\nname: invoice-check\ndescription: Checks an invoice.\n---\n# Invoice check\n",
    "harness/core/skills/refund-check/SKILL.md": "---\nname: refund-check\ndescription: Checks a refund.\n---\n# Refund check\n",
}
# The doctor fixture's findings that live outside git: an adapter copy edited by hand, settings that switch the hooks
# off, and a memory file nobody committed.
DOCTOR_WORKING_TREE = {
    "AGENTS.md": "# Entry, edited by hand\n",
    ".claude/settings.json": '{"disableAllHooks": true}\n',
    f"{MEMORY_FOLDER}/notes.md": "an uncommitted note\n",
}


def copy_bundle(project: Path, folders: Sequence[str] = BUNDLE_FOLDERS) -> None:
    """This repository's own harness scripts as a project's `harness/`: each script finds its project from where it stands."""
    for folder in folders:
        shutil.copytree(REPOSITORY_ROOT / folder, project / "harness" / folder, ignore=shutil.ignore_patterns(BYTECODE_FOLDER))


def release_wiring_template() -> WiringTemplate:
    return parse_wiring_template((REPOSITORY_ROOT / WIRING_TEMPLATE_PATH).read_text(), WIRING_TEMPLATE_PATH)


def project_script(project: Path, script: str) -> list[str]:
    """A script of the project's harness copy started directly on the project interpreter, as the older tests start it."""
    return [*PROJECT_PYTHON, str(project / "harness" / "bin" / script)]


def files_of(folder: Path) -> dict[str, str]:
    """Every file under a fixture folder, by its path relative to the folder."""
    return {path.relative_to(folder).as_posix(): path.read_text() for path in sorted(folder.rglob("*")) if path.is_file()}


class RefusalCase(BaseModel):
    """A command the harness refuses, the edit that sets it up, and the refusal it prints."""

    model_config = ConfigDict(frozen=True)

    case_id: str
    words: tuple[str, ...]
    refused_line: str
    prepare: Callable[[Path], None] | None = None


class CommitStep(BaseModel):
    """One commit of a fixture memory's history: files written, then files removed, committed at `date`."""

    model_config = ConfigDict(frozen=True)

    date: str
    message: str
    files: dict[str, str] = {}
    removed: list[str] = []


def fixture_commit(memory: Path, environ: Mapping[str, str], step: CommitStep) -> None:
    runner = ToolRunner({**environ, "GIT_AUTHOR_DATE": step.date, "GIT_COMMITTER_DATE": step.date})
    if not memory.is_dir():
        memory.mkdir(parents=True)
        git_output(runner, memory, "init", "--quiet")
    write_files(memory, step.files)
    for removed in step.removed:
        (memory / removed).unlink()
    git_output(runner, memory, "add", "--all")
    git_output(runner, memory, "commit", "--quiet", "--allow-empty", "-m", step.message)


class HarnessLayout(BaseModel):
    """A project with this repository's `bin/` and `hooks/` as its `harness/`, its project file and a git memory.

    `installed` adds what an installed and used project also holds: the release's hook wiring, the memory seed's ignore
    file, a `.lock` at the memory root and in each module, and fixture commits at a fixed date. Without it a project is
    the bare layout the older harness tests were written against, file for file.
    """

    model_config = ConfigDict(frozen=True)

    profiles: tuple[str, ...] = DEFAULT_PROFILES
    installed: bool = False
    codex: bool = False

    def build(
        self, root: Path, environ: Mapping[str, str], memory_files: Mapping[str, str], history: Sequence[CommitStep] = ()
    ) -> Path:
        project = root.resolve() / BUILT_PROJECT_FOLDER
        copy_bundle(project)
        memory = project / MEMORY_FOLDER
        if not self.installed:
            bare_settings: dict[str, object] = {"schema_version": 1, "owner": OWNER, "profiles": list(self.profiles)}
            if self.codex:
                bare_settings["codex"] = True
            (project / ".harness").mkdir()
            (project / PROJECT_FILE).write_text(json.dumps(bare_settings))
            make_repo(memory, environ, memory_files)
            return project
        installed_settings = ProjectSettingsFile.for_install(
            OWNER, MEMORY_FOLDER, self.profiles, self.codex, DEFAULT_SCOPE, DEFAULT_COMPACTION_POINT_TOKENS
        )
        installed_settings.write(project)
        wire_as_installed(project)
        seeded = {IGNORE_FILE: IGNORED_IN_MEMORY, **memory_files}
        fixture_commit(memory, environ, CommitStep(date=FIXTURE_COMMIT_DATE, message=FIXTURE_COMMIT_MESSAGE, files=seeded))
        for step in history:
            fixture_commit(memory, environ, step)
        for folder in [memory, *sorted((memory / "modules").glob("*/"))]:
            (folder / LOCK_FILE).touch()
        return project


def wire_as_installed(project: Path) -> None:
    """The hook entries and values install writes for this release, from the kit's own wiring and the project file's
    defaults."""
    wiring = ProjectWiring(project, MEMORY_FOLDER, WIRED_SETTINGS_FILE, ToolRunner({}), AutoCompactSettings())
    desired = wiring.desired(WiringTree(wiring_template=release_wiring_template()))
    settings_file = project / WIRED_SETTINGS_FILE
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(json.dumps({"hooks": desired.hook_entries, **desired.values}, indent=WIRING_INDENT) + "\n")


INSTALLED = HarnessLayout(installed=True)


def base_project_at(root: Path, environ: Mapping[str, str]) -> Path:
    """The project every write and read case starts from: the base memory, laid out as install leaves one."""
    return INSTALLED.build(root, environ, files_of(BASE_MEMORY))


def doctor_project_at(root: Path, environ: Mapping[str, str]) -> Path:
    """The project holding one finding of each co-existing doctor check: its memory history committed step by step,
    then what lives outside git."""
    history = [CommitStep.model_validate(step) for step in json.loads(DOCTOR_HISTORY.read_text())]
    project = HarnessLayout(installed=True, codex=True).build(root, environ, files_of(DOCTOR_MEMORY), history)
    write_files(project, {**ADAPTER_SOURCES, **DOCTOR_WORKING_TREE})
    return project


def copied_project(source: Path, root: Path) -> Path:
    """A fresh copy of a session-built project, so no case sees another case's writes."""
    project = root.resolve() / BUILT_PROJECT_FOLDER
    shutil.copytree(source, project, symlinks=True)
    return project


def harness_tools_at(tools: Path) -> Path:
    """The tools a run finds first on PATH: a `python3` that is the suite's interpreter, a `gh` that refuses. One folder
    serves a whole session, since a script's first start is its slowest."""
    tools.mkdir(parents=True, exist_ok=True)
    for tool, text in {"python3": f'#!/bin/sh\nexec {shlex.join(PROJECT_PYTHON)} "$@"\n', "gh": GH_GUARD}.items():
        (tools / tool).write_text(text)
        (tools / tool).chmod(EXECUTABLE_MODE)
    return tools


def harness_environ(root: Path, tools: Path) -> dict[str, str]:
    """Everything one run sees: the tools folder first on PATH, an isolated home and git config, UTC, UTF-8, no bytecode
    written into the harness copy, and no HARNESS_* variable unless a test adds one."""
    home = root / HOME_FOLDER
    home.mkdir(exist_ok=True)
    git_environ = isolated_git_environ(home)
    return {
        **git_environ,
        "PATH": os.pathsep.join([str(tools), git_environ["PATH"]]),
        "TZ": "UTC",
        "PYTHONUTF8": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }


@pytest.fixture(scope="session")
def harness_tools(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return harness_tools_at(tmp_path_factory.mktemp(TOOLS_FOLDER))


@pytest.fixture(scope="session")
def base_project_source(tmp_path_factory: pytest.TempPathFactory, harness_tools: Path) -> Path:
    root = tmp_path_factory.mktemp("base-project")
    return base_project_at(root, harness_environ(root, harness_tools))


@pytest.fixture(scope="session")
def doctor_project_source(tmp_path_factory: pytest.TempPathFactory, harness_tools: Path) -> Path:
    root = tmp_path_factory.mktemp("doctor-project")
    return doctor_project_at(root, harness_environ(root, harness_tools))


@pytest.fixture
def run_environ(tmp_path: Path, harness_tools: Path) -> dict[str, str]:
    return harness_environ(tmp_path, harness_tools)


@pytest.fixture
def base_project(base_project_source: Path, tmp_path: Path) -> Path:
    return copied_project(base_project_source, tmp_path)


class RunWindow(BaseModel):
    """From just before a case's setup to just after its measured run: only an instant inside it may be masked."""

    model_config = ConfigDict(frozen=True)

    start: datetime
    end: datetime

    @classmethod
    def opened(cls) -> RunWindow:
        now = datetime.now(UTC)
        return cls(start=now, end=now)

    def closed(self) -> RunWindow:
        return self.model_copy(update={"end": datetime.now(UTC)})

    def shifted(self, days: int) -> RunWindow:
        return RunWindow(start=self.start - timedelta(days=days), end=self.end - timedelta(days=days))

    def holds_instant(self, instant: datetime, to_the_minute: bool) -> bool:
        floor = self.start.replace(second=0, microsecond=0) if to_the_minute else self.start.replace(microsecond=0)
        return floor <= instant <= self.end

    def holds_day(self, day: date) -> bool:
        return self.start.date() <= day <= self.end.date()


class Normaliser(BaseModel):
    """Turns what changes from run to run into a mark, and nothing else: the project folder, instants and days inside
    the run's window (or that window moved back by a sweep's days), and memory commit hashes by their place in history."""

    model_config = ConfigDict(frozen=True)

    project: Path
    window: RunWindow
    history: list[str]
    sweep_days: int | None = None

    def text(self, raw: str) -> str:
        replaced = raw.replace(str(self.project), "<PROJECT>")
        replaced = INSTANT.sub(self.instant_mark, replaced)
        replaced = DAY.sub(self.day_mark, replaced)
        return HEX_WORD.sub(self.commit_mark, replaced)

    def file_bytes(self, raw: bytes) -> bytes:
        try:
            return self.text(raw.decode("utf-8")).encode("utf-8")
        except UnicodeDecodeError:
            return raw

    def instant_mark(self, found: re.Match[str]) -> str:
        """The instant's value is masked and its form is kept in the mark, because a list sorted by the text of a
        timestamp reorders when the form changes."""
        instant = datetime.fromisoformat(found.group(0).replace("Z", "+00:00"))
        to_the_minute = found.group("seconds") is None
        form = f"{MINUTE_PRECISION if to_the_minute else SECOND_PRECISION},{found.group('offset')}"
        if self.window.holds_instant(instant, to_the_minute):
            return f"<NOW:{form}>"
        if self.sweep_days is not None and self.window.shifted(self.sweep_days).holds_instant(instant, to_the_minute):
            return f"<NOW-{self.sweep_days}d:{form}>"
        return found.group(0)

    def day_mark(self, found: re.Match[str]) -> str:
        day = date.fromisoformat(found.group(0))
        if self.window.holds_day(day):
            return "<TODAY>"
        if self.sweep_days is not None and self.window.shifted(self.sweep_days).holds_day(day):
            return f"<TODAY-{self.sweep_days}d>"
        return found.group(0)

    def commit_mark(self, found: re.Match[str]) -> str:
        """The place in history is kept with the printed width, which the harness chooses."""
        prefix = found.group(0)
        place = next((number for number, sha in enumerate(self.history, start=1) if sha.startswith(prefix)), None)
        return f"<commit:{place}/{len(prefix)}>" if place is not None else prefix


class RunOutcome(BaseModel):
    """One measured run, normalised: what it printed, how it exited, and what it changed in the memory and project."""

    model_config = ConfigDict(frozen=True)

    exit_code: int
    stdout: str
    stderr: str
    commits: list[str]
    changed: dict[str, bytes]
    removed: list[str]
    # None when the run did not watch the project, so a check that the project is unchanged cannot pass on a run that never looked.
    project_changed: dict[str, bytes] | None = None


class Snapshot(BaseModel):
    """Every file and link under a folder with what it holds; folders are implied by their files."""

    model_config = ConfigDict(frozen=True)

    entries: dict[str, bytes]

    @classmethod
    def of(cls, folder: Path, skipped: Sequence[str] = ()) -> Snapshot:
        held = project_files(folder) if folder.is_dir() else {}
        kept = {
            path: content
            for path, content in held.items()
            if content != FOLDER_MARK
            and BYTECODE_FOLDER not in path.split("/")
            and not any(path == skip or path.startswith(f"{skip}/") for skip in skipped)
        }
        return cls(entries=kept)

    def changed_to(self, after: Snapshot) -> dict[str, bytes]:
        return {path: content for path, content in after.entries.items() if self.entries.get(path) != content}

    def removed_in(self, after: Snapshot) -> list[str]:
        return [path for path in self.entries if path not in after.entries]


def memory_history(memory: Path, environ: Mapping[str, str]) -> list[str]:
    """Every commit of the memory, oldest first; empty when the memory is not a repository of its own."""
    if not (memory / ".git").exists():
        return []
    return git_output(ToolRunner(dict(environ)), memory, "rev-list", "--reverse", "HEAD").split()


def commits_since(memory: Path, environ: Mapping[str, str], head_before: str | None) -> list[str]:
    """Each commit after `head_before`, oldest first, as its author line and raw message."""
    if head_before is None:
        return []
    log = git_output(ToolRunner(dict(environ)), memory, "log", "--reverse", f"--format={COMMIT_FORMAT}", f"{head_before}..HEAD")
    return [entry.lstrip("\n") for entry in log.split(COMMIT_SEPARATOR) if entry.strip()]


def run_measured(
    project: Path,
    environ: Mapping[str, str],
    command: Sequence[str],
    window: RunWindow,
    sweep_days: int | None = None,
    watch_project: bool = False,
    command_environ: Mapping[str, str] | None = None,
) -> RunOutcome:
    """Run one command in the project and read back, normalised, everything it changed; `window` was opened before the
    case's setup. The reads use `environ`, so a variable or a tool given to the command alone never meets them."""
    memory = project / MEMORY_FOLDER
    before = Snapshot.of(memory)
    project_before = Snapshot.of(project, (MEMORY_FOLDER,)) if watch_project else None
    history_before = memory_history(memory, environ)
    finished: CommandResult = ToolRunner(dict(command_environ or environ)).run(command, cwd=project)
    normaliser = Normaliser(project=project.resolve(), window=window.closed(), history=memory_history(memory, environ), sweep_days=sweep_days)
    after = Snapshot.of(memory)
    project_changed = project_before.changed_to(Snapshot.of(project, (MEMORY_FOLDER,))) if project_before is not None else None
    head_before = history_before[-1] if history_before else None
    return RunOutcome(
        exit_code=finished.exit_code,
        stdout=normaliser.text(finished.stdout),
        stderr=normaliser.text(finished.stderr),
        commits=[normaliser.text(commit) for commit in commits_since(memory, environ, head_before)],
        changed={path: normaliser.file_bytes(content) for path, content in before.changed_to(after).items()},
        removed=before.removed_in(after),
        project_changed=None if project_changed is None else {path: normaliser.file_bytes(content) for path, content in project_changed.items()},
    )


def harness_command(project: Path, words: Sequence[str]) -> list[str]:
    """`harness <words>` as the project's own launcher runs it, the interpreter chosen by the launcher."""
    return [LAUNCHER_SHELL, str(project / LAUNCHER), *words]


def run_harness(
    project: Path,
    environ: Mapping[str, str],
    words: Sequence[str],
    window: RunWindow,
    sweep_days: int | None = None,
    watch_project: bool = False,
) -> RunOutcome:
    """`harness <words>` through the project's own launcher, as a person or a session in the project runs it."""
    return run_measured(project, environ, harness_command(project, words), window, sweep_days, watch_project)


def run_setup(project: Path, environ: Mapping[str, str], words: Sequence[str]) -> CommandResult:
    """A harness call a case makes before its measured run; it must succeed, or the case is testing its own setup."""
    finished = ToolRunner(dict(environ)).run(harness_command(project, words), cwd=project)
    assert finished.exit_code == 0, f"setup {list(words)} failed: {finished}"
    return finished


class HarnessCase(BaseModel):
    """One pinned case: setup calls made inside its window, then the measured call."""

    model_config = ConfigDict(frozen=True)

    case_id: str
    words: tuple[str, ...]
    setup: tuple[tuple[str, ...], ...] = ()
    sweep_days: int | None = None
    watch_project: bool = False


def run_case(
    case: HarnessCase, project: Path, environ: Mapping[str, str], prepare: Callable[[Path], None] | None = None
) -> RunOutcome:
    window = RunWindow.opened()
    if prepare is not None:
        prepare(project)
    for words in case.setup:
        run_setup(project, environ, words)
    return run_harness(project, environ, case.words, window, case.sweep_days, case.watch_project)


def pinned_files(folder: Path) -> dict[str, bytes]:
    if not folder.is_dir():
        return {}
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*")) if path.is_file()}


def optional_text(path: Path) -> str:
    return path.read_text() if path.is_file() else ""


def read_pin(case_dir: Path) -> RunOutcome:
    """The pinned outcome; a missing folder fails the case, since nothing in the suite may write one."""
    if not (case_dir / EXIT_CODE_FILE).is_file():
        pytest.fail(f"no pinned outcome at {case_dir}: capture it from the protected release and read it before committing")
    return RunOutcome(
        exit_code=int((case_dir / EXIT_CODE_FILE).read_text()),
        stdout=(case_dir / STDOUT_FILE).read_text(),
        stderr=(case_dir / STDERR_FILE).read_text(),
        commits=[commit for commit in optional_text(case_dir / COMMITS_FILE).split(PINNED_COMMIT_SEPARATOR) if commit],
        changed=pinned_files(case_dir / FILES_FOLDER),
        removed=optional_text(case_dir / REMOVED_FILE).splitlines(),
        project_changed=pinned_files(case_dir / PROJECT_FILES_FOLDER),
    )


def assert_pinned(outcome: RunOutcome, case_dir: Path) -> None:
    """Compare component by component, so a failure names what differs: a stream, the exit code, a commit or a file."""
    pin = read_pin(case_dir)
    assert outcome.stdout == pin.stdout, f"stdout differs from {case_dir}/{STDOUT_FILE}"
    assert outcome.stderr == pin.stderr, f"stderr differs from {case_dir}/{STDERR_FILE}"
    assert outcome.exit_code == pin.exit_code, f"exit code differs from {case_dir}/{EXIT_CODE_FILE}"
    assert outcome.commits == pin.commits, f"commits differ from {case_dir}/{COMMITS_FILE}"
    assert sorted(outcome.changed) == sorted(pin.changed), f"the changed memory files differ from {case_dir}/{FILES_FOLDER}"
    for path, content in pin.changed.items():
        assert outcome.changed[path] == content, f"memory file {path} differs from {case_dir}/{FILES_FOLDER}/{path}"
    assert outcome.removed == pin.removed, f"the removed memory files differ from {case_dir}/{REMOVED_FILE}"
    assert (outcome.project_changed or {}) == pin.project_changed, f"the project files differ from {case_dir}/{PROJECT_FILES_FOLDER}"


def install_pre_commit_hook(project: Path, script: str) -> Path:
    """A pre-commit hook in the memory repository, as a project may install one (the seed installs a secret scan)."""
    hook = project / MEMORY_FOLDER / PRE_COMMIT_HOOK
    hook.write_text(script)
    hook.chmod(EXECUTABLE_MODE)
    return hook


def assert_unchanged(outcome: RunOutcome) -> None:
    """A run that must write nothing: no memory byte, no commit and no project file changed. The run must have watched the
    project (`watch_project=True`), or the project half of this check would pass without looking."""
    assert (outcome.changed, outcome.removed, outcome.commits, outcome.project_changed) == ({}, [], [], {}), outcome


# ---------------------------------------------------------------- the owner path, driven as the Control Plane drives it

OWNER_PROOF_NAME = "HARNESS_OWNER_PROOF"
OWNER_KEY_LENGTH = 64
SPY_FOLDER = "spy"
SPY_LOG = "git-spy.log"
# A git that writes only whether either secret reached it, never a value, and then runs the real git.
GIT_SPY = (
    '#!/bin/sh\nif [ -n "${{{key}+x}}${{{proof}+x}}" ]; then echo seen; else echo "not seen"; fi >> {log}\n'
    'exec {git} "$@"\n'
)
JSON_FLAG = "--json"
# What the pane's own environment holds that would reach outside the test: replaced, and nothing else changed.
ISOLATED_NAMES = ("PATH", "HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "TZ")


class ThrowawayKey(BaseModel):
    """An owner key made for one test, never read from the machine; its repr hides it, so no failure message, log or
    parametrize id can carry it."""

    model_config = ConfigDict(frozen=True)

    text: SecretStr

    @classmethod
    def made(cls, length: int = OWNER_KEY_LENGTH) -> ThrowawayKey:
        return cls(text=SecretStr(secrets.token_hex(OWNER_KEY_LENGTH)[:length]))

    def owner_key(self) -> OwnerKey:
        return OwnerKey(self.text.get_secret_value().encode("utf-8"))

    def env_line(self) -> str:
        return f"{KEY_NAME}={self.text.get_secret_value()}\n"

    def __repr__(self) -> str:
        return "ThrowawayKey(<hidden>)"


OPEN_QUESTION = "inbox/helm/Q-billing-0001.md"


def answer_action(project: Path, mode: str = "approve", words: str = "", question: str = OPEN_QUESTION, rec_tag: str | None = None) -> AnswerAction:
    """The owner's answer as the page sends it, bound to the tag the page shows unless a test names another."""
    return AnswerAction(
        kind="answer", question_id=Path(question).stem, mode=mode,
        rec_tag=rec_tag or own_tag(project, "question", question), words=words,
    )


def write_env_file(project: Path, text: str) -> None:
    (project / ENV_FILE_NAME).write_text(text)


def own_tag(project: Path, kind: str, relative: str) -> str:
    """The rec tag the page shows for a record: the pane's own reading of the raw file."""
    return own_tag_of(kind, (project / MEMORY_FOLDER / relative).read_text(encoding="utf-8", errors="replace"))


class OwnerLaunch(BaseModel):
    """What the Control Plane starts for one owner call: its argument list and its environment."""

    model_config = ConfigDict(frozen=True)

    argv: list[str]
    # Holds the proof and, in a test that adds it, the key: kept out of the repr, so a failure report never prints them.
    environ: dict[str, str] = Field(repr=False)


def owner_launch(
    project: Path,
    environ: Mapping[str, str],
    action: AnswerAction | VerdictAction,
    key: ThrowawayKey,
    dry_run: bool = False,
    as_json: bool = True,
    proof: str | None = None,
    extra_words: Sequence[str] = (),
) -> OwnerLaunch:
    """The pane's own argv and environment for `action`, with a proof made by the pane's own functions now, unless a
    test names the proof; only the names in ISOLATED_NAMES are taken from the test's environment."""
    runner = CliRunner(key.owner_key(), project / MEMORY_FOLDER, project / "harness" / "bin" / "harness.py")
    tokens = owner_tokens(action)
    made_proof = owner_proof(key.owner_key().derive(CLI_PROOF_LABEL), tokens, time.time()) if proof is None else proof
    argv = runner.argv([*tokens, *extra_words], dry_run)
    isolated = {name: environ[name] for name in ISOLATED_NAMES if name in environ}
    return OwnerLaunch(
        argv=argv if as_json else [word for word in argv if word != JSON_FLAG],
        environ={**runner.environment(made_proof), **isolated},
    )


def keyed_launch(
    project: Path,
    environ: Mapping[str, str],
    action: AnswerAction | VerdictAction,
    key: ThrowawayKey | None = None,
    **launch_options: Any,
) -> OwnerLaunch:
    """`owner_launch` for a project whose `.env` holds a key: the one the test hands in, or a new one made for this call."""
    key = key or ThrowawayKey.made()
    write_env_file(project, key.env_line())
    return owner_launch(project, environ, action, key, **launch_options)


def with_git_spy(launch: OwnerLaunch, root: Path) -> OwnerLaunch:
    """The same launch with a git first on its PATH that logs, per call, whether either secret reached it."""
    spy_folder = root / SPY_FOLDER
    spy_folder.mkdir(exist_ok=True)
    log = root / SPY_LOG
    log.touch()
    real_git = shutil.which("git", path=launch.environ["PATH"])
    spy = spy_folder / "git"
    spy.write_text(GIT_SPY.format(key=KEY_NAME, proof=OWNER_PROOF_NAME, log=shlex.quote(str(log)), git=shlex.quote(str(real_git))))
    spy.chmod(EXECUTABLE_MODE)
    path = os.pathsep.join([str(spy_folder), launch.environ["PATH"]])
    return launch.model_copy(update={"environ": {**launch.environ, "PATH": path}})


def git_spy_log(root: Path) -> list[str]:
    return (root / SPY_LOG).read_text().splitlines()


def run_owner(project: Path, environ: Mapping[str, str], launch: OwnerLaunch, window: RunWindow, watch_project: bool = False) -> RunOutcome:
    return run_measured(project, environ, launch.argv, window, watch_project=watch_project, command_environ=launch.environ)
