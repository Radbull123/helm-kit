"""The one way a record reaches the memory, under its lock and in one commit, and the two records that are written on their own:
an action and evidence."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path

from harness_core.memory.frontmatter import render_record
from harness_core.memory.git import memory_repo_root, run_git
from harness_core.memory.models import FileChange, GitFailure, GitNotFound, RecordFile
from harness_core.memory.repository import (
    ROADMAP_FILE_NAME,
    Memory,
    acceptance_ids,
    apply_changes,
    commit_record,
    ledger_lock,
    read_record,
    uncommitted_states,
)
from harness_core.records.models import DEFAULT_PROVENANCE, SETTLED_ACTION_STATUSES, CommitDetails, RecordWrite
from harness_core.records.rules import attribution_text, envelope, feature_value, question_team, reason_text, refuse_invalid
from harness_core.text import comma_list, refuse


def roadmap_changes_by_hand(memory: Memory, roadmap_path: Path) -> list[str]:
    """The iterations, features and top-level fields an uncommitted edit changed against HEAD; the whole file when HEAD has none to compare."""
    try:
        repo_root = memory_repo_root(memory.root)
        committed = json.loads(run_git(repo_root, "show", f"HEAD:{roadmap_path.resolve().relative_to(repo_root)}"))
        current = json.loads(roadmap_path.read_text())
    except (GitFailure, GitNotFound, ValueError):
        return ["the whole file"]
    if not isinstance(committed, dict) or not isinstance(current, dict):
        return ["the whole file"]

    def items_by_id(roadmap: dict) -> dict[str, object]:
        listed = {str(item.get("id")): item for kind in ("iterations", "features") for item in roadmap.get(kind) or [] if isinstance(item, dict)}
        return {**{key: value for key, value in roadmap.items() if key not in ("iterations", "features")}, **listed}

    before, after = items_by_id(committed), items_by_id(current)
    return [name for name in dict.fromkeys([*before, *after]) if before.get(name) != after.get(name)] or ["its layout"]


def refuse_hand_edited_roadmap(memory: Memory, changes: list[FileChange]) -> None:
    """A commit stages the whole roadmap.json, so an uncommitted edit in it would land in this record's commit; the write is refused before anything is written."""
    for change in changes:
        if change.path.name != ROADMAP_FILE_NAME or change.path not in uncommitted_states(memory, [change.path]):
            continue
        relative = memory.relative(change.path)
        raise refuse(
            f"{relative} holds an uncommitted hand edit ({', '.join(roadmap_changes_by_hand(memory, change.path))}); a CLI write commits the whole file, so the edit would land "
            f"in this record's commit. Commit it with its own why (git -C {memory.root} commit -m … -- {relative}) or undo it, then run the command again; a feature's new "
            "status is committed with its line: git add conversations/<feature id>/thread.jsonl and commit both files together"
        )


def write_record(memory: Memory, build: Callable[[], RecordWrite], roadmap_module: str | None = None) -> RecordWrite:
    """Assign ids, check, write and commit under the repo lock, so two writers can never take one id.

    A roadmap write also holds its module's roadmap lock. Between CLI writers that lock is belt and braces, since the repo lock already spans build to commit;
    the guard against a hand edit landing in the commit is refuse_hand_edited_roadmap.
    """
    with ledger_lock(memory.module_dir(roadmap_module)) if roadmap_module else nullcontext(), memory.lock():
        record_write = build()
        refuse_hand_edited_roadmap(memory, record_write.changes)
        apply_changes(record_write.changes)
        refusal = commit_record([change.path for change in record_write.changes], record_write.record_id, record_write.commit.message)
        if refusal:
            memory.commit_refusals.append(refusal)
    return record_write


def outcomes_of(actions: list[RecordFile]) -> dict[str, list[RecordFile]]:
    """Every outcome per action id, in record order; more than one is a broken link."""
    outcome_lists: dict[str, list[RecordFile]] = {}
    for action in actions:
        if action.fields.get("outcome_of"):
            outcome_lists.setdefault(action.fields["outcome_of"], []).append(action)
    return outcome_lists


def build_action(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    actions_dir = memory.module_dir(module) / "actions"
    action_id = memory.next_id(f"A-{module}", [actions_dir])
    provenance = args.provenance or DEFAULT_PROVENANCE
    fields = envelope(action_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    if args.id:
        previous_path = actions_dir / f"{args.id}.md"
        if not previous_path.exists():
            raise refuse(f"unknown action {args.id} in modules/{module}/actions/")
        previous = read_record(previous_path).fields
        if previous.get("status") in SETTLED_ACTION_STATUSES:
            raise refuse(f"{args.id} is already {previous['status']}; record a correction instead")
        earlier_outcomes = outcomes_of(memory.module_records(module, "actions")).get(args.id)
        if earlier_outcomes:
            outcome = earlier_outcomes[-1]
            raise refuse(f"{args.id} already has outcome {outcome.record_id} ({outcome.fields['status']}); act on {outcome.record_id} instead")
        fields.update({"kind": previous.get("kind"), "target": previous.get("target"), "status": args.status, "receipt": args.receipt or previous.get("receipt"), "outcome_of": args.id})
    else:
        if not args.kind or not args.target:
            raise refuse("a new action needs --kind and --target (an outcome names --id instead)")
        fields.update({"kind": args.kind, "target": args.target, "status": args.status, "receipt": args.receipt, "outcome_of": None})
    refuse_invalid("action", fields, f"modules/{module}/actions/{action_id}.md")
    commit = CommitDetails(
        owner=module, record_label=f"{action_id} action", summary=f"{fields['kind']} → {fields['target']}: {fields['status']}", record_path=f"modules/{module}/actions/{action_id}.md",
        modules=[module], author=fields["recorded_by"], attribution=attribution_text(provenance), reason=reason_text(args.why, args.receipt), source=args.source,
        meeting=args.meeting,
    )
    return RecordWrite(action_id, [FileChange(path=actions_dir / f"{action_id}.md", text=render_record(fields, ""), new_record=True)], commit, action_id)


def build_evidence(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    roadmap = memory.roadmap(module)
    feature_ids = comma_list(args.feature)
    for feature_id in feature_ids:
        if roadmap.feature(feature_id) is None:
            raise refuse(f"unknown feature {feature_id} in modules/{module}/roadmap.json")
    evidence_dir = memory.module_dir(module) / "evidence"
    evidence_id = memory.next_id(f"EV-{module}", [evidence_dir])
    provenance = args.provenance or DEFAULT_PROVENANCE
    fields = envelope(evidence_id, provenance, args.why, args.source, args.meeting, bottom_line=args.bottom_line)
    fields.update({
        "criterion": args.criterion,
        "feature": feature_value(feature_ids),
        "checker": args.checker,
        "artifact_rev": args.artifact_rev,
        "result": args.result,
        "ref": args.ref,
        "checked_at": fields["recorded_at"],
    })
    refuse_invalid("evidence", fields, f"modules/{module}/evidence/{evidence_id}.md")
    changes = [FileChange(path=evidence_dir / f"{evidence_id}.md", text=render_record(fields, ""), new_record=True)]
    before = roadmap.text()
    for item in [*roadmap.iterations, *roadmap.features]:
        if args.criterion in acceptance_ids(item.get("acceptance")):
            item["artifact_rev"] = args.artifact_rev
    if roadmap.text() != before:
        changes.append(FileChange(path=roadmap.path, text=roadmap.text()))
    commit = CommitDetails(
        owner=module, record_label=f"{evidence_id} evidence", summary=f"{args.criterion}: {args.result}", record_path=f"modules/{module}/evidence/{evidence_id}.md",
        modules=[module], author=fields["recorded_by"], attribution=attribution_text(provenance), reason=reason_text(args.why), source=args.source,
        meeting=args.meeting,
    )
    return RecordWrite(evidence_id, changes, commit, evidence_id)


def answered_note(memory: Memory, question_id: str) -> RecordFile | None:
    team = question_team(question_id)
    path = memory.outbox_dir(team) / f"{question_id}.answered.md" if team else None
    return read_record(path) if path and path.exists() else None
