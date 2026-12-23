"""The owner key HELM_CONTROL_PLANE_ENCRYPTION_KEY and the purpose keys derived from it. compose's env_file puts the key in the
api container's environment; `harness owner` gets it in the fresh environment it is given, and
run_git in memory/created.py gives git a small one of its own."""

from __future__ import annotations

import hashlib
import hmac
from pathlib import Path
from typing import Self

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

from harness_control_plane.models import FrozenModel

KEY_NAME = "HELM_CONTROL_PLANE_ENCRYPTION_KEY"
OWNER_HOST_NAME = "helm-cp.localhost"
MIN_KEY_BYTES = 32
ENV_FILE_NAME = ".env"
UNLOCK_LABEL = b"helm-control-plane/unlock/v1"
CLI_PROOF_LABEL = b"helm-control-plane/cli-proof/v1"
SESSION_LABEL = b"helm-control-plane/session/v1"
CSRF_LABEL = b"helm-control-plane/csrf/v1"
CONFIRM_LABEL = b"helm-control-plane/confirm/v1"


def keyed_digest(key: bytes, message: bytes) -> bytes:
    return hmac.new(key, message, hashlib.sha256).digest()


class LaunchKeys(FrozenModel):
    """Keys that live only as long as one server launch: a restart ends every session, CSRF and confirm token."""

    session: bytes = Field(repr=False)
    csrf: bytes = Field(repr=False)
    confirm: bytes = Field(repr=False)


class OwnerKey:
    """Holds K as UTF-8 bytes and hands out only keys derived from it."""

    def __init__(self, key: bytes) -> None:
        self.__key = key

    @classmethod
    def from_text(cls, text: str) -> Self | None:
        """A key under 32 bytes is no key."""
        key = text.encode("utf-8")
        return cls(key) if len(key) >= MIN_KEY_BYTES else None

    def derive(self, label: bytes) -> bytes:
        return keyed_digest(self.__key, label)

    def for_launch(self, launch_nonce: bytes) -> LaunchKeys:
        return LaunchKeys(
            session=keyed_digest(self.derive(SESSION_LABEL), launch_nonce),
            csrf=keyed_digest(self.derive(CSRF_LABEL), launch_nonce),
            confirm=keyed_digest(self.derive(CONFIRM_LABEL), launch_nonce),
        )

    def __repr__(self) -> str:
        return "OwnerKey(<hidden>)"


class OwnerKeySettings(BaseSettings):
    """The OS variable first (used even when empty), else the line in <workspace>/.env; nothing from the JSON settings file."""

    model_config = SettingsConfigDict(case_sensitive=True, extra="ignore", dotenv_filtering="only_existing", frozen=True)

    helm_control_plane_encryption_key: SecretStr | None = Field(None, alias=KEY_NAME)

    @classmethod
    def from_workspace(cls, workspace_root: Path) -> Self:
        return cls(_env_file=workspace_root / ENV_FILE_NAME)  # type: ignore[call-arg]

    def owner_key(self) -> OwnerKey | None:
        secret = self.helm_control_plane_encryption_key
        return None if secret is None else OwnerKey.from_text(secret.get_secret_value())
