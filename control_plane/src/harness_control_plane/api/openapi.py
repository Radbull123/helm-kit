"""Prints the /api OpenAPI document for `npm run types`, which generates the front end's types from it; the app serves
none (openapi_url=None), and building it needs no project, memory or key."""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI

from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.problems import api_openapi
from harness_control_plane.api.routers import api_routers

DOCUMENT_INDENT = 2


def api_document() -> dict[str, Any]:
    app = FastAPI()
    for router in api_routers(Providers.unbound()):
        app.include_router(router)
    return api_openapi(app)


def main() -> None:
    print(json.dumps(api_document(), indent=DOCUMENT_INDENT, sort_keys=True))


if __name__ == "__main__":
    main()
