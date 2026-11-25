"""How every /api reply is sent: nothing in it may be stored, sniffed or framed."""

from __future__ import annotations

API_REPLY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
}
