"""The headers of the legacy HTML pages, which the Python server still draws until the front end draws them."""

from __future__ import annotations

NO_STORE = {"Cache-Control": "no-store"}
PAGE_SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    **NO_STORE,
}
