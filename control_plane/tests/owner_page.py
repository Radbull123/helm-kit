"""The owner's browser against an app in this process: the headers a browser sends, the login cookie it keeps, and the form fields it reads."""

from __future__ import annotations

import html
import re
from urllib.parse import urlencode

import httpx2
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import LOOPBACK, PUBLIC_PORT, TEST_OWNER_KEY, control_plane_app
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.owner.keys import KEY_NAME, OWNER_HOST_NAME, OwnerKey
from harness_control_plane.owner.runner import OwnerRunner
from harness_control_plane.owner.unlock import UnlockCodes

FORM_TYPE = "application/x-www-form-urlencoded"
CSRF_FIELD = re.compile(r'name="csrf" value="([^"]+)"')
WRITE_FORM = re.compile(r'<form method="post" action="/owner/write">(.*?)</form>', re.DOTALL)
HIDDEN_FIELD = re.compile(r'<input type="hidden" name="([^"]+)" value="([^"]*)">')
SERVER_UNLOCK_PATH = "/owner/unlock"  # the unlock page the server still draws, where its form posts the code
FIXED_NOW = 1_800_000_000.0  # a clock that never moves: a code minted at it is valid from the app's first second


class OwnerPage:
    """Sends what a browser on the owner host sends, and keeps the cookie the unlock answered with."""

    def __init__(self, client: httpx2.Client, port: int) -> None:
        self.client = client
        self.port = port

    def headers(self, form: bool) -> dict[str, str]:
        headers = {"Host": f"{OWNER_HOST_NAME}:{self.port}", "Sec-Fetch-Site": "same-origin"}
        if form:
            headers |= {"Origin": f"http://{OWNER_HOST_NAME}:{self.port}", "Content-Type": FORM_TYPE}
        return headers

    def get(self, path: str) -> httpx2.Response:
        return self.client.get(path, headers=self.headers(form=False))

    def post(self, path: str, fields: dict[str, str]) -> httpx2.Response:
        return self.client.post(path, content=urlencode(fields), headers=self.headers(form=True))

    def csrf(self) -> str:
        """The token the Waiting page carries in its Lock form once the owner is unlocked."""
        found = CSRF_FIELD.search(self.get("/waiting").text)
        assert found is not None, "the Waiting page holds no csrf field: the owner is not unlocked"
        return found.group(1)

    @staticmethod
    def write_fields(confirm_page: str) -> dict[str, str]:
        """The hidden fields the Confirm page's Write it form sends, as a browser reads them back out of the HTML."""
        form = WRITE_FORM.search(confirm_page)
        assert form is not None, "the page holds no Write it form: the preview did not reach Confirm"
        return {name: html.unescape(value) for name, value in HIDDEN_FIELD.findall(form.group(1))}


def unlocked_page(locations: ProjectLocations, runner: OwnerRunner, port: int = PUBLIC_PORT) -> OwnerPage:
    """An app with an owner key in the project's .env and `runner` for writes, and a page that has typed a valid code."""
    (locations.workspace_root / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")
    app = control_plane_app(locations, port, runner=runner, clock=lambda: FIXED_NOW)
    page = OwnerPage(TestClient(app, base_url=f"http://{LOOPBACK}:{port}", raise_server_exceptions=False), port)
    code = UnlockCodes(OwnerKey.from_text(TEST_OWNER_KEY)).mint(FIXED_NOW)
    granted = page.post(SERVER_UNLOCK_PATH, {"code": code})
    assert granted.status_code == 200, granted.text
    return page
