"""The owner's API through the real app, over a real memory, on the owner host: the login, the writes and their refusals, each
with the one attempts-log line it leaves."""

from __future__ import annotations

from control_plane.tests.owner_runs import (  # noqa: F401 - a fixture registers by being imported
    LOCK,
    OWNER_API,
    UNLOCK,
    no_owner_key,
    owner_app,
    owner_client,
    owner_project,
    post_form,
)


def test_owner_write__when_there_is_no_owner_key__then_every_owner_post_but_unlock_is_not_allowed(owner_project, no_owner_key):
    app = owner_app(owner_project)
    # The document lists every route the API serves, so an owner POST added later is asked here too.
    writes = [path for path, operations in app.openapi()["paths"].items() if path.startswith(OWNER_API) and "post" in operations and path != UNLOCK]
    client = owner_client(app)

    answered = {path: (reply.status_code, reply.headers.get("allow")) for path in writes for reply in [post_form(client, path, {"csrf": "any"})]}

    assert LOCK in answered
    assert answered == dict.fromkeys(writes, (405, "GET"))
