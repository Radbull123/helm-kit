"""The hand-off of an owner write from the API container to `harness web` on the host, over files in the state folder.

The memory is read-only in the container, so the API sends each call as two new files and the host answers with a third.
Only the host deletes or replaces a file here, so no file name is acted on by both sides across the Docker VM."""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from pydantic import ConfigDict, Field, StringConstraints, ValidationError, field_validator

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import MAX_WORDS, OwnerAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, OwnerKey
from harness_control_plane.owner.runner import (PROOF_VERSION, WORDS_OPTION, CliResult, failed_status, owner_argv_words, owner_proof,
                                                owner_tokens, run_owner_cli)

RELAY_POLL_SECONDS = 0.2  # one turn of the relay: it beats and takes what has arrived
BEAT_WAIT_SECONDS = 2.0  # how long the API waits for a beat before it refuses without sending
RESULT_SECONDS = 125.0  # the CLI's own 120 s timeout plus a margin
API_POLL_SECONDS = 0.05
BEAT_FILE = "relay.beat"
CALL_SUFFIX = ".call"
MARKER_SUFFIX = ".sent"
RESULT_SUFFIX = ".result"
CALL_FILE_MODE = 0o600  # a call carries a live proof
CALL_OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # a link is refused, and a FIFO never blocks the relay
MAX_CALL_TOKENS = 8
MAX_TOKEN_LENGTH = MAX_WORDS + len(WORDS_OPTION)
RELAY_ADDED_FLAGS = frozenset({"--json", "--dry-run"})
PROOF_SECONDS_DIGITS = 12
PROOF_MAC_DIGITS = 64  # an HMAC-SHA256 in hex
PROOF_PATTERN = rf"^{PROOF_VERSION}\.[0-9]{{1,{PROOF_SECONDS_DIGITS}}}\.[0-9a-f]{{{PROOF_MAC_DIGITS}}}$"
LONGEST_JSON_CHARACTER = "\x00"  # JSON spells a control character in six bytes, more than it takes for any other character
NO_BEAT = (
    "harness web is not taking owner writes for this pane, so nothing was sent and nothing was written; if another owner "
    "write is still running, wait for it and try again, otherwise stop the pane with docker compose -p {name} down and "
    "start it with harness web"
)
NO_RESULT = "harness web gave no result for this call within {seconds:g} seconds; nothing is known about this attempt, tell Helm"
UNREADABLE_CALL = "the owner call could not be read, so nothing was run; send it again from the page"
ALREADY_RUN = "this owner call was already run once, so nothing was run again; start again from a new preview on the page"


class OwnerCall(FrozenModel):
    """The words after `owner` without the two flags the relay adds, and the proof made for them."""

    model_config = ConfigDict(strict=True)

    tokens: list[Annotated[str, StringConstraints(max_length=MAX_TOKEN_LENGTH)]] = Field(max_length=MAX_CALL_TOKENS)
    dry_run: bool
    proof: Annotated[str, StringConstraints(pattern=PROOF_PATTERN)]

    @field_validator("tokens")
    @classmethod
    def carry_no_flag_of_the_relay(cls, tokens: list[str]) -> list[str]:
        if RELAY_ADDED_FLAGS & set(tokens):
            raise ValueError("the relay adds --json and --dry-run itself")
        return tokens


# The longest call the API can write, and so the most of a call file the relay reads: every token at its longest, in the
# character JSON spells longest, the longest proof the pattern takes, and false, which is spelled longer than true.
LARGEST_CALL_BYTES = len(OwnerCall(
    tokens=[LONGEST_JSON_CHARACTER * MAX_TOKEN_LENGTH] * MAX_CALL_TOKENS, dry_run=False,
    proof=f"{PROOF_VERSION}.{'9' * PROOF_SECONDS_DIGITS}.{'f' * PROOF_MAC_DIGITS}",
).model_dump_json().encode("utf-8"))


class RelayRunner:
    """The API's `OwnerRunner`: makes the proof, sends a call only while `harness web` beats, and waits for its result."""

    def __init__(self, owner_key: OwnerKey, calls: Path, stack: str, *, beat_seconds: float = BEAT_WAIT_SECONDS,
                 result_seconds: float = RESULT_SECONDS, clock: Callable[[], float] = time.time) -> None:
        self.__cli_key = owner_key.derive(CLI_PROOF_LABEL)
        self.calls = calls
        self.stack = stack
        self.beat_seconds = beat_seconds
        self.result_seconds = result_seconds
        self.clock = clock

    def run(self, action: OwnerAction, dry_run: bool) -> CliResult:
        if not self._relay_beats():
            return CliResult(status="refused", reason=NO_BEAT.format(name=self.stack))
        tokens = owner_tokens(action)
        call = OwnerCall(tokens=tokens, dry_run=dry_run, proof=owner_proof(self.__cli_key, owner_argv_words(tokens, dry_run), self.clock()))
        call_id = uuid.uuid4().hex
        self._create(self.calls / f"{call_id}{CALL_SUFFIX}", call.model_dump_json())
        self._create(self.calls / f"{call_id}{MARKER_SUFFIX}", "")
        deadline = time.monotonic() + self.result_seconds
        while time.monotonic() < deadline:
            try:  # the host replaces a result into place whole, so one that does not parse is no result
                return CliResult.model_validate_json((self.calls / f"{call_id}{RESULT_SUFFIX}").read_text(encoding="utf-8"))
            except (OSError, ValidationError):
                time.sleep(API_POLL_SECONDS)
        return CliResult(status=failed_status(dry_run), reason=NO_RESULT.format(seconds=self.result_seconds))

    def _beat(self) -> str | None:
        try:
            return (self.calls / BEAT_FILE).read_text(encoding="utf-8")
        except OSError:
            return None

    def _relay_beats(self) -> bool:
        """The beat is a counter compared by content, never a time, so no clock crosses the Docker VM."""
        first, deadline = self._beat(), time.monotonic() + self.beat_seconds
        while time.monotonic() < deadline:
            time.sleep(API_POLL_SECONDS)
            if self._beat() != first:
                return True
        return False

    @staticmethod
    def _create(path: Path, text: str) -> None:
        """A new name only, complete on disk before the marker that makes it visible is created."""
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, CALL_FILE_MODE), "w", encoding="utf-8") as created:
            created.write(text)
            created.flush()
            os.fsync(created.fileno())


class OwnerRelay:
    """The host's half: beats, runs `harness owner` once per proof for each complete call, and answers it."""

    def __init__(self, calls: Path, memory_root: Path, harness_py: Path) -> None:
        self.calls = calls
        self.memory_root = memory_root
        self.harness_py = harness_py
        self.beats = 0
        self.run_proofs: set[str] = set()  # a call copied back into the folder is refused

    def clear(self) -> None:
        """What an earlier run left is never run later."""
        shutil.rmtree(self.calls, ignore_errors=True)
        self.calls.mkdir(parents=True, exist_ok=True)

    def beat(self) -> None:
        self.beats += 1
        self._replace_into_place(BEAT_FILE, str(self.beats))

    def serve_once(self) -> None:
        for marker in sorted(self.calls.glob(f"*{MARKER_SUFFIX}")):
            call_path = marker.with_suffix(CALL_SUFFIX)
            text = self._read_call(call_path)
            try:
                call_path.unlink(missing_ok=True)
                marker.unlink(missing_ok=True)
            except OSError:  # a directory the container left under the call's name: the call is left alone, never run
                continue
            self._replace_into_place(marker.with_suffix(RESULT_SUFFIX).name, self._result_for(text).model_dump_json())

    @staticmethod
    def _read_call(call_path: Path) -> str | None:
        """Only a regular file no longer than the largest call is read: the container can leave anything under a call's name."""
        try:
            descriptor = os.open(call_path, CALL_OPEN_FLAGS)
        except OSError:
            return None
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            return None
        with os.fdopen(descriptor, "rb") as opened:
            try:
                call_bytes = opened.read(LARGEST_CALL_BYTES + 1)
                return call_bytes.decode("utf-8") if len(call_bytes) <= LARGEST_CALL_BYTES else None
            except (OSError, UnicodeDecodeError):
                return None

    def _replace_into_place(self, name: str, text: str) -> None:
        """A fresh file moved over `name`: os.replace swaps a link the container left there instead of writing through it.
        A directory left there cannot be replaced; the page then hears no beat, or no result, and says so."""
        descriptor, fresh_path = tempfile.mkstemp(dir=self.calls)
        with os.fdopen(descriptor, "w", encoding="utf-8") as fresh:
            fresh.write(text)
        try:
            os.replace(fresh_path, self.calls / name)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(fresh_path)

    def _result_for(self, text: str | None) -> CliResult:
        try:
            call = OwnerCall.model_validate_json(text or "")
        except ValidationError:
            return CliResult(status="refused", reason=UNREADABLE_CALL)
        if call.proof in self.run_proofs:
            return CliResult(status="refused", reason=ALREADY_RUN)
        self.run_proofs.add(call.proof)
        return run_owner_cli(call.tokens, call.dry_run, call.proof, self.memory_root, self.harness_py)
