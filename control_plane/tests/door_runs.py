"""What the door tests share: a stand-in `docker` that logs every call and answers from a scenario file, and `harness web` run as the owner runs it."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping
from pathlib import Path

from control_plane.tests.control_plane_runs import MEMORY_FOLDER
from control_plane.tests.host_runs import HostProcess, stack_name
from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import EXECUTABLE_MODE

SCENARIO_VARIABLE = "STAND_IN_DOCKER_SCENARIO"
DEFAULT_INFO = {"ServerVersion": "28.1.0", "OperatingSystem": "Ubuntu 24.04", "OSType": "linux",
                "SecurityOptions": ["name=seccomp,profile=builtin"]}
# Answers what the wrapper asks, from the scenario file the test rewrites between calls, and logs each call: the words, the
# folder it ran in and the HELM_ and HARNESS_WEB_ variables it was given. `compose up` returns at once, or holds until it is
# signalled, which is a first build in progress.
STAND_IN_DOCKER = '''
import json, os, signal, sys, time
from pathlib import Path

scenario = json.loads(Path(os.environ["STAND_IN_DOCKER_SCENARIO"]).read_text())
words = sys.argv[1:]
variables = {name: value for name, value in os.environ.items() if name.startswith(("HELM_", "HARNESS_WEB_"))}
with open(scenario["log"], "a") as log:
    log.write(json.dumps({"words": words, "cwd": os.getcwd(), "variables": variables}) + "\\n")


def answer(text, code=0):
    (sys.stdout if code == 0 else sys.stderr).write(text)
    sys.exit(code)


if words[:2] == ["compose", "version"]:
    answer(scenario["compose_error"], scenario["compose_exit"])
if words[:1] == ["info"]:
    if scenario["info"] is None:
        answer("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?\\n", 1)
    answer(json.dumps(scenario["info"]) + "\\n")
if "ps" in words:
    answer("".join(json.dumps(container) + "\\n" for container in scenario["ps"]))
if "up" in words and scenario["up"] == "wait":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    signal.signal(signal.SIGINT, lambda *_: sys.exit(0))
    while True:
        time.sleep(0.05)
sys.exit(0)
'''


class StandInDocker:
    """The stand-in `docker` of one test: its folder (to put first on PATH), the scenario it answers from and the log of what it was asked."""

    def __init__(self, tmp_path: Path) -> None:
        self.folder = tmp_path / "docker-bin"
        self.scenario_file = tmp_path / "docker-scenario.json"
        self.log = tmp_path / "docker-calls.jsonl"
        self.folder.mkdir()
        script = self.folder / "docker"
        script.write_text(f"#!{sys.executable}\n{STAND_IN_DOCKER}")
        script.chmod(EXECUTABLE_MODE)
        self.answer()

    def answer(self, **changes: object) -> None:
        """Rewrites the scenario: compose answers, `info` (None is a daemon that is down), `ps` (a list of containers) and `up` ("exit" or "wait")."""
        scenario = {"log": str(self.log), "compose_exit": 0, "compose_error": "", "info": DEFAULT_INFO, "ps": [], "up": "exit"}
        self.scenario_file.write_text(json.dumps({**scenario, **changes}))

    def environ(self) -> dict[str, str]:
        return {SCENARIO_VARIABLE: str(self.scenario_file)}

    def calls(self) -> list[dict[str, object]]:
        return [json.loads(line) for line in self.log.read_text().splitlines()] if self.log.exists() else []

    def up_calls(self) -> list[dict[str, object]]:
        return [call for call in self.calls() if "up" in call["words"]]


def run_web(project: Path, environ: Mapping[str, str], *arguments: str) -> CommandResult:
    """`harness web` to its end, as the owner's terminal sees it: the exit code, standard output and standard error apart."""
    return ToolRunner(dict(environ)).run([str(project / "harness" / "bin" / "harness"), "web", *arguments], cwd=project)


class HarnessWeb(HostProcess):
    """`harness web` as the owner starts it, in a session of its own so a test signals it alone; its output is read as it comes."""

    def __init__(self, project: Path, environ: Mapping[str, str], *arguments: str) -> None:
        super().__init__([str(project / "harness" / "bin" / "harness"), "web", *arguments], project, environ)


def calls_folder(project: Path, memory: Path | None = None) -> Path:
    """Where this stack's relay beats and takes calls, by the spec's layout."""
    return project / ".harness" / "state" / "control-pane" / "owner-calls" / stack_name(project, memory or project / MEMORY_FOLDER)
