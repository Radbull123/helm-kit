"""Vite runs as the launcher's child with an environment the launcher builds, so the owner key and the shell's variables
never reach it, and it tells the launcher which port it took through a pipe of its own."""

from __future__ import annotations

import os
import select
import shlex
import shutil
import signal
import subprocess
import time
from collections.abc import Mapping
from typing import Literal, Self

from pydantic import ConfigDict, Field, StrictInt, ValidationError

from harness_control_plane.layout import HarnessLayout
from harness_control_plane.models import FrozenModel
from harness_control_plane.settings import MAX_PORT
from helm_kit.node_range import (FRONT_END_MANIFEST_PATH, NODE_FIX, NODE_WANTED_FROM_MANIFEST, NPM_CI_COMMAND, allows,
                                  is_readable, version_of)

NODE_PROGRAM = "node"
INHERITED_NAMES = ("PATH", "HOME", "LANG", "TMPDIR")
COLOUR_SWITCH = "NO_COLOR"
API_ORIGIN_NAME = "HELM_CP_API_ORIGIN"
PREFERRED_PORT_NAME = "HELM_CP_PREFERRED_PORT"
STRICT_PORT_NAME = "HELM_CP_STRICT_PORT"
LAUNCHER_PID_NAME = "HELM_CP_LAUNCHER_PID"
REPORT_FD_NAME = "HELM_CP_REPORT_FD"
STRICT_PORT_ON = "1"
STRICT_PORT_OFF = "0"
STOP_GRACE_SECONDS = 5
REPORT_MAX_BYTES = 256
LINE_END = b"\n"
NODE_VERSION_SECONDS = 10
NODE_VERSION_OPTION = "--version"
# Where the fix points when the front end states no range it can quote.
NODE_WANTED_BY_THE_MANIFEST = NODE_WANTED_FROM_MANIFEST.format(manifest=FRONT_END_MANIFEST_PATH)
FRONT_END_INSTALL = "cd {web} && " + shlex.join(NPM_CI_COMMAND)
UPGRADE_FIX = "move the project to another release with: helm-kit upgrade --to <tag>, or helm-kit rollback"
NODE_MISSING = "node is not on PATH; {fix}"
NODE_NEEDED = "the Control Plane needs node {engines} (from " + FRONT_END_MANIFEST_PATH + "); {fix}"
NODE_OUTSIDE_RANGE = "node on PATH is {version}; " + NODE_NEEDED
NODE_NAMES_NO_VERSION = (
    f"node on PATH reported no version to node {NODE_VERSION_OPTION} within {NODE_VERSION_SECONDS} s; " + NODE_NEEDED
)
WEB_RANGE_UNREADABLE = (
    FRONT_END_MANIFEST_PATH + " states its node range as {engines}, which harness web cannot read; " + UPGRADE_FIX
)
WEB_MANIFEST_UNREADABLE = (
    FRONT_END_MANIFEST_PATH
    + ' holds no text at "engines"."node", so harness web cannot tell which Node the front end needs; '
    + UPGRADE_FIX
)
FRONT_END_NOT_INSTALLED = "the Control Plane's front end is not installed in {web}; install it with: " + FRONT_END_INSTALL
CONFIG_LOAD_SECONDS = 10
CONFIG_FILE = "vite.config.ts"
# Vite's own loader imports the config and every plugin it names, binding no port: what a start loads first.
CONFIG_LOAD_SCRIPT = (
    f"import {{ loadConfigFromFile }} from 'vite'; "
    f"await loadConfigFromFile({{ command: 'serve', mode: 'development' }}, '{CONFIG_FILE}');"
)
FRONT_END_DOES_NOT_RUN = (
    "the Control Plane's front end does not run: its configuration did not load ({outcome}); reinstall it with: "
    + FRONT_END_INSTALL
)
CONFIG_EXITED = "exited {code}"
CONFIG_DID_NOT_FINISH = f"did not finish in {CONFIG_LOAD_SECONDS} s"


class WebEngines(FrozenModel):
    model_config = ConfigDict(extra="ignore")

    node: str


class WebManifest(FrozenModel):
    """The one key of the front end's package.json the harness reads; the kit reads the same key through a model of
    its own, because the harness may import no kit module but node_range."""

    model_config = ConfigDict(extra="ignore")

    engines: WebEngines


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
        LAUNCHER_PID_NAME: str(os.getpid()),
    }


def node_on_path(environ: Mapping[str, str]) -> str | None:
    """The node `environ`'s PATH finds, the one Vite would run on; None when there is none."""
    return shutil.which(NODE_PROGRAM, path=environ.get("PATH", os.defpath))


def node_version(environ: Mapping[str, str]) -> str | None:
    """The version the node on `environ`'s PATH reports, asked with the environment Vite would get, so the owner key
    never reaches it; None when there is no node or it names no version."""
    node = node_on_path(environ)
    if node is None:
        return None
    try:
        reported = subprocess.run(
            [node, NODE_VERSION_OPTION], env=base_environment(environ), stdin=subprocess.DEVNULL,
            capture_output=True, text=True, timeout=NODE_VERSION_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return version_of(reported.stdout)


def web_engines(layout: HarnessLayout) -> str | None:
    """The Node range this copy's front end states, or None when its package.json holds no text at engines.node."""
    try:
        return WebManifest.model_validate_json(layout.package_json.read_bytes()).engines.node
    except (OSError, ValidationError):
        return None


def node_range_problem(engines: str | None, environ: Mapping[str, str]) -> str | None:
    """Why the node on PATH, which is there, cannot run this copy's front end, or None when it can."""
    if engines is None:
        return WEB_MANIFEST_UNREADABLE
    if not is_readable(engines):
        return WEB_RANGE_UNREADABLE.format(engines=engines)
    fix = NODE_FIX.format(wanted=engines)
    version = node_version(environ)
    if version is None:
        return NODE_NAMES_NO_VERSION.format(engines=engines, fix=fix)
    if not allows(engines, version):
        return NODE_OUTSIDE_RANGE.format(version=version, engines=engines, fix=fix)
    return None


def config_problem(layout: HarnessLayout, environ: Mapping[str, str]) -> str | None:
    """Vite loads the front end's config once, as a start would, so a release missing a plugin is found before a start."""
    command = [NODE_PROGRAM, "--input-type=module", "-e", CONFIG_LOAD_SCRIPT]
    try:
        finished = subprocess.run(command, cwd=layout.web_folder, env=base_environment(environ), stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=CONFIG_LOAD_SECONDS)
    except subprocess.TimeoutExpired:
        outcome = CONFIG_DID_NOT_FINISH
    else:
        if finished.returncode == 0:
            return None
        outcome = CONFIG_EXITED.format(code=finished.returncode)
    return FRONT_END_DOES_NOT_RUN.format(outcome=outcome, web=layout.web_folder)


def front_end_problems(layout: HarnessLayout, environ: Mapping[str, str]) -> list[str]:
    """Why Vite would not start from this copy, as unprefixed sentences: whoever prints them names itself first."""
    problems = []
    engines = web_engines(layout)
    if node_on_path(environ) is None:
        wanted = engines if engines is not None and is_readable(engines) else NODE_WANTED_BY_THE_MANIFEST
        problems.append(NODE_MISSING.format(fix=NODE_FIX.format(wanted=wanted)))
    elif (range_problem := node_range_problem(engines, environ)) is not None:
        problems.append(range_problem)
    if not layout.vite_entry.is_file():
        problems.append(FRONT_END_NOT_INSTALLED.format(web=layout.web_folder))
    return problems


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
