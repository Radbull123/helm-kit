"""The pages the server still draws: each screen builds its view from the snapshot and draws it as HTML."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from harness_control_plane.models import FrozenModel
from harness_control_plane.screens.owner_pages import OwnerAccess, access_line, reply_block
from harness_control_plane.screens.pages import Drawn, PageDrawer, ReplyDrawer
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.record import RecordView, record_view
from harness_control_plane.views.waiting import WaitingQuery, WaitingView, waiting_view


ScreenView = RecordView | WaitingView
Build = Callable[[Snapshot, "ScreenArgs"], ScreenView | None]
Draw = Callable[[PageDrawer, ScreenView, "ScreenArgs", list[str]], Drawn]


class ScreenArgs(FrozenModel):
    argument: str
    query: dict[str, str]
    choices: tuple[str, ...] = ()
    owner_access: OwnerAccess = OwnerAccess()


class Screen(FrozenModel):
    name: str
    build: Build
    draw: Draw


def build_record(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return record_view(snapshot, args.argument)


def build_waiting(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return waiting_view(snapshot, WaitingQuery.model_validate({**args.query, "type": list(args.choices)}))


def reply_drawer(drawer: PageDrawer, access: OwnerAccess) -> ReplyDrawer:
    return lambda item, own_html: reply_block(item, access, own_html)


def draw_record(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_record(cast(RecordView, view), reply_drawer(drawer, args.owner_access))


def draw_waiting(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    access = args.owner_access
    return drawer.draw_waiting(cast(WaitingView, view), access_line(access), reply_drawer(drawer, access))


SCREENS: dict[str, Screen] = {
    screen.name: screen
    for screen in (
        Screen(name="record", build=build_record, draw=draw_record),
        Screen(name="waiting", build=build_waiting, draw=draw_waiting),
    )
}
