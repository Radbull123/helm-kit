"""The one place external tools are started, so tests can script uv and the project's harness command."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TextIO

from helm_kit.folders import same_folder
from helm_kit.outcome import StepFailed

COMMAND_NOT_FOUND_EXIT = 127
# Read what has arrived rather than waiting for a full buffer: a test runner prints one dot per test and flushes it
# without a newline, so a line-buffered reader would show nothing until the suite ended.
ECHO_CHUNK_BYTES = 4096
# The Docker CLI's own selection of its config folder, engine and TLS, passed on as the machine sets it: a Docker chosen
# by a context, a host or a config folder elsewhere than ~/.docker is still the user's Docker. No other DOCKER_* name.
DOCKER_SELECTION_NAMES = ("DOCKER_CONFIG", "DOCKER_HOST", "DOCKER_CONTEXT", "DOCKER_CERT_PATH", "DOCKER_TLS_VERIFY")
# What a fresh run keeps from the runner's environment: the basics, the variables that choose a git config (never a
# repo or a memory) and the Docker selection. Every name with one of the prefixes is kept too.
FRESH_ENVIRONMENT_NAMES = (
    "PATH",
    "HOME",
    "LANG",
    "TMPDIR",
    "GIT_CONFIG_GLOBAL",
    "GIT_CONFIG_SYSTEM",
    "GIT_CONFIG_NOSYSTEM",
    "XDG_CONFIG_HOME",
    "GIT_CONFIG_COUNT",
    *DOCKER_SELECTION_NAMES,
)
FRESH_ENVIRONMENT_PREFIXES = ("LC_", "GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")
NOT_OWN_REPOSITORY = "{folder} is not a git repository of its own ({found}), so helm-kit runs no git command in it"
SURROUNDING_REPOSITORY = "git there answers for {top}"


@dataclass(frozen=True)
class CommandResult:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0

    @property
    def detail(self) -> str:
        """What the tool said, for a failure message."""
        return (self.stderr.strip() or self.stdout.strip() or f"exit {self.exit_code}").splitlines()[-1]


class Runner(Protocol):
    def find(self, tool: str) -> str | None: ...

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
    ) -> CommandResult: ...


class ToolRunner:
    """Runs tools with one fixed environment; nothing is inherited beyond it."""

    def __init__(self, environ: Mapping[str, str] | None = None) -> None:
        self.environ = dict(os.environ if environ is None else environ)

    def find(self, tool: str) -> str | None:
        return shutil.which(tool, path=self.environ.get("PATH", ""))

    def run(
        self,
        command: Sequence[str],
        cwd: Path | None = None,
        extra_environ: Mapping[str, str] | None = None,
        inherit: bool = True,
        echo: TextIO | None = None,
        stdin_text: str | None = None,
    ) -> CommandResult:
        """With inherit=False the tool gets only the basics of this runner's environment and the extra variables.

        With an `echo` stream the tool's output is written there as it arrives and still returned in full, so a long
        command is visible while it runs without any caller losing what it needs from the result.
        `stdin_text` is what the tool reads on stdin, for a call without `echo`.
        """
        base = self.environ if inherit else fresh_environment(self.environ)
        environment = {**base, **(extra_environ or {})}
        words = [str(word) for word in command]
        try:
            if echo is not None:
                return run_echoing(words, cwd, environment, echo)
            finished = subprocess.run(
                words, cwd=cwd, env=environment, capture_output=True, text=True, check=False, input=stdin_text
            )
        except FileNotFoundError as error:
            return CommandResult(COMMAND_NOT_FOUND_EXIT, "", str(error))
        return CommandResult(finished.returncode, finished.stdout, finished.stderr)


def run_echoing(words: Sequence[str], cwd: Path | None, environment: Mapping[str, str], echo: TextIO) -> CommandResult:
    """The tool's output, written out as it arrives and returned whole.

    The two streams are merged, because keeping them apart would mean waiting on one while the other has something to
    say. `failing_tests` reads both for that reason. Chunks are read straight off the pipe with os.read, which returns
    what is there instead of blocking for a full buffer.
    """
    collected: list[str] = []
    with subprocess.Popen(
        list(words), cwd=cwd, env=dict(environment), stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    ) as process:
        output = process.stdout
        assert output is not None
        while True:
            chunk = os.read(output.fileno(), ECHO_CHUNK_BYTES)
            if not chunk:
                break
            text = chunk.decode(errors="replace")
            collected.append(text)
            echo.write(text)
            echo.flush()
        exit_code = process.wait()
    return CommandResult(exit_code, "".join(collected), "")


def fresh_environment(environ: Mapping[str, str]) -> dict[str, str]:
    return {
        name: value
        for name, value in environ.items()
        if name in FRESH_ENVIRONMENT_NAMES or name.startswith(FRESH_ENVIRONMENT_PREFIXES)
    }


def git(runner: Runner, repo: Path, *arguments: str) -> CommandResult:
    return runner.run(["git", "-C", str(repo), *arguments])


def git_output(runner: Runner, repo: Path, *arguments: str) -> str:
    """The command's output; a git failure fails the step that asked."""
    finished = git(runner, repo, *arguments)
    if not finished.ok:
        raise StepFailed(f"git {' '.join(arguments)} failed in {repo}: {finished.detail}")
    return finished.stdout.strip()


class NotOwnRepository(StepFailed):
    """git in this folder would act on the repository around it, or on none."""


def own_repository_problem(runner: Runner, folder: Path) -> str | None:
    """Why `folder` is not the top of a git repository of its own, or None when it is.

    git reads the nearest repository at or above the folder it is given, so a folder that lost its `.git` would hand
    every command to the repository around it.
    """
    top_level = git(runner, folder, "rev-parse", "--show-toplevel")
    top = top_level.stdout.strip()
    if top_level.ok and same_folder(Path(top), folder):
        return None
    found = SURROUNDING_REPOSITORY.format(top=top) if top_level.ok else top_level.detail
    return NOT_OWN_REPOSITORY.format(folder=folder, found=found)


def own_git(runner: Runner, repo: Path, *arguments: str) -> CommandResult:
    """git in a folder the kit treats as a repository of its own, run only while git agrees that it is one."""
    problem = own_repository_problem(runner, repo)
    if problem is not None:
        raise NotOwnRepository(problem)
    return git(runner, repo, *arguments)


def own_git_output(runner: Runner, repo: Path, *arguments: str) -> str:
    finished = own_git(runner, repo, *arguments)
    if not finished.ok:
        raise StepFailed(f"git {' '.join(arguments)} failed in {repo}: {finished.detail}")
    return finished.stdout.strip()
