"""Vite runs as the launcher's child with an environment the launcher builds, so the owner key and the shell's variables
never reach it, and it tells the launcher which port it took through a pipe of its own."""

from __future__ import annotations

import os
import select
import signal
import subprocess
import time
from collections.abc import Mapping
from typing import Literal, Self

from pydantic import Field, StrictInt, ValidationError

from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import MAX_PORT

NODE_PROGRAM = "node"
INHERITED_NAMES = ("PATH", "HOME", "LANG", "TMPDIR")
COLOUR_SWITCH = "NO_COLOR"
API_ORIGIN_NAME = "HELM_CP_API_ORIGIN"
PREFERRED_PORT_NAME = "HELM_CP_PREFERRED_PORT"
STRICT_PORT_NAME = "HELM_CP_STRICT_PORT"
PARENT_PID_NAME = "HELM_CP_PARENT_PID"
REPORT_FD_NAME = "HELM_CP_REPORT_FD"
STRICT_PORT_ON = "1"
STRICT_PORT_OFF = "0"
STOP_GRACE_SECONDS = 5
REPORT_MAX_BYTES = 256
LINE_END = b"\n"


class PortReport(FrozenModel):
    """What Vite says it bound; anything but loopback is refused, so a front end listening wider starts nothing."""

    address: Literal["127.0.0.1"]
    port: StrictInt = Field(ge=1, le=MAX_PORT)


def base_environment(environ: Mapping[str, str]) -> dict[str, str]:
    return {name: environ[name] for name in (*INHERITED_NAMES, COLOUR_SWITCH) if name in environ}


def front_end_environment(environ: Mapping[str, str], api_origin: str, preferred_port: int, strict: bool) -> dict[str, str]:
    return base_environment(environ) | {
        API_ORIGIN_NAME: api_origin,
        PREFERRED_PORT_NAME: str(preferred_port),
        STRICT_PORT_NAME: STRICT_PORT_ON if strict else STRICT_PORT_OFF,
        PARENT_PID_NAME: str(os.getpid()),
    }


class FrontEndProcess:
    """Vite in a session of its own, so a signal meant for the launcher's terminal reaches the launcher alone."""

    def __init__(self, process: subprocess.Popen[bytes], report_reader: int) -> None:
        self.process = process
        self.report_reader = report_reader

    @classmethod
    def start(cls, layout: HarnessLayout, environment: Mapping[str, str]) -> Self:
        """`node` is looked up on the PATH of `environment`, the one Vite gets."""
        report_reader, report_writer = os.pipe()
        try:
            process = subprocess.Popen(
                [NODE_PROGRAM, str(layout.vite_entry)], cwd=layout.web_folder,
                env={**environment, REPORT_FD_NAME: str(report_writer)},
                stdin=subprocess.DEVNULL, start_new_session=True, pass_fds=(report_writer,),
            )
        except BaseException:
            os.close(report_reader)
            raise
        finally:
            os.close(report_writer)
        return cls(process, report_reader)

    @property
    def pid(self) -> int:
        return self.process.pid

    def reported(self, timeout: float) -> PortReport | None:
        """The first line Vite writes to the report pipe, read once; silence, a closed pipe or a line that is no report is None."""
        deadline = time.monotonic() + timeout
        received = b""
        try:
            while LINE_END not in received and len(received) < REPORT_MAX_BYTES:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([self.report_reader], [], [], remaining)[0]:
                    return None
                chunk = os.read(self.report_reader, REPORT_MAX_BYTES - len(received))
                if not chunk:
                    break
                received += chunk
        finally:
            os.close(self.report_reader)
        try:
            return PortReport.model_validate_json(received.split(LINE_END, 1)[0])
        except ValidationError:
            return None

    def alive(self) -> bool:
        return self.process.poll() is None

    def stop(self) -> None:
        """SIGTERM to Vite's group, SIGKILL when the grace runs out; a group already gone is not an error."""
        for stop_signal in (signal.SIGTERM, signal.SIGKILL):
            if not self.alive():
                return
            try:
                os.killpg(self.process.pid, stop_signal)
                self.process.wait(STOP_GRACE_SECONDS)
            except ProcessLookupError:
                return
            except subprocess.TimeoutExpired:
                continue
