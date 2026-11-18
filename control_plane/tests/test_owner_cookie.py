"""The owner's login cookie through the real app, over a real memory: named for the port the browser opens."""

from __future__ import annotations

import time

from control_plane.tests.control_plane_runs import OTHER_PORT, PUBLIC_PORT, TEST_OWNER_KEY
from control_plane.tests.owner_runs import fresh_code, owner_app, owner_client, unlock
from harness_control_plane.owner.keys import KEY_NAME


def test_owner_cookie__when_the_owner_unlocks__then_only_the_cookie_named_for_the_public_port_opens_the_login(memory_project, monkeypatch):
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)
    client = owner_client(owner_app(memory_project))

    granted = unlock(client, fresh_code(time.time()))

    assert granted.status_code == 200, granted.text
    own_name, other_name = f"cp_owner_{PUBLIC_PORT}", f"cp_owner_{OTHER_PORT}"
    assert [cookie.split("=", 1)[0] for cookie in granted.headers.get_list("set-cookie")] == [own_name]
    login_cookie = granted.cookies[own_name]
    client.cookies.clear()

    def state_under(name: str) -> str:
        return client.get("/api/owner/session", headers={"Cookie": f"{name}={login_cookie}"}).json()["view"]["state"]

    assert (state_under(own_name), state_under(other_name)) == ("unlocked", "locked")
