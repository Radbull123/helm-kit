"""What reaches the browser from memory, through the API and through the pages Python still draws: no text the scrubber
would change, whichever field of whichever file it was planted in."""

from __future__ import annotations

from control_plane.tests.control_plane_runs import api_client
from control_plane.tests.record_memory import PLACEHOLDER, SCRUB_RECORD_PATHS, SECRET

COLLECTION_PATHS = [f"/api/{collection}" for collection in ("tasks", "questions", "decisions", "escalations", "evidence", "actions")]
OLD_PAGE_PATHS = ["/r/" + path.rsplit("/", 1)[1] for path in SCRUB_RECORD_PATHS]
# Replies that carry a planted field of their own, so each must show the placeholder where the secret was.
PLANTED_REPLY_PATHS = ["/api/memory", "/api/settings", *SCRUB_RECORD_PATHS]


def test_reply__when_memory_holds_a_secret__then_no_reply_that_reaches_the_browser_carries_it(scrub_project):
    client = api_client(scrub_project, pr_repo_name=SECRET)
    paths = ["/api/memory", "/api/settings", *COLLECTION_PATHS, *SCRUB_RECORD_PATHS, *OLD_PAGE_PATHS]
    replies = {path: client.get(path) for path in paths}
    assert {path: reply.status_code for path, reply in replies.items()} == dict.fromkeys(paths, 200)
    assert [path for path, reply in replies.items() if SECRET in reply.text] == []
    assert [path for path in PLANTED_REPLY_PATHS if PLACEHOLDER not in replies[path].text] == []
