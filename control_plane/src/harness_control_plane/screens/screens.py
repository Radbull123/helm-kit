"""One screen table for both transports: each screen builds a view (served as JSON under /api/) and draws it (served as HTML)."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from harness_control_plane.models import FrozenModel
from harness_control_plane.screens.owner_pages import OwnerAccess, access_line, reply_block
from harness_control_plane.screens.pages import Drawn, PageDrawer, ReplyDrawer
from harness_control_plane.snapshot import Snapshot
from harness_control_plane.views.board import RETIRED_SWITCH_ON, BoardOptions, BoardView, board_view
from harness_control_plane.views.decisions import DecisionAsk, DecisionsView, decisions_view
from harness_control_plane.views.home import HomeView, home_view
from harness_control_plane.views.questions import QuestionAsk, QuestionsView, questions_view
from harness_control_plane.views.record import RecordView, record_view
from harness_control_plane.views.search import SearchView, search_view
from harness_control_plane.views.waiting import WaitingAsk, WaitingView, chosen_types, waiting_view


class DesignView(FrozenModel):
    """The design book has no data of its own: it is drawn from fixed samples."""


ScreenView = HomeView | BoardView | RecordView | QuestionsView | DecisionsView | SearchView | WaitingView | DesignView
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
    return home_view(snapshot)


def build_board(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    options = BoardOptions(status=args.query.get("status", ""), sort=args.query.get("sort", ""), direction=args.query.get("dir", ""),
                           show_retired=args.shows_retired_by_default or args.query.get("retired") == RETIRED_SWITCH_ON)
    return board_view(snapshot, args.argument, args.query.get("it", ""), options)


def build_record(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return record_view(snapshot, args.argument)


def build_questions(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    asked = QuestionAsk(module=args.query.get("module", ""), state=args.query.get("state", ""), priority=args.query.get("priority", ""), blocking=args.query.get("blocking") == BLOCKING_SWITCH_ON,
                        q=args.query.get("q", ""), sort=args.query.get("sort", ""), direction=args.query.get("dir", ""))
    return questions_view(snapshot, asked)


def build_decisions(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    asked = DecisionAsk(status=args.query.get("status", ""), by=args.query.get("by", ""), q=args.query.get("q", ""), sort=args.query.get("sort", ""),
                        direction=args.query.get("dir", ""), limit=args.query.get("limit", ""))
    return decisions_view(snapshot, asked)


def build_waiting(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    asked = WaitingAsk(module=args.query.get("module", ""), priority=args.query.get("priority", ""), order=args.query.get("order", ""), open_id=args.query.get("open", ""))
    return waiting_view(snapshot, chosen_types(args.choices), asked)


def build_search(snapshot: Snapshot, args: ScreenArgs) -> ScreenView | None:
    return search_view(snapshot, args.query.get("q", ""))


def draw_home(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_home(cast(HomeView, view))


def draw_board(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_board(cast(BoardView, view))


def reply_drawer(drawer: PageDrawer, access: OwnerAccess) -> ReplyDrawer:
    return lambda item, own_html: reply_block(item, access, own_html)


def draw_record(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_record(cast(RecordView, view), reply_drawer(drawer, args.owner_access))


def draw_questions(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_questions(cast(QuestionsView, view))


def draw_decisions(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    return drawer.draw_decisions(cast(DecisionsView, view))


def draw_waiting(drawer: PageDrawer, view: ScreenView, args: ScreenArgs, modules: list[str]) -> Drawn:
    access = args.owner_access
    return drawer.draw_waiting(cast(WaitingView, view), access_line(access), reply_drawer(drawer, access))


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
