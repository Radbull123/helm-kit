"""The owner pages and the reply block (answer or verdict) shown on "Waiting for you" and on record pages; plain forms, no script, every text escaped."""

from __future__ import annotations

from typing import Literal

from harness_control_plane.memory.rectag import NO_TAG
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import AnswerAction, OwnerAction, VerdictAction
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.sessions import UnlockResult
from harness_control_plane.design.components import action_row, box, button, esc, facts, hint, id_link, note, own_box, page, reply_frame, technical, words_label
from harness_control_plane.screens.pages import READ_ONLY_LINE, Drawn, ReplyBlock
from harness_control_plane.screens.views import WaitingItem
from harness_control_plane.screens.waiting import VERDICT_TYPES, has_recommendation

AccessState = Literal["off", "locked", "unlocked"]

WORDS_BOX = '<textarea name="words" maxlength="2000" required></textarea>'
NO_BOUND_TEXT_LINE = "No bound text to approve: answer this one in Helm's chat."
NO_RECOMMENDATION_LINE = "The team gave no recommendation, so there is nothing to approve."
NOT_OPEN_LINE = "Not open yet. A verdict becomes possible when Helm's next daily digest lists this decision."
ANSWER_HINT = ("Answer closes the question with your words as your decision. A note goes to the team and the question stays open. "
               "You confirm on the next page; nothing is written before that.")
VERDICT_HINT = ("Reject replaces this decision with your words. Clarify sends it back and keeps it pending. "
                "You confirm on the next page; nothing is written before that.")
CODE_EXAMPLE = "7R2K-9DPA-M4QX-H1TB"
SPENT_CODE_LINE = "This code was used or has expired: run <code>harness web unlock</code> again."
UNLOCK_MESSAGES: dict[UnlockResult, str] = {
    "login-active": "A login is already active. Lock it first, or wait until it ends.",
    "used": SPENT_CODE_LINE,
    "expired": SPENT_CODE_LINE,
    "forged": SPENT_CODE_LINE,
    "malformed": f"That is not an unlock code. A code has 16 letters and digits in four groups, like {CODE_EXAMPLE}.",
}
SPENT_CONFIRM_LINE = "This confirmation was already used. Open Waiting for you to see the item's state."
STOPPED_LINE = "Part of this was written. Open the item in Waiting for you and preview it again; the write finishes the missing steps. Tell Helm."


class OwnerAccess(FrozenModel):
    """What a page may offer: off (no key), locked (no login on this host), or unlocked with this session's CSRF token."""

    state: AccessState = "off"
    csrf: str = ""
    unlock_href: str = ""
    ends_at: str = ""
    env_file: str = ""


def hidden(name: str, value: str) -> str:
    return f'<input type="hidden" name="{esc(name)}" value="{esc(value)}">'


def access_line(access: OwnerAccess) -> str:
    match access.state:
        case "off":
            return f'<div class="qnote">{READ_ONLY_LINE.format(env_file=esc(access.env_file))}</div>'
        case "locked":
            return (f'<div class="qnote">Read-only. Run <code>harness web unlock</code> in your terminal, then type the code at '
                    f'<a href="{esc(access.unlock_href)}">{esc(access.unlock_href)}</a>.</div>')
        case "unlocked":
            return (f'<div class="lock"><span class="dot"></span>Unlocked as the owner until {esc(access.ends_at)} (or Lock, or a server restart). '
                    f'<form method="post" action="/owner/lock">{hidden("csrf", access.csrf)}<button class="btn quiet" type="submit">Lock</button></form></div>')


PREVIEW_FORM_ATTRIBUTES = ' method="post" action="/owner/preview"'


def reply_block(item: WaitingItem, access: OwnerAccess, own_html: str) -> ReplyBlock:
    """Forms only when unlocked; none for a record with no bound text, and a verdict only after a digest row lists it."""
    if access.state == "off":
        return ReplyBlock()
    if access.state == "locked":
        return ReplyBlock(html=reply_frame("", note(f'Locked. <a href="{esc(access.unlock_href)}">Unlock</a> to answer here.')))
    is_verdict = item.type in VERDICT_TYPES
    heading = "Your verdict" if is_verdict else "Your answer"
    if item.rec_tag == NO_TAG:
        return ReplyBlock(html=reply_frame(heading, note(esc(NO_BOUND_TEXT_LINE))))
    if is_verdict and not item.digest_day:
        return ReplyBlock(html=reply_frame(heading, note(esc(NOT_OPEN_LINE))))
    target = {"kind": "verdict", "decision_id": item.bound_id} if is_verdict else {"kind": "answer", "question_id": item.id}
    choice_field = "verdict" if is_verdict else "mode"
    carried = {"rec_tag": item.rec_tag, "csrf": access.csrf}

    def fields(extra: dict[str, str]) -> str:
        return "".join(hidden(name, value) for name, value in {**target, **extra, **carried}.items())

    def choice_button(text: str, primary: bool, value: str) -> str:
        return button(text, primary, "submit", choice_field, value)

    has_box = has_recommendation(item) and bool(own_html)
    if has_box:
        box_label, approve_text, approve_value = ("This decision waits for your approval", "Confirm", "ok") if is_verdict else ("The team recommends", "Approve", "approve")
        approve = f"{fields({choice_field: approve_value})}{button(approve_text, True)}"
        one_click = box(box_label, own_html, f"<form{PREVIEW_FORM_ATTRIBUTES}>{approve}</form>")
    else:
        one_click = note(esc(NO_RECOMMENDATION_LINE))
    if is_verdict:
        label_text, hint_text = "Not right? Say what holds instead, or what is unclear", VERDICT_HINT
        buttons = choice_button("Reject with these words", True, "no") + choice_button("Ask to clarify", False, "clarify")
    else:
        label_text, hint_text = "Or write your own", ANSWER_HINT
        buttons = choice_button("Answer and close", True, "answer") + choice_button("Send as note, keep open", False, "partial")
    own_form = own_box(f"{fields({})}{words_label(label_text, WORDS_BOX)}{action_row(buttons)}", PREVIEW_FORM_ATTRIBUTES)
    digest = f" Digest {esc(item.digest_day)}." if item.digest_day else ""
    binding = technical(f'Your answer binds to the "{esc(item.bound_section)}" text of {esc(item.bound_id)}, '
                        f"version {esc(item.rec_tag)}. If that text changes before you confirm, the write is refused and you see the new text.{digest}")
    return ReplyBlock(html=reply_frame(heading, f"{one_click}{own_form}{hint(hint_text)}{binding}"), own_in_box=has_box)


def action_fields(action: OwnerAction) -> dict[str, str]:
    match action:
        case AnswerAction():
            fields = {"kind": "answer", "question_id": action.question_id, "mode": action.mode}
        case VerdictAction():
            fields = {"kind": "verdict", "decision_id": action.decision_id, "verdict": action.verdict}
    return {**fields, "rec_tag": action.rec_tag, **({"words": action.words} if action.words else {})}


def choice_of(action: OwnerAction) -> str:
    match action:
        case AnswerAction():
            return action.mode
        case VerdictAction():
            return action.verdict


def record_href(action: OwnerAction) -> str:
    return f"/r/{esc(action.target_id)}"


def back_link(action: OwnerAction) -> str:
    return f'<a class="btn" href="{record_href(action)}">Back to {esc(action.target_id)}</a>'


def draw_unlock_form(on_owner_host: bool, unlock_href: str) -> Drawn:
    if not on_owner_host:
        return Drawn(title="Unlock", body=page(f'<h1>Unlock</h1><div class="box"><div class="bb">Type the code on the owner host: <a href="{esc(unlock_href)}">{esc(unlock_href)}</a>.</div></div>'))
    form = ('<form method="post" action="/owner/unlock"><label>Code <input class="field" name="code" autocomplete="off" autocapitalize="characters" spellcheck="false" '
            f'maxlength="24" placeholder="{CODE_EXAMPLE}" required></label> <button class="btn primary" type="submit">Unlock</button></form>')
    return Drawn(title="Unlock", body=page(f'<h1>Unlock</h1><div class="box"><div class="bb"><p>Run <code>harness web unlock</code> in your terminal and type the code here. '
                                           f'It works once, for 5 minutes.</p>{form}</div></div>'))


def draw_unlock_outcome(result: UnlockResult, ends_at: str) -> Drawn:
    if result == "granted":
        return Drawn(title="Unlocked", body=page(f'<h1>Unlocked</h1><div class="box"><div class="bb">You are logged in as the owner until {esc(ends_at)}. '
                                                 '<a href="/waiting">Go to Waiting for you</a>.</div></div>'))
    return Drawn(title="Not unlocked", body=page(f'<h1>Not unlocked</h1><div class="box"><div class="bb">{UNLOCK_MESSAGES[result]} <a href="/owner/unlock">Unlock</a></div></div>'))


def draw_locked() -> Drawn:
    return Drawn(title="Locked", body=page('<h1>Locked</h1><div class="box"><div class="bb">The owner login has ended. <a href="/waiting">Waiting for you</a></div></div>'))


def id_list_row(label_text: str, record_ids: list[str]) -> tuple[str, str]:
    return (label_text, ", ".join(id_link(record_id) for record_id in record_ids)) if record_ids else ("", "")


def draw_preview(action: OwnerAction, result: CliResult, csrf: str, confirm: str, type_label: str) -> Drawn:
    """The dry run's own lists: the held questions an ok releases, and those a no or clarify answers with the new decision."""
    preview = result.preview
    assert preview is not None
    files = "".join(f"<li>{esc(path)}</li>" for path in preview.files)
    fields = "".join(hidden(name, value) for name, value in {**action_fields(action), "csrf": csrf, "confirm": confirm}.items())
    rows = [("Item", f"{id_link(action.target_id)} · {esc(choice_of(action))}"), ("Type", esc(type_label)), ("Bound tag", esc(action.rec_tag)),
            ("Statement", esc(preview.statement)), ("Answer", esc(preview.answer)), ("Source", esc(preview.source)),
            id_list_row("Releases", result.released), id_list_row("Answers", result.answered), ("Files", f"<ul>{files}</ul>")]
    body = (f'<h1>Confirm</h1><div class="box own"><p>You are about to write, as the owner via control plane:</p>{facts([row for row in rows if row[0]])}'
            f'<form method="post" action="/owner/write">{fields}<div class="acts"><button type="submit" class="btn primary" autofocus>Write it</button> {back_link(action)}</div></form></div>')
    return Drawn(title="Confirm", body=page(body))


def draw_spent_confirm(action: OwnerAction) -> Drawn:
    return Drawn(title="Already used", body=page(f'<h1>Already used</h1><div class="box"><div class="bb"><p>{esc(SPENT_CONFIRM_LINE)}</p>'
                                                 f'<p><a href="{record_href(action)}">Reload</a></p></div></div>'))


def draw_cli_result(action: OwnerAction, result: CliResult) -> Drawn:
    if result.status == "refused":
        if result.current_rec_tag and result.current_rec_tag != action.rec_tag:
            reason = f"This item changed after you opened it. You saw {esc(action.rec_tag)}; it is now {esc(result.current_rec_tag)}."
        else:
            reason = esc(result.reason)
        return Drawn(title="Not written", body=page(f'<h1>Not written</h1><div class="box"><div class="bb"><p>{reason}</p><p>Nothing was written. '
                                                    f'<a href="{record_href(action)}">Reload</a></p></div></div>'))
    records = "".join(f"<li>{esc(record.step)} {id_link(record.id)} {esc(record.commit)}</li>" for record in result.records)
    released = f"<p>Released: {', '.join(id_link(question) for question in result.released)}</p>" if result.released else ""
    answered = f"<p>Answered: {', '.join(id_link(question) for question in result.answered)}</p>" if result.answered else ""
    commits = ", ".join(esc(commit) for commit in result.commits)
    stopped = f"<p><b>{esc(STOPPED_LINE)}</b> {esc(result.reason)}</p>" if result.status == "stopped" else ""
    title = "Stopped part-way" if result.status == "stopped" else "Written"
    body = (f'<h1>{title}</h1><div class="box"><div class="bb">{stopped}<ul>{records}</ul><p>Commits: {commits}</p>{released}{answered}'
            f'<p class="muted">Helm will post: {esc(result.echo)}</p><div class="acts"><a class="btn primary" href="/waiting" autofocus>Next item</a>'
            f'<a class="btn" href="{record_href(action)}">Back to {esc(action.target_id)}</a></div></div></div>')
    return Drawn(title=title, body=page(body))
