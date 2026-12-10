"""An owner preview or write, and the promises around it: a preview's confirm token is bound to the login, the action and the
preview; a write spends its token before the CLI runs, so a double click writes once; every attempt is one log line, one a stop
cuts short included; and memory is read again after every write the gate admitted, before either answer."""

import asyncio
from collections.abc import Callable
from typing import Literal, assert_never

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import Attempt, AttemptLog, utc_text
from harness_control_plane.owner.confirms import SpentConfirms
from harness_control_plane.owner.forms import OwnerAction, OwnerForm
from harness_control_plane.owner.refusal import CONFIRM_REFUSED, CONFIRM_SPENT, REFUSED_PREFIX, OwnerRefused
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.owner.tokens import CONFIRM_SEPARATOR, confirm_is_valid, issue_confirm
from harness_control_plane.services.memory_port import MemoryReader
from harness_control_plane.services.owner_port import CliResult, OwnerRunner

REASON_LIMIT = 200  # the log keeps the start of a CLI's refusal, never a whole paragraph of it
ConfirmState = Literal["fresh", "invalid", "spent"]
STOPPED = CliResult(status="stopped")  # how a call a stop cancelled is logged: its CLI may have run on, so nothing is known of it


class PreviewOutcome(FrozenModel):
    """What the CLI previewed, and the confirm token for it; no token when the CLI did not preview."""

    result: CliResult
    confirm: str | None


class OwnerActions:
    def __init__(self, runner: OwnerRunner, reader: MemoryReader, confirm_key: bytes, log: AttemptLog, clock: Callable[[], float]) -> None:
        self.runner = runner
        self.reader = reader
        self.confirm_key = confirm_key
        self.log = log
        self.clock = clock
        self.spent_confirms = SpentConfirms()

    async def record(self, route: str, result: str, **details: object) -> None:
        await self.log.append(Attempt(at=utc_text(self.clock()), route=route, result=result, **details))  # type: ignore[arg-type]

    async def record_result(self, route: str, form: OwnerForm, result: CliResult) -> None:
        outcome = f"{REFUSED_PREFIX}{result.reason[:REASON_LIMIT]}" if result.status == "refused" else result.status
        await self.record(route, outcome, kind=form.action.kind, id=form.action.target_id, rec_tag=form.action.rec_tag,
                          commits=result.commits)

    async def run_logged(self, route: str, form: OwnerForm, dry_run: bool) -> CliResult:
        try:
            result = await self.runner.run(form.action, dry_run=dry_run)
        except asyncio.CancelledError:
            await self.record_result(route, form, STOPPED)  # a stop cancels once, so this await still runs
            raise
        await self.record_result(route, form, result)
        return result

    def take_confirm(self, session: OwnerSession, action: OwnerAction, token: str) -> ConfirmState:
        """The write repeats, word for word and within 10 minutes, the action this session previewed, and its token is spent once."""
        if not confirm_is_valid(self.confirm_key, session.session_id, action, token, self.clock()):
            return "invalid"
        return "fresh" if self.spent_confirms.spend(token.rpartition(CONFIRM_SEPARATOR)[2], self.clock()) else "spent"

    async def preview(self, route: str, session: OwnerSession, form: OwnerForm) -> PreviewOutcome:
        result = await self.run_logged(route, form, dry_run=True)
        if result.status != "preview" or result.preview is None:
            return PreviewOutcome(result=result, confirm=None)
        confirm = issue_confirm(self.confirm_key, session.session_id, form.action, result.preview_digest(), self.clock())
        return PreviewOutcome(result=result, confirm=confirm)

    async def write(self, route: str, session: OwnerSession, form: OwnerForm) -> CliResult:
        """No await between the token's check and its spending, so two sends of one token cannot both pass."""
        match self.take_confirm(session, form.action, form.confirm):
            case "invalid":
                await self.record(route, REFUSED_PREFIX + CONFIRM_REFUSED.reason)
                raise OwnerRefused(CONFIRM_REFUSED)
            case "spent":
                await self.record(route, REFUSED_PREFIX + CONFIRM_SPENT.reason, kind=form.action.kind, id=form.action.target_id,
                                  rec_tag=form.action.rec_tag)
                raise OwnerRefused(CONFIRM_SPENT)
            case "fresh":
                pass
            case unexpected:
                assert_never(unexpected)  # a state this service does not know must not reach the CLI
        try:
            result = await self.run_logged(route, form, dry_run=False)
        finally:
            await self.reader.refresh()
        return result
