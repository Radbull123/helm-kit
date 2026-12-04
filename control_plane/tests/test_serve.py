"""The API container's door, started as the container starts it: `uvicorn --factory harness_control_plane.serve:app`."""

from __future__ import annotations

from control_plane.tests.control_plane_runs import LOOPBACK, MODULE, START_SECONDS, fetch
from control_plane.tests.host_runs import free_ports, start_api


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
