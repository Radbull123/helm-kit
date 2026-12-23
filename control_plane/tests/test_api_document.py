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
# 403 from the host gate, 405 for another method and 500 for a crash can reach any route.
EVERY_ROUTE_ERRORS = {"403", "405", "500"}
# 422 where a route takes query parameters: without it FastAPI documents its own HTTPValidationError there.
QUERY_ROUTE_ERRORS = EVERY_ROUTE_ERRORS | {"422"}
# Only a record route can miss.
RECORD_ROUTE_ERRORS = QUERY_ROUTE_ERRORS | {"404"}
UNQUERIED_PATHS = {"/api/memory", "/api/settings", "/api/access"}
PROBLEM_CONTENT = {"application/problem+json": {"schema": {"$ref": "#/components/schemas/Problem"}}}
# The members a problem body leaves out when it has nothing to say in them.
OPTIONAL_PROBLEM_MEMBERS = ("reason", "detail", "refusal", "current_status")
FORM_MEDIA_TYPE = "application/x-www-form-urlencoded"
# What an owner POST can answer besides every route's 403, 405 and 500: its form, its length, its size, its type, its rate.
POST_ERRORS = {"400", "411", "413", "415", "429"}
OWNER_ROUTE_ERRORS = {
    "/api/owner/unlock": EVERY_ROUTE_ERRORS | POST_ERRORS | {"404", "409"},
    "/api/owner/session": EVERY_ROUTE_ERRORS | {"404"},
    "/api/owner/lock": EVERY_ROUTE_ERRORS | POST_ERRORS,
    "/api/owner/previews": EVERY_ROUTE_ERRORS | POST_ERRORS | {"409"},
    "/api/owner/writes": EVERY_ROUTE_ERRORS | POST_ERRORS | {"409"},
    "/api/owner/changes": EVERY_ROUTE_ERRORS | POST_ERRORS | {"409"},
    "/api/owner/targets/{record_id}": RECORD_ROUTE_ERRORS,
    "/api/owner/chat": EVERY_ROUTE_ERRORS | {"404"},
    "/api/owner/chat/{record_id}/start": EVERY_ROUTE_ERRORS | POST_ERRORS | {"404", "422", "503"},
    "/api/owner/chat/{record_id}/finish": EVERY_ROUTE_ERRORS | POST_ERRORS | {"404", "422"},
    "/api/owner/chat/{record_id}/turns": EVERY_ROUTE_ERRORS | POST_ERRORS | {"404", "409", "422", "502", "503"},
}
# Neither digest read takes a query; each answers 503 when harness cannot read, and only the day can miss.
DIGEST_ROUTE_ERRORS = {"/api/digests": EVERY_ROUTE_ERRORS | {"503"}, "/api/digests/{day}": RECORD_ROUTE_ERRORS | {"503"}}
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


# The decides read answers a plain no for an id memory does not hold, so it never answers 404.
NEVER_MISSING_RECORD_PATHS = {"/api/waiting/decides/{record_id}"}


def errors_a_route_can_answer(path: str) -> set[str]:
    if "{record_id}" in path and path not in NEVER_MISSING_RECORD_PATHS:
        return RECORD_ROUTE_ERRORS
    return EVERY_ROUTE_ERRORS if path in UNQUERIED_PATHS else QUERY_ROUTE_ERRORS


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


def test_api_document__when_dumped__then_each_route_documents_only_the_errors_it_can_answer():
    documented = {path: {code for code in operation["responses"] if code[0] in "45"}
                  for path, operations in api_document()["paths"].items() for operation in operations.values()}
    named = {**OWNER_ROUTE_ERRORS, **DIGEST_ROUTE_ERRORS}
    expected = {path: named.get(path, errors_a_route_can_answer(path)) for path in documented}
    assert documented == expected


def test_api_document__when_dumped__then_each_owner_post_names_the_form_it_reads():
    document = api_document()
    schemas = document["components"]["schemas"]

    read = {path: fields_of_each_form(schemas, operations["post"]["requestBody"]["content"][FORM_MEDIA_TYPE]["schema"])
            for path, operations in document["paths"].items() if "post" in operations}

    assert read == OWNER_FORM_FIELDS


def test_api_document__when_dumped__then_every_member_a_problem_may_leave_out_is_optional_for_the_generated_types():
    problem = api_document()["components"]["schemas"]["Problem"]

    # openapi-typescript marks a field with a default as always present, but the server leaves each out when it has nothing to say.
    shapes = {name: (name in problem.get("required", []), "default" in problem["properties"][name]) for name in OPTIONAL_PROBLEM_MEMBERS}

    assert shapes == dict.fromkeys(OPTIONAL_PROBLEM_MEMBERS, (False, False))


def test_types_command__when_run__then_it_prints_the_api_document(tmp_path: Path):
    printed = ToolRunner().run(TYPES_COMMAND, cwd=tmp_path)
    assert (printed.exit_code, json.loads(printed.stdout or "null")) == (0, api_document())
