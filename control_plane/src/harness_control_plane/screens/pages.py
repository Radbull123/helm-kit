"""Draws each view as an HTML page from the design book's parts; every id token becomes a link to its record page, every PR token a GitHub link."""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import date

from harness_control_plane.models import FrozenModel
from harness_control_plane.design import components
from harness_control_plane.design.book import design_book
from harness_control_plane.design.components import (
    NavLink,
    SectionText,
    esc,
    id_link,
    label,
    note,
    page,
    pill,
    pri,
    query_href,
    sections,
    sort_header,
    table,
    text_filter,
    tool,
    toolbar,
    tools,
)
from harness_control_plane.design.components import card as card_html
from harness_control_plane.design.stylesheet import DESIGN_STYLE
from harness_control_plane.views.board import RETIRED_ITERATION, SORT_KEYS, STATUSES, BoardView, Card
from harness_control_plane.views.decisions import DECISION_AUTHORS, DECISION_LIMIT_ALL, DEFAULT_DECISION_SORT, EVERY_DECISION_STATUS, DecisionsView, author_group
from harness_control_plane.views.home import HomeView
from harness_control_plane.views.lists import NO_PRIORITY, PRIORITY_FILTERS, SORT_DIRECTIONS, SWITCH_ON
from harness_control_plane.views.queue import TYPE_LABELS, WAITING_TYPES, WaitingItem
from harness_control_plane.views.questions import DEFAULT_QUESTION_SORT, DEFAULT_QUESTION_STATE, EVERY_QUESTION_STATE, QuestionsView
from harness_control_plane.views.record import RecordView
from harness_control_plane.views.search import SearchView
from harness_control_plane.views.summary import Summary, TextSection
from harness_control_plane.views.tokens import IdToken, PrToken, TextToken, Token
from harness_control_plane.views.waiting import DEFAULT_ORDER, WAITING_ORDERS, WaitingView

WAITING_DECISIONS_HREF = "/waiting?type=decision&type=held-default"
READ_ONLY_LINE = "Read-only. Answering here is off: it needs the owner-writes package and HELM_CONTROL_PLANE_ENCRYPTION_KEY in {env_file}."
NOTHING_WAITING_LINE = "Nothing waits on you here."
ANSWER_LABEL = "Answer"
QUESTION_COLUMNS = (("Pri", "priority"), ("Id", "id"), ("Question", "title"), ("Status", "status"), ("Blocks", "blocking"), ("Module", "module"), ("Task", "task"), ("Created", "created"))
DECISION_COLUMNS = (("Id", "id"), ("Decision", "title"), ("Status", "status"), ("By", "by"), ("Question", "question"), ("Created", "created"))
DECISION_STATUS_CHIPS = (("all", ""), ("waiting for approval", "waiting"), ("active", "active"), ("replaced", "replaced"))
FOOT_PREFIX = "Read-only view of {memory}, read at "
BRAND_HTML = '<a href="/">Control Plane</a>'
SEARCH_PLACEHOLDER = "Go to id (PROJ-001, Q-team-0001, D-T-0001) or search titles"


class ReplyBlock(FrozenModel):
    """The drawn answer area, and whether it shows the bound record's own text (so the page need not show it twice)."""

    html: str = ""
    own_in_box: bool = False


ReplyDrawer = Callable[[WaitingItem, str], ReplyBlock]
NO_REPLY = ReplyBlock()


class Drawn(FrozenModel):
    title: str
    body: str
    current: str = ""


NOT_FOUND = Drawn(title="Not found", body=page("<h1>Not found</h1>"))
SERVER_ERROR = Drawn(title="Error", body=page("<h1>Something went wrong</h1><p>The page could not be built from memory. Try again in a moment.</p>"))


def created_cell(created: str) -> str:
    return f'<td class="num">{esc(created)}</td>'


def waited(created: str, today: date) -> str:
    """How long an item has waited, in whole days since the day it was created."""
    if not created:
        return ""
    days = (today - date.fromisoformat(created)).days
    return "today" if days == 0 else f"{days} day{'s' if days != 1 else ''}"


def plain_text(tokens: list[Token]) -> str:
    return "".join(token.text for token in tokens if isinstance(token, TextToken))


def waiting_href(view: WaitingView, types: list[str] | None = None, module: str | None = None, priority: str | None = None,
                 order: str | None = None, open_id: str = "") -> str:
    """The waiting URL for the view's filters with some changed; a None keeps the current value, an empty one drops it. `open` is set only when given."""
    chosen = view.chosen if types is None else types
    params = [("type", name) for name in chosen]
    params += [("module", view.module if module is None else module), ("priority", view.priority if priority is None else priority)]
    wanted_order = view.order if order is None else order
    params += [("order", "" if wanted_order == DEFAULT_ORDER else wanted_order), ("open", open_id)]
    return query_href("/waiting", params)


def question_params(view: QuestionsView, changes: dict[str, str]) -> list[tuple[str, str]]:
    is_default_sort = (view.sort, view.direction) == (DEFAULT_QUESTION_SORT, SORT_DIRECTIONS[0])
    current = {"state": "" if view.state == DEFAULT_QUESTION_STATE else view.state, "module": view.module, "priority": view.priority, "blocking": SWITCH_ON if view.blocking else "",
               "q": view.q, "sort": "" if is_default_sort else view.sort, "dir": "" if is_default_sort else view.direction}
    return list({**current, **changes}.items())


def questions_href(view: QuestionsView, **changes: str) -> str:
    return query_href("/questions", question_params(view, changes))


def decision_params(view: DecisionsView, changes: dict[str, str]) -> list[tuple[str, str]]:
    is_default_sort = (view.sort, view.direction) == (DEFAULT_DECISION_SORT, SORT_DIRECTIONS[1])
    current = {"status": "" if view.status == EVERY_DECISION_STATUS else view.status, "by": view.by, "q": view.q, "sort": "" if is_default_sort else view.sort,
               "dir": "" if is_default_sort else view.direction, "limit": view.limit}
    return list({**current, **changes}.items())


def decisions_href(view: DecisionsView, **changes: str) -> str:
    return query_href("/decisions", decision_params(view, changes))


def flipped_direction(current_sort: str, current_direction: str, column: str) -> str:
    """A click on a column sorts it ascending; a click on the sorted column flips its direction."""
    if column == current_sort and current_direction == SORT_DIRECTIONS[0]:
        return SORT_DIRECTIONS[1]
    return SORT_DIRECTIONS[0]


def board_href(view: BoardView, **changes: str) -> str:
    """The board URL for the view's current filters with some changed; a value left empty drops its key."""
    current = {"it": view.iteration, "status": view.status, "sort": view.sort, "dir": view.direction, "retired": SWITCH_ON if view.retired else ""}
    params = {**current, **changes}
    if not params["sort"]:
        params["dir"] = ""
    return query_href(f"/board/{view.module}", list(params.items()))


def retired_switch_changes(view: BoardView) -> dict[str, str]:
    """Turning the switch off also drops a chosen `retired` iteration, which would otherwise leave an empty board."""
    if not view.retired:
        return {"retired": SWITCH_ON}
    return {"retired": "", "it": "" if view.iteration == RETIRED_ITERATION else view.iteration}


def board_controls(view: BoardView) -> str:
    iterations = tool("all", board_href(view, it=""), not view.iteration) + "".join(tool(name, board_href(view, it=name), name == view.iteration) for name in view.iterations)
    statuses = tool("all", board_href(view, status=""), not view.status) + "".join(tool(name.replace("_", " "), board_href(view, status=name), name == view.status) for name in STATUSES)
    sorts = tool("priority", board_href(view, sort="", dir=""), not view.sort) + "".join(
        tool(f"{key} {components.SORT_ARROWS[direction]}", board_href(view, sort=key, dir=direction), view.sort == key and view.direction == direction)
        for key in SORT_KEYS for direction in SORT_DIRECTIONS)
    switch = tool("Show retired", board_href(view, **retired_switch_changes(view)), view.retired)
    return toolbar(tools("Iteration", iterations) + tools("Status", statuses) + tools("Sort", sorts) + tools("Show", switch))


def task_card(task: Card, title_html: str, column_status: str) -> str:
    is_retired = str(task.iteration) == RETIRED_ITERATION
    foot = " · ".join(part for part in (f"Created {task.created}" if task.created else "", f"{task.decisions} decision{'s' if task.decisions != 1 else ''}" if task.decisions else "",
                                        f"{task.open_questions} open question{'s' if task.open_questions != 1 else ''}" if task.open_questions else "") if part)
    return card_html("Task", task.id, title_html, f"In {task.iteration}", pill(column_status) + (pill("retired") if is_retired else ""), foot, task.priority)


def decision_card(decision: Summary) -> str:
    by = decision.decided_by or "unknown"
    foot = " · ".join(part for part in (f"Recorded {decision.created}" if decision.created else "", f"question {decision.question}" if decision.question else "") if part)
    return card_html("Decision", decision.id, esc(decision.title), f"Decided by {by}", pill(decision.status), foot)


class PageDrawer:
    """Draws each view as an HTML page; every id token becomes a link to its record page, every PR token a GitHub link."""

    def __init__(self, pr_url_base: str | None, today: Callable[[], date] = date.today, memory_name: str = "the memory") -> None:
        self.pr_url_base = pr_url_base
        self.memory_name = memory_name
        self.today = today

    def pr_link(self, number: str) -> str:
        if self.pr_url_base is None:
            return f"#{esc(number)}"
        return f'<a href="{esc(self.pr_url_base)}{esc(number)}" target="_blank" rel="noopener">#{esc(number)}</a>'

    def linked(self, pieces: list[Token]) -> str:
        out = []
        for piece in pieces:
            if isinstance(piece, IdToken):
                out.append(id_link(piece.id))
            elif isinstance(piece, PrToken):
                out.append(self.pr_link(piece.pr))
            else:
                out.append(esc(piece.text))
        return "".join(out)

    def task_card_html(self, task: Card, column_status: str) -> str:
        return task_card(task, self.linked(task.title), column_status)

    def draw_home(self, view: HomeView) -> Drawn:
        module_cards = []
        for module in view.modules:
            counts = "".join(f"{pill(status)}<span>{count}</span>" for status, count in module.counts.items())
            module_cards.append(f'<div class="card"><div class="ct"><a href="/board/{esc(module.module)}">{esc(module.module)}</a></div><div class="prop">{counts}</div>'
                                f'<div class="prop"><a href="/questions?module={esc(module.module)}">{module.open_questions} open questions</a></div></div>')
        decisions = "".join(decision_card(decision) for decision in view.newest_decisions)
        body = page(f'<h1>Where things stand</h1><div class="cards">{"".join(module_cards)}</div><h2>Newest decisions</h2><div class="cards">{decisions}</div>')
        return Drawn(title="Home", body=body)

    def draw_board(self, view: BoardView) -> Drawn:
        columns = []
        for column in view.columns:
            cards = "".join(self.task_card_html(task, column.status) for task in column.cards)
            columns.append(f'<div class="col"><div class="ch">{pill(column.status)}<span class="n">{len(column.cards)}</span></div>{cards}</div>')
        body = page(f'<h1>{esc(view.module)} board</h1>{board_controls(view)}<div class="board">{"".join(columns)}</div>')
        return Drawn(title=f"{view.module} board", body=body, current=f"board:{view.module}")

    def draw_answer(self, view: RecordView) -> str:
        if view.answer is None:
            return f"<h2>{ANSWER_LABEL}</h2>" + note("No answer yet.")
        answer = view.answer
        replaced = f"replaces {self.linked(answer.replaced)}" if answer.replaced else ""
        who = " · ".join(part for part in [self.linked(answer.decision), replaced, esc(answer.by or ""), esc(answer.at or "")] if part)
        return f"<h2>{ANSWER_LABEL}</h2>" + components.box(who, self.linked(answer.text))

    def record_labels(self, view: RecordView) -> str:
        by_label = {fact.label: plain_text(fact.tokens) for fact in view.facts}
        tags = [tag.strip() for tag in by_label.get("Tags", "").split(",") if tag.strip()]
        blocks = label("blocks", "red") if by_label.get("Blocks work") == "true" else ""
        return blocks + "".join(label(tag) for tag in tags)

    def section_texts(self, parts: list[TextSection]) -> list[SectionText]:
        return [SectionText(part.name, self.linked(part.tokens)) for part in parts]

    def record_component(self, view: RecordView, reply_of: ReplyDrawer | None) -> str:
        """The one view of a record, drawn the same on its own page and beside the inbox queue: text left, facts in a rail."""
        by_label = {fact.label: plain_text(fact.tokens) for fact in view.facts}
        fact_rows = [(fact.label, self.linked(fact.tokens)) for fact in view.facts if fact.label != "Priority"]
        reply = view.reply
        block_html, own_in_box, bound_html, held = "", False, "", ""
        if reply is not None and reply_of is not None:
            own = next((section for section in reply.sections if section.name == reply.bound_section), None)
            block = reply_of(reply, self.linked(own.tokens) if own else "")
            block_html, own_in_box = block.html, block.own_in_box
            if reply.bound_id != view.id:
                bound_html = f'<div class="sec"><h3>From {id_link(reply.bound_id)}</h3></div>{sections(self.section_texts(reply.bound_sections))}'
            if reply.held_decision:
                held = sections([SectionText(f"Held answer {reply.held_decision}", esc(reply.held_statement))])
        shown = [section for section in view.sections if not (own_in_box and reply is not None and reply.bound_id == view.id and section.name == reply.bound_section)]
        prs = ""
        if view.prs:
            prs = '<div class="sec"><h3>PRs</h3>' + " ".join(self.pr_link(str(number)) for number in view.prs) + "</div>"
        created = f"<span>created {esc(view.created)}</span>" if view.created else ""
        meta = f'{pri(by_label["Priority"]) if by_label.get("Priority") else ""}{pill(view.status)}{self.record_labels(view)}{created}'
        main = (f'<div class="meta"><span class="mono">{esc(view.id)}</span><span>{esc(view.kind_label)} · {esc(view.module)}</span></div>'
                f'<h1 class="item-title">{self.linked(view.title)}</h1><div class="meta">{meta}</div>{sections(self.section_texts(shown))}{prs}{held}')
        if view.kind == "question":
            main += self.draw_answer(view)
        main += bound_html + block_html
        for group in view.related:
            rows = [[f'<td class="id">{id_link(entry.id, mono=True)}</td>', f"<td>{pill(entry.status)}</td>", f'<td class="title">{esc(entry.title)}</td>', created_cell(entry.created)] for entry in group.items]
            head = "".join(sort_header(name, None, "") for name in ("Id", "Status", "Title", "Created"))
            main += f'<h2>{esc(group.label)} <span class="n">{len(group.items)}</span></h2>{table(head, rows)}'
        return f'<article class="record"><div>{main}</div><aside class="rail">{components.facts(fact_rows)}</aside></article>'

    def draw_record(self, view: RecordView, reply_of: ReplyDrawer | None = None) -> Drawn:
        back = '<div class="meta"><a class="btn quiet" href="/waiting">← Waiting for you</a></div>'
        current = {"question": "questions", "decision": "decisions"}.get(view.kind, "")
        return Drawn(title=view.id, body=page(back + self.record_component(view, reply_of)), current=current)

    def sortable_head(self, columns: tuple[tuple[str, str], ...], sort: str, direction: str, href_for: Callable[[str, str], str]) -> str:
        return "".join(sort_header(text, href_for(key, flipped_direction(sort, direction, key)), direction if key == sort else "") for text, key in columns)

    def draw_questions(self, view: QuestionsView) -> Drawn:
        def count_tools(name: str, options: list[tuple[str, str, int | None, bool]]) -> str:
            return tools(name, "".join(tool(text, href, active, count) for text, href, active, count in options))

        show = [(state, questions_href(view, state="" if state == DEFAULT_QUESTION_STATE else state), state == view.state, view.state_counts.get(state)) for state in (DEFAULT_QUESTION_STATE, EVERY_QUESTION_STATE)]
        modules = [("all", questions_href(view, module=""), not view.module, None)] + [(name, questions_href(view, module=name), name == view.module, count) for name, count in view.module_counts.items()]
        priorities = [("all", questions_href(view, priority=""), not view.priority, None)] + [
            (name, questions_href(view, priority=name), name == view.priority, view.priority_counts.get(name)) for name in PRIORITY_FILTERS
            if name != NO_PRIORITY or view.priority_counts.get(name) or view.priority == name]
        blocks = [("any", questions_href(view, blocking=""), not view.blocking, None), ("blocks work", questions_href(view, blocking=SWITCH_ON), view.blocking, view.blocking_counts.get("yes"))]
        hidden = [("state", "" if view.state == DEFAULT_QUESTION_STATE else view.state), ("module", view.module), ("priority", view.priority), ("blocking", SWITCH_ON if view.blocking else "")]
        hidden += [(key, value) for key, value in question_params(view, {}) if key in ("sort", "dir")]
        text = tools("Text", text_filter("/questions", hidden, view.q, "Filter by words in the question"))
        controls = toolbar(count_tools("Show", show) + count_tools("Module", modules) + count_tools("Priority", priorities) + count_tools("Blocks", blocks) + text)
        head = self.sortable_head(QUESTION_COLUMNS, view.sort, view.direction, lambda key, direction: questions_href(view, sort=key, dir=direction))
        rows = [[f"<td>{pri(row.priority)}</td>", f'<td class="id">{id_link(row.id, mono=True)}</td>', f'<td class="title">{esc(row.title)}</td>', f"<td>{pill(row.status)}</td>",
                 f'<td>{label("blocks", "red") if row.blocking else ""}</td>', f"<td>{esc(row.module)}</td>", f"<td>{self.linked(row.task)}</td>", created_cell(row.created)] for row in view.rows]
        return Drawn(title="Questions", body=page(f'<h1>Questions<span class="n">{len(rows)}</span></h1>{controls}{table(head, rows)}'), current="questions")

    def draw_decisions(self, view: DecisionsView) -> Drawn:
        statuses = "".join(tool(text, decisions_href(view, status=value), (value or EVERY_DECISION_STATUS) == view.status, view.status_counts.get(value or EVERY_DECISION_STATUS)) for text, value in DECISION_STATUS_CHIPS)
        verdicts = f'<a class="btn quiet" href="{esc(WAITING_DECISIONS_HREF)}">Give verdicts in Waiting for you</a>'
        authors = tool("anyone", decisions_href(view, by=""), not view.by) + "".join(tool(name, decisions_href(view, by=name), name == view.by, view.by_counts.get(name)) for name in DECISION_AUTHORS)
        hidden = [("status", "" if view.status == EVERY_DECISION_STATUS else view.status), ("by", view.by)] + [(key, value) for key, value in decision_params(view, {}) if key in ("sort", "dir", "limit")]
        controls = toolbar(tools("Status", statuses, verdicts) + tools("By", authors) + tools("Text", text_filter("/decisions", hidden, view.q, "Filter by words in the decision")))
        head = self.sortable_head(DECISION_COLUMNS, view.sort, view.direction, lambda key, direction: decisions_href(view, sort=key, dir=direction))
        rows = [[f'<td class="id">{id_link(row.id, mono=True)}</td>', f'<td class="title">{esc(row.title)}</td>', f"<td>{pill(row.status)}</td>", f"<td>{esc(author_group(str(row.by or ''), str(row.id or '')))}</td>",
                 f"<td>{self.linked(row.question)}</td>", created_cell(row.created)] for row in view.rows]
        more = ""
        if view.matched > len(view.rows):
            more = f'<div class="foot">Showing {len(view.rows)} of {view.matched} · <a href="{decisions_href(view, limit=DECISION_LIMIT_ALL)}">show all</a></div>'
        return Drawn(title="Decisions", body=page(f'<h1>Decisions<span class="n">{view.matched}</span></h1>{controls}{table(head, rows)}{more}'), current="decisions")

    def waiting_filters(self, view: WaitingView) -> str:
        total = sum(view.counts.values())
        types = tool("All", waiting_href(view, types=[]), not view.chosen, total)
        for waiting_type in WAITING_TYPES:
            if not view.counts[waiting_type] and waiting_type not in view.chosen:
                continue
            toggled = [name for name in WAITING_TYPES if (name in view.chosen) != (name == waiting_type)]
            types += tool(TYPE_LABELS[waiting_type], waiting_href(view, types=toggled), waiting_type in view.chosen, view.counts[waiting_type])
        modules = tool("all", waiting_href(view, module=""), not view.module) + "".join(tool(name, waiting_href(view, module=name), name == view.module, count) for name, count in view.module_counts.items())
        priorities = tool("all", waiting_href(view, priority=""), not view.priority) + "".join(
            tool(name, waiting_href(view, priority=name), name == view.priority, count) for name, count in view.priority_counts.items() if name != NO_PRIORITY or count or view.priority == name)
        orders = "".join(tool(name, waiting_href(view, order=name), name == view.order) for name in WAITING_ORDERS)
        return tools("Type", types) + tools("Module", modules) + tools("Priority", priorities) + tools("Order", orders)

    def waiting_row(self, view: WaitingView, item: WaitingItem, selected: bool) -> str:
        days = waited(item.created, self.today())
        meta = " · ".join(part for part in (esc(item.id), esc(TYPE_LABELS[item.type]), esc(days)) if part)
        fragment = f"#r-{esc(item.id)}"
        return (f'<a class="row{" sel" if selected else ""}" id="r-{esc(item.id)}" href="{waiting_href(view, open_id=item.id)}{fragment}">{pri(item.priority)}'
                f'<span class="t">{esc(item.title)}</span><span class="m">{meta}</span></a>')

    def waiting_pane(self, view: WaitingView, position: int, previous_id: str, next_id: str, reply_of: ReplyDrawer) -> str:
        item = view.items[position]

        def step(text: str, target_id: str, access_key: str) -> str:
            if not target_id:
                return f'<span class="btn quiet" aria-disabled="true">{text}</span>'
            return f'<a class="btn quiet" href="{waiting_href(view, open_id=target_id)}#r-{esc(target_id)}" accesskey="{access_key}">{text}</a>'

        navigation = (f'<div class="dnav"><a class="btn quiet back" href="{waiting_href(view)}">← List</a>{step("↑ Previous", previous_id, "p")}{step("↓ Next", next_id, "n")}'
                      f'<span class="pos">{position + 1} of {len(view.items)}</span><a class="rec mono" href="/r/{esc(item.id)}">{esc(item.id)} ↗</a></div>')
        record = self.record_component(view.open_record, reply_of) if view.open_record is not None else ""
        return f'<section class="pane" id="d-{esc(item.id)}">{navigation}{record}</section>'

    def draw_waiting(self, view: WaitingView, access_html: str = "", reply_of: ReplyDrawer | None = None) -> Drawn:
        """`access_html` and `reply_of` come from the owner pages; with none, the page has no form that posts."""
        reply_for = reply_of if reply_of is not None else (lambda item, own_html: NO_REPLY)
        opened = next((position for position, item in enumerate(view.items) if item.id == view.open_id), 0)
        state = "opened" if view.open_id else "listing"
        head = f'<div class="qhead"><div class="qtitle"><h1>Waiting for you <span class="n">{len(view.items)}</span></h1></div>{access_html}{self.waiting_filters(view)}</div>'
        if not view.items:
            return Drawn(title="Waiting for you", body=f'<div class="inbox {state}"><div class="queue">{head}<div class="rows empty">{note(NOTHING_WAITING_LINE)}</div></div><div class="detail"></div></div>', current="waiting")
        rows = "".join(self.waiting_row(view, item, position == opened) for position, item in enumerate(view.items))
        previous_id = view.previous_id if view.open_id else ""
        next_id = view.next_id if view.open_id else (view.items[1].id if len(view.items) > 1 else "")
        pane = self.waiting_pane(view, opened, previous_id, next_id, reply_for)
        body = f'<div class="inbox {state}"><div class="queue">{head}<div class="rows">{rows}</div></div><div class="detail">{pane}</div></div>'
        return Drawn(title="Waiting for you", body=body, current="waiting")

    def draw_search(self, view: SearchView, query: str) -> Drawn:
        head = "".join(sort_header(name, None, "") for name in ("Id", "Kind", "Status", "Created", "Title"))
        rows = [[f'<td class="id">{id_link(item.id, mono=True)}</td>', f"<td>{esc(item.kind_label)}</td>", f"<td>{pill(item.status)}</td>", created_cell(item.created), f'<td class="title">{esc(item.title)}</td>']
                for item in view.hits]
        return Drawn(title="Search", body=page(f'<h1>Search: {esc(query)}<span class="n">{len(view.hits)}</span></h1>{table(head, rows)}'))

    def draw_design(self) -> Drawn:
        return Drawn(title="Design book", body=design_book(), current="design")

    def top_links(self, modules: list[str], waiting_count: int | None) -> list[NavLink]:
        waiting_html = "Waiting for you" + ("" if waiting_count is None else components.count_badge(waiting_count))
        boards = [NavLink(f"board:{module}", f"/board/{esc(module)}", f"{esc(module.capitalize())} board") for module in modules]
        return [*boards, NavLink("questions", "/questions", "Questions"), NavLink("decisions", "/decisions", "Decisions"),
                NavLink("waiting", "/waiting", waiting_html), NavLink("design", "/design", "Design book")]

    def frame(self, drawn: Drawn, modules: list[str], loaded_at: float, waiting_count: int | None = None, failure_note: str = "") -> bytes:
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(loaded_at))
        failure_line = components.foot(failure_note) if failure_note else ""
        top = components.top_bar(BRAND_HTML, self.top_links(modules, waiting_count), drawn.current, SEARCH_PLACEHOLDER)
        return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(drawn.title)} · Control Plane</title><style>{DESIGN_STYLE}</style></head><body>
{top}
<main>{drawn.body}</main>{components.foot(f"{FOOT_PREFIX.format(memory=esc(self.memory_name))}{stamp}.")}{failure_line}</body></html>""".encode("utf-8")

