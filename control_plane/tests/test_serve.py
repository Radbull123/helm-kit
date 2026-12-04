"""The API container's door, started as the container starts it: `uvicorn --factory harness_control_plane.serve:app`."""

from __future__ import annotations

import pytest

from control_plane.tests.control_plane_runs import LOOPBACK, MODULE, START_SECONDS, TEST_OWNER_KEY, fetch
from control_plane.tests.host_runs import HostProcess, api_environ, free_ports, start_api, uvicorn_argv
from harness_control_plane.owner.keys import KEY_NAME

# A start outside compose that misses a variable the relay needs: one not set, one set to nothing.
RELAY_VARIABLE_GAPS = [
    pytest.param("HELM_CP_CALLS", None, id="HELM_CP_CALLS not set"),
    pytest.param("HELM_CP_NAME", "", id="HELM_CP_NAME empty"),
]


def test_serve__when_started_as_the_container_starts_it__then_the_api_answers_the_public_port_s_hosts_only(
    project, git_environ, tmp_path
):
    web_port, api_port = free_ports(2)
    api = start_api(project, git_environ["HOME"], web_port, api_port, tmp_path / "owner calls")
    try:
        api.wait_until_answers(api_port, "/api/memory", f"{LOOPBACK}:{web_port}", START_SECONDS)
        for_the_public_port = fetch(api_port, "/api/memory", f"{LOOPBACK}:{web_port}")
        for_its_own_port = fetch(api_port, "/api/memory", f"{LOOPBACK}:{api_port}")
    finally:
        api.stop()

    assert (for_the_public_port.status, MODULE.encode() in for_the_public_port.body) == (200, True)
    assert for_its_own_port.status == 403


@pytest.mark.parametrize(("variable", "value"), RELAY_VARIABLE_GAPS)
def test_serve__when_the_project_has_an_owner_key_and_a_relay_variable_is_missing__then_it_ends_naming_it_and_harness_web(
    project, git_environ, tmp_path, variable, value
):
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    web_port, api_port = free_ports(2)
    environ = api_environ(project, git_environ["HOME"], web_port, api_port, tmp_path / "owner calls")
    del environ[variable]
    if value is not None:
        environ[variable] = value
    api = HostProcess(uvicorn_argv(api_port), project, environ)
    try:
        exit_code = api.wait_until_ended(START_SECONDS)
    finally:
        api.stop()

    output = api.output()
    assert exit_code != 0, output
    assert variable in output and "harness web" in output, output
    assert "Traceback" not in output, output
