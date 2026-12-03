"""Which ports the Control Plane publishes: the launch variables, else the documented defaults."""

from __future__ import annotations

import pytest

from harness_control_plane.launch.ports import API_PORT_VARIABLE, WEB_PORT_VARIABLE, LaunchPorts


@pytest.mark.parametrize(
    ("variables", "expected"),
    [
        ({}, (18766, 18767)),
        ({WEB_PORT_VARIABLE: "19001", API_PORT_VARIABLE: "19002"}, (19001, 19002)),
        ({WEB_PORT_VARIABLE: "19001"}, (19001, 18767)),
    ],
    ids=["none given", "both given", "only the web port given"],
)
def test_launch_ports__when_given_at_launch__then_each_is_its_variable_else_its_default(monkeypatch, variables, expected):
    for name in (WEB_PORT_VARIABLE, API_PORT_VARIABLE):
        monkeypatch.delenv(name, raising=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    ports = LaunchPorts()

    assert (ports.web_port, ports.api_port) == expected
