"""One screen table for both transports: each screen builds a view (served as JSON under /api/) and draws it (served as HTML)."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from harness_control_plane.models import FrozenModel
from harness_control_plane.screens import listings, views, waiting
from harness_control_plane.screens.listings import DecisionAsk, QuestionAsk
from harness_control_plane.screens.owner_pages import OwnerAccess, access_line, reply_block
from harness_control_plane.screens.pages import Drawn, PageDrawer, ReplyDrawer
from harness_control_plane.screens.views import RETIRED_SWITCH_ON, BoardOptions, SearchView, View
from harness_control_plane.snapshot import Snapshot


class DesignView(FrozenModel):
    """The design book has no data of its own: it is drawn from fixed samples."""


ScreenView = View | waiting.WaitingView | DesignView
Build = Callable[[Snapshot, "ScreenArgs"], ScreenView | None]
Draw = Callable[[PageDrawer, ScreenView, "ScreenArgs", list[str]], Drawn]
Redirect = Callable[[ScreenView], str | None]
BLOCKING_SWITCH_ON = "1"


class ScreenArgs(FrozenModel):
    argument: str
    query: dict[str, str]
    shows_retired_by_default: bool = False
    choices: tuple[str, ...] = ()
    owner_access: OwnerAccess = OwnerAccess()


def no_redirect(view: ScreenView) -> str | None:
    return None


def to_found_record(view: ScreenView) -> str | None:
    return f"/r/{view.go_to}" if isinstance(view, SearchView) and view.go_to else None


class Screen(FrozenModel):
    name: str
    build: Build
    draw: Draw
    redirect: Redirect = no_redirect


def build_home(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return views.home(snapshot.index)


def build_board(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    options = BoardOptions(status=args.query.get("status", ""), sort=args.query.get("sort", ""), direction=args.query.get("dir", ""),
                           show_retired=args.shows_retired_by_default or args.query.get("retired") == RETIRED_SWITCH_ON)
    return views.board(snapshot.index, args.argument, args.query.get("it", ""), options)


def record_with_reply(snapshot: Snapshot, record_id: str) -> views.RecordView | None:
    found = views.record(snapshot.index, record_id)
    return found.model_copy(update={"reply": waiting.reply_item(snapshot.index, snapshot.waiting, found.id)}) if found is not None else None


def build_record(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return record_with_reply(snapshot, args.argument)


def build_questions(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    asked = QuestionAsk(module=args.query.get("module", ""), state=args.query.get("state", ""), priority=args.query.get("priority", ""), blocking=args.query.get("blocking") == BLOCKING_SWITCH_ON,
                        q=args.query.get("q", ""), sort=args.query.get("sort", ""), direction=args.query.get("dir", ""))
    return listings.questions(snapshot.index, asked)


def build_decisions(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    asked = DecisionAsk(status=args.query.get("status", ""), by=args.query.get("by", ""), q=args.query.get("q", ""), sort=args.query.get("sort", ""),
                        direction=args.query.get("dir", ""), limit=args.query.get("limit", ""))
    return listings.decisions(snapshot.index, asked)


def build_waiting(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    asked = waiting.WaitingAsk(module=args.query.get("module", ""), priority=args.query.get("priority", ""), order=args.query.get("order", ""), open_id=args.query.get("open", ""))
    view = waiting.build_waiting(snapshot.index, snapshot.waiting, waiting.chosen_types(args.choices), asked)
    opened = next((item for item in view.items if item.id == view.open_id), view.items[0] if view.items else None)
    return view.model_copy(update={"open_record": record_with_reply(snapshot, opened.id)}) if opened is not None else view


def build_search(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return views.search(snapshot.index, args.query.get("q", ""))


def draw_home(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_home(cast(views.HomeView, view))


def draw_board(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_board(cast(views.BoardView, view))


def reply_drawer(drawer: PageDrawer, access: OwnerAccess) -> ReplyDrawer:
    return lambda item, own_html: reply_block(item, access, own_html)


def draw_record(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_record(cast(views.RecordView, view), reply_drawer(drawer, args.owner_access))


def draw_questions(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_questions(cast(views.QuestionsView, view))


def draw_decisions(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_decisions(cast(views.DecisionsView, view))


def draw_waiting(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    access = args.owner_access
    return drawer.draw_waiting(cast(waiting.WaitingView, view), access_line(access), reply_drawer(drawer, access))


def build_design(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return DesignView()


def draw_design(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_design()


def draw_search(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_search(cast(SearchView, view), args.query.get("q", ""))


SCREENS: dict[str, Screen] = {
    screen.name: screen
    for screen in (
        Screen(name="home", build=build_home, draw=draw_home),
        Screen(name="board", build=build_board, draw=draw_board),
        Screen(name="record", build=build_record, draw=draw_record),
        Screen(name="questions", build=build_questions, draw=draw_questions),
        Screen(name="decisions", build=build_decisions, draw=draw_decisions),
        Screen(name="search", build=build_search, draw=draw_search, redirect=to_found_record),
        Screen(name="waiting", build=build_waiting, draw=draw_waiting),
        Screen(name="design", build=build_design, draw=draw_design),
    )
}
