"""What a digest day holds, worked out from records already read: nothing here runs git or opens a file."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from datetime import date, timedelta

from harness_core.digest.models import (
    PULL_REQUEST_URL,
    DigestChannelCount,
    DigestLeadNext,
    DigestMerge,
    DigestMove,
    DigestMoves,
    DigestOwnerRecord,
    DigestWaitingDecision,
    DigestWriteCheck,
    MergedPull,
    Past,
    RoadmapFeature,
    Status,
    Window,
)
from harness_core.harness import (
    DIGEST_WINDOW_DAYS,
    FLAGGED_OTHER_CHANNEL,
    FLAGGED_PANE_CHANNEL,
    RETIRED_STATUS,
    Digest,
    DigestDecisionRow,
    OwnerRecordRow,
    feature_report,
)
from harness_core.memory.frontmatter import NONE_GIVEN, body_title
from harness_core.memory.models import PaneStep, RecordFile
from harness_core.memory.repository import acceptance_ids, decision_sort_key, record_number
from harness_core.records.rules import BOTTOM_LINE_FIELD
from harness_core.text import CUT_MARK, comma_list, one_line

STATEMENT_LINE_MAX_CHARACTERS = 256
FLAGGED_CHANNELS = (FLAGGED_OTHER_CHANNEL, FLAGGED_PANE_CHANNEL)
# Helm's answer cell opens with the marker a precedent answer carries; no other marker travels.
INFERRED_MARKER_PATTERN = re.compile(r"\[inferred: [^\]]*\]")
TURN_COUNT_PATTERN = re.compile(r"[0-9]+ turn\(s\)")
PULL_LINK_FIELDS = ("target", "receipt", "why")
BARE_SHA_PATTERN = re.compile(r"[0-9a-f]{7,40}")
PULL_REQUEST_PATTERN = re.compile(PULL_REQUEST_URL)
# `## <date>[ remark] · <session name> · <agent>`, then the block's lines up to the next heading (STANDARD §6.11).
PROGRESS_BLOCK_PATTERN = re.compile(
    r"^## (?P<dated>[0-9]{4}-[0-9]{2}-[0-9]{2})[^·\n]* · (?P<session>[^·\n]+)[^\n]*\n(?P<lines>.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL
)
NEXT_LINE_PATTERN = re.compile(r"^- Next:(.*)$", re.MULTILINE)
LEADING_TAGS_PATTERN = re.compile(r"^(?:\[[^\]]*\]\s*)+")
SESSION_SUFFIX_PATTERN = re.compile(r"\s*\(session .*$")
LEAD_BLOCK_DAYS = 7


def day_window(day: date, digest_days: list[date]) -> Window:
    """From the day after the newest digest before `day`, else the digest's first week, `day` among its days."""
    earlier = [digest_day for digest_day in digest_days if digest_day < day]
    since = max(earlier) + timedelta(days=1) if earlier else day - timedelta(days=DIGEST_WINDOW_DAYS - 1)
    return Window(since=since, day=day)


def day_title(day: date, decision_count: int, wait_count: int) -> str:
    decisions = "1 decision" if decision_count == 1 else f"{decision_count} decisions"
    waits = {0: "none waits", 1: "one waits"}.get(wait_count, f"{wait_count} wait")
    return f"{day:%A} {day.day} {day:%B}: {decisions}, {waits} for your ok"


def newest_open_days(digests: list[Digest]) -> dict[str, date]:
    """For each decision a digest lists with an empty Verdict cell, the newest such day. `digests` come oldest first."""
    return {row.decision_id: digest.day for digest in digests for row in digest.decisions if not row.verdict}


def waits_on(digest: Digest, open_days: dict[str, date], decision_of: Callable[[str], RecordFile | None]) -> list[DigestDecisionRow]:
    """The rows of one day that wait for a verdict: an empty cell, no newer digest listing it open again, and still pending
    review. `decision_of` is asked only about such a row, so the list of days reads no other decision."""
    def is_pending(decision_id: str) -> bool:
        decision = decision_of(decision_id)
        return decision is not None and decision.fields.get("status") == Status.PENDING_REVIEW

    return [row for row in digest.decisions if not row.verdict and open_days[row.decision_id] == digest.day and is_pending(row.decision_id)]


def own_title(decision: RecordFile) -> str | None:
    """The title the heading writes; a heading that only repeats the statement, as `decide` without --title writes, is none."""
    title = one_line(body_title(decision.body))
    return title if title and title != one_line(decision.section("Decision")) else None


def plain_line(decision: RecordFile) -> str:
    """The bottom line, else the title, whole; else the statement, cut."""
    written = one_line(str(decision.fields.get(BOTTOM_LINE_FIELD) or "")) or own_title(decision)
    if written:
        return written
    statement = one_line(decision.section("Decision"))
    if len(statement) <= STATEMENT_LINE_MAX_CHARACTERS:
        return statement
    return statement[: STATEMENT_LINE_MAX_CHARACTERS - len(CUT_MARK)].rstrip() + CUT_MARK


def cell_text(cell: str) -> str:
    """A table cell as written: the table's `\\|` back to a plain bar."""
    return cell.replace("\\|", "|")


def waiting_decision(row: DigestDecisionRow, decision: RecordFile) -> DigestWaitingDecision:
    marker = INFERRED_MARKER_PATTERN.match(cell_text(row.answer))
    return DigestWaitingDecision(
        id=row.decision_id,
        title=own_title(decision),
        line=plain_line(decision),
        question=None if row.question == NONE_GIVEN else cell_text(row.question),
        precedents=[] if row.precedent == NONE_GIVEN else comma_list(row.precedent),
        marker=marker[0] if marker else None,
    )


def listed_decisions(decisions: list[RecordFile], window: Window, restatused: frozenset[str]) -> list[RecordFile]:
    """Recorded in the window, or given a new status in it; newest recorded first, the higher id first within one second."""
    def recorded_at(decision: RecordFile) -> str:
        return str(decision.fields.get("recorded_at") or "")

    listed = [decision for decision in decisions if window.holds(recorded_at(decision)) or decision.record_id in restatused]
    return sorted(listed, key=lambda decision: (recorded_at(decision), decision_sort_key(decision.record_id)), reverse=True)


def shown_record(row: OwnerRecordRow) -> DigestOwnerRecord:
    """The file's row as written, but the view's JSON crosses the open read route: a conversation keeps only its turn count, since
    its cell carries the chat's title, and a comment keeps no words, since its cell carries the owner's."""
    words = cell_text(row.words)
    if row.kind == PaneStep.CONVERSATION:
        counted = TURN_COUNT_PATTERN.match(words)
        words = counted[0] if counted else ""
    elif row.kind == PaneStep.COMMENT:
        words = ""
    return DigestOwnerRecord(id=cell_text(row.record_id), kind=row.kind, channel=row.channel, words=words, commit=row.commit)


def write_check(rows: list[OwnerRecordRow]) -> DigestWriteCheck:
    """Rows counted by channel, the flagged channels last and each group in order of first appearance."""
    counted = Counter(row.channel for row in rows)
    return DigestWriteCheck(
        channels=[
            DigestChannelCount(channel=channel, count=counted[channel])
            for channel in sorted(counted, key=lambda channel: channel in FLAGGED_CHANNELS)
        ],
        flagged=[cell_text(row.record_id) for row in rows if row.channel in FLAGGED_CHANNELS],
    )


def recorded_merges(actions: list[RecordFile], window: Window, feature_token: re.Pattern[str] | None, feature_ids: set[str]) -> list[MergedPull]:
    """A merge is a succeeded `github-merge` of the window whose receipt is a bare commit sha. Its pull is the target's URL,
    else one the receipt or why holds; its features are those the three fields name."""
    merged: dict[str, MergedPull] = {}
    for action in actions:
        fields = action.fields
        if fields.get("kind") != "github-merge" or fields.get("status") != Status.SUCCEEDED:
            continue
        if not BARE_SHA_PATTERN.fullmatch(str(fields.get("receipt") or "")) or not window.holds(str(fields.get("recorded_at") or "")):
            continue
        linked_text = " ".join(str(fields.get(name) or "") for name in PULL_LINK_FIELDS)
        named = feature_ids.intersection(feature_token.findall(linked_text)) if feature_token else set()
        target_links = list(PULL_REQUEST_PATTERN.finditer(str(fields.get("target") or "")))
        for link in target_links or PULL_REQUEST_PATTERN.finditer(linked_text):
            merged[link[0]] = MergedPull(merge=DigestMerge(number=int(link["number"]), url=link[0]), feature_ids=named)
    return list(merged.values())


def roadmap_order(feature_id: str) -> tuple[str, int]:
    return (feature_id.rsplit("-", 1)[0], record_number(feature_id))


def status_of(feature: RoadmapFeature) -> str:
    return str(feature.entry.get("status") or "")


def next_after_done(done_id: str, features: dict[str, RoadmapFeature]) -> str | None:
    """The features that were waiting on this one as their last unfinished dependency."""
    def is_done(feature_id: str) -> bool:
        return feature_id in features and status_of(features[feature_id]) == Status.DONE

    ready = [
        feature_id for feature_id, feature in features.items()
        if status_of(feature) in (Status.PENDING, Status.BLOCKED)
        and done_id in (needed := feature.entry.get("depends_on") or []) and all(map(is_done, needed))
    ]
    return f"{', '.join(sorted(ready, key=roadmap_order))} can start" if ready else None


def items_left(feature: RoadmapFeature, evidence: list[RecordFile]) -> str | None:
    """The acceptance items `harness complete` would not pass with this evidence."""
    passed = feature_report(feature.entry, evidence).passed
    left = [item_id for item_id in acceptance_ids(feature.entry.get("acceptance")) if item_id not in passed]
    return f"{', '.join(left)} not passed yet" if left else None


def task_moves(past: Past, merges: list[MergedPull], evidence_by_module: dict[str, list[RecordFile]]) -> DigestMoves:
    """Each lane's features in roadmap order; a feature that meets two lanes' rules stands in both."""
    done: list[DigestMove] = []
    started: list[DigestMove] = []
    new_and_retired: list[DigestMove] = []
    for feature_id in sorted(past.after, key=roadmap_order):
        feature, earlier = past.after[feature_id], past.before.get(feature_id)
        from_status, to_status = status_of(earlier) if earlier else Status.NEW, status_of(feature)
        links = sorted((pull.merge for pull in merges if feature_id in pull.feature_ids), key=lambda link: link.number)
        move = DigestMove(
            id=feature_id, title=str(feature.entry.get("title") or ""), from_status=from_status, to_status=to_status,
            merges=links, next=None,
        )
        moved = to_status != from_status
        if to_status == Status.DONE and moved:
            done.append(move.model_copy(update={"next": next_after_done(feature_id, past.after)}))
        elif to_status == Status.IN_PROGRESS:
            staying = move.model_copy(update={"next": items_left(feature, evidence_by_module[feature.module])})
            if links:
                done.append(staying)
            if moved:
                started.append(staying)
        if earlier is None or (to_status == RETIRED_STATUS and moved):
            new_and_retired.append(move.model_copy(update={"merges": []}))
    return DigestMoves(done=done, started=started, new_and_retired=new_and_retired)


def lead_name(session_name: str) -> str:
    """A session name (STANDARD §6.11) without tags, session id and ` lead`, so successive sessions of one seat are one lead."""
    name = SESSION_SUFFIX_PATTERN.sub("", LEADING_TAGS_PATTERN.sub("", session_name.strip())).strip()
    return name.removesuffix(" lead")


def lead_rows(
    progress_texts: list[str], day: date, feature_token: re.Pattern[str] | None, features: dict[str, RoadmapFeature],
) -> list[DigestLeadNext]:
    """Each lead's newest block of the seven days ending on `day`. `progress_texts` come in module order, so of two blocks of
    one date the later in a file, and then the later module, wins."""
    newest: dict[str, re.Match[str]] = {}
    for text in progress_texts:
        for block in PROGRESS_BLOCK_PATTERN.finditer(text):
            dated, name = block["dated"], lead_name(block["session"])
            if dated <= day.isoformat() and (name not in newest or dated >= newest[name]["dated"]):
                newest[name] = block
    earliest = (day - timedelta(days=LEAD_BLOCK_DAYS - 1)).isoformat()
    rows = []
    for name, block in sorted(newest.items()):
        if block["dated"] < earliest:
            continue
        next_line = NEXT_LINE_PATTERN.search(block["lines"])
        found = feature_token.search(next_line[1]) if feature_token and next_line else None
        feature_id = found[0] if found else None
        title = features[feature_id].entry.get("title") if feature_id in features else None
        rows.append(DigestLeadNext(lead=name, feature=feature_id, title=title))
    return rows
