"""What routes share: the query read with today's first-non-blank rule, a screen served as a page, and a view served as an envelope."""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import Depends, Request, Response
from starlette.responses import RedirectResponse

from harness_control_plane.api.envelope import Envelope, envelope
from harness_control_plane.screens.screens import SCREENS, ScreenArgs
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.web.errors import ViewNotFound
from harness_control_plane.web.responses import PageResponse
from harness_control_plane.web.services import Services, services_of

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
    services = services_of(request)
    drawer = services.drawer
    snapshot = services.cache.current()
    screen = SCREENS[screen_name]
    view = screen.build(snapshot, args)
    if view is None:
        raise ViewNotFound
    location = screen.redirect(view)
    if location:
        return RedirectResponse(location, status_code=HTTP_FOUND)
    if screen.draw is None:  # a screen with no page draw is answered only under /api
        raise ViewNotFound
    drawn = screen.draw(drawer, view, args, snapshot.repository.modules)
    return PageResponse(drawer.frame(drawn, snapshot.repository.modules, snapshot.loaded_at, len(snapshot.waiting), snapshot.failure_note()))


def served_envelope(services: Services, build: Callable[[Snapshot], object | None]) -> Envelope[Any]:
    snapshot = services.cache.current()
    view = build(snapshot)
    if view is None:
        raise ViewNotFound
    return envelope(snapshot, services.settings, view)
