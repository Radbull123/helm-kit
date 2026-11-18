"""The design book's parts: each is one drawing function, and every page is built from them and from nothing else."""

from __future__ import annotations

import html
from collections.abc import Iterable
from typing import NamedTuple
from urllib.parse import quote

SORT_ARROWS = {"asc": "▲", "desc": "▼"}


class SectionText(NamedTuple):
    """One titled text block, its body already drawn as HTML."""

    name: str
    html: str


class NavLink(NamedTuple):
    key: str
    href: str
    html: str


def esc(value: object) -> str:
    return html.escape(str(value if value is not None else ""))


def id_link(record_id: object, mono: bool = False) -> str:
    css_class = ' class="mono"' if mono else ""
    return f'<a{css_class} href="/r/{esc(record_id)}">{esc(record_id)}</a>'


def query_href(path: str, params: list[tuple[str, str]]) -> str:
    """The URL with every non-empty parameter quoted, ready to sit in an attribute."""
    query = "&".join(f"{quote(key)}={quote(value)}" for key, value in params if value)
    return esc(path + (f"?{query}" if query else ""))


def pill(status: object) -> str:
    status_text = str(status or "")
    return f'<span class="pill s-{esc(status_text)}">{esc(status_text.replace("_", " ").replace("-", " ") or "no status")}</span>'


def pri(priority: object) -> str:
    return f'<span class="pri {esc(priority or "")}">{esc(priority or "–")}</span>'


def label(text: object, hue: str = "") -> str:
    return f'<span class="label{" h-" + esc(hue) if hue else ""}">{esc(text)}</span>'


def tool(text: str, href: str, active: bool, count: int | None = None) -> str:
    number = f'<span class="n">{count}</span>' if count is not None else ""
    return f'<a class="tool{" on" if active else ""}" href="{href}">{esc(text)}{number}</a>'


def tools(name: str, links_html: str, extra_html: str = "") -> str:
    return f'<div class="tools"><span class="lbl">{esc(name)}</span>{links_html}{extra_html}</div>'


def sections(parts: Iterable[SectionText]) -> str:
    return "".join(f'<div class="sec"><h3>{esc(part.name)}</h3><div class="body">{part.html}</div></div>' for part in parts)


def facts(rows: list[tuple[str, str]]) -> str:
    return '<dl class="facts">' + "".join(f"<dt>{esc(name)}</dt><dd>{value_html}</dd>" for name, value_html in rows) + "</dl>"


def note(text_html: str) -> str:
    return f'<div class="note">{text_html}</div>'


def button(text: str, primary: bool = False, kind: str = "submit", choice_name: str = "", choice_value: str = "") -> str:
    """A square button; a choice button carries its field's name and value, as a browser sends them."""
    css_class = "btn primary" if primary else "btn"
    choice = f' name="{esc(choice_name)}" value="{esc(choice_value)}"' if choice_name else ""
    return f'<button type="{esc(kind)}" class="{css_class}"{choice}>{esc(text)}</button>'


def reply_frame(heading: str, inner_html: str) -> str:
    """The answer block's outer shell; a block with no heading (a locked page) has only its note."""
    title = f'<h3 class="you">{esc(heading)}</h3>' if heading else ""
    return f'<div class="reply">{title}{inner_html}</div>'


def box(label_html: str, body_html: str, action_html: str = "") -> str:
    """A bordered box: a head with a label and an optional action at its right, then the body text."""
    return f'<div class="box"><div class="bh"><span class="lbl">{label_html}</span>{action_html}</div><div class="bb">{body_html}</div></div>'


def own_box(content_html: str, form_attributes: str | None = None) -> str:
    """The box for the owner's own words: a form when given its attributes, a plain block when not."""
    if form_attributes is None:
        return f'<div class="box own">{content_html}</div>'
    return f'<form class="box own"{form_attributes}>{content_html}</form>'


def words_label(text_html: str, control_html: str) -> str:
    return f'<label><span class="lt">{text_html}</span>{control_html}</label>'


def action_row(buttons_html: str) -> str:
    return f'<div class="acts">{buttons_html}</div>'


def hint(text_html: str) -> str:
    return f'<p class="hint">{text_html}</p>'


def technical(text_html: str) -> str:
    return f'<details class="tech"><summary>Technical details</summary>{text_html}</details>'


def sort_header(text: str, href: str | None, direction: str) -> str:
    """A table heading; with a href it is a link, and the sorted column carries its arrow."""
    arrow = f'<span class="arrow">{SORT_ARROWS[direction]}</span>' if direction else ""
    inner = f'<a href="{href}">{esc(text)}{arrow}</a>' if href else esc(text)
    return f'<th class="{"sorted" if direction else ""}">{inner}</th>'


def table(head_html: str, rows: list[list[str]]) -> str:
    body = "".join("<tr>" + "".join(row) + "</tr>" for row in rows)
    return f'<div class="tbl"><table><thead><tr>{head_html}</tr></thead><tbody>{body}</tbody></table></div>'


def page(body_html: str) -> str:
    return f'<div class="page">{body_html}</div>'


def top_bar(brand_html: str, links: list[NavLink], current: str, search_placeholder: str) -> str:
    nav = "".join(f'<a class="{"cur" if link.key == current else ""}" href="{link.href}">{link.html}</a>' for link in links)
    return (f'<header class="top"><b>{brand_html}</b><nav>{nav}</nav>'
            f'<form action="/search"><input class="field" name="q" placeholder="{esc(search_placeholder)}"></form></header>')


def count_badge(count: int) -> str:
    return f'<span class="count">{count}</span>'


def foot(text: str) -> str:
    return f'<div class="foot">{esc(text)}</div>'
