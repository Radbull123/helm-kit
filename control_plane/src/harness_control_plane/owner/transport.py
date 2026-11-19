"""TransportCheck: what an owner POST's headers must say before its body is read (I4), in a fixed order, the first failure named;
and the refusal every owner check raises, which the web layer answers with its status."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Mapping

from harness_control_plane.models import FrozenModel
from harness_control_plane.origin import PublicOrigin

FORM_TYPE = "application/x-www-form-urlencoded"
SAME_ORIGIN = "same-origin"
MAX_BODY_BYTES = 8192
WRITES_PER_MINUTE = 20
RATE_WINDOW_SECONDS = 60
HTTP_BAD_REQUEST = 400
HTTP_FORBIDDEN = 403
HTTP_CONFLICT = 409
HTTP_LENGTH_REQUIRED = 411
HTTP_TOO_LARGE = 413
HTTP_UNSUPPORTED_TYPE = 415
HTTP_TOO_MANY = 429


class Refusal(FrozenModel):
    status_code: int
    reason: str


class OwnerRefused(Exception):
    """An owner request stopped before anything was written; the web layer answers `refused: <reason>` with its status."""

    def __init__(self, refusal: Refusal) -> None:
        super().__init__(refusal.reason)
        self.refusal = refusal


class RateLimiter:
    """At most `limit` owner POSTs in any window of `window_seconds`, counted per server launch."""

    def __init__(self, limit: int = WRITES_PER_MINUTE, window_seconds: float = RATE_WINDOW_SECONDS) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self.seen: deque[float] = deque()
        self.lock = threading.Lock()

    def allow(self, now: float) -> bool:
        with self.lock:
            while self.seen and now - self.seen[0] >= self.window_seconds:
                self.seen.popleft()
            if len(self.seen) >= self.limit:
                return False
            self.seen.append(now)
            return True


class TransportCheck:
    """The owner host, its origin, a same-origin fetch (an absent Sec-Fetch-Site passes), the rate, then a urlencoded body of a stated
    length within the limit: each from the headers alone, so a refused request's body is never read."""

    def __init__(self, origin: PublicOrigin, limiter: RateLimiter | None = None) -> None:
        self.origin = origin
        self.limiter = limiter or RateLimiter()

    def verdict(self, headers: Mapping[str, str], now: float) -> Refusal | None:
        if headers.get("host") != self.origin.owner_host():
            return Refusal(status_code=HTTP_FORBIDDEN, reason="host")
        if headers.get("origin") != self.origin.owner_origin():
            return Refusal(status_code=HTTP_FORBIDDEN, reason="origin")
        if headers.get("sec-fetch-site", SAME_ORIGIN) != SAME_ORIGIN:
            return Refusal(status_code=HTTP_FORBIDDEN, reason="fetch site")
        if not self.limiter.allow(now):
            return Refusal(status_code=HTTP_TOO_MANY, reason="rate limit")
        if headers.get("content-type", "").split(";", 1)[0].strip().lower() != FORM_TYPE:
            return Refusal(status_code=HTTP_UNSUPPORTED_TYPE, reason="content type")
        declared_length = headers.get("content-length", "")
        if not declared_length.isdigit():
            return Refusal(status_code=HTTP_LENGTH_REQUIRED, reason="length required")
        if int(declared_length) > MAX_BODY_BYTES:
            return Refusal(status_code=HTTP_TOO_LARGE, reason="too large")
        return None
