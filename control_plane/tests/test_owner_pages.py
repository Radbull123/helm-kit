"""Until the owner's forms move to the front end, the Python record and waiting pages carry them for an item that waits on the owner."""

from __future__ import annotations

import math
import time

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, TEST_OWNER_KEY, control_plane_app
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.unlock import UnlockCodes

OWNER_HOST = f"helm-cp.localhost:{PUBLIC_PORT}"
COOKIE_NAME = f"cp_owner_{PUBLIC_PORT}"
WAITING_QUESTION = "Q-billing-0001"
PREVIEW_FORM = 'action="/owner/preview"'
ITS_TARGET = f'name="question_id" value="{WAITING_QUESTION}"'


@pytest.mark.parametrize("path", [f"/r/{WAITING_QUESTION}", f"/waiting?open={WAITING_QUESTION}"], ids=["record page", "waiting pane"])
def test_owner_page__when_the_owner_is_unlocked__then_the_waiting_item_carries_its_preview_form(read_memory_project, monkeypatch, path):
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)
    client = TestClient(control_plane_app(read_memory_project), base_url=f"http://{OWNER_HOST}")
    # The server refuses a code issued before the whole second after it started, as the owner's would be after a restart.
    code = UnlockCodes(OwnerKey.from_text(TEST_OWNER_KEY)).mint(math.ceil(time.time()))
    granted = client.post("/owner/unlock", data={"code": code}, headers={"Origin": f"http://{OWNER_HOST}"})
    assert granted.status_code == 200, granted.text
    session = granted.cookies[COOKIE_NAME]
    client.cookies.clear()

    page = client.get(path, headers={"Cookie": f"{COOKIE_NAME}={session}"})

    assert page.status_code == 200
    assert PREVIEW_FORM in page.text
    assert ITS_TARGET in page.text
