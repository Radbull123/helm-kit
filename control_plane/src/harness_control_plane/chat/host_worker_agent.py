"""The chat's session runs on the host, in the worker harness web starts beside the stack (D-T-0197). This adapter hands it one turn
through the queue in the state folder, reads its reply, and tells a live worker from a gone one by its heartbeat."""

from __future__ import annotations

import asyncio
import contextlib
from pathlib import Path

from pydantic import ValidationError

from harness_control_plane.chat.queue import HEARTBEAT_FILE, PROBE_FILE, reply_file, turn_file, write_whole
from harness_control_plane.services.chat_port import (DRAIN_SECONDS, NO_ANSWER_IN_TIME, SDK_CLOSE_SECONDS, WORKER_DEADLINE_SECONDS,
                                                       ChatOutcome, TurnInput)

REPLY_POLL_SECONDS = 0.2
STALE_HEARTBEAT_SECONDS = 15.0
HAND_BACK_SECONDS = 5.0  # the worker's log line and reply, and the API's next poll for it
# Past the worker's longest turn, its stop included, so the worker's own ending is the one memory gets.
API_DEADLINE_SECONDS = WORKER_DEADLINE_SECONDS + DRAIN_SECONDS + SDK_CLOSE_SECONDS + HAND_BACK_SECONDS


class HostWorkerAgent:
    def __init__(self, chat_dir: Path, deadline_seconds: float = API_DEADLINE_SECONDS) -> None:
        self.chat_dir = chat_dir
        self.deadline_seconds = deadline_seconds

    async def worker(self) -> str | None:
        return await asyncio.to_thread(self.fresh_heartbeat)

    def fresh_heartbeat(self) -> str | None:
        """The probe and the heartbeat are stamped through the one mount, so the container's clock is never set against the host's."""
        probe, heartbeat = self.chat_dir / PROBE_FILE, self.chat_dir / HEARTBEAT_FILE
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.touch()
        try:
            age_seconds = probe.stat().st_mtime - heartbeat.stat().st_mtime
            return heartbeat.read_text(encoding="utf-8") if age_seconds <= STALE_HEARTBEAT_SECONDS else None
        except FileNotFoundError:
            return None

    async def run(self, turn: TurnInput) -> ChatOutcome:
        """Both files go when the turn ends, however it ends, so the worker is never left a turn nobody waits for."""
        handed = turn_file(self.chat_dir, turn.turn_id)
        reply = reply_file(self.chat_dir, turn.turn_id)
        try:
            write_whole(handed, turn.model_dump_json())  # no await: a cancelled hand-off cannot leave the file after the unlink below
            async with asyncio.timeout(self.deadline_seconds):
                while not reply.exists():
                    await asyncio.sleep(REPLY_POLL_SECONDS)
            return ChatOutcome.model_validate_json(await asyncio.to_thread(reply.read_bytes))
        except TimeoutError:
            return ChatOutcome(status="stopped", reason=NO_ANSWER_IN_TIME)
        except asyncio.CancelledError:
            with contextlib.suppress(OSError, ValidationError):  # no reply yet, or none that can be read: the turn ends here
                return ChatOutcome.model_validate_json(reply.read_bytes())  # the session ended the turn first, so its answer is kept
            raise
        finally:
            for written in (handed, reply):
                written.unlink(missing_ok=True)
