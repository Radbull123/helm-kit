"""The API as the api container's uvicorn builds it (`uvicorn --factory harness_control_plane.serve:app`), from this copy's
project and the port the browser opens; nothing here binds a socket or starts the front end."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI

from harness_control_plane.app import create_app
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import WebSettings


def app() -> FastAPI:
    """An unset HARNESS_WEB_PORT is refused by PublicOrigin, naming `port`; a broken settings file by its own sentence."""
    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home())
    return create_app(settings, PublicOrigin(port=settings.port), layout=layout)
