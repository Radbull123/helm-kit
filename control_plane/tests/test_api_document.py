"""The document the front end's types are generated from is the API the app serves, with one error body."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from control_plane.tests.control_plane_runs import control_plane_app
from harness_control_plane.api.openapi import api_document
from harness_control_plane.api.routes import api_router
from helm_kit.runner import ToolRunner

TYPES_COMMAND = [sys.executable, "-m", "harness_control_plane.api.openapi"]  # what `npm run types` runs
# 403 from the host gate, 405 for another method and 500 for a crash can reach any route.
EVERY_ROUTE_ERRORS = {"403", "405", "500"}
# 422 where a route takes query parameters: without it FastAPI documents its own HTTPValidationError there.
QUERY_ROUTE_ERRORS = EVERY_ROUTE_ERRORS | {"422"}
# Only a record route can miss.
RECORD_ROUTE_ERRORS = QUERY_ROUTE_ERRORS | {"404"}
UNQUERIED_PATHS = {"/api/memory", "/api/settings"}
PROBLEM_CONTENT = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}


def errors_a_route_can_answer(path: str) -> set[str]:
    if "{record_id}" in path:
        return RECORD_ROUTE_ERRORS
    return EVERY_ROUTE_ERRORS if path in UNQUERIED_PATHS else QUERY_ROUTE_ERRORS


def test_api_document__when_dumped__then_it_describes_every_api_route_with_the_one_problem_body(memory_project):
    document = api_document()
    # The router's own routes: in FastAPI 0.162.7 an included router is one _IncludedRouter in app.routes.
    served = {(method, route.path) for route in api_router.routes for method in route.methods}
    documented = {(method.upper(), path) for path, operations in document["paths"].items() for method in operations}
    error_contents = [response.get("content") for operations in document["paths"].values() for operation in operations.values()
                      for code, response in operation["responses"].items() if code[0] in "45"]
    assert document == control_plane_app(memory_project).openapi()
    assert documented == served
    assert "HTTPValidationError" not in document["components"]["schemas"]
    assert "Problem" in document["components"]["schemas"]
    assert error_contents and all(content == PROBLEM_CONTENT for content in error_contents)


def test_api_document__when_dumped__then_each_route_documents_only_the_errors_it_can_answer():
    documented = {path: {code for code in operation["responses"] if code[0] in "45"}
                  for path, operations in api_document()["paths"].items() for operation in operations.values()}
    expected = {path: errors_a_route_can_answer(path) for path in documented}
    assert documented == expected


def test_types_command__when_run__then_it_prints_the_api_document(tmp_path: Path):
    printed = ToolRunner().run(TYPES_COMMAND, cwd=tmp_path)
    assert (printed.exit_code, json.loads(printed.stdout or "null")) == (0, api_document())
