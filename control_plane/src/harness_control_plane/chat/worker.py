"""The chat worker harness web starts beside its stack. It serves the chat's queue on the project owner's own Claude login and on
nothing else, so it refuses to start where a credential variable or an Anthropic profile would take the login's place, and it does
not start while the chat is off."""

from __future__ import annotations

import asyncio
import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path

from intake.config import forbidden_credentials_present

from harness_control_plane.chat.queue import CHAT_FOLDER, HEARTBEAT_FILE, QUEUE_FOLDER, write_whole
from harness_control_plane.settings import CHAT_OFF_SENTENCE, CHAT_ON, chat_switch_file, chat_switch_in

HEARTBEAT_SECONDS = 5
REFUSED_EXIT = 2
CREDENTIAL_REFUSED = ("the chat worker refuses to start: {name} is set; the chat runs on the Claude login only, so unset it and "
                      "start harness web again")
PROFILE_REFUSED = ("the chat worker refuses to start: {path} holds an Anthropic profile, which would outrank the chat's Claude "
                   "login; remove it or log it out with ant auth logout")
ANTHROPIC_PROFILES = Path(".config") / "anthropic"
PROFILE_FILES = ("active_config", "configs/*")


def start_refusal(environ: Mapping[str, str], home: Path) -> str | None:
    """The first credential that would take the owner's login's place, as the sentence naming it; None when the login alone is there."""
    variables = forbidden_credentials_present(environ)
    if variables:
        return CREDENTIAL_REFUSED.format(name=variables[0])
    profiles = [found for pattern in PROFILE_FILES for found in sorted((home / ANTHROPIC_PROFILES).glob(pattern))]
    return PROFILE_REFUSED.format(path=profiles[0]) if profiles else None


async def beat(chat_dir: Path) -> None:
    """worker.alive holds this process's id and is written again every few seconds; the API compares its time with a probe of its own."""
    while True:
        await asyncio.to_thread(write_whole, chat_dir / HEARTBEAT_FILE, str(os.getpid()))
        await asyncio.sleep(HEARTBEAT_SECONDS)


def cleared_queue(chat_dir: Path) -> None:
    """A turn left from an earlier start has no API waiting for it any more."""
    queue = chat_dir / QUEUE_FOLDER
    shutil.rmtree(queue, ignore_errors=True)
    queue.mkdir(parents=True)


def main(arguments: list[str] | None = None) -> int:
    state_dir, chat_claude_dir = (Path(argument) for argument in (sys.argv[1:] if arguments is None else arguments))
    settings_file = chat_switch_file(state_dir)
    if chat_switch_in(settings_file) != CHAT_ON:
        print(CHAT_OFF_SENTENCE.format(settings_file=settings_file))
        return 0
    refusal = start_refusal(os.environ, Path.home())
    if refusal is not None:
        print(refusal, file=sys.stderr)
        return REFUSED_EXIT
    chat_dir = state_dir / CHAT_FOLDER
    cleared_queue(chat_dir)
    asyncio.run(beat(chat_dir))
    return 0


if __name__ == "__main__":
    sys.exit(main())
