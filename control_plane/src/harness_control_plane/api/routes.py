"""The /api routes: a collection and a record route per kind, from one table, so a later slice gives one collection its
query model by one entry, and each route has a literal path the document names."""

from __future__ import annotations

from collections.abc import Callable
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from starlette.responses import RedirectResponse, Response
from starlette.status import HTTP_308_PERMANENT_REDIRECT, HTTP_404_NOT_FOUND

from harness_control_plane.api.reading import collection_reply, record_reply
from harness_control_plane.api.replies import CollectionReply, RecordReply
from harness_control_plane.api.responses import API_REPLY_HEADERS
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.memory.graph import RELATION_OF_KIND
from harness_control_plane.memory.records import Kind

COLLECTIONS: dict[str, Kind] = {collection: kind for kind, collection in RELATION_OF_KIND.items()}

api_router = APIRouter(prefix="/api")


def cache_of(request: Request) -> IndexCache:
    return request.app.state.cache


def collection_endpoint(kind: Kind) -> Callable[[Request], CollectionReply]:
    def collection(request: Request) -> CollectionReply:
        return collection_reply(cache_of(request).current(), kind)

    return collection


def record_endpoint(kind: Kind) -> Callable[[Request, str], RecordReply | Response]:
    def record(request: Request, record_id: str) -> RecordReply | Response:
        index = cache_of(request).current()
        found = index.records.get(record_id)
        if found is None:
            raise HTTPException(status_code=HTTP_404_NOT_FOUND)
        if found.kind != kind:
            # Built with the API's headers itself: FastAPI sends a returned Response as it is.
            own_address = f"{api_router.prefix}/{RELATION_OF_KIND[found.kind]}/{quote(found.id, safe='')}"
            return RedirectResponse(own_address, status_code=HTTP_308_PERMANENT_REDIRECT, headers=API_REPLY_HEADERS)
        return record_reply(index, found)

    return record


for collection_name, collection_kind in COLLECTIONS.items():
    api_router.add_api_route(f"/{collection_name}", collection_endpoint(collection_kind), methods=["GET"],
                             name=f"{collection_kind}_collection", response_model=CollectionReply)
    api_router.add_api_route(f"/{collection_name}/{{record_id}}", record_endpoint(collection_kind), methods=["GET"],
                             name=f"{collection_kind}_record", response_model=RecordReply)
