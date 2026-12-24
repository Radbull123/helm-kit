"""What the services may know of the owner CLI: the shape of its answer, and the runner they ask to run it. How it is started stays in owner/runner.py."""

from __future__ import annotations

import hashlib
import json
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import CliAction

CliStatus = Literal["written", "refused", "stopped", "preview"]


class CliModel(BaseModel):
    """CLI output is read leniently: a field the CLI adds later must not break the page."""

    model_config = ConfigDict(frozen=True, extra="ignore")


class CliRecord(CliModel):
    step: str = ""
    id: str = ""
    commit: str = ""


class CliPreview(CliModel):
    statement: str = ""
    answer: str = ""
    bottom_line: str = ""
    files: list[str] = []
    source: str = ""


class CliResult(CliModel):
    status: CliStatus
    records: list[CliRecord] = []
    commits: list[str] = []
    released: list[str] = []
    answered: list[str] = []
    echo: str = ""
    reason: str = ""
    rec_tag: str = ""
    current_rec_tag: str = ""
    current_status: str = ""
    refusal: str = ""
    preview: CliPreview | None = None

    def preview_digest(self) -> str:
        """What the owner saw of what will be written, hashed as `refuse_unshown_write` in the CLI hashes what it writes."""
        words = self.preview.model_dump(mode="json", include={"answer", "bottom_line", "statement"}) if self.preview else {}
        shown = {**words, "answered": self.answered, "released": self.released}
        return hashlib.sha256(json.dumps(shown, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


class ConverseCall(FrozenModel):
    """One chat turn's memory write: never an OwnerAction, so no owner form can name it; the pane's chat alone builds one."""

    record_id: str
    turn_id: str
    body_sha256: str
    new: bool
    title: str = ""


@runtime_checkable
class OwnerRunner(Protocol):
    async def run(self, action: CliAction | ConverseCall, dry_run: bool, body: bytes = b"", shown_sha256: str = "") -> CliResult: ...

    async def finish_writes(self) -> None: ...  # returns once no write child it started still runs
