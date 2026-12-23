"""The per-session CSRF token and the confirm token that binds a write to the exact preview the owner saw."""

from __future__ import annotations

import hmac
import json

from harness_control_plane.owner.forms import OwnerAction
from harness_control_plane.owner.keys import keyed_digest

CONFIRM_LIFETIME_SECONDS = 600
CONFIRM_SEPARATOR = "."
CONFIRM_PARTS = 3
MAX_ISSUED_DIGITS = 12


def csrf_token(csrf_key: bytes, session_id: str) -> str:
    return keyed_digest(csrf_key, session_id.encode("ascii")).hex()


def csrf_matches(csrf_key: bytes, session_id: str, given: str) -> bool:
    return given.isascii() and hmac.compare_digest(csrf_token(csrf_key, session_id), given)


def canonical_action(action: OwnerAction) -> str:
    return json.dumps(action.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))


def confirm_mac(confirm_key: bytes, session_id: str, action: OwnerAction, preview_digest: str, issued: int) -> str:
    message = json.dumps([session_id, canonical_action(action), preview_digest, issued], separators=(",", ":")).encode("utf-8")
    return keyed_digest(confirm_key, message).hex()


def issue_confirm(confirm_key: bytes, session_id: str, action: OwnerAction, preview_digest: str, now: float) -> str:
    issued = int(now)
    return CONFIRM_SEPARATOR.join((str(issued), preview_digest, confirm_mac(confirm_key, session_id, action, preview_digest, issued)))


def shown_sha256(token: str) -> str:
    """The digest of the preview a valid confirm token was issued for; the write sends it to the CLI, which compares."""
    return token.split(CONFIRM_SEPARATOR)[1]


def confirm_is_valid(confirm_key: bytes, session_id: str, action: OwnerAction, token: str, now: float) -> bool:
    """The same session, the same action word for word, a preview digest the MAC covers, and under 10 minutes old."""
    parts = token.split(CONFIRM_SEPARATOR)
    if len(parts) != CONFIRM_PARTS or not token.isascii() or not parts[0].isdigit() or len(parts[0]) > MAX_ISSUED_DIGITS:
        return False
    issued, preview_digest, mac = int(parts[0]), parts[1], parts[2]
    fresh = 0 <= now - issued <= CONFIRM_LIFETIME_SECONDS
    return fresh and hmac.compare_digest(confirm_mac(confirm_key, session_id, action, preview_digest, issued), mac)
