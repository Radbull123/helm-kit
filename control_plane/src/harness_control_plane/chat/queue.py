"""Where the API and the chat worker on the host meet: files under the state folder, which compose mounts at its host path. Each
file has one writer and is written whole through os.replace, so neither side ever reads half of one; nothing here imports the SDK,
which the API's image does not hold."""

from __future__ import annotations

import os
from pathlib import Path

CHAT_FOLDER = Path("control-pane") / "chat"
QUEUE_FOLDER = "queue"
HEARTBEAT_FILE = "worker.alive"
PROBE_FILE = "probe"
TURN_SUFFIX = ".turn.json"
REPLY_SUFFIX = ".reply.json"
PARTIAL_SUFFIX = ".partial"


def write_whole(path: Path, text: str) -> None:
    partial = path.with_name(f"{path.name}{PARTIAL_SUFFIX}")
    partial.write_text(text, encoding="utf-8")
    os.replace(partial, path)
