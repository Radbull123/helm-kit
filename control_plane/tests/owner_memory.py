"""One invented memory for the owner's tests: a decision a digest lists and one no digest lists yet, an owner question with the
team's recommendation, an open question Waiting for you does not list, an answered question, an owner question whose bound
text's rec-tag is all decimal digits, a held default (a question bound to the decision held for the owner) and an owner question
whose recommendation is none, and one whose recommendation reads "none." (shown, yet recommending nothing). The ids sit in 9000-9999, the range the CLI keeps for fixtures and never assigns."""

from __future__ import annotations

from collections.abc import Mapping

VERDICT_ON = "D-T-9102"  # pending review and listed in the open digest: a verdict item the reply guard binds to; Waiting for you hides it (no ticket)
UNLISTED_DECISION = "D-T-9103"  # pending review, in no digest yet
OWNER_QUESTION = "Q-billing-9101"
OWNER_QUESTION_TITLE, OWNER_QUESTION_ASKED = "May the team send invoices by email?", "May we?"
OUTSIDE_WAITING = "Q-billing-9102"  # open, but nothing makes it wait on the owner
ANSWERED_QUESTION = "Q-billing-9103"
DIGIT_TAG_QUESTION = "Q-billing-9104"
HELD_QUESTION = "Q-billing-9105"  # open, held until the owner agrees to the lead's default, which is HELD_DECISION
HELD_DECISION = "D-T-9104"
NO_RECOMMENDATION_QUESTION = "Q-billing-9106"
DOTTED_NONE_QUESTION = "Q-billing-9107"
DIGEST_DAY = "2026-11-05"
# Each bound text and its rec-tag-v1, worked out once by hand: "rec:" and the first 8 hex digits of the text's sha256.
DECISION_TEXT, SHOWN_TAG = "Archive after a year.", "rec:dd0a9124"
UNLISTED_TEXT, UNLISTED_TAG = "Send reminders weekly.", "rec:98fc9c07"
QUESTION_TEXT, QUESTION_TAG = "Send them by email.", "rec:4e9a21ef"
OUTSIDE_TEXT, OUTSIDE_TAG = "Use the new printer.", "rec:bc607e15"
# Found by trying "Send the invoice on day N." from 0 up: the first whose tag has no letter, which the scrub would rewrite.
DIGIT_TAG_TEXT, DIGIT_TAG = "Send the invoice on day 35.", "rec:98403886"
HELD_TEXT, HELD_TAG = "Keep the current invoice layout.", "rec:702c100b"
NO_RECOMMENDATION_TAG = "rec:140bedbf"  # of "none"
DOTTED_NONE_TEXT, DOTTED_NONE_TAG = "none.", "rec:007fdb0d"  # the tag is sha256(b"none.")'s first 8 hex digits
OPEN_DIGEST = f"""# Digest {DIGEST_DAY}

## Decisions pending review
| Id | Title | By | Question | Recorded | Verdict |
|---|---|---|---|---|---|
| {VERDICT_ON} | Archive paid invoices after a year | default:policy | none | {DIGEST_DAY} |  |
"""


def record_text(front: Mapping[str, str], heading: str, sections: Mapping[str, str]) -> str:
    """One memory record as the CLI writes it: front matter, a `# id · title` heading, then `## ` sections."""
    lines = ["---", *(f"{key}: {value}" for key, value in front.items()), "---", f"# {heading}", ""]
    for name, text in sections.items():
        lines += [f"## {name}", text, ""]
    return "\n".join(lines)


def owner_question(record_id: str, title: str, question: str, recommendation: str, extra_front: Mapping[str, str] | None = None) -> str:
    """An owner question; `extra_front` adds front-matter keys, such as the `from` and `category` the real CLI needs to answer it."""
    front = {"id": record_id, "status": "open", "module": "billing", "tags": "[owner]", "recorded_at": "2026-11-06T09:00:00Z", **(extra_front or {})}
    return record_text(front, f"{record_id} · {title}", {"Question": question, "What the team would do": recommendation})


OWNER_MEMORY_FILES: dict[str, str] = {
    "STANDARD.md": "# STANDARD\n",
    f"decisions/{VERDICT_ON}.md": record_text(
        {"id": VERDICT_ON, "status": "pending-review", "decided_by": "default:policy", "category": "process", "recorded_at": "2026-11-05T12:00:00Z"},
        f"{VERDICT_ON} · Archive paid invoices after a year", {"Decision": DECISION_TEXT}),
    f"decisions/{UNLISTED_DECISION}.md": record_text(
        {"id": UNLISTED_DECISION, "status": "pending-review", "decided_by": "lead", "recorded_at": "2026-11-06T12:00:00Z"},
        f"{UNLISTED_DECISION} · Remind unpaid customers weekly", {"Decision": UNLISTED_TEXT}),
    f"inbox/helm/{OWNER_QUESTION}.md": owner_question(OWNER_QUESTION, OWNER_QUESTION_TITLE, OWNER_QUESTION_ASKED, QUESTION_TEXT),
    f"inbox/helm/{OUTSIDE_WAITING}.md": record_text(
        {"id": OUTSIDE_WAITING, "status": "open", "module": "billing", "recorded_at": "2026-11-06T10:00:00Z"},
        f"{OUTSIDE_WAITING} · Which printer prints the returns label?", {"Question": "Old or new?", "What the team would do": OUTSIDE_TEXT}),
    f"inbox/helm/archive/{ANSWERED_QUESTION}.md": record_text(
        {"id": ANSWERED_QUESTION, "status": "answered", "module": "billing", "recorded_at": "2026-10-30T09:00:00Z"},
        f"{ANSWERED_QUESTION} · Which label printer do we use?", {"Question": "The old one or the new one?"}),
    f"inbox/helm/{DIGIT_TAG_QUESTION}.md": owner_question(DIGIT_TAG_QUESTION, "When does the invoice go out?", "Which day?", DIGIT_TAG_TEXT),
    f"inbox/helm/{HELD_QUESTION}.md": record_text(
        {"id": HELD_QUESTION, "status": "open", "module": "billing", "held_until": "owner-ok", "lead_answer": HELD_DECISION,
         "recorded_at": "2026-11-06T11:00:00Z"},
        f"{HELD_QUESTION} · Which invoice layout do we keep?", {"Question": "Old layout or new?", "What the team would do": "Keep the old one."}),
    f"decisions/{HELD_DECISION}.md": record_text(
        {"id": HELD_DECISION, "status": "pending-review", "decided_by": "default:policy", "recorded_at": "2026-11-06T11:30:00Z"},
        f"{HELD_DECISION} · Keep the current invoice layout", {"Decision": HELD_TEXT}),
    f"inbox/helm/{NO_RECOMMENDATION_QUESTION}.md": owner_question(NO_RECOMMENDATION_QUESTION, "Who signs the invoices?", "Who signs?", "none"),
    f"inbox/helm/{DOTTED_NONE_QUESTION}.md": owner_question(DOTTED_NONE_QUESTION, "Who stamps the invoices?", "Who stamps?", DOTTED_NONE_TEXT),
    f"digest/{DIGEST_DAY}.md": OPEN_DIGEST,
}
