"""What routes share: the query read with today's first-non-blank rule, and the screen served as a page or as an envelope."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request, Response
from starlette.responses import RedirectResponse

from harness_control_plane import contract
from harness_control_plane.memory.cache import IndexCache
from harness_control_plane.screens.pages import PageDrawer
from harness_control_plane.screens.screens import SCREENS, ScreenArgs
from harness_control_plane.screens.waiting import waiting_total
from harness_control_plane.web.errors import ViewNotFound
from harness_control_plane.web.responses import PageResponse

HTTP_FOUND = 302


def first_non_blank_query(request: Request) -> dict[str, str]:
    """The first value that is not empty wins for each key: `?q=&q=gate` is `gate`, `?q=` is no q at all."""
    query: dict[str, str] = {}
    for key, value in request.query_params.multi_items():
        if value:
            query.setdefault(key, value)
    return query


QueryValues = Annotated[dict[str, str], Depends(first_non_blank_query)]
WAITING_TYPE_PARAMETER = "type"


def waiting_types_asked(request: Request) -> tuple[str, ...]:
    return tuple(request.query_params.getlist(WAITING_TYPE_PARAMETER))


WaitingTypes = Annotated[tuple[str, ...], Depends(waiting_types_asked)]


def serve_page(request: Request, screen_name: str, args: ScreenArgs) -> Response:
    cache: IndexCache = request.app.state.cache
    drawer: PageDrawer = request.app.state.drawer
    index = cache.current()
    screen = SCREENS[screen_name]
    view = screen.build(index, args)
    if view is None:
        raise ViewNotFound
    location = screen.redirect(view)
    if location:
        return RedirectResponse(location, status_code=HTTP_FOUND)
    drawn = screen.draw(drawer, view, args, index.modules)
    return PageResponse(drawer.frame(drawn, index.modules, cache.loaded_at, waiting_total(index), cache.failure_note()))


def serve_envelope(request: Request, screen_name: str, args: ScreenArgs) -> Response:
    cache: IndexCache = request.app.state.cache
    index = cache.current()
    view = SCREENS[screen_name].build(index, args)
    if view is None:
        raise ViewNotFound
    return contract.EnvelopeResponse(contract.envelope(index, view))
