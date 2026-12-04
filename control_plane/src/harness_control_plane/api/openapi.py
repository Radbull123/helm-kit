"""Prints the /api OpenAPI document for `npm run types`, which generates the front end's types from it; the app serves
none (openapi_url=None), and building it needs no project, memory or key."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI

from harness_control_plane.api.owner_routes import owner_api_router
from harness_control_plane.api.problems import api_openapi
from harness_control_plane.api.routes import api_router

DOCUMENT_INDENT = 2


def api_document() -> dict[str, Any]:
    app = FastAPI()
    app.include_router(api_router)
    app.include_router(owner_api_router)
    return api_openapi(app)


def main() -> None:
    print(json.dumps(api_document(), indent=DOCUMENT_INDENT, sort_keys=True))


if __name__ == "__main__":
    main()
