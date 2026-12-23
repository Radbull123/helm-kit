"""One record of each kind, invented, holding every case the record tests read: provenance, a preamble, "none" sections,
texts past main's old cuts, and a record named only in another's source; then a second memory with one secret
planted in each field the scrub covers."""

from __future__ import annotations

import json
from collections.abc import Mapping

MODULE = "billing"
LONG_TITLE = "invoice " * 49 + "invoices"  # 400 characters
LONG_GOAL = "goal " * 100  # 500 characters
LONG_TEXT = "word " * 1399 + "words"  # 7,000 characters
# Author and committer time of the fixture's one commit, so the created_at of its task and its question is known.
FIXED_DATE_ENVIRON = {"GIT_AUTHOR_DATE": "2026-02-01T08:00:00Z", "GIT_COMMITTER_DATE": "2026-02-01T08:00:00Z"}
COMMITTED_AT = "2026-02-01T08:00:00Z"


# D-T-9002 writes no title: its heading is its statement on one line. The statement runs over two lines, with a doubled
# space, and past 220 characters, so the record screen's heading shows it whole.
UNTITLED_STATEMENT = ("Send each invoice by registered mail to the billing address on file,\n"
                      "and keep  the postal receipt with the invoice copy, so that a dispute about delivery is answered from the "
                      "receipt alone, whatever the customer remembers of the day it arrived.")
UNTITLED_HEADING = ("Send each invoice by registered mail to the billing address on file, and keep the postal receipt with the invoice "
                    "copy, so that a dispute about delivery is answered from the receipt alone, whatever the customer remembers of "
                    "the day it arrived.")


def record_text(front: Mapping[str, str], body: str) -> str:
    """A memory record file: `key: value` front matter between fences, then the body."""
    return "---\n" + "".join(f"{key}: {value}\n" for key, value in front.items()) + "---\n" + body


ROADMAP = {"module": MODULE, "iterations": [{"id": "I1", "goal": LONG_GOAL}],
           "features": [{"id": "BIL-901", "title": LONG_TITLE, "status": "in_progress", "iteration": "I1", "priority": 2,
                         "depends_on": [], "decision_refs": ["D-T-9001"], "passes_review": False,
                         "acceptance": ["Every invoice carries a yearly number"], "legacy_ids": []}]}
RECORD_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": json.dumps(ROADMAP) + "\n",
    "inbox/helm/archive/Q-billing-9001.md": record_text(
        {"id": "Q-billing-9001", "status": "answered", "module": MODULE, "priority": "P1", "blocking": "true",
         "feature": "BIL-901", "tags": "[numbering, invoices]", "recorded_at": "2026-03-01T09:00:00Z",
         "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# Q-billing-9001 · How are invoices numbered?\n\n## Question\nPer year or per customer?\n"),
    "outbox/billing/Q-billing-9001.answered.md": record_text(
        {"question": "Q-billing-9001", "decision": "D-T-9001", "answered_by": "human:owner", "answered_at": "2026-03-02T10:00:00Z"},
        LONG_TEXT + "\n"),
    "decisions/D-T-9001.md": record_text(
        {"id": "D-T-9001", "recorded_by": "claude-code", "source": "chat 2026-03-02",
         "bottom_line": '"Invoices carry a yearly number, starting at 1 each January."', "question": "Q-billing-9001",
         "modules": "[billing]", "category": "domain", "desk": "owner", "decided_by": "human:owner", "status": "active",
         "precedents": "[]", "tags": "[numbering]", "recorded_at": "2026-03-02T10:15:00Z"},
        "# D-T-9001 · Invoices are numbered per year\n\nRecorded from the billing review.\n\n## Decision\n"
        "Number invoices per calendar year, as #12 does.\n\n## Why\nQ-billing-9001 asked it.\n\n## Alternatives\nnone\n\n"
        "## Notes\n" + LONG_TEXT + "\n"),
    "decisions/D-T-9002.md": record_text(
        {"id": "D-T-9002", "status": "pending-review", "category": "process", "decided_by": "lead",
         "recorded_at": "2026-03-05T09:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-05"},
        f"# D-T-9002 · {UNTITLED_HEADING}\n\n## Decision\n{UNTITLED_STATEMENT}\n"),
    "escalations/E-9001.md": record_text(
        {"id": "E-9001", "status": "open", "question": "Q-billing-9001", "module": MODULE,
         "recorded_at": "2026-03-01T12:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# E-9001 · Which year starts the count?\n\n## Options\nnone\n\n## Decision\nStart counting in 2026.\n"),
    f"modules/{MODULE}/evidence/EV-billing-9001.md": record_text(
        {"id": "EV-billing-9001", "feature": "BIL-901", "criterion": "Every invoice carries a yearly number",
         "result": "pass", "recorded_at": "2026-03-03T08:00:00Z", "recorded_by": "claude-code",
         "source": "noted while reading A-billing-9001"}, ""),
    f"modules/{MODULE}/actions/A-billing-9001.md": record_text(
        {"id": "A-billing-9001", "kind": "deploy", "target": "staging", "status": "succeeded",
         "recorded_at": "2026-03-04T08:00:00Z", "recorded_by": "claude-code", "source": "deploy log"}, ""),
}

SECRET = "leak.9001@example.invalid"  # an invented email, which the scrub replaces with [email]
PLACEHOLDER = "[email]"
KEY_PLACEHOLDER = "[token]"
# An invented digit run stored as a JSON number, which the scrub replaces with [number].
NUMBER_SECRET = 900190019001
PLANTED_ITEM = f"AC-billing-9001-{SECRET}"  # an acceptance id, the criterion its evidence names
PLANTED_REV = f"rev-{SECRET}"
SCRUB_ROADMAP = {"module": SECRET, "features": [{"id": "BIL-901", "title": f"Send the invoice to {SECRET}", "status": SECRET,
                                                 "priority": NUMBER_SECRET,  # 1 roadmap module, 2 title, 3 status, 21 a number
                                                 "bottom_line": f"Send it to {SECRET}.",  # 30 a feature's bottom line
                                                 "acceptance": [f"{PLANTED_ITEM}: Each invoice names a contact"],  # 26 item id and text
                                                 "artifact_rev": PLANTED_REV}]}  # 27 the head revision
REPLACED_DECISION = f"D-T-9002 {SECRET}"  # the decision a correction replaces, shown as the answer's replaced one
# A front-matter key is only [a-z_], so no email fits there: an invented key-shaped token, which the scrub replaces with [token].
KEY_SECRET = "pk_" + "inventedkey" * 2
BOARD_MODULE = "shipping"  # a second roadmap, so its planted feature id shows in the tasks of a second module
SCRUB_BOARD_ROADMAP = {"module": BOARD_MODULE, "features": [
    {"id": f"SHP-901 {SECRET}", "title": "Ship the invoice", "status": "pending"},
    {"id": "SHP-902", "title": "Ship the reminder", "status": "in_progress"}]}  # the feature the waiting items below stand on
SCRUB_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{MODULE}/roadmap.json": json.dumps(SCRUB_ROADMAP) + "\n",
    f"modules/{BOARD_MODULE}/roadmap.json": json.dumps(SCRUB_BOARD_ROADMAP) + "\n",  # 4 roadmap feature id
    "inbox/helm/Q-billing-9001.md": record_text({"id": "Q-billing-9001", "status": "open", "module": SECRET,  # 5 module
        "recorded_at": "2026-03-01T09:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# Q-billing-9001 · Who gets the invoice?\n\n## Question\nWhich address?\n"),
    "outbox/billing/Q-billing-9001.answered.md": record_text({"question": "Q-billing-9001",
        "decision": SECRET, "answered_by": "human:owner", "answered_at": SECRET},  # 6 answer decision, 7 answered_at
        f"Send it to {SECRET}.\n"),  # 8 answer text
    "inbox/helm/Q-billing-9002.md": record_text({"id": "Q-billing-9002", "status": "answered", "module": MODULE,
        "recorded_at": "2026-03-01T10:00:00Z", "recorded_by": "claude-code", "source": f"chat with {SECRET}"},  # 9 source
        "# Q-billing-9002 · Which copy is kept?\n\n## Question\nPaper or file?\n"),
    "outbox/billing/Q-billing-9002.answered.md": record_text({"question": "Q-billing-9002", "decision": REPLACED_DECISION,  # 10 replaced
        "answered_by": SECRET, "answered_at": "2026-03-02T10:00:00Z"}, "Keep the file.\n"),  # 11 answered_by
    "inbox/helm/Q-billing-9003.md": record_text({"id": "Q-billing-9003", "status": "open", "module": MODULE, "tags": "[owner]",
        "brief": f'"modules/{MODULE}/domain/briefs.md#Q-billing-9003"',
        "recorded_at": "2026-03-01T11:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        f"# Q-billing-9003 · Who signs the invoice?\n\n## Question\nWhich person?\n\n## What the team would do\nAsk {SECRET} first.\n"),  # 23 an owner reply's bound text
    f"modules/{MODULE}/domain/briefs.md": f'## <a id="Q-billing-9003"></a>Brief · Q-billing-9003 · Signing\n\nAsk {SECRET} before signing.\n',  # 29 a brief's text
    "outbox/billing/D-T-9002.corrected.md": record_text({"replaces": REPLACED_DECISION, "decision": SECRET}, ""),  # 12 correction's decision
    # Case 22 is caught by q only: /api scrubs a reply again when it renders it.
    "decisions/D-T-9001.md": record_text({"id": "D-T-9001", "status": "active",
        "category": SECRET, "tags": f"[numbering, {SECRET}]",  # 13 a front string, 14 a front list item
        "recorded_at": "2026-03-02T10:15:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-02"},
        f"# D-T-9001 · Invoices name {SECRET}\n\n## Decision\nName {SECRET} on each invoice.\n"),  # 15 section text, 22 heading title
    "escalations/E-9001.md": record_text({"id": "E-9001", "status": SECRET,  # 16 status
        "bottom_line": r'"Ask leak.9001\u0040example.invalid first."',  # 31 a secret written with an escape
        "recorded_at": "2026-03-01T12:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# E-9001 · Which contact?\n\n## Options\nA or B.\n"),
    f"modules/{MODULE}/evidence/EV-billing-9001.md": record_text({"id": "EV-billing-9001", "feature": "BIL-901",
        "criterion": "Each invoice names a contact", "result": "pass", "recorded_at": SECRET,  # 17 recorded_at
        "recorded_by": "claude-code", "source": "review", KEY_SECRET: "yes"}, ""),  # 18 a front key
    f"modules/{MODULE}/evidence/EV-billing-9002.md": record_text({"id": f"EV-billing-9002 {SECRET}", "feature": "BIL-901",  # 19 id, among BIL-901's related
        "criterion": PLANTED_ITEM, "result": "pass", "recorded_at": "2026-03-03T09:00:00Z",  # 19 also an older run of the item
        "recorded_by": "claude-code", "source": "review"}, ""),
    f"modules/{MODULE}/evidence/EV-billing-9003.md": record_text({"id": "EV-billing-9003", "feature": "BIL-901", "criterion": PLANTED_ITEM,
        "artifact_rev": PLANTED_REV, "result": SECRET,  # 27 the deciding revision, 28 a result that is the item's state
        "recorded_at": "2026-03-03T10:00:00Z", "recorded_by": "claude-code", "source": "review"}, ""),
    f"modules/{MODULE}/actions/A-billing-9001.md": record_text({"id": "A-billing-9001", "kind": "send", "target": "invoice",
        "status": "succeeded", "recorded_at": "2026-03-04T08:00:00Z", "recorded_by": SECRET, "source": "log"}, ""),  # 20 recorded_by
    "inbox/helm/Q-billing-9004.md": record_text({"id": "Q-billing-9004", "status": "open", "module": MODULE, "tags": "[owner]", "feature": "SHP-902",
        "recorded_at": "2026-03-01T13:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        f"# Q-billing-9004 · Who gets the reminder?\n\n## Question\nWhich desk?\n\n"
        f"## Options the team sees\nAsk {SECRET}, or ask the desk.\n"),  # 24 a waiting question's options
    # An open question no reason holds by itself: E-9002 shows it, and the feature it names is in progress.
    "inbox/helm/Q-billing-9005.md": record_text({"id": "Q-billing-9005", "status": "open", "module": MODULE, "feature": "SHP-902",
        "recorded_at": "2026-03-01T13:30:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        "# Q-billing-9005 · Which desk is asked?\n\n## Question\nWhich desk?\n"),
    "escalations/E-9002.md": record_text({"id": "E-9002", "status": "open", "question": "Q-billing-9005",
        "recorded_at": "2026-03-01T14:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-03-01"},
        f"# E-9002 · Which desk answers?\n\n## Options\nThe desk, or the owner.\n\n## Recommendation\nWrite to {SECRET}.\n"),  # 25 a waiting escalation's recommendation
}
SCRUB_RECORD_PATHS = ["/api/tasks/BIL-901", "/api/questions/Q-billing-9001", "/api/questions/Q-billing-9002",
                      "/api/decisions/D-T-9001", "/api/escalations/E-9001", "/api/evidence/EV-billing-9001",
                      "/api/actions/A-billing-9001", "/api/tasks/BIL-901?checklist=true"]

HOVER_MODULE = "team"
HOVER_TASK_TITLE = "Scheduled CSV export for saved reports"
# Each description wraps to four lines and more in a 360 px card, so a card that clamps it at three shows less than it holds.
HOVER_ITEM = ("A saved report can be exported as CSV on a schedule its owner picks, daily or weekly at a set hour, and each export "
              "lands in the team's shared folder under the report's name and the day it ran, so nobody has to ask for it again.")
HOVER_ITEM_LINE = f"AC-TEAM-001: {HOVER_ITEM}"
HOVER_DECISION_TITLE = "A failed export is retried once, then its creator is emailed"
HOVER_DECISION_STATEMENT = ("A failed scheduled export is retried once, ten minutes after the failure; if the retry fails too, the "
                            "report's creator is emailed with the error the export ended on and a link to run it by hand, and nothing "
                            "is retried after that.")
HOVER_ROADMAP = {"module": HOVER_MODULE, "features": [{"id": "TASK-001", "title": HOVER_TASK_TITLE, "status": "in_progress",
                                                       "acceptance": [HOVER_ITEM_LINE]}]}
HOVER_LONG_ID = "D-T-0002"
HOVER_LONG_TITLE = "Scheduled exports are archived after a year and then removed"
HOVER_LONG_TOKEN = "x" * 80  # a path nobody can break by hand, wider than the card's text column
HOVER_LONG_END = "Nothing older is kept, and nobody has to ask for it."
# About 1,500 characters: more than twice what the card's text block shows before it scrolls.
HOVER_LONG_STATEMENT = " ".join([
    "Every scheduled export keeps its files in the team's shared folder for a year, and the folder is checked once a night.",
    "A file older than a year is moved to the archive folder first and is removed only after the archive copy has been read "
    "back and found complete.",
    "If the archive copy cannot be read back, the file stays where it is and the report's creator is told which file it was "
    "and why it was not moved.",
    "The nightly check writes one line per file it looked at, so a missing export can be found later by the report's name "
    "and the day it ran.",
    "A person who needs an older export asks the folder's owner, who restores it from the archive within one working day.",
    "Reports that are deleted keep their exports for the same year, because the people who read them may still need the numbers.",
    f"The path of the shared folder is long and is never typed by hand; in the notes it appears as {HOVER_LONG_TOKEN} so "
    "nobody retypes it wrongly.",
    "Exports larger than the folder's limit are split by month, and each part is named after its month and the report's name.",
    "A saved report that is renamed keeps its old exports under the new name, so the history is not split in two.",
    "The archive folder is read-only for everyone except the nightly check, which is the only thing allowed to add to it.",
    "A change to these periods is a new decision and does not reach files already archived.",
    HOVER_LONG_END,
])
HOVER_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{HOVER_MODULE}/roadmap.json": json.dumps(HOVER_ROADMAP) + "\n",
    "inbox/helm/Q-team-0001.md": record_text(
        {"id": "Q-team-0001", "status": "open", "module": HOVER_MODULE, "feature": "TASK-001", "recorded_at": "2026-01-10T09:00:00Z",
         "recorded_by": "claude-code", "source": "chat 2026-01-10"},
        "# Q-team-0001 · Should a failed export alert someone at once?\n\n## Question\n"
        "D-T-0001 says how a failed export is retried; does AC-TEAM-001 still hold when it fails twice?\n"),
    "decisions/D-T-0001.md": record_text(
        {"id": "D-T-0001", "status": "active", "question": "Q-team-0001", "modules": f"[{HOVER_MODULE}]", "decided_by": "human:owner",
         "recorded_at": "2026-01-10T10:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-01-10"},
        f"# D-T-0001 · {HOVER_DECISION_TITLE}\n\n## Decision\n{HOVER_DECISION_STATEMENT}\n"),
    f"decisions/{HOVER_LONG_ID}.md": record_text(
        {"id": HOVER_LONG_ID, "status": "active", "modules": f"[{HOVER_MODULE}]", "decided_by": "human:owner",
         "recorded_at": "2026-01-11T10:00:00Z", "recorded_by": "claude-code", "source": "chat 2026-01-11"},
        f"# {HOVER_LONG_ID} · {HOVER_LONG_TITLE}\n\n## Decision\n{HOVER_LONG_STATEMENT}\n"),
}
