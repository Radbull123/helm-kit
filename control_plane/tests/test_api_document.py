"""The document the front end's types are generated from is the API the app serves, with one error body."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from control_plane.tests.control_plane_runs import control_plane_app
from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.openapi import api_document
from harness_control_plane.api.routers import api_routers
from helm_kit.runner import ToolRunner

TYPES_COMMAND = [sys.executable, "-m", "harness_control_plane.api.openapi"]  # what `npm run types` runs
PROBLEM_CONTENT = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
FORM_MEDIA_TYPE = "application/x-www-form-urlencoded"
# The fields each owner POST's form names; a union's members each on their own.
OWNER_FORM_FIELDS = {
    "/api/owner/unlock": {frozenset({"code"})},
    "/api/owner/lock": {frozenset({"csrf"})},
    "/api/owner/previews": {frozenset({"kind", "question_id", "mode", "rec_tag", "words", "csrf"}),
                            frozenset({"kind", "decision_id", "verdict", "rec_tag", "words", "csrf"})},
    "/api/owner/writes": {frozenset({"kind", "question_id", "mode", "rec_tag", "words", "csrf", "confirm"}),
                          frozenset({"kind", "decision_id", "verdict", "rec_tag", "words", "csrf", "confirm"})},
    "/api/owner/changes": {frozenset({"kind", "module", "feature_id", "to", "from_status", "csrf"}),
                           frozenset({"kind", "record_id", "turn_id", "text", "csrf"}),
                           frozenset({"kind", "module", "feature_id", "item_id", "tag", "csrf"}),
                           frozenset({"kind", "module", "feature_id", "text", "csrf"})},
    "/api/owner/chat/{record_id}/start": {frozenset({"csrf"})},
    "/api/owner/chat/{record_id}/finish": {frozenset({"csrf"})},
    "/api/owner/chat/{record_id}/turns": {frozenset({"text", "csrf"})},
}


def resolved(schemas: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    """The schema a reference names; a reference that names none raises KeyError, which is the failure."""
    return schemas[schema["$ref"].rsplit("/", 1)[1]] if "$ref" in schema else schema


def fields_of_each_form(schemas: dict[str, Any], schema: dict[str, Any]) -> set[frozenset[str]]:
    form = resolved(schemas, schema)
    return {frozenset(resolved(schemas, member)["properties"]) for member in form.get("oneOf", [form])}


def test_api_document__when_dumped__then_it_describes_every_api_route_with_the_one_problem_body(memory_project):
    document = api_document()
    # The router's own routes: in FastAPI 0.162.7 an included router is one _IncludedRouter in app.routes.
    served = {(method, route.path) for router in api_routers(Providers.unbound()) for route in router.routes for method in route.methods}
    documented = {(method.upper(), path) for path, operations in document["paths"].items() for method in operations}
    error_contents = [response.get("content") for operations in document["paths"].values() for operation in operations.values()
                      for code, response in operation["responses"].items() if code[0] in "45"]
    assert document == control_plane_app(memory_project).openapi()
    assert documented == served
    assert "HTTPValidationError" not in document["components"]["schemas"]
    assert "Problem" in document["components"]["schemas"]
    assert error_contents and all(content == PROBLEM_CONTENT for content in error_contents)


def test_api_document__when_dumped__then_each_owner_post_names_the_form_it_reads():
    document = api_document()
    schemas = document["components"]["schemas"]

    read = {path: fields_of_each_form(schemas, operations["post"]["requestBody"]["content"][FORM_MEDIA_TYPE]["schema"])
            for path, operations in document["paths"].items() if "post" in operations}

    assert read == OWNER_FORM_FIELDS


def test_types_command__when_run__then_it_prints_the_api_document(tmp_path: Path):
    printed = ToolRunner().run(TYPES_COMMAND, cwd=tmp_path)
    assert (printed.exit_code, json.loads(printed.stdout or "null")) == (0, api_document())
