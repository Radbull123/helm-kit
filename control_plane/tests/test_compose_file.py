"""The shipped compose file, rendered by Docker's own CLI (no daemon): where it publishes and what it refuses to render without."""

from __future__ import annotations

import json
import os

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT

pytestmark = pytest.mark.docker

COMPOSE_FOLDER = REPOSITORY_ROOT / "control_plane"
LAUNCH_VARIABLES = {
    "HELM_CP_NAME": "helm-cp-0123456789ab",
    "HELM_CP_UID": "501",
    "HELM_CP_GID": "20",
    "HELM_CP_PROJECT": "/work/shop",
    "HELM_CP_MEMORY": "/work/shop/helm-memory",
    "HELM_CP_STATE": "/work/shop/.harness/state",
    "HELM_CP_CALLS": "/work/shop/.harness/state/control-pane/owner-calls/helm-cp-0123456789ab",
    "HARNESS_WEB_SETTINGS_FILE": "/work/shop/.harness/state/harness-web.json",
    "HELM_WEB_PORT": "18866",
    "HELM_API_PORT": "18867",
}


def render(variables: dict[str, str]) -> CommandResult:
    """`docker compose config` with only the variables a test gives, as `harness web` runs compose: from the file's folder."""
    runner = ToolRunner({"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]})
    return runner.run(
        ["docker", "compose", "--project-directory", str(COMPOSE_FOLDER), "-f", str(COMPOSE_FOLDER / "compose.yaml"),
         "config", "--format", "json"],
        extra_environ=variables,
    )


def test_compose_file__when_every_launch_variable_is_given__then_each_service_publishes_its_given_port_on_loopback_only():
    rendered = render(LAUNCH_VARIABLES)

    assert rendered.exit_code == 0, rendered.stderr
    services = json.loads(rendered.stdout)["services"]
    published = {
        name: [(port["host_ip"], port["published"], port["target"]) for port in service["ports"]]
        for name, service in services.items()
    }
    assert published == {"api": [("127.0.0.1", "18867", 18867)], "web": [("127.0.0.1", "18866", 18866)]}


def test_compose_file__when_a_launch_variable_is_missing__then_it_refuses_naming_the_variable_and_the_fix():
    variables = {name: value for name, value in LAUNCH_VARIABLES.items() if name != "HELM_WEB_PORT"}

    refused = render(variables)

    assert refused.exit_code != 0
    assert "HELM_WEB_PORT" in refused.stderr
    assert "start the Control Plane with harness web" in refused.stderr
