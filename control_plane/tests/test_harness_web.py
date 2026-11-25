"""`harness web` and `harness web unlock` as the owner runs them, in a project whose harness is a copy of this tree:
a real launcher, a real Vite and a real API; each test has its own project, memory and ports."""

from __future__ import annotations

import fcntl
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
from enum import Enum
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict

from control_plane.tests.control_plane_runs import (
    CHOSEN_NAMES,
    DEAF_NODE,
    FALSE_REPORT_NODE,
    LEFTOVER_RECORD,
    LOOPBACK,
    MEMORY_FILES,
    MEMORY_FOLDER,
    PREFERRED_PORT_COUNT,
    RECORDING_NODE,
    SILENT_NODE,
    SLOW_VERSION_NODE,
    START_SECONDS,
    STOP_SECONDS,
    UNLOCK_URL,
    VERSION_NODE,
    WEB_PACKAGES,
    WRAPPER_NODE,
    accepts,
    fetch,
    holds_for,
    leftover_record,
    lock_file,
    node_first,
    path_without,
    pid_alive,
    port_is_free,
    preferred_port,
    record_file,
    run_unlock,
    stand_in_node,
    wait_until,
)
from harness_control_plane.launch.front_end import FrontEndProcess, PortReport
from harness_control_plane.launch.launcher import supervise
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES
from kit.tests.helm_kit_runs import FRONT_END_PACKAGES, make_repo, recording_npm

LOCK_FILE_MODE = 0o600
REPORTED_PORT_SEARCH = range(18900, 18999)  # above every preferred port: a port the stand-in front end claims and never binds
# What `unlock` must say when no Control Plane serves: the state it found, and the command that moves past it.
NOT_RUNNING = ("is not running for", "start it with: harness web")
STARTING = ("is starting", "run harness web unlock again in a few seconds")
SUPERVISED_STOP_SECONDS = 5  # the supervision tick, or the orphan watchdog's, plus a stop, with room to spare
SETTINGS_FILE = Path(".harness") / "state" / "harness-web.json"
PORT_VARIABLE = "HARNESS_WEB_PORT"
STOP_SIGNALS = [signal.SIGINT, signal.SIGTERM, signal.SIGHUP]
STOP_SIGNAL_NAMES = ["Ctrl-C", "SIGTERM", "a closed terminal's SIGHUP"]
# What `harness web` must say when one half stops on its own: which half, and the command that starts it again.
FRONT_END_STOPPED = ("the front end stopped", "start it again with: harness web")
# A settings file each command must refuse in one line, and what the line must say is wrong with it.
UNREADABLE_SETTINGS_FILES = [('{"port": 18000,}\n', "is not JSON"), ("[1]\n", "is not a JSON object"),
                             ('[["port", 18000]]\n', "is not a JSON object"), ('["ab"]\n', "is not a JSON object")]
UNREADABLE_SETTINGS_FILE_IDS = ["not JSON", "a JSON list", "a list of pairs", "a list of a two-letter string"]
NODE_TOOLS = frozenset({"node", "npm", "npx", "corepack"})
NPM_TOOLS = frozenset({"npm", "npx", "corepack"})
NO_MEMORY_FOLDER = "notes, not a memory"
API_STOPPED = ("the API stopped", "start it again with: harness web")


@pytest.mark.front_end
def test_harness_web__when_started_without_a_port__then_it_opens_its_preferred_port_and_prints_it(
    project, owner_environ, start_harness_web, record_property
):
    preferred = preferred_port(project, project / MEMORY_FOLDER)
    assert port_is_free(preferred), f"port {preferred} is taken on this machine, so this case cannot tell"
    started_at = time.monotonic()

    port = start_harness_web(project, owner_environ).port()

    record_property("start_to_url_seconds", round(time.monotonic() - started_at, 2))
    assert port == preferred
    assert fetch(port, "/api/memory", f"{LOOPBACK}:{port}").status == 200


@pytest.mark.front_end
def test_harness_web__when_its_preferred_port_is_held__then_it_opens_a_later_port_and_prints_it(
    project, owner_environ, start_harness_web
):
    preferred = preferred_port(project, project / MEMORY_FOLDER)
    # Only the port this case holds is asserted on: a port it merely checked another process could take before Vite.
    with socket.create_server((LOOPBACK, preferred)):
        port = start_harness_web(project, owner_environ).port()

        assert preferred < port < preferred + PREFERRED_PORT_COUNT
        assert fetch(port, "/api/memory", f"{LOOPBACK}:{port}").status == 200


@pytest.mark.front_end
def test_unlock__when_its_control_plane_took_the_next_free_port__then_it_names_that_port(
    project, owner_environ, start_harness_web
):
    preferred = preferred_port(project, project / MEMORY_FOLDER)
    with socket.create_server((LOOPBACK, preferred)):
        port = start_harness_web(project, owner_environ).port()
        unlocked = run_unlock(project, owner_environ)
    assert unlocked.exit_code == 0, unlocked
    assert port != preferred
    assert [int(found) for found in UNLOCK_URL.findall(unlocked.stdout)] == [port]


@pytest.mark.front_end
def test_harness_web__when_a_leftover_record_names_a_live_process__then_a_new_start_is_not_blocked(
    project, owner_environ, start_harness_web
):
    memory = project / MEMORY_FOLDER
    leftover_record(project, memory, json.dumps(
        {"pid": os.getpid(), "front_end_pid": os.getpid(), "memory_root": str(memory), **LEFTOVER_RECORD}))
    web = start_harness_web(project, owner_environ)
    port = web.port()
    assert (web.record()["pid"], web.record()["ui_port"]) == (web.process.pid, port)


@pytest.mark.front_end
def test_harness_web__when_a_memory_copy_runs_beside_the_project_s_own__then_each_unlock_names_its_own_url(
    project, owner_environ, git_environ, start_harness_web
):
    """Proves only the sequential case: the second starts after the first has its port, and each memory has its own preferred
    port, so no start here has to move off a port the other holds."""
    copy = make_repo(project / "memory copy", git_environ, MEMORY_FILES)
    own_port = start_harness_web(project, owner_environ).port()
    copy_port = start_harness_web(project, owner_environ, "--memory", "./memory copy/").port(memory=copy)

    own_unlock = run_unlock(project, owner_environ)
    copy_unlock = run_unlock(project, owner_environ, "--memory", str(copy))

    assert own_port != copy_port
    assert [int(found) for found in UNLOCK_URL.findall(own_unlock.stdout)] == [own_port], own_unlock
    assert [int(found) for found in UNLOCK_URL.findall(copy_unlock.stdout)] == [copy_port], copy_unlock


@pytest.mark.front_end
def test_harness_web__when_the_same_control_plane_is_started_twice_at_once__then_exactly_one_runs(
    project, owner_environ, start_harness_web
):
    # A record left by an earlier run, so the refused start could only name the stale URL if the record outlived the lock.
    a_leftover_record(project, project / MEMORY_FOLDER)
    starts = [start_harness_web(project, owner_environ), start_harness_web(project, owner_environ)]
    wait_until(lambda: any(web.has_url() for web in starts) and any(web.process.poll() is not None for web in starts),
               START_SECONDS, "one start serving and the other ending")
    (serving,) = [web for web in starts if web.has_url()]
    (refused,) = [web for web in starts if web.process.poll() is not None]
    assert refused.process.returncode == 2, refused.output()
    port = serving.port()
    assert (f"is already running at http://127.0.0.1:{port}/" in refused.output()
            or "is starting; run harness web again in a few seconds" in refused.output()), refused.output()


def none_ran(project: Path, memory: Path) -> int | None:
    return None


def a_leftover_record(project: Path, memory: Path) -> int | None:
    leftover_record(project, memory, json.dumps(
        {"pid": os.getpid(), "front_end_pid": os.getpid(), "memory_root": str(memory), **LEFTOVER_RECORD}))
    return None


def an_unreadable_record(project: Path, memory: Path) -> int | None:
    leftover_record(project, memory, '{"pid": ')
    return None


def a_lock_held_with_no_record(project: Path, memory: Path) -> int | None:
    lock_file(project, memory).parent.mkdir(parents=True, exist_ok=True)
    held = os.open(lock_file(project, memory), os.O_RDWR | os.O_CREAT, LOCK_FILE_MODE)
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    return held


def a_lock_held_with_a_record_no_run_writes(project: Path, memory: Path) -> int | None:
    leftover_record(project, memory, json.dumps(
        {"pid": os.getpid(), "front_end_pid": os.getpid(), "memory_root": str(memory), **LEFTOVER_RECORD, "ui_port": 0}))
    return a_lock_held_with_no_record(project, memory)


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        (none_ran, NOT_RUNNING),
        (a_leftover_record, NOT_RUNNING),
        (an_unreadable_record, NOT_RUNNING),
        (a_lock_held_with_no_record, STARTING),
        (a_lock_held_with_a_record_no_run_writes, STARTING),
    ],
    ids=["none ran", "a leftover record with a free lock", "an unreadable record with a free lock", "a lock held with no record",
         "a lock held with a record whose port is 0"],
)
def test_unlock__when_its_control_plane_is_not_running__then_it_refuses_saying_how_to_go_on(
    project, owner_environ, case, expected
):
    held = case(project, project / MEMORY_FOLDER)
    try:
        unlocked = run_unlock(project, owner_environ)
    finally:
        if held is not None:
            os.close(held)
    assert unlocked.exit_code == 2, unlocked
    assert all(fragment in unlocked.stderr for fragment in expected), unlocked
    assert "Unlock code" not in unlocked.stdout


@pytest.mark.front_end
def test_front_end__when_the_owner_key_is_in_the_launcher_s_environment__then_the_front_end_starts_without_it(
    tmp_path, project, owner_environ, start_harness_web
):
    recorded = tmp_path / "node-environments"
    node_folder = stand_in_node(tmp_path / "node-bin", RECORDING_NODE.format(
        record=shlex.quote(str(recorded)), node=shlex.quote(shutil.which("node"))))
    environ = {**node_first(owner_environ, node_folder), "SOME_SHELL_VAR": "from the owner's shell"}

    start_harness_web(project, environ).port()

    names = {line.split("=", 1)[0] for line in recorded.read_text().splitlines() if "=" in line}
    assert KEY_NAME not in names
    assert "SOME_SHELL_VAR" not in names
    assert CHOSEN_NAMES <= names


@pytest.mark.front_end
def test_control_plane__when_running__then_both_servers_listen_on_127_0_0_1_only(project, owner_environ, start_harness_web):
    web = start_harness_web(project, owner_environ)
    port = web.port()
    record = web.record()
    assert (record["ui_address"], record["api_address"]) == (LOOPBACK, LOOPBACK)
    for listening in (port, record["api_port"]):
        assert accepts(LOOPBACK, listening)
        assert not accepts("::1", listening)


@pytest.mark.front_end
def test_harness_web__when_the_front_end_reports_another_address__then_it_starts_nothing(
    tmp_path, project, owner_environ, start_harness_web
):
    reported_port = next(port for port in REPORTED_PORT_SEARCH if port_is_free(port))
    started = tmp_path / "front-end-pid"
    node_folder = stand_in_node(tmp_path / "node-bin", FALSE_REPORT_NODE.format(
        python=sys.executable, port=reported_port, started=str(started)))
    environ = node_first(owner_environ, node_folder)
    web = start_harness_web(project, environ)
    assert web.ended(START_SECONDS) == 1, web.output()
    web.adopt_front_end(int(started.read_text()))
    assert "the front end did not start, so nothing is running" in web.output()
    assert not record_file(project, project / MEMORY_FOLDER).exists()
    assert not pid_alive(web.front_end_pid)


@pytest.mark.front_end
@pytest.mark.parametrize("stop_signal", STOP_SIGNALS, ids=STOP_SIGNAL_NAMES)
def test_harness_web__when_stopped_by_a_signal__then_it_stops_the_front_end_and_the_api_and_exits_0(
    project, owner_environ, start_harness_web, stop_signal
):
    web = start_harness_web(project, owner_environ)
    web.port()
    record = web.record()

    web.signal(stop_signal)

    assert web.ended() == 0, web.output()  # the API serves in the launcher's own process, so this exit is its stop too
    wait_until(lambda: not pid_alive(record["front_end_pid"]), STOP_SECONDS, "the front end ending")
    assert not record_file(project, project / MEMORY_FOLDER).exists()
    assert "front end stopped" not in web.output()


class PortPin(Enum):
    OPTION = "--port"
    VARIABLE = "HARNESS_WEB_PORT"
    SETTINGS_FILE = "the settings file"


class VersionNodeEnviron(BaseModel):
    """An environment whose node only answers its version, and the file it notes each question in."""

    model_config = ConfigDict(frozen=True)

    environ: dict[str, str]
    asked: Path


def version_node_environ(tmp_path: Path, environ: dict[str, str], version: str) -> VersionNodeEnviron:
    asked = tmp_path / "node-asked"
    folder = stand_in_node(tmp_path / "node-bin", VERSION_NODE.format(record=shlex.quote(str(asked)), version=version))
    return VersionNodeEnviron(environ=node_first(environ, folder), asked=asked)


@pytest.mark.parametrize("pinned_by", list(PortPin), ids=[pin.value for pin in PortPin])
def test_harness_web__when_its_pinned_port_is_taken__then_it_starts_nothing_and_names_where_the_port_was_pinned(
    tmp_path, project, owner_environ, start_harness_web, pinned_by
):
    settings_file = project / SETTINGS_FILE
    with socket.create_server((LOOPBACK, 0)) as taken:
        port = taken.getsockname()[1]
        arguments, variables = (), {}
        if pinned_by is PortPin.OPTION:
            arguments = ("--port", str(port))
        elif pinned_by is PortPin.VARIABLE:
            variables = {PORT_VARIABLE: str(port)}
        else:
            settings_file.parent.mkdir(parents=True, exist_ok=True)
            settings_file.write_text(json.dumps({"port": port}))
        version_node = version_node_environ(tmp_path, {**owner_environ, **variables}, "22.12.0")
        web = start_harness_web(project, version_node.environ, *arguments)
        assert web.ended(START_SECONDS) == 2, web.output()
    named = {PortPin.OPTION: "--port", PortPin.VARIABLE: PORT_VARIABLE, PortPin.SETTINGS_FILE: f"port in {settings_file}"}
    assert all(part in web.output() for part in (f"port {port} is in use", named[pinned_by], "remove it")), web.output()
    assert version_node.asked.read_text().splitlines() == ["--version"]


def write_settings_file(project: Path, text: str) -> Path:
    settings_file = project / SETTINGS_FILE
    settings_file.parent.mkdir(parents=True, exist_ok=True)
    settings_file.write_text(text)
    return settings_file


@pytest.mark.parametrize(("text", "problem"), UNREADABLE_SETTINGS_FILES, ids=UNREADABLE_SETTINGS_FILE_IDS)
def test_harness_web__when_its_settings_file_is_not_a_json_object__then_it_refuses_in_one_line_naming_the_file(
    tmp_path, project, owner_environ, start_harness_web, text, problem
):
    settings_file = write_settings_file(project, text)
    version_node = version_node_environ(tmp_path, owner_environ, "22.12.0")

    web = start_harness_web(project, version_node.environ)

    assert web.ended(START_SECONDS) == 2, web.output()
    assert web.output().splitlines() == [web.output()], web.output()
    assert all(part in web.output() for part in (str(settings_file), problem, "correct it")), web.output()
    assert not version_node.asked.exists()


@pytest.mark.parametrize(("text", "problem"), UNREADABLE_SETTINGS_FILES, ids=UNREADABLE_SETTINGS_FILE_IDS)
def test_unlock__when_its_settings_file_is_not_a_json_object__then_it_refuses_in_one_line_naming_the_file(
    project, owner_environ, text, problem
):
    settings_file = write_settings_file(project, text)

    unlocked = run_unlock(project, owner_environ)

    assert (unlocked.exit_code, unlocked.stdout) == (2, ""), unlocked
    assert unlocked.stderr.splitlines() == [unlocked.stderr.rstrip("\n")], unlocked
    assert all(part in unlocked.stderr for part in (str(settings_file), problem, "correct it")), unlocked


@pytest.mark.parametrize(
    ("arguments", "settings_text", "named"),
    [
        (("--memory", NO_MEMORY_FOLDER), None, "harness web unlock: --memory: "),
        ((), '{"port": 0}\n', "harness web unlock: port: "),
    ],
    ids=["--memory that is no memory folder", "a settings file's port 0"],
)
def test_unlock__when_a_setting_is_no_valid_value__then_it_refuses_in_one_line_naming_it_as_typed(
    project, owner_environ, arguments, settings_text, named
):
    (project / NO_MEMORY_FOLDER).mkdir()
    if settings_text is not None:
        write_settings_file(project, settings_text)

    unlocked = run_unlock(project, owner_environ, *arguments)

    assert (unlocked.exit_code, unlocked.stdout) == (2, ""), unlocked
    assert unlocked.stderr.splitlines() == [unlocked.stderr.rstrip("\n")], unlocked
    assert unlocked.stderr.startswith(named), unlocked


@pytest.mark.parametrize(
    ("remove_front_end", "node", "expected"),
    [
        (True, "22.12.0", ("the Control Plane's front end is not installed in", "npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts")),
        (False, "22.11.0", ("node on PATH is 22.11.0", "^20.19.0 || >=22.12.0", "brew install node")),
        (False, None, ("node is not on PATH", "^20.19.0 || >=22.12.0", "brew install node")),
    ],
    ids=["node_modules absent", "node 22.11.0", "no node on PATH"],
)
def test_harness_web__when_its_front_end_cannot_run__then_it_starts_nothing_and_names_the_fix(
    tmp_path, project, owner_environ, start_harness_web, remove_front_end, node, expected
):
    if remove_front_end and (project / WEB_PACKAGES).is_symlink():
        (project / WEB_PACKAGES).unlink()
    if node is None:
        version_node = VersionNodeEnviron(environ=path_without(owner_environ, NODE_TOOLS, tmp_path / "bin"),
                                          asked=tmp_path / "node-asked")
    else:
        version_node = version_node_environ(tmp_path, owner_environ, node)
    web = start_harness_web(project, version_node.environ)
    assert web.ended(START_SECONDS) == 2, web.output()
    assert all(fragment in web.output() for fragment in expected), web.output()
    asked = version_node.asked.read_text().splitlines() if version_node.asked.exists() else []
    assert asked == ([] if node is None else ["--version"])


VITE_TEMP_FOLDER = ".vite-temp"


def packages_without(project: Path, scope: str, package: str) -> None:
    """The project's node_modules as links to each package of this checkout's, the one named left out. Vite's temp
    folder is not linked: Vite imports the bundled config from there, and a link would find the plugin beside it."""
    packages = project / WEB_PACKAGES
    packages.unlink()
    packages.mkdir()
    for entry in FRONT_END_PACKAGES.iterdir():
        if entry.name not in (scope, VITE_TEMP_FOLDER):
            (packages / entry.name).symlink_to(entry)
    (packages / scope).mkdir()
    for entry in (FRONT_END_PACKAGES / scope).iterdir():
        if entry.name != package:
            (packages / scope / entry.name).symlink_to(entry)


@pytest.mark.front_end
def test_harness_web__when_a_runtime_package_is_missing__then_it_starts_nothing_and_names_the_reinstall(
    project, owner_environ, start_harness_web
):
    packages_without(project, "@vitejs", "plugin-vue")

    web = start_harness_web(project, owner_environ)

    assert web.ended(START_SECONDS) == 2, web.output()
    assert all(part in web.output() for part in ("configuration did not load", "npm ci --omit=dev --include=prod --no-dev --no-also --production --ignore-scripts")), web.output()


@pytest.mark.parametrize(
    ("arguments", "variables", "named"),
    [
        (("--port", "0"), {}, "harness web: --port: "),
        (("--port", "x"), {}, "--port: "),
        (("--port", "65536"), {}, "harness web: --port: "),
        ((), {"HARNESS_WEB_PORT": "abc"}, "harness web: HARNESS_WEB_PORT: "),
    ],
    ids=["--port 0", "--port x", "--port 65536", "HARNESS_WEB_PORT=abc"],
)
def test_harness_web__when_the_port_given_is_no_port__then_it_refuses_naming_it_as_typed(
    tmp_path, project, owner_environ, start_harness_web, arguments, variables, named
):
    version_node = version_node_environ(tmp_path, {**owner_environ, **variables}, "22.12.0")
    web = start_harness_web(project, version_node.environ, *arguments)
    assert web.ended(START_SECONDS) == 2, web.output()
    assert named in web.output()
    assert "Traceback" not in web.output()
    assert not version_node.asked.exists()


@pytest.mark.front_end
@pytest.mark.parametrize("stop_signal", STOP_SIGNALS, ids=STOP_SIGNAL_NAMES)
def test_harness_web__when_stopped_by_a_signal_while_its_front_end_starts__then_it_stops_the_front_end_and_exits_0(
    tmp_path, project, owner_environ, start_harness_web, stop_signal
):
    started = tmp_path / "front-end-pid"
    node_folder = stand_in_node(tmp_path / "node-bin", SILENT_NODE.format(python=sys.executable, started=str(started)))
    web = start_harness_web(project, node_first(owner_environ, node_folder))
    wait_until(started.is_file, START_SECONDS, "the front end starting")
    web.adopt_front_end(int(started.read_text()))

    web.signal(stop_signal)

    assert web.ended() == 0, web.output()
    wait_until(lambda: not pid_alive(web.front_end_pid), STOP_SECONDS, "the front end ending")


@pytest.mark.front_end
def test_harness_web__when_a_second_stop_signal_comes_while_it_stops_its_front_end__then_it_still_stops_it_and_exits_0(
    tmp_path, project, owner_environ, start_harness_web
):
    started, stop_asked = tmp_path / "front-end-pid", tmp_path / "front-end-stop-asked"
    node_folder = stand_in_node(tmp_path / "node-bin", DEAF_NODE.format(
        python=sys.executable, started=str(started), stop_asked=str(stop_asked)))
    web = start_harness_web(project, node_first(owner_environ, node_folder))
    wait_until(started.is_file, START_SECONDS, "the front end starting")
    web.adopt_front_end(int(started.read_text()))
    web.signal(signal.SIGINT)
    wait_until(stop_asked.is_file, STOP_SECONDS, "the launcher asking the front end to stop")

    web.signal(signal.SIGINT)

    assert web.ended() == 0, web.output()
    assert not pid_alive(web.front_end_pid)


def test_harness_web__when_stopped_by_a_signal_while_it_asks_node_its_version__then_it_exits_0_saying_nothing(
    tmp_path, project, owner_environ, start_harness_web
):
    asked = tmp_path / "node-asked"
    node_folder = stand_in_node(tmp_path / "node-bin", SLOW_VERSION_NODE.format(record=shlex.quote(str(asked))))
    web = start_harness_web(project, node_first(owner_environ, node_folder))
    wait_until(asked.is_file, START_SECONDS, "the launcher asking node its version")

    web.signal(signal.SIGTERM)

    assert web.ended() == 0, web.output()
    assert web.output() == ""


@pytest.mark.front_end
def test_harness_web__when_the_front_end_ends__then_the_api_stops_the_record_goes_and_it_exits_1(
    project, owner_environ, start_harness_web
):
    web = start_harness_web(project, owner_environ)
    web.port()
    record = web.record()

    os.kill(record["front_end_pid"], signal.SIGKILL)

    wait_until(lambda: not accepts(LOOPBACK, record["api_port"]), SUPERVISED_STOP_SECONDS, "the API port closing")
    assert web.ended() == 1, web.output()
    assert all(part in web.output() for part in FRONT_END_STOPPED), web.output()
    assert not record_file(project, project / MEMORY_FOLDER).exists()


def test_supervision__when_the_api_stops_while_the_front_end_runs__then_it_names_the_api(tmp_path):
    # Nothing outside the launcher can end its API thread, so this drives supervision itself; the case above is the real one.
    front_end_process = subprocess.Popen(["sleep", str(START_SECONDS)])
    report_reader, report_writer = os.pipe()
    stopped_api = threading.Thread(target=lambda: None)
    stopped_api.start()
    stopped_api.join()
    try:
        stopped = supervise(threading.Event(), FrontEndProcess(front_end_process, report_reader), stopped_api)
    finally:
        front_end_process.kill()
        front_end_process.wait()
        os.close(report_reader)
        os.close(report_writer)
    assert stopped is not None
    assert all(part in stopped for part in API_STOPPED), stopped


@pytest.mark.front_end
def test_front_end__when_its_launcher_is_killed__then_it_exits_on_its_own(project, owner_environ, start_harness_web):
    web = start_harness_web(project, owner_environ)
    web.port()
    front_end_pid = web.record()["front_end_pid"]

    web.signal(signal.SIGKILL)
    web.ended()  # reaped, as the owner's shell reaps it: a dead launcher nobody reaps still holds its pid

    wait_until(lambda: not pid_alive(front_end_pid), SUPERVISED_STOP_SECONDS, "the orphaned front end ending")


@pytest.mark.front_end
def test_harness_web__when_node_runs_under_a_wrapper_that_does_not_exec_it__then_the_control_plane_stays_up(
    tmp_path, project, owner_environ, start_harness_web
):
    node_folder = stand_in_node(tmp_path / "node-bin", WRAPPER_NODE.format(node=shlex.quote(shutil.which("node"))))
    web = start_harness_web(project, node_first(owner_environ, node_folder))
    port = web.port()

    assert holds_for(lambda: web.process.poll() is None, SUPERVISED_STOP_SECONDS), web.output()
    assert fetch(port, "/api/memory", f"{LOOPBACK}:{port}").status == 200


@pytest.mark.parametrize("key", [None, "k" * (MIN_KEY_BYTES - 1)], ids=["no key", "a key of 31 bytes"])
def test_unlock__when_there_is_no_owner_key__then_it_prints_no_code_but_where_to_add_one(project, owner_environ, key):
    environ = {name: value for name, value in owner_environ.items() if name != KEY_NAME} | ({KEY_NAME: key} if key else {})

    unlocked = run_unlock(project, environ)

    assert (unlocked.exit_code, unlocked.stdout) == (1, ""), unlocked
    assert all(part in unlocked.stderr for part in (KEY_NAME, str(project / ".env"))), unlocked
    assert key is None or key not in unlocked.stderr


def test_harness_web__when_its_memory_folder_holds_no_modules__then_it_starts_nothing_and_names_the_folder(
    tmp_path, project, owner_environ, start_harness_web
):
    not_a_memory = project / NO_MEMORY_FOLDER
    not_a_memory.mkdir()
    (not_a_memory / "notes.md").write_text("mine\n")
    version_node = version_node_environ(tmp_path, owner_environ, "22.12.0")

    web = start_harness_web(project, version_node.environ, "--memory", str(not_a_memory))

    assert web.ended(START_SECONDS) == 2, web.output()
    assert all(part in web.output() for part in ("--memory", str(not_a_memory), "modules/")), web.output()
    assert not version_node.asked.exists()


@pytest.mark.front_end
def test_harness_web__when_it_serves__then_it_never_runs_npm(tmp_path, project, owner_environ, start_harness_web):
    record = tmp_path / "npm-was-run.env"
    without_npm = path_without(owner_environ, NPM_TOOLS, tmp_path / "bin")
    recording = recording_npm(tmp_path / "recording", shutil.which("npm"), record)
    environ = {**without_npm, "PATH": f"{recording}{os.pathsep}{without_npm['PATH']}"}

    port = start_harness_web(project, environ).port()

    assert fetch(port, "/api/memory", f"{LOOPBACK}:{port}").status == 200
    assert not record.exists()


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (b'{"address": "127.0.0.1", "port": 1}\n', 1),
        (b'{"address": "127.0.0.1", "port": 65535}\n', 65535),
        (b'{"address": "127.0.0.1", "port": 0}\n', None),
        (b'{"address": "127.0.0.1", "port": 65536}\n', None),
        (b'{"address": "127.0.0.1", "port": "18000"}\n', None),
        (b'{"address": "127.0.0.1", "port": 18000.5}\n', None),
        (b'{"address": "127.0.0.1", "port": true}\n', None),
        (b'{"address": "127.0.0.1"}\n', None),
    ],
    ids=["port 1", "port 65535", "port 0", "port 65536", "a string", "a fraction", "a boolean", "no port"],
)
def test_port_report__when_read__then_only_one_integer_in_1_to_65535_is_taken(report, expected):
    # The report comes through a pipe the test writes, as the front end would; the process only owns it.
    front_end_process = subprocess.Popen(["true"])
    report_reader, report_writer = os.pipe()
    try:
        os.write(report_writer, report)
        os.close(report_writer)
        reported = FrontEndProcess(front_end_process, report_reader).reported(STOP_SECONDS)
    finally:
        front_end_process.wait()
    assert (reported.port if isinstance(reported, PortReport) else None) == expected
