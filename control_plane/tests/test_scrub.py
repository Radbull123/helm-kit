"""What reaches the browser from memory, through the API and through the pages Python still draws: no text the scrubber
would change, whichever field of whichever file it was planted in."""

from __future__ import annotations

from control_plane.tests.control_plane_runs import api_client
from control_plane.tests.record_memory import (KEY_PLACEHOLDER, KEY_SECRET, NUMBER_SECRET, PLACEHOLDER, SCRUB_BOARD_PATH,
                                               SCRUB_RECORD_PATHS, SECRET)

COLLECTION_PATHS = [f"/api/{collection}" for collection in ("tasks", "questions", "decisions", "escalations", "evidence", "actions")]
OLD_PAGE_PATHS = ["/r/" + path.rsplit("/", 1)[1] for path in SCRUB_RECORD_PATHS]
# Replies that carry a planted field of their own, so each must show the placeholder where the secret was.
PLANTED_REPLY_PATHS = ["/api/memory", "/api/settings", *SCRUB_RECORD_PATHS]
PLANTED_SECRETS = (SECRET, KEY_SECRET, str(NUMBER_SECRET))
# REPLACED_DECISION with its email scrubbed, written out by hand.
REPLACED_AS_SHOWN = "D-T-9002 [email]"


def test_reply__when_memory_holds_a_secret__then_no_reply_that_reaches_the_browser_carries_it(scrub_project):
    client = api_client(scrub_project, pr_repo_name=SECRET)
    paths = ["/api/memory", "/api/settings", *COLLECTION_PATHS, *SCRUB_RECORD_PATHS, *OLD_PAGE_PATHS, SCRUB_BOARD_PATH]
    replies = {path: client.get(path) for path in paths}
    assert {path: reply.status_code for path, reply in replies.items()} == dict.fromkeys(paths, 200)
    assert [path for path, reply in replies.items() if any(secret in reply.text for secret in PLANTED_SECRETS)] == []
    assert [path for path in PLANTED_REPLY_PATHS if PLACEHOLDER not in replies[path].text] == []
    assert KEY_PLACEHOLDER in replies["/api/evidence/EV-billing-9001"].json()["fields"]


def test_correction__when_the_decision_it_replaces_is_scrubbed__then_the_answer_still_names_it_as_replaced(scrub_project):
    client = api_client(scrub_project)
    answer = client.get("/api/questions/Q-billing-9002").json()["answer"]
    page = client.get("/r/Q-billing-9002").text
    assert (answer["decision"], answer["replaced"]) == (PLACEHOLDER, REPLACED_AS_SHOWN)
    assert f"replaces {REPLACED_AS_SHOWN}" in page
