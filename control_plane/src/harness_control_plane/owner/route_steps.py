"""What every owner route does around the gate: read the body as one form, a malformed one refused in the log, and log what
`harness owner` answered. Every owner route uses it, so it lives beside the gate and not in the routes."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Request

from harness_control_plane.api.owner_gate import FORM_REFUSED, OwnerGate
from harness_control_plane.owner.forms import FormRefused, OwnerForm
from harness_control_plane.owner.refusal import REFUSED_PREFIX
from harness_control_plane.services.owner_port import CliResult

REASON_LIMIT = 200  # the log keeps the start of a CLI's refusal, never a whole paragraph of it


def parsed[Parsed](request: Request, owner_gate: OwnerGate, parse: Callable[[dict[str, str]], Parsed], fields: dict[str, str]) -> Parsed:
    """A body that is not exactly one well-formed form is a logged 400."""
    try:
        return parse(fields)
    except FormRefused as error:
        raise owner_gate.refuse(request, FORM_REFUSED) from error


def record_result(request: Request, owner_gate: OwnerGate, form: OwnerForm, result: CliResult) -> None:
    outcome = f"{REFUSED_PREFIX}{result.reason[:REASON_LIMIT]}" if result.status == "refused" else result.status
    owner_gate.record(request, outcome, kind=form.action.kind, id=form.action.target_id, rec_tag=form.action.rec_tag, commits=result.commits)
