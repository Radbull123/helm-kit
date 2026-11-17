"""The HTML pages: one three-line function per path."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from harness_control_plane.screens.owner_pages import OwnerAccess
from harness_control_plane.screens.screens import ScreenArgs
from harness_control_plane.web.dependencies import QueryValues, WaitingTypes, serve_page
from harness_control_plane.web.owner_routes import owner_access_of

page_router = APIRouter(include_in_schema=False)


@page_router.get("/")
def home(request: Request) -> Response:
    return serve_page(request, "home", ScreenArgs(argument="", query={}))


@page_router.get("/board/{module}")
def board(request: Request, module: str, query: QueryValues) -> Response:
    return serve_page(request, "board", ScreenArgs(argument=module, query=query))


@page_router.get("/r/{record_id}")
def record(request: Request, record_id: str, access: Annotated[OwnerAccess, Depends(owner_access_of)]) -> Response:
    return serve_page(request, "record", ScreenArgs(argument=record_id, query={}, owner_access=access))


@page_router.get("/questions")
def questions(request: Request, query: QueryValues) -> Response:
    return serve_page(request, "questions", ScreenArgs(argument="", query=query))


@page_router.get("/decisions")
def decisions(request: Request, query: QueryValues) -> Response:
    return serve_page(request, "decisions", ScreenArgs(argument="", query=query))


@page_router.get("/search")
def search(request: Request, query: QueryValues) -> Response:
    return serve_page(request, "search", ScreenArgs(argument="", query=query))


@page_router.get("/waiting")
def waiting(request: Request, types: WaitingTypes, query: QueryValues, access: Annotated[OwnerAccess, Depends(owner_access_of)]) -> Response:
    return serve_page(request, "waiting", ScreenArgs(argument="", query=query, choices=types, owner_access=access))


@page_router.get("/design")
def design(request: Request) -> Response:
    return serve_page(request, "design", ScreenArgs(argument="", query={}))
