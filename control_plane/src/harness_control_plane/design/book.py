"""The design book page: every part drawn from fixed neutral samples, so the page cannot drift from the pages built from the same parts."""

from __future__ import annotations

from harness_control_plane.design.components import (
    PRIORITY_BADGES,
    SectionText,
    action_row,
    box,
    button,
    card,
    facts,
    hint,
    id_link,
    label,
    own_box,
    page,
    pill,
    pri,
    reply_frame,
    sections,
    sort_header,
    table,
    tool,
    tools,
    words_label,
)
from harness_control_plane.design.stylesheet import TOKEN_GROUPS

SAMPLE_STATUSES = ("pending", "in_progress", "blocked", "done", "open", "partial", "answered", "pending-review", "active", "superseded")
SAMPLE_LABELS = (("team", ""), ("design", "purple"), ("feature", "green"), ("bug", "red"), ("docs", "blue"))
SAMPLE_REPLY_TEXT = "A. Keep the current plan and review it after the next release."
SAMPLE_WORDS_BOX = '<textarea aria-label="Your own words"></textarea>'
SAMPLE_HINT = "Answer closes the question with your words as your decision. A note goes to the team and the question stays open. You confirm on the next page; nothing is written before that."
RULES = (
    "Near-black ground, one step lighter for cards, one more for raised parts. No pure white, no pure black.",
    "Solid colour only on status pills, priority P0 and labels. Everything else is grey text on grey surfaces.",
    "One accent (violet) for the selected thing, links and the one primary button on a block.",
    "Round tool buttons for choices that keep you on the page (filter, sort). Square buttons for actions that change something.",
    "A status always looks the same: the same pill on the board, in tables, on a record and in the inbox.",
    "Every page is built from these parts only. A new part is added here first.",
    "No script. State lives in the URL. Colours come only from the tokens, so a colour changes in one place.",
)


def sample_cards() -> str:
    """One card shape for six kinds of object: kind and id, title, context line, status and labels, foot line."""
    return "".join((
        card("Task", "TASK-001", "Scheduled CSV export for saved reports", "In iteration one", pill("in_progress") + label("design", "purple") + label("feature", "green"),
             "Created 2026-01-10 · 5 decisions"),
        card("Question", "Q-team-0001", "Retry a failed export once, or alert the creator straight away?", "team → architecture",
             pill("open") + label("blocks", "red") + label("owner-only"), "Asked 2026-01-10 · task TASK-001", "P1"),
        card("Decision", "D-T-0001", "A failed export is retried once, then its creator is emailed", "Decided by a team lead", pill("active") + label("product", "blue"),
             "Recorded 2026-01-10 · 1 task"),
        card("Escalation", "E-0001", "Does a download link need a sign-in?", "On Q-team-0002 · security zone", pill("closed") + label("security", "red"),
             "Opened 2026-01-09 · 1 question"),
        card("Evidence", "EV-team-0001", "AC-1", "For TASK-001 · checked by the build lead", pill("pass") + label("pkg-sample"), "Checked 2026-01-09 · 1 task"),
        card("Action", "A-team-0001", "deploy: the export worker to staging", "Outcome of A-team-0002", pill("succeeded") + label("install"), "Done 2026-01-09"),
    ))


def swatches() -> str:
    return "".join(
        f'<div class="card"><div class="ct">{title}</div>' + "".join(f'<div class="swatch"><i class="sw-{name}"></i><span class="mono">--{name}</span></div>' for name in names) + "</div>"
        for title, names in TOKEN_GROUPS)


def sample_table() -> str:
    head = sort_header("Pri", "#", "asc") + sort_header("Id", "#", "") + sort_header("Question", "#", "") + sort_header("Status", "#", "")
    rows = [[f"<td>{pri(priority)}</td>", f'<td class="id">{id_link(record_id, mono=True)}</td>', f'<td class="title">{title}</td>', f"<td>{pill(status)}</td>"]
            for priority, record_id, title, status in (("P0", "Q-team-0001", "Does a download link need a sign-in?", "open"), ("P2", "Q-team-0002", "Keep the current plan?", "answered"))]
    return table(head, rows)


def sample_sections() -> str:
    return sections([SectionText("Question", "Should the first release include the sorting controls?"), SectionText("Options", "A: yes, in the first release. B: no, in the second.")])


def sample_facts() -> str:
    return facts([("Status", pill("open")), ("Module", "team"), ("Task", id_link("TASK-001")), ("Asked", "2026-01-10")])


def sample_reply() -> str:
    """The answer block drawn from its shell parts, with no form and no field: nothing here can post."""
    one_click = box("The team recommends", SAMPLE_REPLY_TEXT, button("Approve", True, "button"))
    own = own_box(words_label("Or write your own", SAMPLE_WORDS_BOX) + action_row(button("Answer and close", True, "button") + button("Send as note, keep open", False, "button")))
    return reply_frame("Your answer", f"{one_click}{own}{hint(SAMPLE_HINT)}")


def design_book() -> str:
    """The page body, every part drawn by its own function from fixed neutral samples."""
    badges = "".join(pri(name) for name in PRIORITY_BADGES) + pri("") + "".join(label(text, hue) for text, hue in SAMPLE_LABELS)
    status_tools = tools("Status", tool("all", "#", True, 716) + tool("waiting for approval", "#", False, 58) + tool("active", "#", False, 149))
    buttons = f'<div class="tools">{button("Approve", True, "button")}{button("Send as note, keep open", False, "button")}{button("↓ Next", False, "button")}</div>'
    body = (f'<h1>Design book</h1><p class="muted lead">The parts every page is built from. This page is drawn by the same functions as the other pages, so it cannot drift from them.</p>'
            f'<h2>Rules</h2><ul class="rules">{"".join(f"<li>{rule}</li>" for rule in RULES)}</ul><h2>Colour tokens</h2><div class="grid">{swatches()}</div>'
            f'<h2>Status pill</h2><div class="tools">{"".join(pill(status) for status in SAMPLE_STATUSES)}</div><h2>Priority and labels</h2><div class="tools">{badges}</div>'
            f'<h2>Tool buttons (filter, sort)</h2>{status_tools}<h2>Buttons</h2>{buttons}'
            f'<h2>Card: one shape for every object</h2><p class="muted lead">Five lines, always in this order: kind and id (priority at the right when the object has one), '
            f'title, one context line, status and labels, one foot line.</p><div class="cards">{sample_cards()}</div>'
            f'<h2>Table with a sortable heading</h2>{sample_table()}<h2>Text sections</h2>{sample_sections()}<h2>Facts</h2>{sample_facts()}'
            f'<h2>Answer block (the same wherever a record is opened)</h2><div class="stack">{sample_reply()}</div>')
    return page(body)
