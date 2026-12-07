"""The confirm tokens already spent this launch, so each one writes once."""

from __future__ import annotations

import threading

from harness_control_plane.owner.tokens import CONFIRM_LIFETIME_SECONDS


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
