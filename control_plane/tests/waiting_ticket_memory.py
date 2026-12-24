"""A memory for the ticket rule of Waiting for you, every value invented: owner questions on features in each status and in
iterations, a decision, an escalation and a held default that reach a feature through a question or a decision_refs, records that
name no feature, and each way an id, a question or a status can be unknown. test_waiting_tickets.py says which are listed."""

from __future__ import annotations

import json

from control_plane.tests.list_memory import task
from control_plane.tests.waiting_memory import BILLING, DECISIONS, ESCALATIONS, QUESTIONS, SHIPPING, record_file

DAY = "2026-04-01T09:00:00Z"
OWNER_TAG = "[owner]"
BILLING_FEATURES = [
    task("BIL-901", "In progress", "in_progress"),
    task("BIL-902", "Blocked", "blocked"),
    task("BIL-903", "Done", "done"),
    task("BIL-904", "Pending", "pending"),
    task("BIL-905", "Retired", "retired"),
    task("BIL-906", "In progress, inside an iteration named retired", "in_progress", "retired"),
    task("BIL-907", "A status the roadmap does not define", "paused"),
    task("BIL-908", "Pending, in iteration one", "pending", "I-ONE"),
    task("BIL-909", "In progress, in iteration one", "in_progress", "I-ONE"),
    task("BIL-910", "Pending, in iteration three", "pending", 3),
    task("BIL-911", "In progress, names two decisions", "in_progress", decisions=["D-T-9101", "D-T-9108"]),
    task("BIL-912", "Pending, names two decisions", "pending", decisions=["D-T-9102", "D-T-9108"]),
    task("BIL-913", "In progress, names a held default's decision", "in_progress", decisions=["D-T-9104"]),
]
SHIPPING_FEATURES = [task("SHP-901", "Pending, in iteration one", "pending", "I-ONE")]
# The inventory roadmap is half-written, so INV-901 cannot be read.
HALF_WRITTEN_ROADMAP = '{"module": "inventory", "features": [{"id": "INV-901", '
# Each owner question and the text its feature field holds; None writes no field.
OWNER_QUESTIONS = {
    "Q-billing-9101": "BIL-901", "Q-billing-9102": "BIL-902", "Q-billing-9103": "BIL-903", "Q-billing-9104": "BIL-904",
    "Q-billing-9105": "BIL-905", "Q-billing-9106": "BIL-906",
    "Q-billing-9111": None, "Q-billing-9123": '""',  # no feature field; a quoted blank one
    "Q-billing-9112": "I-ONE", "Q-billing-9113": "3",  # iterations: billing's has a feature in progress, the number's are all pending
    "Q-billing-9114": "[BIL-904, BIL-901]", "Q-billing-9115": "[BIL-904, BIL-905]", "Q-billing-9121": "[BIL-904, 3]",
    "Q-billing-9118": "INV-901", "Q-billing-9119": "I-EMPTY", "Q-billing-9120": "BIL-907",  # unreadable roadmap, no feature, odd status
}


def record(folder: str, record_id: str, status: str, **fields: str | None) -> tuple[str, str]:
    """A record file with the front matter these tests share; a field given None is left out."""
    named = {name: text for name, text in fields.items() if text is not None}
    return record_file(folder, record_id, "Which way?", {"status": status, "module": BILLING, "recorded_at": DAY, **named})


TICKET_RECORDS = [
    *(record(QUESTIONS, question_id, "open", tags=OWNER_TAG, feature=feature) for question_id, feature in OWNER_QUESTIONS.items()),
    # In shipping: iteration one there holds only a pending feature; and a task of billing's roadmap, whose status decides.
    record(QUESTIONS, "Q-shipping-9101", "open", tags=OWNER_TAG, feature="I-ONE", module=SHIPPING),
    record(QUESTIONS, "Q-shipping-9102", "open", tags=OWNER_TAG, feature="BIL-904", module=SHIPPING),
    # An escalation, a decision and a held default reach a feature through a question.
    record(ESCALATIONS, "E-9101", "open", question="Q-billing-9107"),
    record(QUESTIONS, "Q-billing-9107", "open", feature="BIL-904"),
    record(DECISIONS, "D-T-9103", "pending-review", question="Q-billing-9108"),
    record(QUESTIONS, "Q-billing-9108", "answered", feature="BIL-901"),
    record(DECISIONS, "D-T-9109", "pending-review", module=SHIPPING, question="Q-billing-9117"),
    record(QUESTIONS, "Q-billing-9117", "answered", feature="I-ONE"),
    record(QUESTIONS, "Q-billing-9109", "open", feature="BIL-904", held_until="owner-ok", lead_answer="D-T-9105"),
    record(DECISIONS, "D-T-9105", "pending-review"),
    record(QUESTIONS, "Q-billing-9110", "open", feature="BIL-904", held_until="owner-ok", lead_answer="D-T-9104"),
    record(DECISIONS, "D-T-9104", "pending-review"),
    record(QUESTIONS, "Q-billing-9122", "open", feature="BIL-901", held_until="owner-ok", lead_answer="D-T-9111"),
    record(DECISIONS, "D-T-9111", "pending-review"),
    # Naming no ticket, or one memory cannot resolve: a decision with no question, with a blank one and with one memory lacks, and
    # an escalation with no question and with one memory lacks.
    record(DECISIONS, "D-T-9106", "pending-review"),
    record(DECISIONS, "D-T-9110", "pending-review", question='""'),
    record(DECISIONS, "D-T-9107", "pending-review", question="Q-billing-9999"),
    record(ESCALATIONS, "E-9102", "open"),
    record(ESCALATIONS, "E-9103", "open", question="Q-billing-9998"),
    # Named only by features' decision_refs.
    record(DECISIONS, "D-T-9101", "pending-review"),
    record(DECISIONS, "D-T-9102", "pending-review"),
    record(DECISIONS, "D-T-9108", "pending-review"),
    # Open, yet no waiting reason holds it: an owner reply still binds to it.
    record(QUESTIONS, "Q-billing-9116", "open", feature="BIL-901"),
]
TICKET_MEMORY_FILES = {
    "STANDARD.md": "# STANDARD\n",
    f"modules/{BILLING}/roadmap.json": json.dumps({"module": BILLING, "iterations": [{"id": "I-EMPTY", "goal": "No feature is planned yet"}],
                                                   "features": BILLING_FEATURES}) + "\n",
    f"modules/{SHIPPING}/roadmap.json": json.dumps({"module": SHIPPING, "features": SHIPPING_FEATURES}) + "\n",
    "modules/inventory/roadmap.json": HALF_WRITTEN_ROADMAP,
    **dict(TICKET_RECORDS),
}
