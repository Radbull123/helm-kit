"""The document the front end's types are generated from is the API the app serves, with one error body."""

from __future__ import annotations

from control_plane.tests.control_plane_runs import control_plane_app
from harness_control_plane.api.openapi import api_document
from harness_control_plane.api.routes import api_router

PROBLEM_CONTENT = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}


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
