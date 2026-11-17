"""What one confirm click wrote, kept for the GET result page after a 303, and the confirm tokens already spent this launch."""

from __future__ import annotations

import hmac
import secrets
import threading

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import OwnerAction
from harness_control_plane.owner.runner import CliResult
from harness_control_plane.owner.tokens import CONFIRM_LIFETIME_SECONDS

RESULT_ID_BYTES = 24
MAX_KEPT_RESULTS = 50


class KeptResult(FrozenModel):
    session_id: str
    action: OwnerAction
    result: CliResult
    kept_at: float


class SpentConfirms:
    """A confirm token works once: spent here, under a lock, before the CLI runs; forgotten once it would have expired anyway."""

    def __init__(self) -> None:
        self.spent: dict[str, float] = {}
        self.lock = threading.Lock()

    def spend(self, token: str, now: float) -> bool:
        """True the first time a token is spent; False for every later use."""
        with self.lock:
            self.spent = {spent_token: at for spent_token, at in self.spent.items() if now - at <= CONFIRM_LIFETIME_SECONDS}
            if token in self.spent:
                return False
            self.spent[token] = now
            return True


class ResultStore:
    """Each result is readable only by the login that wrote it, for as long as a confirm token lives."""

    def __init__(self) -> None:
        self.kept: dict[str, KeptResult] = {}
        self.lock = threading.Lock()

    def keep(self, session_id: str, action: OwnerAction, result: CliResult, now: float) -> str:
        result_id = secrets.token_urlsafe(RESULT_ID_BYTES)
        with self.lock:
            fresh = {kept_id: kept for kept_id, kept in self.kept.items() if now - kept.kept_at <= CONFIRM_LIFETIME_SECONDS}
            self.kept = dict(list(fresh.items())[-(MAX_KEPT_RESULTS - 1):])
            self.kept[result_id] = KeptResult(session_id=session_id, action=action, result=result, kept_at=now)
        return result_id

    def find(self, result_id: str, session_id: str, now: float) -> KeptResult | None:
        with self.lock:
            kept = self.kept.get(result_id)
        if kept is None or now - kept.kept_at > CONFIRM_LIFETIME_SECONDS or not hmac.compare_digest(kept.session_id, session_id):
            return None
        return kept
