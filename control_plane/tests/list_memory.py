"""A memory whose lists tell a wrong sort apart: ids whose text order is not their number order, ties, and a blank in every
column that can have one. Its tasks are added over two dated commits and one change not yet committed, so a task's day differs."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path

from control_plane.tests.read_memory import record_text
from harness_control_plane.layout import ProjectLocations
from helm_kit.runner import ToolRunner, git_output
from kit.tests.helm_kit_runs import make_repo, write_files

LIST_MEMORY_FOLDER = "helm-memory"
ROADMAP_PATH = "modules/pay/roadmap.json"
FIRST_COMMIT_MOMENT = "2026-11-02T09:00:00+00:00"
SECOND_COMMIT_MOMENT = "2026-11-03T09:00:00+00:00"
FIRST_TASKS = [
    {"id": "PAY-999", "title": "Bill the customer", "status": "pending", "priority": "P2"},
    {"id": "PAY-1000", "title": "Audit the bill", "status": "pending", "priority": "P1"},
]
SECOND_TASKS = [
    {"id": "PAY-005", "title": "Refund by card", "status": "pending", "priority": 0},
    {"id": "PAY-10", "title": "Refund by bank", "status": "pending", "priority": 5},
]
UNCOMMITTED_TASKS = [{"id": "PAY-007", "title": "Refund in cash", "status": "pending"}]


def roadmap_text(features: list[dict[str, object]]) -> str:
    return json.dumps({"module": "pay", "features": features}) + "\n"


def question(record_id: str, title: str, place: str = "inbox/helm", **front: str) -> dict[str, str]:
    return {f"{place}/{record_id}.md": record_text({"id": record_id, **front}, f"{record_id} · {title}", {"Question": "Which way?"})}


def decision(record_id: str, title: str, **front: str) -> dict[str, str]:
    return {f"decisions/{record_id}.md": record_text({"id": record_id, **front}, f"{record_id} · {title}", {"Decision": "This way."})}


LIST_MEMORY_FILES: dict[str, str] = {
    "STANDARD.md": "# STANDARD\n",
    ROADMAP_PATH: roadmap_text(FIRST_TASKS),
    **question("Q-pay-0002", "Charlie refunds", status="partial", blocking="true", module="ops", tags="[owner]"),
    **question("Q-pay-0003", "Delta", place="inbox/helm/archive", status="answered", priority="P3", module="ops", feature="PAY-10",
               recorded_at="2026-10-30T09:00:00Z"),
    **question("Q-pay-0004", "Echo", status="open", priority="P0", module="pay", feature="PAY-005", tags="[owner]",
               recorded_at="2026-11-05T09:00:00Z"),
    **question("Q-pay-8999", "Bravo", status="open", priority="P1", blocking="true", module="pay", feature="PAY-1000", tags="[owner]",
               recorded_at="2026-11-03T09:00:00Z"),
    **question("Q-pay-10000", "Alpha", status="open", priority="P1", module="pay", feature="PAY-999", recorded_at="2026-11-03T09:00:00Z"),
    **decision("D-CTO-0001", "Retry a payment later", status="pending-review", decided_by="billing (lead)", question="Q-pay-0002",
               recorded_at="2026-11-03T12:00:00Z"),
    **decision("D-CTO-0005", "Archive old invoices", status="pending-review", decided_by="default:policy", recorded_at="2026-11-01T09:00:00Z"),
    **decision("D-CTO-0006", "Drop the fax", status="revoked", decided_by="inferred:history", question="Q-pay-0003",
               recorded_at="2026-11-02T09:00:00Z"),
    **decision("D-CTO-0010", "Name the ledger", status="active"),
    **decision("D-P-0002", "Keep the euro", status="superseded", decided_by="human:product_owner", question="Q-pay-10000",
               recorded_at="2026-11-04T08:00:00Z"),
    **decision("D-T-8999", "Use cards", status="active", decided_by="human:owner", question="Q-pay-8999", recorded_at="2026-11-03T10:00:00Z"),
    **decision("D-T-10000", "Bill monthly", status="active", decided_by="human:owner", recorded_at="2026-11-03T10:00:00Z"),
}


def dated(git_environ: Mapping[str, str], moment: str) -> dict[str, str]:
    return {**git_environ, "GIT_AUTHOR_DATE": moment, "GIT_COMMITTER_DATE": moment}


def list_memory_locations(root: Path, git_environ: Mapping[str, str]) -> ProjectLocations:
    workspace = root / "project"
    memory = make_repo(workspace / LIST_MEMORY_FOLDER, dated(git_environ, FIRST_COMMIT_MOMENT), LIST_MEMORY_FILES)
    write_files(memory, {ROADMAP_PATH: roadmap_text(FIRST_TASKS + SECOND_TASKS)})
    git_output(ToolRunner(dated(git_environ, SECOND_COMMIT_MOMENT)), memory, "commit", "--quiet", "--all", "-m", "second")
    write_files(memory, {ROADMAP_PATH: roadmap_text(FIRST_TASKS + SECOND_TASKS + UNCOMMITTED_TASKS)})
    return ProjectLocations(workspace_root=workspace, memory_dir=memory, state_dir=workspace / ".harness" / "state")
