"""The hand-off of an owner write from the API container to `harness web` on the host, over files in the state folder.

The memory is read-only in the container, so the API sends each call as two new files and the host answers with a third.
Only the host deletes or replaces a file here, so no file name is acted on by both sides across the Docker VM. The container
can also swap any folder under the state folder for a link, so the host reaches the calls folder only through descriptors."""

from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import stat
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated

from pydantic import ConfigDict, Field, StringConstraints, ValidationError, field_validator

from harness_control_plane.folder_walk import open_folder_under
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import MAX_WORDS, OwnerAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, OwnerKey
from harness_control_plane.owner.runner import (WORDS_OPTION, CliResult, failed_status, owner_argv_words, owner_proof, owner_tokens,
                                                run_owner_cli)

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
FRESH_OPEN_FLAGS = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW  # a new name only, never one that stands already
FRESH_FILE_MODE = 0o600  # as mkstemp made them: only the owner's user reads what the host writes
FRESH_NAME_BYTES = 16  # a name no other process can guess before the relay makes it
FRESH_SUFFIX = ".part"
MAX_CALL_TOKENS = 8
MAX_TOKEN_LENGTH = MAX_WORDS + len(WORDS_OPTION)
RELAY_ADDED_FLAGS = frozenset({"--json", "--dry-run"})
PROOF_PATTERN = r"^v1\.[0-9]{1,12}\.[0-9a-f]{64}$"
# The most of a call file the relay reads: well above the longest call the API writes, about 96 KB, which is
# MAX_CALL_TOKENS tokens of MAX_TOKEN_LENGTH characters at six JSON bytes a character at worst.
MAX_CALL_BYTES = 2**18
NO_BEAT = (
    "harness web is not taking owner writes for this pane, so nothing was sent and nothing was written; if another owner "
    "write is still running, wait for it and try again, otherwise stop the pane with docker compose -p {name} down and "
    "start it with harness web"
)
NO_RESULT = "harness web gave no result for this call within {seconds:g} seconds; nothing is known about this attempt, tell Helm"
UNREADABLE_CALL = "the owner call could not be read, so nothing was run; send it again from the page"
NOT_CLEARED_UNSAFE = "{entry} is a folder harness web cannot remove without following a link"
NOT_CLEARED_FAILED = "{entry} could not be removed: {reason}"
ALREADY_RUN = "this owner call was already run once, so nothing was run again; start again from a new preview on the page"


class CallsFolderNotCleared(OSError):
    """An entry the container left in the calls folder that the host will not or cannot remove; the owner removes it by hand."""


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
    """The host's half: beats, runs `harness owner` once per proof for each complete call, and answers it. It acts only
    inside the directory its descriptor holds, so a link swapped in at the calls folder's path later leads it nowhere."""

    def __init__(self, state: Path, calls: Path, memory_root: Path, harness_py: Path) -> None:
        self.state = state
        self.calls = calls  # where the API leaves its calls; the relay walks it from `state` and keeps a descriptor
        self.memory_root = memory_root
        self.harness_py = harness_py
        self.beats = 0
        self.run_proofs: set[str] = set()  # a call copied back into the folder is refused
        self._calls_fd = open_folder_under(state, calls)

    def reach_folder(self) -> None:
        """Walks to the calls folder again and holds what stands there now, making it when the container took it away."""
        walked_fd = open_folder_under(self.state, self.calls)
        os.close(self._calls_fd)
        self._calls_fd = walked_fd

    def clear(self) -> None:
        """What an earlier run left is never run later, a directory the container left included, removed through the
        descriptor; where that cannot be done without following links, nothing is removed and the start is refused."""
        self.reach_folder()
        for name in os.listdir(self._calls_fd):
            if stat.S_ISDIR(os.stat(name, dir_fd=self._calls_fd, follow_symlinks=False).st_mode):
                self._remove_folder(name)
            else:
                os.unlink(name, dir_fd=self._calls_fd)

    def _remove_folder(self, name: str) -> None:
        if not shutil.rmtree.avoids_symlink_attacks:
            raise CallsFolderNotCleared(NOT_CLEARED_UNSAFE.format(entry=name))
        try:
            shutil.rmtree(name, dir_fd=self._calls_fd)
        except OSError as error:
            if error.strerror is None:  # rmtree's own refusal of a link that stands where the folder was
                raise CallsFolderNotCleared(NOT_CLEARED_UNSAFE.format(entry=name)) from error
            raise CallsFolderNotCleared(NOT_CLEARED_FAILED.format(entry=name, reason=error.strerror)) from error

    def close(self) -> None:
        """Lets go of the calls folder once `harness web` stops relaying."""
        os.close(self._calls_fd)

    def beat(self) -> None:
        self.beats += 1
        self._replace_into_place(BEAT_FILE, str(self.beats))

    def serve_once(self) -> None:
        for marker in sorted(name for name in os.listdir(self._calls_fd) if name.endswith(MARKER_SUFFIX)):
            call_id = marker.removesuffix(MARKER_SUFFIX)
            text = self._read_call(call_id + CALL_SUFFIX)
            try:
                self._remove(call_id + CALL_SUFFIX)
                self._remove(marker)
            except OSError:  # a directory the container left under the call's name: the call is never run and gets no result
                continue
            self._replace_into_place(call_id + RESULT_SUFFIX, self._result_for(text).model_dump_json())

    def _remove(self, name: str) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(name, dir_fd=self._calls_fd)

    def _read_call(self, call_name: str) -> str | None:
        """Only a regular file within MAX_CALL_BYTES is read: the container can leave anything under a call's name."""
        try:
            descriptor = os.open(call_name, CALL_OPEN_FLAGS, dir_fd=self._calls_fd)
        except OSError:
            return None
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            os.close(descriptor)
            return None
        with os.fdopen(descriptor, "rb") as opened:
            try:
                call_bytes = opened.read(MAX_CALL_BYTES + 1)
                return call_bytes.decode("utf-8") if len(call_bytes) <= MAX_CALL_BYTES else None
            except (OSError, UnicodeDecodeError):
                return None

    def _replace_into_place(self, name: str, text: str) -> None:
        """A fresh file moved over `name`: os.replace swaps a link the container left there instead of writing through it.
        A directory left there cannot be replaced; the page then hears no beat, or no result, and says so."""
        while True:
            fresh_name = secrets.token_hex(FRESH_NAME_BYTES) + FRESH_SUFFIX
            try:
                descriptor = os.open(fresh_name, FRESH_OPEN_FLAGS, FRESH_FILE_MODE, dir_fd=self._calls_fd)
                break
            except FileExistsError:
                continue
            except OSError:  # a folder removed while the relay held it, or one it may not write in, takes no new file
                return
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as fresh:
                fresh.write(text)
            os.replace(fresh_name, name, src_dir_fd=self._calls_fd, dst_dir_fd=self._calls_fd)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(fresh_name, dir_fd=self._calls_fd)

    def _result_for(self, text: str | None) -> CliResult:
        try:
            call = OwnerCall.model_validate_json(text or "")
        except ValidationError:
            return CliResult(status="refused", reason=UNREADABLE_CALL)
        if call.proof in self.run_proofs:
            return CliResult(status="refused", reason=ALREADY_RUN)
        self.run_proofs.add(call.proof)
        return run_owner_cli(call.tokens, call.dry_run, call.proof, self.memory_root, self.harness_py)
