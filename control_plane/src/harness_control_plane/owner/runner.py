"""Runs one `harness owner …` call as an argument list with a fresh environment and a proof, and reads its JSON."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError

from harness_control_plane.owner.forms import AnswerAction, OwnerAction, VerdictAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, OwnerKey

CliStatus = Literal["written", "refused", "stopped", "preview"]

CLI_TIMEOUT_SECONDS = 120
SAFE_PATH = "/usr/bin:/bin:/opt/homebrew/bin"
CLI_LANG = "en_US.UTF-8"
JOB_NAME = "control-pane"
PROOF_VERSION = "v1"
UNSIGNED_FLAGS = frozenset({"--json"})
WORDS_OPTION = "--words="  # the owner's own text rides in one word after this prefix
NO_ANSWER_REASON = "the harness CLI ended without a result (exit {exit_code}); nothing is known about this attempt, tell Helm"
TIMEOUT_REASON = "the harness CLI did not finish in time; tell Helm"
NOT_STARTED_REASON = "the harness CLI could not start, so nothing was written; tell Helm"


class CliModel(BaseModel):
    """CLI output is read leniently: a field the CLI adds later must not break the page."""

    model_config = ConfigDict(frozen=True, extra="ignore")


class CliRecord(CliModel):
    step: str = ""
    id: str = ""
    commit: str = ""


class CliPreview(CliModel):
    statement: str = ""
    answer: str = ""
    files: list[str] = []
    source: str = ""


class CliResult(CliModel):
    status: CliStatus
    records: list[CliRecord] = []
    commits: list[str] = []
    released: list[str] = []
    answered: list[str] = []
    echo: str = ""
    reason: str = ""
    rec_tag: str = ""
    current_rec_tag: str = ""
    preview: CliPreview | None = None

    def preview_digest(self) -> str:
        shown = self.preview.model_dump(mode="json") if self.preview else None
        return hashlib.sha256(json.dumps(shown, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class OwnerRunner(Protocol):
    def run(self, action: OwnerAction, dry_run: bool) -> CliResult: ...


def owner_tokens(action: OwnerAction) -> list[str]:
    """The signed argv words after `owner`: one `--name=value` word per option, words only when given."""
    match action:
        case AnswerAction():
            tokens = ["answer", action.question_id, f"--mode={action.mode}", f"--rec-tag={action.rec_tag}"]
        case VerdictAction():
            tokens = ["verdict", action.decision_id, f"--verdict={action.verdict}", f"--rec-tag={action.rec_tag}"]
    return tokens + ([f"{WORDS_OPTION}{action.words}"] if action.words else [])


def owner_argv_words(tokens: list[str], dry_run: bool) -> list[str]:
    """The words after `owner`, in the order the CLI receives them; the proof signs all of them but `--json`."""
    return [*tokens, "--json", *(["--dry-run"] if dry_run else [])]


def owner_proof(cli_key: bytes, words: list[str], now: float) -> str:
    timestamp = int(now)
    signed = [word for word in words if word not in UNSIGNED_FLAGS]
    canonical = json.dumps([timestamp, signed], ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return f"{PROOF_VERSION}.{timestamp}.{hmac.new(cli_key, canonical, hashlib.sha256).hexdigest()}"


def last_json_line(output: str) -> CliResult | None:
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        return None
    try:
        return CliResult.model_validate(json.loads(lines[-1]))
    except (ValueError, ValidationError):
        return None


def failed_status(dry_run: bool) -> CliStatus:
    """A dry run writes nothing, so its failure is a refusal; a write that fails may have written part of itself."""
    return "refused" if dry_run else "stopped"


def run_owner_cli(tokens: list[str], dry_run: bool, proof: str, memory_root: Path, harness_py: Path) -> CliResult:
    """One `harness owner …` call as an argument list, never through a shell, with a fresh environment and the proof."""
    environment = {"PATH": SAFE_PATH, "HOME": os.environ.get("HOME", str(Path.home())), "LANG": CLI_LANG,
                   "HARNESS_MEMORY_ROOT": str(memory_root), "HARNESS_JOB": JOB_NAME, "HARNESS_OWNER_PROOF": proof}
    try:
        done = subprocess.run([sys.executable, "-I", str(harness_py), "owner", *owner_argv_words(tokens, dry_run)],
                              env=environment, capture_output=True, text=True, timeout=CLI_TIMEOUT_SECONDS, shell=False,
                              check=False, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return CliResult(status=failed_status(dry_run), reason=TIMEOUT_REASON)
    except (ValueError, OSError):
        return CliResult(status="refused", reason=NOT_STARTED_REASON)
    result = last_json_line(done.stdout)
    return result if result is not None else CliResult(status=failed_status(dry_run), reason=NO_ANSWER_REASON.format(exit_code=done.returncode))


class CliRunner:
    """Only the CLI writes memory; this class holds the CLI purpose key, never K itself."""

    def __init__(self, owner_key: OwnerKey, memory_root: Path, harness_py: Path, clock: Callable[[], float] = time.time) -> None:
        self.__cli_key = owner_key.derive(CLI_PROOF_LABEL)
        self.memory_root = memory_root
        self.harness_py = harness_py
        self.clock = clock

    def run(self, action: OwnerAction, dry_run: bool) -> CliResult:
        tokens = owner_tokens(action)
        proof = owner_proof(self.__cli_key, owner_argv_words(tokens, dry_run), self.clock())
        return run_owner_cli(tokens, dry_run, proof, self.memory_root, self.harness_py)
