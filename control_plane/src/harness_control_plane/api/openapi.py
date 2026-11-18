"""Prints the /api OpenAPI document for `npm run types`, which generates the front end's types from it.

The app itself never serves the document (`openapi_url=None`), and building it needs no project, memory or key.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI

from harness_control_plane.web.api_routes import api_router
from harness_control_plane.web.owner_routes import owner_session_router, owner_writes_router

DOCUMENT_INDENT = 2


def api_document() -> dict[str, Any]:
    app = FastAPI()
    for router in (api_router, owner_session_router, owner_writes_router):
        app.include_router(router)
    return app.openapi()


def main() -> None:
    print(json.dumps(api_document(), indent=DOCUMENT_INDENT, sort_keys=True))


if __name__ == "__main__":
    main()
