"""Runs `harness doctor` and, at one moment of it, another command, so a test can move a record exactly there.

    doctor_moment.py <harness.py> <the memory's lock file> <moments: JSON list of [audit event, text]> <command> …

The command starts just before the last moment. A moment is Python's own audit event whose arguments hold the text, and the moments
come in their order; no code of the harness is replaced. The command is finished before doctor goes on; when doctor holds the lock,
which the command would wait for, that is as soon as doctor has let the lock go. A moment that never comes is an error."""

from __future__ import annotations

import fcntl
import json
import runpy
import subprocess
import sys

harness_file, lock_file, moments, *command = sys.argv[1:]


class CommandAtTheMoment:
    def __init__(self) -> None:
        self.waited_for = json.loads(moments)
        self.started: subprocess.Popen | None = None
        self.lock_is_free = False

    def on_audit_event(self, event: str, arguments: tuple[object, ...]) -> None:
        if self.started and self.lock_is_free:
            self.finish()
        if self.waited_for and event == self.waited_for[0][0] and self.waited_for[0][1] in str(arguments):
            self.waited_for.pop(0)
            if not self.waited_for:
                self.lock_is_free = not lock_is_held()
                self.started = subprocess.Popen(command, stdout=subprocess.DEVNULL)
                if self.lock_is_free:
                    self.finish()
        if event == "fcntl.flock" and arguments[1] == fcntl.LOCK_UN:
            self.lock_is_free = True  # from doctor's next step on

    def finish(self) -> None:
        started, self.started = self.started, None
        if started.wait() != 0:
            raise RuntimeError(f"{command} failed")


def lock_is_held() -> bool:
    with open(lock_file, "a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


move = CommandAtTheMoment()
sys.addaudithook(move.on_audit_event)
sys.argv = [harness_file, "doctor"]
try:
    runpy.run_path(harness_file, run_name="__main__")
finally:
    if move.waited_for:
        sys.exit(f"doctor never came to {move.waited_for[0]}")
