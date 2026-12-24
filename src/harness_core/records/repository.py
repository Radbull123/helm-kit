"""The one way a record reaches the memory, under its lock and in one commit, and what is written on its own: an action, evidence and a
knowledge claim, whose line and place in the domain INDEX are written together so the index never lags."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from contextlib import nullcontext
from pathlib import Path

from harness_core.memory.frontmatter import render_record
from harness_core.memory.git import memory_repo_root, run_git, text_in_head
from harness_core.memory.models import FileChange, GitFailure, GitNotFound, RecordFile
from harness_core.memory.repository import (
    MIGRATION_STANDARD_VERSION,
    ROADMAP_FILE_NAME,
    Memory,
    acceptance_ids,
    apply_changes,
    commit_record,
    ledger_lock,
    next_record_number,
    read_record,
    record_number,
    uncommitted_states,
)
from harness_core.records.knowledge import CLAIM_ANCHOR_PATTERN, CLAIM_NUMBER_WIDTH, find_index_row, index_with_claim, insert_before_sources
from harness_core.records.models import DEFAULT_PROVENANCE, SETTLED_ACTION_STATUSES, CommitDetails, RecordWrite
from harness_core.records.rules import attribution_text, default_author, envelope, feature_value, question_team, reason_text, refuse_invalid
from harness_core.text import comma_list, one_line, refuse, utc_now

DOMAIN_INDEX_ROW_FORM = "| [{topic}]({topic}) | what it holds | open it when | date |"
UNTRACKED_STATUS = "??"


def roadmap_changes_by_hand(memory: Memory, roadmap_path: Path) -> list[str]:
    """The iterations, features and top-level fields an uncommitted edit changed against HEAD; the whole file when HEAD has none to compare."""
    try:
        repo_root = memory_repo_root(memory.root)
        committed = json.loads(text_in_head(repo_root, roadmap_path))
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
    return RecordWrite(record_id=action_id, changes=[FileChange(path=actions_dir / f"{action_id}.md", text=render_record(fields, ""), new_record=True)], commit=commit, printed=action_id)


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
    return RecordWrite(record_id=evidence_id, changes=changes, commit=commit, printed=evidence_id)


def answered_note(memory: Memory, question_id: str) -> RecordFile | None:
    team = question_team(question_id)
    path = memory.outbox_dir(team) / f"{question_id}.answered.md" if team else None
    return read_record(path) if path and path.exists() else None


def claim_anchors(memory: Memory, module: str) -> dict[str, list[Path]]:
    anchors: dict[str, list[Path]] = {}
    for path in memory.domain_files(module):
        for claim_id in CLAIM_ANCHOR_PATTERN.findall(path.read_text()):
            anchors.setdefault(claim_id, []).append(path)
    return anchors


def adds_only_the_topic_row(memory: Memory, index_path: Path, topic: str) -> bool:
    """The INDEX diff against HEAD adds one line, the topic's row, and removes nothing."""
    try:
        repo_root = memory_repo_root(memory.root)
        diff = run_git(repo_root, "diff", "HEAD", "--unified=0", "--", str(index_path.resolve().relative_to(repo_root)))
    except (GitFailure, GitNotFound, ValueError):
        return False
    changed = [line for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    return len(changed) == 1 and changed[0].startswith("+") and find_index_row([changed[0][1:]], topic) is not None


def new_topic_steps(memory: Memory, topic_path: Path, index_path: Path, states: dict[Path, str]) -> set[Path]:
    """The steps the missing-topic refusal prescribes are this claim's own: an untracked new topic file, and an INDEX diff that only adds its row."""
    accepted = {topic_path} if states.get(topic_path) == UNTRACKED_STATUS else set()
    if index_path in states and states[index_path] != UNTRACKED_STATUS and adds_only_the_topic_row(memory, index_path, topic_path.name):
        accepted.add(index_path)
    return accepted


def refuse_uncommitted_prose(memory: Memory, paths: list[Path], states: dict[Path, str], record_label: str, accepted: set[Path]) -> None:
    """A commit stages whole files, so a file that already holds uncommitted prose (perhaps another session's) is refused, never swept into this record."""
    for path in paths:
        if path in states and path not in accepted:
            raise refuse(
                f"{memory.relative(path)} has uncommitted changes, perhaps another session's prose; {record_label} would commit them as its own. "
                "Let the session that wrote them commit them (its Stop hook), or commit them with their own why, then run learn again"
            )


def build_claim(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    if not args.topic:
        raise refuse(f"claims live in topic files since STANDARD v{MIGRATION_STANDARD_VERSION}. Use: harness learn {module} --topic <file> --claim … --source …")
    domain = memory.module_dir(module) / "domain"
    if Path(args.topic).name != args.topic or args.topic == "INDEX.md":
        raise refuse(f"--topic must name a topic file inside modules/{module}/domain/, not {args.topic!r}")
    topic_path = domain / args.topic
    if not topic_path.is_file():
        raise refuse(
            f"no topic file modules/{module}/domain/{args.topic}; create it directly, add its row to domain/INDEX.md "
            f"({DOMAIN_INDEX_ROW_FORM.format(topic=args.topic)}), then run learn again: the new file and its row are committed with the claim (STANDARD §6.9)"
        )
    anchors = claim_anchors(memory, module)
    claim_id = f"K-{next_record_number([record_number(anchor) for anchor in anchors]):0{CLAIM_NUMBER_WIDTH}d}"
    index_path = domain / "INDEX.md"
    index_text = index_with_claim(index_path.read_text(), args.topic, claim_id) if index_path.is_file() else None
    if index_text is None:
        raise refuse(f"modules/{module}/domain/INDEX.md has no row for {args.topic}; add it ({DOMAIN_INDEX_ROW_FORM.format(topic=args.topic)}), then run learn again (STANDARD §6.9)")
    texts = {path: path.read_text() for path in memory.domain_files(module)}
    if args.supersedes:
        if args.supersedes not in anchors:
            raise refuse(f"unknown claim {args.supersedes} in modules/{module}/domain/")
        old_path = anchors[args.supersedes][0]
        anchor_text = f'<a id="{args.supersedes}"></a>'
        old_lines = texts[old_path].splitlines()
        old_index = next(index for index, line in enumerate(old_lines) if anchor_text in line)
        if "~~" in old_lines[old_index]:
            raise refuse(f"{args.supersedes} is already replaced")
        bullet, claim_text = ("- ", old_lines[old_index][2:]) if old_lines[old_index].startswith("- ") else ("", old_lines[old_index])
        link = f"#{claim_id}" if old_path == topic_path else f"{args.topic}#{claim_id}"
        old_lines[old_index] = f"{bullet}~~{claim_text}~~ Replaced by [{claim_id}]({link})."
        texts[old_path] = "\n".join(old_lines) + "\n"
    observed = f"; observed at `{args.observed_rev}`" if args.observed_rev else ""
    claim_line = f'- <a id="{claim_id}"></a>**{claim_id}** {one_line(args.claim)} (source: {args.source}{observed}; {utc_now()[:10]})'
    texts[topic_path] = "\n".join(insert_before_sources(texts[topic_path].splitlines(), claim_line)) + "\n"
    changed_paths = [topic_path] + ([anchors[args.supersedes][0]] if args.supersedes and anchors[args.supersedes][0] != topic_path else [])
    checked_paths = [*changed_paths, index_path]
    states = uncommitted_states(memory, checked_paths)
    refuse_uncommitted_prose(memory, checked_paths, states, claim_id, new_topic_steps(memory, topic_path, index_path, states))
    commit = CommitDetails(
        owner=module, record_label=f"{claim_id} knowledge", summary=args.claim, record_path=f"modules/{module}/domain/{args.topic}#{claim_id}", modules=[module],
        author=default_author(), attribution="", reason=reason_text(args.why), source=args.source,
    )
    changes = [*(FileChange(path=path, text=texts[path]) for path in changed_paths), FileChange(path=index_path, text=index_text)]
    return RecordWrite(record_id=claim_id, changes=changes, commit=commit, printed=claim_id)
