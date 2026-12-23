"""Runs one `harness owner …` call as an argument list with a fresh environment and a proof, and reads its JSON."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path

from pydantic import ConfigDict, ValidationError

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import AddItemAction, AnswerAction, CliAction, CommentAction, ItemAction, StatusAction, VerdictAction
from harness_control_plane.owner.keys import CLI_PROOF_LABEL, KEY_NAME, OwnerKey
from harness_control_plane.services.owner_port import CliResult, CliStatus, ConverseCall

CLI_TIMEOUT_SECONDS = 120
KILL_WAIT_SECONDS = 5  # after a kill, the most it waits for pipes a grandchild may still hold
SAFE_PATH = "/usr/bin:/bin:/opt/homebrew/bin"
CLI_LANG = "en_US.UTF-8"
CLI_ENCODING = "utf-8"  # what CLI_LANG makes the child write, whatever the server's own locale
JOB_NAME = "control-pane"
PROOF_VERSION = "v1"
UNSIGNED_FLAGS = frozenset({"--json", "--dry-run"})
NO_ANSWER_REASON = "the harness CLI ended without a readable result; nothing is known about this attempt, tell Helm"
TIMEOUT_REASON = "the harness CLI did not finish in time; tell Helm"
NOT_STARTED_REASON = "the harness CLI could not start, so nothing was written; tell Helm"


def owner_tokens(action: CliAction | ConverseCall, deadline: int) -> list[str]:
    """The signed argv words after `owner`: one `--name=value` word per option, words only when given. A converse call signs
    the digest of the block it sends on stdin and the moment the runner kills it, so the CLI starts no commit it cannot finish."""
    match action:
        case StatusAction():
            return ["status", action.module, action.feature_id, f"--to={action.to}", f"--from={action.from_status}"]
        case CommentAction():
            return ["comment", action.record_id, f"--turn-id={action.turn_id}", f"--text={action.text}"]
        case ItemAction():
            return ["checklist", action.module, action.feature_id, f"--{action.kind}={action.item_id}", f"--seen={action.tag}"]
        case AddItemAction():
            return ["checklist", action.module, action.feature_id, f"--add={action.text}"]
        case ConverseCall():
            return ["converse", action.record_id, f"--turn-id={action.turn_id}", f"--body-sha256={action.body_sha256}",
                    f"--deadline={deadline}", *(["--new", f"--title={action.title}"] if action.new else [])]
        case AnswerAction():
            tokens = ["answer", action.question_id, f"--mode={action.mode}", f"--rec-tag={action.rec_tag}"]
        case VerdictAction():
            tokens = ["verdict", action.decision_id, f"--verdict={action.verdict}", f"--rec-tag={action.rec_tag}"]
    return tokens + ([f"--words={action.words}"] if action.words else [])


def owner_proof(cli_key: bytes, tokens: list[str], now: float) -> str:
    timestamp = int(now)
    signed = [token for token in tokens if token not in UNSIGNED_FLAGS]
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


class RunningWrite(FrozenModel):
    """A write's child the gateway still answers for: its output, read to the end, and when its limit runs out."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    process: asyncio.subprocess.Process
    output: asyncio.Future[tuple[bytes, bytes]]
    deadline: float


class CliRunner:
    """Only the CLI writes memory; this class holds the CLI purpose key, and passes K on only as its own environment holds it."""

    def __init__(self, owner_key: OwnerKey, memory_root: Path, harness_py: Path, clock: Callable[[], float] = time.time,
                 timeout_seconds: float = CLI_TIMEOUT_SECONDS) -> None:
        self.__cli_key = owner_key.derive(CLI_PROOF_LABEL)
        self.memory_root = memory_root
        self.harness_py = harness_py
        self.clock = clock
        self.timeout_seconds = timeout_seconds
        self.running_writes: dict[int, RunningWrite] = {}

    def environment(self, proof: str) -> dict[str, str]:
        # In the api container env_file puts the key in this process's environment alone; harness owner checks the proof with it,
        # then pops it before it parses arguments or reads a record.
        passed_key = {KEY_NAME: os.environ[KEY_NAME]} if KEY_NAME in os.environ else {}
        return {"PATH": SAFE_PATH, "HOME": os.environ.get("HOME", str(Path.home())), "LANG": CLI_LANG,
                "HARNESS_MEMORY_ROOT": str(self.memory_root), "HARNESS_JOB": JOB_NAME, "HARNESS_OWNER_PROOF": proof, **passed_key}

    def argv(self, tokens: list[str], dry_run: bool) -> list[str]:
        return [sys.executable, "-I", str(self.harness_py), "owner", *tokens, "--json", *(["--dry-run"] if dry_run else [])]

    async def run(self, action: CliAction | ConverseCall, dry_run: bool, body: bytes = b"", shown_sha256: str = "") -> CliResult:
        now = self.clock()
        tokens = owner_tokens(action, deadline=int(now + self.timeout_seconds)) + ([f"--shown-sha256={shown_sha256}"] if shown_sha256 else [])
        try:
            process = await asyncio.create_subprocess_exec(
                *self.argv(tokens, dry_run), env=self.environment(owner_proof(self.__cli_key, tokens, now)),
                stdin=asyncio.subprocess.PIPE if body else asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE)
        except (ValueError, OSError):
            return CliResult(status="refused", reason=NOT_STARTED_REASON)
        output = asyncio.ensure_future(process.communicate(body or None))
        if not dry_run:
            self.track(RunningWrite(process=process, output=output, deadline=asyncio.get_running_loop().time() + self.timeout_seconds))
        return await self.answer(process, output, dry_run)

    async def answer(self, process: asyncio.subprocess.Process, output: asyncio.Future[tuple[bytes, bytes]], dry_run: bool) -> CliResult:
        """Waits for the started child within the limit and reads its JSON answer."""
        failed_status: CliStatus = "refused" if dry_run else "stopped"
        try:
            finished, _ = await asyncio.wait({output}, timeout=self.timeout_seconds)
        except asyncio.CancelledError:
            if dry_run:  # a preview writes nothing, so stopping it loses nothing; a write's child runs on, and finish_writes waits for it
                output.cancel()
                await self.killed(process)
            raise
        if not finished:
            self.untrack(process)
            await self.killed(process)
            return CliResult(status=failed_status, reason=TIMEOUT_REASON)
        unreadable_answer = CliResult(status=failed_status, reason=NO_ANSWER_REASON)
        try:
            stdout, _stderr = output.result()  # stderr is never decoded: nothing reads it, so a byte there cannot touch the answer
        except OSError:  # the pipes failed after the CLI started: its result cannot be read, and a write may have landed
            return unreadable_answer
        result = last_json_line(stdout.decode(CLI_ENCODING, errors="replace"))
        return result if result is not None else unreadable_answer

    def track(self, running: RunningWrite) -> None:
        """Registered before the call's first await after the spawn; dropped once its output is read to the end, never when a stop
        cancels the read, so a cancelled write stays for finish_writes until the launch ends."""
        self.running_writes[running.process.pid] = running

        def untrack_once_read(drained: asyncio.Future[tuple[bytes, bytes]]) -> None:
            if not drained.cancelled():
                self.untrack(running.process)

        running.output.add_done_callback(untrack_once_read)

    def untrack(self, process: asyncio.subprocess.Process) -> None:
        """Drops the write this process ran and no other: once the process has ended, its pid may name a newer write's child."""
        tracked = self.running_writes.get(process.pid)
        if tracked is not None and tracked.process is process:
            del self.running_writes[process.pid]

    async def killed(self, process: asyncio.subprocess.Process) -> None:
        """Kills the child if it still runs, then waits for it at most KILL_WAIT_SECONDS: a grandchild holding its pipes must not hold the answer."""
        if process.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                process.kill()
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(process.wait(), KILL_WAIT_SECONDS)

    async def finish_writes(self) -> None:
        """At a launch's end, waits for every write child still running at once, so one child's kill never delays another's beyond
        its own limit and the post-kill bound."""
        await asyncio.gather(*(self.finish_write(running) for running in list(self.running_writes.values())))

    async def finish_write(self, running: RunningWrite) -> None:
        """Waits for one write child up to its call's limit, then kills it as its call would. It waits on the child, not its drain,
        which a forced stop cancels: unread pipes then hold about 128 KiB each, ample for the CLI's one JSON line."""
        try:
            await asyncio.wait_for(running.process.wait(), max(0.0, running.deadline - asyncio.get_running_loop().time()))
        except TimeoutError:
            await self.killed(running.process)
