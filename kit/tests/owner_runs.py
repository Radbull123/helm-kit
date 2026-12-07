"""The owner path, driven as the Control Plane drives it: the pane's own argv, environment and proof for one owner call,
a key made for one test, and a git that reports whether a secret reached it. It lives apart from `harness_runs` so that
only the tests that drive the owner door import the Control Plane."""

from __future__ import annotations

import os
import secrets
import shlex
import shutil
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, SecretStr

from harness_control_plane.memory.rectag import own_tag_of
from harness_control_plane.owner.forms import AnswerAction, VerdictAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, ENV_FILE_NAME, KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import CliRunner, owner_proof, owner_tokens

from kit.tests.harness_runs import MEMORY_FOLDER, RunOutcome, RunWindow, run_measured
from kit.tests.helm_kit_runs import EXECUTABLE_MODE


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
