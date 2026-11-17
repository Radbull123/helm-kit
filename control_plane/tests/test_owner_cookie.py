"""The owner's login cookie through the real app, over a real memory: named for the port the browser opens."""

from __future__ import annotations

import math
import time

from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import OTHER_PORT, PUBLIC_PORT, TEST_OWNER_KEY, control_plane_app
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes

UNLOCKED_LINE = "Unlocked as the owner until"


def test_owner_cookie__when_the_owner_unlocks__then_it_is_named_for_the_public_port_and_no_other_name_is_read(
    memory_project, monkeypatch
):
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)
    owner_host = f"helm-cp.localhost:{PUBLIC_PORT}"
    unlock_href = f"http://{owner_host}/owner/unlock"
    client = TestClient(control_plane_app(memory_project), base_url=f"http://{owner_host}")
    # The server refuses a code issued before the whole second after it started, as the owner's would be after a restart.
    code = UnlockCodes(OwnerKey.from_text(TEST_OWNER_KEY)).mint(math.ceil(time.time()))

    granted = client.post("/owner/unlock", data={"code": code}, headers={"Origin": f"http://{owner_host}"})

    assert granted.status_code == 200, granted.text
    own_name, other_name = f"cp_owner_{PUBLIC_PORT}", f"cp_owner_{OTHER_PORT}"
    assert [cookie.split("=", 1)[0] for cookie in granted.headers.get_list("set-cookie")] == [own_name]
    session = granted.cookies[own_name]
    client.cookies.clear()
    read_under_its_own_name = client.get("/waiting", headers={"Cookie": f"{own_name}={session}"}).text
    assert UNLOCKED_LINE in read_under_its_own_name
    assert unlock_href not in read_under_its_own_name
    read_under_another_name = client.get("/waiting", headers={"Cookie": f"{other_name}={session}"}).text
    assert UNLOCKED_LINE not in read_under_another_name
    assert unlock_href in read_under_another_name
