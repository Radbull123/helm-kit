"""What reaches the browser from memory through the API: no text the scrubber would change, whichever field of whichever file
it was planted in."""

from __future__ import annotations

import time

from control_plane.tests.control_plane_runs import TEST_OWNER_KEY, api_client
from control_plane.tests.record_memory import KEY_PLACEHOLDER, KEY_SECRET, NUMBER_SECRET, PLACEHOLDER, SCRUB_RECORD_PATHS, SECRET
from control_plane.tests.owner_runs import OWNER_HOST, log_in
from harness_control_plane.owner.keys import KEY_NAME

COLLECTION_PATHS = [f"/api/{collection}" for collection in ("tasks", "questions", "decisions", "escalations", "evidence", "actions")]
# Replies that carry a planted field of their own, so each must show the placeholder where the secret was.
RECORDS_PATHS = ["/api/records", "/api/records?q=invoice"]  # every kind at once, and cut by a word of a planted title
# A waiting question's options and a waiting escalation's recommendation, each in the list of its own reason.
WAITING_PATHS = ["/api/waiting?reason=owner-question", "/api/waiting?reason=escalation"]
SHIPPING_PATHS = ["/api/tasks?module=shipping"]  # the second roadmap, whose feature id holds the planted secret
PLANTED_REPLY_PATHS = ["/api/memory", "/api/settings", *SCRUB_RECORD_PATHS, *RECORDS_PATHS, *WAITING_PATHS, *SHIPPING_PATHS]
PLANTED_SECRETS = (SECRET, KEY_SECRET, str(NUMBER_SECRET))
# REPLACED_DECISION with its email scrubbed, written out by hand.
REPLACED_AS_SHOWN = "D-T-9002 [email]"
SCRUB_TARGET_PATH = "/api/owner/targets/Q-billing-9003"  # its bound section holds the planted secret


def test_reply__when_memory_holds_a_secret__then_no_reply_that_reaches_the_browser_carries_it(scrub_project, monkeypatch):
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)  # the target read answers only with an owner key and a live login
    client = api_client(scrub_project, pr_repo_name=SECRET)
    paths = ["/api/memory", "/api/settings", *COLLECTION_PATHS, *RECORDS_PATHS, *WAITING_PATHS, *SHIPPING_PATHS, *SCRUB_RECORD_PATHS]
    replies = {path: client.get(path) for path in paths}
    login = log_in(client, time.time())
    replies[SCRUB_TARGET_PATH] = client.get(SCRUB_TARGET_PATH, headers={"Host": OWNER_HOST, **login.headers()})
    assert {path: reply.status_code for path, reply in replies.items()} == dict.fromkeys([*paths, SCRUB_TARGET_PATH], 200)
    assert [path for path, reply in replies.items() if any(secret in reply.text for secret in PLANTED_SECRETS)] == []
    assert [path for path in [*PLANTED_REPLY_PATHS, SCRUB_TARGET_PATH] if PLACEHOLDER not in replies[path].text] == []
    assert KEY_PLACEHOLDER in replies["/api/evidence/EV-billing-9001"].json()["fields"]
    waiting_question = next(item for item in replies[WAITING_PATHS[0]].json()["items"] if item["record"]["id"] == "Q-billing-9004")
    assert PLACEHOLDER in str(waiting_question)  # planting 24 itself, not the owner reply's 23
    [row] = replies["/api/tasks/BIL-901?checklist=true"].json()["checklist"]
    planted_in_row = {"text": row["text"], "state": row["state"], "deciding.artifact_rev": row["deciding"]["artifact_rev"],  # 26, 28, 27
                      "deciding.result": row["deciding"]["result"], "older[0].id": row["older"][0]["id"]}  # 28, 19
    assert [field for field, value in planted_in_row.items() if PLACEHOLDER not in value] == []
    signing = next(item for item in replies["/api/questions"].json()["items"] if item["id"] == "Q-billing-9003")
    assert (signing["brief"]["state"], PLACEHOLDER in signing["brief"]["text"]) == ("shown", True)  # planting 29
    assert PLACEHOLDER in replies["/api/tasks/BIL-901?checklist=true"].json()["fields"]["bottom_line"]  # planting 30
    assert replies["/api/escalations/E-9001"].json()["fields"]["bottom_line"] == "Ask [email] first."  # planting 31


def test_correction__when_the_decision_it_replaces_is_scrubbed__then_the_answer_still_names_it_as_replaced(scrub_project):
    client = api_client(scrub_project)
    answer = client.get("/api/questions/Q-billing-9002").json()["answer"]
    assert (answer["decision"], answer["replaced"]) == (PLACEHOLDER, REPLACED_AS_SHOWN)


def test_records__when_q_is_text_the_scrubber_hid__then_it_finds_no_record_by_it(scrub_project):
    client = api_client(scrub_project)
    by_secret = client.get("/api/records", params={"q": SECRET})
    by_other_word = client.get("/api/records", params={"q": "invoice"})  # BIL-901 is "Send the invoice to <SECRET>"
    assert (by_secret.status_code, [item["id"] for item in by_secret.json()["items"]]) == (200, [])
    assert "BIL-901" in [item["id"] for item in by_other_word.json()["items"]]


def test_task__when_asked_for_a_module_status_or_id_the_scrubber_hid__then_no_record_is_found(scrub_project):
    client = api_client(scrub_project)
    asked = [("/api/tasks", {"module": SECRET}), ("/api/tasks", {"status": SECRET}),
             ("/api/records", {"id": f"SHP-901 {SECRET}"})]  # the roadmap's module and status, and the board roadmap's feature id
    replies = [client.get(path, params=params) for path, params in asked]
    assert [(reply.status_code, reply.json()["items"]) for reply in replies] == [(200, [])] * len(asked)
