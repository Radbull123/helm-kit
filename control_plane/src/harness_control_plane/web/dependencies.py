"""What the /api routes share: a view built from the current snapshot and served as an envelope, or not found."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from harness_control_plane.api.envelope import Envelope, envelope
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.web.errors import ViewNotFound
from harness_control_plane.web.services import Services


def served_envelope(services: Services, build: Callable[[Snapshot], object | None]) -> Envelope[Any]:
    snapshot = services.cache.current()
    view = build(snapshot)
    if view is None:
        raise ViewNotFound
    return envelope(snapshot, services.settings, view)
