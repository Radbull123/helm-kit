"""The page and harness complete must read the same records in the same order and decide by one rule, so this module asks
harness_core for both and only reshapes the answer."""

from __future__ import annotations

import asyncio
import logging
from functools import partial
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Self

from harness_control_plane.memory.redact import scrub
from harness_control_plane.offloop import run_locked
from harness_control_plane.services.memory_port import ChecklistItem, EvidenceRun, Kind

if TYPE_CHECKING:
    from harness_core.harness import CompletionReport, Memory, RecordFile

PASS = "pass"
MISSING = "missing"
EVIDENCE_KIND: Kind = "evidence"
NO_HARNESS_CORE = "harness_core cannot be imported ({error}): this package needs harness/src on PYTHONPATH, next to harness/control_plane/src"
# The error's type alone, never its message, which may quote memory.
NO_CHECKLIST_LINE = "no checklist for %s: harness stopped with %s; harness complete <module> <id> shows where"

logger = logging.getLogger(__name__)


def text_or_none(value: object) -> str | None:
    return None if value is None else scrub(str(value))


def evidence_run(record: RecordFile) -> EvidenceRun:
    return EvidenceRun(id=scrub(str(record.record_id)), kind=EVIDENCE_KIND, artifact_rev=text_or_none(record.fields.get("artifact_rev")),
                       result=text_or_none(record.fields.get("result")))


def same[Value](value: Value) -> Value:
    return value


def state_of(criterion: str, report: CompletionReport, deciding: RecordFile | None) -> str:
    """The verdict harness complete gives; a failing item shows the result its deciding evidence writes."""
    if criterion in report.passed:
        return PASS
    if criterion in report.missing:
        return MISSING
    return str(deciding.fields.get("result"))


def feature_in(memory: Memory, module: str, feature_id: str) -> dict | None:
    """A roadmap harness cannot read holds no feature here, so a module searched before the feature's own cannot hide it."""
    try:
        return memory.roadmap(module).feature(feature_id)
    except (Exception, SystemExit):
        return None


class HarnessChecklists:
    """Answers ChecklistReader by asking harness_core, one read at a time."""

    def __init__(self, rule: ModuleType, memory_root: Path) -> None:
        self.rule = rule
        self.memory_root = memory_root
        self.lock = asyncio.Lock()

    @classmethod
    def load(cls, memory_root: Path) -> Self:
        try:
            import harness_core.harness as rule  # it reads the project file, so it is imported at start, never with main
        except ModuleNotFoundError as error:
            raise ImportError(NO_HARNESS_CORE.format(error=error)) from error
        return cls(rule, memory_root)

    async def checklist(self, feature_id: str) -> list[ChecklistItem] | None:
        return await run_locked(self.lock, partial(self.feature_checklist, feature_id), same)

    def feature_checklist(self, feature_id: str) -> list[ChecklistItem] | None:
        """Reversed, so the module found is the one whose task the snapshot keeps; any harness failure leaves the feature with none."""
        try:
            memory = self.rule.Memory(self.memory_root)
            for module in reversed(memory.modules()):
                feature = feature_in(memory, module, feature_id)
                if feature is not None:
                    return self.rows_of(feature, memory.module_records(module, EVIDENCE_KIND))
            return None
        except (Exception, SystemExit) as error:
            logger.warning(NO_CHECKLIST_LINE, scrub(feature_id), type(error).__name__)
            return None

    def rows_of(self, feature: dict, evidence: list[RecordFile]) -> list[ChecklistItem]:
        head = feature.get("artifact_rev")
        report = self.rule.feature_report(feature, evidence)
        rows = []
        for item in feature.get("acceptance") or []:
            for criterion in self.rule.acceptance_ids([item]):
                deciding = self.rule.deciding_evidence(criterion, head, evidence)
                state = state_of(criterion, report, deciding)
                # The fold only shows what the rule passed over; it decides nothing.
                older = [record for record in reversed(evidence) if record.fields.get("criterion") == criterion and record is not deciding]
                rows.append(ChecklistItem(id=scrub(criterion), text=scrub(str(item)), tag=self.rule.item_tag(item), state=scrub(state),
                                          deciding=None if deciding is None else evidence_run(deciding),
                                          older=[evidence_run(record) for record in older]))
        for item in self.rule.proposed_items(feature):
            rows += [ChecklistItem(id=scrub(criterion), text=scrub(item), tag=self.rule.item_tag(item), state=None, deciding=None, older=[])
                     for criterion in self.rule.acceptance_ids([item])]
        return rows
