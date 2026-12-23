"""An owner preview, write or change, and the promises around it: a preview's confirm token is bound to the login, the
action and the preview; a write spends its token before the CLI runs, so a double click writes once; a change takes no
token, because the CLI checks it against memory, so a second send writes nothing; every attempt is one log line, one a stop cuts short
included; and memory is read again after every write or change the gate admitted, before either answer, and after a preview the CLI
refused, because what it refused may be a text the page still shows."""

import asyncio
from collections.abc import Callable
from typing import Literal, assert_never

from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.attempts import AttemptLog
from harness_control_plane.owner.confirms import SpentConfirms
from harness_control_plane.owner.forms import AddItemAction, AnswerAction, ChangeForm, CliAction, CommentAction, ItemAction, OwnerAction, OwnerForm, StatusAction, VerdictAction
from harness_control_plane.owner.refusal import CONFIRM_REFUSED, CONFIRM_SPENT, REFUSED_PREFIX, OwnerRefused
from harness_control_plane.owner.sessions import OwnerSession
from harness_control_plane.owner.tokens import CONFIRM_SEPARATOR, confirm_is_valid, issue_confirm, shown_sha256
from harness_control_plane.services.memory_port import MemoryReader
from harness_control_plane.services.owner_port import CliResult, OwnerRunner

REASON_LIMIT = 200  # the log keeps the start of a CLI's refusal, never a whole paragraph of it
MAY_BE_WRITTEN = "may be written"  # how the CLI's reason says its commit may have landed; the page reads the same words
ConfirmState = Literal["fresh", "invalid", "spent"]
STOPPED = CliResult(status="stopped")  # how a call a stop cancelled is logged: its CLI may have run on, so nothing is known of it


def logged_target(action: CliAction) -> dict[str, str]:
    """What an attempt's line names of its action: the record, and the text it binds to, the status asked, or the item clicked."""
    match action:
        case StatusAction():
            return {"id": action.target_id, "to": action.to}
        case ItemAction():
            return {"id": action.target_id, "item": action.item_id}
        case CommentAction() | AddItemAction():
            return {"id": action.target_id}
        case AnswerAction() | VerdictAction():
            return {"id": action.target_id, "rec_tag": action.rec_tag}
        case unexpected:
            assert_never(unexpected)  # a new kind of action names here what its log line carries


def logged_refusal(action: CliAction, result: CliResult) -> str:
    """The CLI's reason may quote a comment or an added item, which the log never holds, so their lines say only what kind of refusal it was."""
    if not isinstance(action, CommentAction | AddItemAction):
        return result.reason[:REASON_LIMIT]
    return MAY_BE_WRITTEN if MAY_BE_WRITTEN in result.reason else result.refusal or "not started"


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

    async def record_result(self, route: str, action: CliAction, result: CliResult) -> None:
        outcome = f"{REFUSED_PREFIX}{logged_refusal(action, result)}" if result.status == "refused" else result.status
        await self.log.record(route, outcome, kind=action.kind, commits=result.commits, **logged_target(action))

    async def run_logged(self, route: str, action: CliAction, dry_run: bool, shown: str = "") -> CliResult:
        try:
            result = await self.runner.run(action, dry_run=dry_run, shown_sha256=shown)
        except asyncio.CancelledError:
            await self.record_result(route, action, STOPPED)  # a stop cancels once, so this await still runs
            raise
        await self.record_result(route, action, result)
        return result

    async def run_written(self, route: str, action: CliAction, shown: str = "") -> CliResult:
        """Memory is read again after every write the gate admitted, before either answer, so the next read shows what the CLI saw."""
        try:
            return await self.run_logged(route, action, dry_run=False, shown=shown)
        finally:
            await self.reader.refresh()

    def take_confirm(self, session: OwnerSession, action: OwnerAction, token: str) -> ConfirmState:
        """The write repeats, word for word and within 10 minutes, the action this session previewed, and its token is spent once."""
        if not confirm_is_valid(self.confirm_key, session.session_id, action, token, self.clock()):
            return "invalid"
        return "fresh" if self.spent_confirms.spend(token.rpartition(CONFIRM_SEPARATOR)[2], self.clock()) else "spent"

    async def preview(self, route: str, session: OwnerSession, form: OwnerForm) -> PreviewOutcome:
        result = await self.run_logged(route, form.action, dry_run=True)
        if result.status != "preview" or result.preview is None:
            await self.reader.refresh()
            return PreviewOutcome(result=result, confirm=None)
        confirm = issue_confirm(self.confirm_key, session.session_id, form.action, result.preview_digest(), self.clock())
        return PreviewOutcome(result=result, confirm=confirm)

    async def write(self, route: str, session: OwnerSession, form: OwnerForm) -> CliResult:
        """No await between the token's check and its spending, so two sends of one token cannot both pass."""
        match self.take_confirm(session, form.action, form.confirm):
            case "invalid":
                await self.log.record(route, REFUSED_PREFIX + CONFIRM_REFUSED.reason)
                raise OwnerRefused(CONFIRM_REFUSED)
            case "spent":
                await self.log.record(route, REFUSED_PREFIX + CONFIRM_SPENT.reason, kind=form.action.kind, id=form.action.target_id,
                                      rec_tag=form.action.rec_tag)
                raise OwnerRefused(CONFIRM_SPENT)
            case "fresh":
                pass
            case unexpected:
                assert_never(unexpected)  # a state this service does not know must not reach the CLI
        return await self.run_written(route, form.action, shown_sha256(form.confirm))

    async def change(self, route: str, form: ChangeForm) -> CliResult:
        """No confirm token: harness owner refuses what memory already holds or has moved past, and writes one turn id once, so a second send writes nothing."""
        return await self.run_written(route, form.action)
