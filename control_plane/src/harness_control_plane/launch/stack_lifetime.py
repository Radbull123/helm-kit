"""What lasts as long as `harness web` runs, once its door has let the start through: the stack lock, the owner-call relay
and the compose child it waits on and passes signals to."""

from __future__ import annotations

import fcntl
import os
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING

from harness_control_plane.folder_walk import FOLDER_OPEN_FLAGS
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.owner.relay import RELAY_POLL_SECONDS, OwnerRelay

if TYPE_CHECKING:  # annotations only: compose.py's door calls this module, so a run-time import would be a cycle
    from harness_control_plane.launch.compose import ComposeCommand, ProjectMounts

LOCK_FILE_MODE = 0o600
LOCK_OPEN_FLAGS = os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK  # never a link; a FIFO never blocks the open
NOT_A_REGULAR_FILE = "{name} is not a regular file"
RELAY_TURN_FAILED = "harness web cannot reach the owner-calls folder {calls} ({reason}); it tries again, and owner writes wait"
RELAY_NOT_EMPTIED = "harness web could not empty the owner-calls folder {calls} ({reason}); remove what it names by hand"


def take_stack_lock(lock_file: Path) -> int | None:
    """Held until this process ends; the descriptor is not inherited, and a killed process releases it in the kernel. A link, a
    folder or any file that is not a regular one at the lock's name, or a lock that cannot be opened, is an OSError: the
    lock is never unlinked or replaced."""
    lock_file.parent.mkdir(exist_ok=True)
    folder_fd = os.open(lock_file.parent, FOLDER_OPEN_FLAGS)
    try:
        descriptor = os.open(lock_file.name, LOCK_OPEN_FLAGS, LOCK_FILE_MODE, dir_fd=folder_fd)
    finally:
        os.close(folder_fd)
    try:
        if not stat.S_ISREG(os.fstat(descriptor).st_mode):
            raise OSError(NOT_A_REGULAR_FILE.format(name=lock_file.name))
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(descriptor)
        return None
    except OSError:
        os.close(descriptor)
        raise
    return descriptor


def serve_relay_while_running(child: subprocess.Popen, relay: OwnerRelay) -> None:
    """One turn of the relay each RELAY_POLL_SECONDS. What the container did to the calls folder costs the turn, never
    the loop: it says so once, and tries again."""
    reported = False
    while child.poll() is None:
        try:
            relay.reach_folder()
            relay.beat()
            relay.serve_once()
            reported = False
        except OSError as error:
            if not reported:
                print(RELAY_TURN_FAILED.format(calls=relay.calls, reason=error), file=sys.stderr, flush=True)
            reported = True
        time.sleep(RELAY_POLL_SECONDS)


def run_compose(command: ComposeCommand, relay: OwnerRelay) -> int:
    """Compose stops both containers on the terminal's Ctrl-C, so this process outlives it, serves the owner-call relay
    while compose runs, and returns its exit code, and passes a SIGTERM on. Ctrl-C gets a handler, not SIG_IGN, which a
    child would inherit."""
    child: subprocess.Popen | None = None
    received: list[int] = []

    def pass_on(number: int, _frame: object) -> None:
        if child is None:
            received.append(number)
        else:
            child.send_signal(number)

    signal.signal(signal.SIGINT, lambda _number, _frame: None)
    signal.signal(signal.SIGTERM, pass_on)  # before the child exists, so a SIGTERM in the gap is not lost
    child = subprocess.Popen(command.words("up", "--abort-on-container-exit"), cwd=command.compose_folder,
                             env=command.environment(os.environ), stdin=subprocess.DEVNULL)
    for number in received:  # a signal that came before the child existed
        child.send_signal(number)
    serve_relay_while_running(child, relay)
    return child.returncode


def start_relay(mounts: ProjectMounts, layout: HarnessLayout) -> OwnerRelay:
    """The relay on an emptied folder: what an earlier run left is never run."""
    relay = OwnerRelay(mounts.state, mounts.calls_folder, mounts.memory, layout.harness_py)
    try:
        relay.clear()
    except OSError:
        relay.close()
        raise
    return relay


def stop_relay(relay: OwnerRelay) -> None:
    try:
        relay.clear()
    except OSError as error:
        print(RELAY_NOT_EMPTIED.format(calls=relay.calls, reason=error), file=sys.stderr, flush=True)
    finally:
        relay.close()
