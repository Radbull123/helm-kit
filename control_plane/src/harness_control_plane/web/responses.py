"""The HTML reply of every page route: text/html with the charset Starlette adds, never cached, no script, no framing."""

from __future__ import annotations

from typing import Any

from starlette.responses import HTMLResponse

from harness_control_plane.contract import PAGE_SECURITY_HEADERS


class PageResponse(HTMLResponse):
    def __init__(self, content: bytes | str, status_code: int = 200, **options: Any) -> None:
        super().__init__(content=content, status_code=status_code, headers=PAGE_SECURITY_HEADERS, **options)
