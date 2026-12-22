"""TransportCheck: what an owner POST's headers must say before its body is read, in a fixed order, the first failure named."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping

from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.refusal import (
    HTTP_FORBIDDEN,
    HTTP_LENGTH_REQUIRED,
    HTTP_TOO_LARGE,
    HTTP_TOO_MANY,
    HTTP_UNSUPPORTED_TYPE,
    Refusal,
)

FORM_TYPE = "application/x-www-form-urlencoded"
SAME_ORIGIN = "same-origin"
MAX_BODY_BYTES = 8192
CHAT_MAX_BODY_BYTES = 16384  # the chat route's alone: 2000 Cyrillic characters urlencode to 12 000 bytes
WRITES_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60
HOST_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="host")
FETCH_SITE_REFUSED = Refusal(status_code=HTTP_FORBIDDEN, reason="fetch site")


class RateLimiter:
    """At most `limit` owner POSTs in any window of `window_seconds`, counted per server launch."""

    def __init__(self, limit: int = WRITES_PER_MINUTE, window_seconds: float = RATE_WINDOW_SECONDS) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.seen: deque[float] = deque()

    def allow(self, now: float) -> bool:
        while self.seen and now - self.seen[0] >= self.window_seconds:
            self.seen.popleft()
        if len(self.seen) >= self.limit:
            return False
        self.seen.append(now)
        return True


class TransportCheck:
    """The owner host, its origin, a same-origin fetch (an absent Sec-Fetch-Site passes), the rate, then a urlencoded body of a stated
    length, never chunked, within the limit: each from the headers alone, so a refused request's body is never read."""

    def __init__(self, origin: PublicOrigin, limiter: RateLimiter | None = None) -> None:
        self.origin = origin
        self.limiter = limiter or RateLimiter()

    def names_owner_host(self, headers: Mapping[str, str]) -> bool:
        return headers.get("host") == self.origin.owner_host()

    def is_same_origin_fetch(self, headers: Mapping[str, str]) -> bool:
        """An absent Sec-Fetch-Site passes, as an older browser sends none."""
        return headers.get("sec-fetch-site", SAME_ORIGIN) == SAME_ORIGIN

    def verdict(self, headers: Mapping[str, str], now: float, max_bytes: int = MAX_BODY_BYTES) -> Refusal | None:
        if not self.names_owner_host(headers):
            return HOST_REFUSED
        if headers.get("origin") != self.origin.owner_origin():
            return Refusal(status_code=HTTP_FORBIDDEN, reason="origin")
        if not self.is_same_origin_fetch(headers):
            return FETCH_SITE_REFUSED
        if not self.limiter.allow(now):
            return Refusal(status_code=HTTP_TOO_MANY, reason="rate limit")
        if headers.get("content-type", "").split(";", 1)[0].strip().lower() != FORM_TYPE:
            return Refusal(status_code=HTTP_UNSUPPORTED_TYPE, reason="content type")
        declared_length = headers.get("content-length", "")
        if "transfer-encoding" in headers or not (declared_length.isascii() and declared_length.isdigit()):
            return Refusal(status_code=HTTP_LENGTH_REQUIRED, reason="length required")
        if int(declared_length) > max_bytes:
            return Refusal(status_code=HTTP_TOO_LARGE, reason="too large")
        return None
