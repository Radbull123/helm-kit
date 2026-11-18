"""The document the front end's types are generated from is the one the app would serve: a route the app adds to its
schema and the dump leaves out would leave the front end's types without it."""

from __future__ import annotations

from control_plane.tests.control_plane_runs import control_plane_app
from harness_control_plane.api.openapi import api_document


def test_api_document__when_dumped__then_it_equals_the_apps_own(memory_project):
    assert api_document() == control_plane_app(memory_project).openapi()
