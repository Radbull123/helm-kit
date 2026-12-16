"""The chat's session runs on the host, in the worker harness web starts beside the stack (D-T-0197). This adapter hands it one turn
through the queue in the state folder, reads its reply, and tells a live worker from a gone one by its heartbeat."""

from __future__ import annotations

import asyncio
from pathlib import Path

from harness_control_plane.chat.queue import HEARTBEAT_FILE, PROBE_FILE, QUEUE_FOLDER, REPLY_SUFFIX, TURN_SUFFIX, write_whole
from harness_control_plane.services.chat_port import ChatOutcome, TurnInput

REPLY_POLL_SECONDS = 0.2
STALE_HEARTBEAT_SECONDS = 15.0


class HostWorkerAgent:
    def __init__(self, chat_dir: Path) -> None:
        self.chat_dir = chat_dir
        self.queue = chat_dir / QUEUE_FOLDER

    async def alive(self) -> bool:
        return await asyncio.to_thread(self.heartbeat_is_fresh)

    def heartbeat_is_fresh(self) -> bool:
        """The probe and the heartbeat are stamped through the one mount, so the container's clock is never set against the host's."""
        probe = self.chat_dir / PROBE_FILE
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.touch()
        try:
            beat_at = (self.chat_dir / HEARTBEAT_FILE).stat().st_mtime
        except FileNotFoundError:
            return False
        return probe.stat().st_mtime - beat_at <= STALE_HEARTBEAT_SECONDS

    async def run(self, turn: TurnInput) -> ChatOutcome:
        """Both files go when the turn ends, however it ends, so the worker is never left a turn nobody waits for."""
        turn_file = self.queue / f"{turn.turn_id}{TURN_SUFFIX}"
        reply_file = self.queue / f"{turn.turn_id}{REPLY_SUFFIX}"
        try:
            await asyncio.to_thread(write_whole, turn_file, turn.model_dump_json())
            while not reply_file.exists():
                await asyncio.sleep(REPLY_POLL_SECONDS)
            return ChatOutcome.model_validate_json(await asyncio.to_thread(reply_file.read_bytes))
        finally:
            for written in (turn_file, reply_file):
                written.unlink(missing_ok=True)
