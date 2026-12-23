"""`harness digest show`: one digest day as the Control Plane reads it, over a memory whose commits carry set dates."""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Mapping
from pathlib import Path

import pytest

from kit.tests.conversation_runs import GIT_TIMEOUT_ONE_SECOND, SLOWER_THAN_THE_TIMEOUT_SECONDS, git_shim
from kit.tests.digest_runs import (
    action_text,
    commit_at,
    dated_project,
    decision_row,
    decision_text,
    digest_text,
    evidence_text,
    memory_state,
    show,
    view_of,
    waits_by_day,
)
from kit.tests.roadmap_runs import MEMORY_FOLDER, MODULE, OTHER_MODULE, feature, roadmap, roadmap_text

EXAMPLE_FILE = Path(__file__).parent / "fixtures" / "digest_day_view.json"
DAY = "2026-11-06"
PREVIOUS_DAY = "2026-11-05"
BEFORE = f"{PREVIOUS_DAY}T23:59:59Z"   # the last second before the day's window
WITHIN = f"{DAY}T23:59:59Z"            # the window's last second
AFTER = "2026-11-07T00:00:00Z"         # the first second after it
FAR_FROM_UTC = "TST-10"                # ten hours east: a cutoff that git reads as local time moves
RECORDED = f"{DAY}T10:00:00Z"
ROADMAP = f"modules/{MODULE}/roadmap.json"
DIGEST = f"digest/{DAY}.md"
PREVIOUS_DIGEST = f"digest/{PREVIOUS_DAY}.md"


def roadmap_of(*features: dict) -> str:
    return roadmap_text(roadmap(list(features)))


def lanes(view: dict) -> dict[str, list[tuple[str, str, str]]]:
    return {
        lane: [(move["id"], move["from_status"], move["to_status"]) for move in moves] for lane, moves in view["moves"].items()
    }


def moves_of(view: dict, lane: str) -> dict[str, dict]:
    return {move["id"]: move for move in view["moves"][lane]}


def two_states(tmp_path: Path, environ: Mapping[str, str], before: list[dict], after: list[dict], files: Mapping[str, str] | None = None) -> Path:
    """Billing's roadmap as `before` at the window's start and as `after` inside it, with the day's digest and `files`."""
    project = dated_project(tmp_path, environ, BEFORE, {ROADMAP: roadmap_of(*before), PREVIOUS_DIGEST: digest_text(PREVIOUS_DAY)})
    commit_at(project, environ, WITHIN, {ROADMAP: roadmap_of(*after), DIGEST: digest_text(DAY), **(files or {})})
    return project


def contract_memory(tmp_path: Path, environ: Mapping[str, str]) -> Path:
    """The memory `digest_day_view.json` describes."""
    remind = feature("BIL-902", title="Remind late payers", depends_on=["BIL-901"])
    send = feature("BIL-901", title="Send invoices by email", status="in_progress")
    project = dated_project(tmp_path, environ, BEFORE, {
        ROADMAP: roadmap_of(send, remind),
        "decisions/D-T-9001.md": decision_text("D-T-9001", "2026-11-04T09:00:00Z", status="active"),
        "decisions/D-T-9003.md": decision_text("D-T-9003", f"{PREVIOUS_DAY}T09:00:00Z", status="active"),
        PREVIOUS_DIGEST: digest_text(PREVIOUS_DAY),
    })
    commit_at(project, environ, WITHIN, {
        ROADMAP: roadmap_of(send | {"status": "done"}, remind, feature("BIL-903", title="Archive old invoices")),
        "decisions/D-CTO-9001.md": decision_text(
            "D-CTO-9001", RECORDED, heading="Number invoices per year", statement="Number invoices per calendar year.",
            bottom_line="Helm chose yearly numbers, from your rule on receipts.",
        ),
        "decisions/D-T-9002.md": decision_text(
            "D-T-9002", f"{DAY}T09:00:00Z", status="active", heading="Send invoices by email.", statement="Send invoices by email.",
        ),
        f"modules/{MODULE}/actions/A-billing-9001.md": action_text(
            "A-billing-9001", f"{DAY}T11:00:00Z", target="https://github.com/example/billing/pull/12", why="Merged BIL-901.",
        ),
        f"modules/{MODULE}/progress.md": f"## {DAY} · Billing lead · claude-code\n- Next: BIL-902\n",
        DIGEST: digest_text(
            DAY, summary="Invoices now go out by email. One naming rule waits for you.",
            decisions=[decision_row("D-CTO-9001", question="Q-billing-9001", answer="[inferred: D-T-9001] Yearly numbers.", precedent="D-T-9001")],
            owner_records=[
                ("D-T-9003", "decision", "helm-chat", "Keep the old layout.", "a1b2c3d4e"),
                ("D-T-9002", "decision", "other (flagged)", "Send invoices by email.", "b2c3d4e5f"),
                ("Q-billing-9001", "conversation", "control-pane", "3 turn(s): Year the count starts", "c3d4e5f6a"),
                ("E-9001", "conversation", "other (flagged)", "billing · conversation: a title", "d4e5f6a7b"),
            ],
        ),
    })
    return project


def test_digest_show__when_the_memory_matches_the_contract_example__then_it_prints_that_view_and_writes_nothing(tmp_path, git_environ):
    project = contract_memory(tmp_path, git_environ)
    state_before = memory_state(project, git_environ)
    assert view_of(project, git_environ, DAY) == json.loads(EXAMPLE_FILE.read_text())
    assert memory_state(project, git_environ) == state_before


def test_digest_show__when_json_is_not_asked_for__then_it_prints_the_title_the_summary_and_the_waiting_lines(tmp_path, git_environ):
    project = contract_memory(tmp_path, git_environ)
    finished = show(project, git_environ, DAY)
    assert finished.stdout.splitlines() == [
        "Friday 6 November: 2 decisions, one waits for your ok",
        "Invoices now go out by email. One naming rule waits for you.",
        "waits for you: D-CTO-9001 · Helm chose yearly numbers, from your rule on receipts.",
    ]


def test_digest_show__when_the_day_has_no_digest_file__then_it_is_refused_naming_the_build_command(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, BEFORE, {ROADMAP: roadmap_of()})
    finished = show(project, git_environ, DAY, "--json")
    assert finished.exit_code == 1
    assert f"there is no digest of {DAY} (digest/{DAY}.md); build it with harness digest build --date {DAY}" in finished.stderr


def test_digest_show__when_a_decision_no_longer_waits__then_it_is_left_out_and_digest_waits_agrees(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, BEFORE, {
        ROADMAP: roadmap_of(),
        "decisions/D-CTO-0001.md": decision_text("D-CTO-0001", RECORDED),
        "decisions/D-CTO-0002.md": decision_text("D-CTO-0002", RECORDED, status="active"),
        "decisions/D-CTO-0003.md": decision_text("D-CTO-0003", RECORDED),
        "decisions/D-CTO-0004.md": decision_text("D-CTO-0004", RECORDED),
        "decisions/D-CTO-0005.md": decision_text("D-CTO-0005", RECORDED),
        PREVIOUS_DIGEST: digest_text(PREVIOUS_DAY, decisions=[
            decision_row("D-CTO-0004"), decision_row("D-CTO-0001"), decision_row("D-CTO-0002"), decision_row("D-CTO-0003"),
            decision_row("D-CTO-0005", verdict="ok"),   # its cell is filled
            decision_row("D-CTO-0006"),                 # no decision file
        ]),
        DIGEST: digest_text(DAY, decisions=[decision_row("D-CTO-0001")]),
        "digest/notes.md": "not a digest\n",
    })
    view = view_of(project, git_environ, PREVIOUS_DAY)
    waiting = view["waiting"]
    # The file's own order, which here is not the order of the ids.
    assert [(row["id"], row["question"], row["precedents"]) for row in waiting] == [("D-CTO-0004", None, []), ("D-CTO-0003", None, [])]
    assert view["counts"]["waits"] == 2
    assert waits_by_day(project) == {PREVIOUS_DAY: 2, DAY: 1}


def test_digest_show__when_helms_answer_cell_has_a_marker__then_only_the_inferred_one_travels(tmp_path, git_environ):
    inferred = "[inferred: owner-precedent (D-T-0001, D-T-0002)]"
    project = dated_project(tmp_path, git_environ, BEFORE, {
        ROADMAP: roadmap_of(),
        "decisions/D-CTO-0001.md": decision_text("D-CTO-0001", RECORDED),
        "decisions/D-CTO-0002.md": decision_text("D-CTO-0002", RECORDED),
        DIGEST: digest_text(DAY, decisions=[
            decision_row("D-CTO-0001", answer=f"{inferred} Yes.", precedent="D-T-0001, D-T-0002"),
            decision_row("D-CTO-0002", answer="[lead-settled Helm phase] Yes."),
        ]),
    })
    waiting = view_of(project, git_environ, DAY)["waiting"]
    assert [(row["marker"], row["precedents"]) for row in waiting] == [(inferred, ["D-T-0001", "D-T-0002"]), (None, [])]


def test_digest_show__when_a_decision_has_no_bottom_line__then_its_line_falls_back_to_its_title_then_its_statement(tmp_path, git_environ):
    long_title, long_statement = "t" * 300, "s" * 300
    files = {
        "D-CTO-0001": decision_text("D-CTO-0001", RECORDED, heading="Its title", bottom_line="Use yearly numbers."),
        "D-CTO-0002": decision_text("D-CTO-0002", RECORDED, heading="Number invoices per year"),
        "D-CTO-0003": decision_text("D-CTO-0003", RECORDED, heading=long_title),
        "D-CTO-0004": decision_text("D-CTO-0004", RECORDED, heading=long_statement, statement=long_statement),
    }
    project = dated_project(tmp_path, git_environ, BEFORE, {
        ROADMAP: roadmap_of(),
        **{f"decisions/{decision_id}.md": text for decision_id, text in files.items()},
        DIGEST: digest_text(DAY, decisions=[decision_row(decision_id) for decision_id in files]),
    })
    waiting = view_of(project, git_environ, DAY)["waiting"]
    assert {row["id"]: (row["title"], row["line"]) for row in waiting} == {
        "D-CTO-0001": ("Its title", "Use yearly numbers."),
        "D-CTO-0002": ("Number invoices per year", "Number invoices per year"),
        "D-CTO-0003": (long_title, long_title),
        "D-CTO-0004": (None, "s" * 255 + "…"),
    }


def test_digest_show__when_decisions_are_recorded_settled_or_replaced_in_the_window__then_each_is_listed_once_newest_first(tmp_path, git_environ):
    def recorded(decision_id: str, moment: str, **fields: str) -> dict[str, str]:
        return {f"decisions/{decision_id}.md": decision_text(decision_id, moment, **fields)}

    project = dated_project(tmp_path, git_environ, BEFORE, {
        ROADMAP: roadmap_of(),
        **recorded("D-T-0001", "2026-11-01T09:00:00Z"),
        **recorded("D-T-0002", "2026-11-02T09:00:00Z", status="active"),
        **recorded("D-T-0003", "2026-11-03T09:00:00Z", status="active"),
        **recorded("D-T-0006", f"{PREVIOUS_DAY}T23:59:59Z", status="active"),
    })
    commit_at(project, git_environ, WITHIN, {
        **recorded("D-T-0001", "2026-11-01T09:00:00Z", status="superseded"),
        **recorded("D-T-0002", "2026-11-02T09:00:00Z", status="revoked"),
        **recorded("D-T-0003", "2026-11-03T09:00:00Z", status="active", statement="Edited, the status unchanged."),
        **recorded("D-CTO-0001", f"{DAY}T00:00:00Z"),
        **recorded("D-CTO-0002", f"{DAY}T00:00:00Z"),            # one second, three ids: the higher one first
        **recorded("D-T-0007", f"{DAY}T00:00:00Z", status="active"),
        **recorded("D-T-0004", f"{DAY}T23:59:59Z", status="active"),
        **recorded("D-T-0005", "2026-11-07T00:00:00Z", status="active"),
        DIGEST: digest_text(DAY),
        PREVIOUS_DIGEST: digest_text(PREVIOUS_DAY),
    })
    view = view_of(project, git_environ, DAY)
    assert [decision["id"] for decision in view["decisions"]] == ["D-T-0004", "D-CTO-0002", "D-CTO-0001", "D-T-0007", "D-T-0002", "D-T-0001"]
    assert view["counts"]["decisions"] == 6
    assert view["summary"] is None


# BIL-010 stands before BIL-002 in the file: a lane is ordered by prefix, then number.
START_STATUSES = {
    "BIL-001": "in_progress", "BIL-010": "in_progress", "BIL-002": "blocked", "BIL-003": "pending", "BIL-004": "in_progress",
    "BIL-005": "done",
}
END_STATUSES = {
    "BIL-001": "done", "BIL-010": "done", "BIL-002": "done", "BIL-003": "in_progress", "BIL-004": "retired", "BIL-005": "done",
    "BIL-006": "pending",
}


def features_with(statuses: Mapping[str, str]) -> list[dict]:
    return [feature(feature_id, status=status) for feature_id, status in statuses.items()]


def test_digest_show__when_statuses_change_in_the_window__then_each_feature_stands_in_its_lane(tmp_path, git_environ):
    after = features_with(END_STATUSES)
    # Not ASCII, so that a module read after this roadmap is found only if git's byte counts are followed as bytes.
    after[-1]["title"] = "Надсилати рахунки поштою"
    ops = roadmap_text(roadmap([feature("OPS-001")], OTHER_MODULE, "OPS"))   # a module the window's start did not have
    merged = action_text(                                                    # names a retired and a new feature
        "A-billing-0001", RECORDED, target="https://github.com/example/billing/pull/12", why="Merged BIL-004 and BIL-006.",
    )
    project = two_states(tmp_path, git_environ, features_with(START_STATUSES), after, {
        ROADMAP: json.dumps(roadmap(after), ensure_ascii=False),             # as the CLI writes it: UTF-8, not escapes
        f"modules/{OTHER_MODULE}/roadmap.json": ops,
        f"modules/{MODULE}/actions/A-billing-0001.md": merged,
    })
    commit_at(project, git_environ, AFTER, {ROADMAP: roadmap_of(*features_with(END_STATUSES | {"BIL-003": "done"}))})
    view = view_of(project, {**git_environ, "TZ": FAR_FROM_UTC}, DAY)
    assert lanes(view) == {
        "done": [("BIL-001", "in_progress", "done"), ("BIL-002", "blocked", "done"), ("BIL-010", "in_progress", "done")],
        "started": [("BIL-003", "pending", "in_progress")],
        "new_and_retired": [("BIL-004", "in_progress", "retired"), ("BIL-006", "new", "pending"), ("OPS-001", "new", "pending")],
    }
    assert moves_of(view, "new_and_retired")["BIL-006"]["title"] == "Надсилати рахунки поштою"
    assert [moves_of(view, "new_and_retired")[feature_id]["merges"] for feature_id in ("BIL-004", "BIL-006")] == [[], []]


def test_digest_show__when_no_commit_precedes_the_window__then_every_feature_is_new(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, WITHIN, {ROADMAP: roadmap_of(*features_with(END_STATUSES)), DIGEST: digest_text(DAY)})
    moves = lanes(view_of(project, git_environ, DAY))
    assert moves["new_and_retired"] == [(feature_id, "new", status) for feature_id, status in sorted(END_STATUSES.items())]
    assert moves["done"] == [(feature_id, "new", "done") for feature_id in ("BIL-001", "BIL-002", "BIL-005", "BIL-010")]


def test_digest_show__when_pull_requests_were_merged_in_the_window__then_each_counts_once_and_nothing_else_does(tmp_path, git_environ):
    def pull(number: int) -> str:
        return f"https://github.com/example/billing/pull/{number}"

    def action(number: int, target: str, why: str = "Merged BIL-001.", moment: str = RECORDED, **fields: str) -> dict[str, str]:
        action_id = f"A-billing-{number:04d}"
        return {f"modules/{MODULE}/actions/{action_id}.md": action_text(action_id, moment, target=target, why=why, **fields)}

    project = two_states(tmp_path, git_environ, [feature("BIL-001", status="in_progress")], [feature("BIL-001", status="done")], {
        **action(1, pull(12), why=f"Merged BIL-001, which follows {pull(11)}."),   # the target's pull, not the why's
        **action(2, pull(12)),                                       # the same PR recorded twice
        **action(3, pull(13), why="Merged the docs."),               # names no feature: counts, joins no lane
        **action(4, pull(14), kind="github-pr"),                     # opening a PR
        **action(5, pull(15), moment=f"{PREVIOUS_DAY}T11:00:00Z"),   # before the window
        **action(6, pull(16), status="failed"),
        **action(7, pull(17), receipt="merged as 1a2b3c4d5e"),       # the receipt is not a bare sha
        **action(8, "main", why=f"Merged BIL-001 as {pull(18)}."),   # no pull in the target: the why's counts
    })
    view = view_of(project, git_environ, DAY)
    assert view["counts"]["merges"] == 3
    assert view["moves"]["done"][0]["merges"] == [{"number": 12, "url": pull(12)}, {"number": 18, "url": pull(18)}]


def test_digest_show__when_a_merged_feature_is_still_in_progress__then_it_stands_under_done(tmp_path, git_environ):
    started = [feature("BIL-001", status="in_progress"), feature("BIL-002", status="in_progress")]
    project = two_states(tmp_path, git_environ, started, started, {
        f"modules/{MODULE}/actions/A-billing-0001.md": action_text(
            "A-billing-0001", RECORDED, target="https://github.com/example/billing/pull/12", why="Merged BIL-001.",
        ),
    })
    assert lanes(view_of(project, git_environ, DAY)) == {
        "done": [("BIL-001", "in_progress", "in_progress")], "started": [], "new_and_retired": [],
    }


def test_digest_show__when_a_task_is_done__then_next_names_the_features_it_was_the_last_open_dependency_of(tmp_path, git_environ):
    waiting = [
        feature("BIL-002", depends_on=["BIL-001"]),
        feature("BIL-003", depends_on=["BIL-001", "BIL-004"]),           # another dependency is still open
        feature("BIL-004", status="in_progress"),
        feature("BIL-005", status="in_progress", depends_on=["BIL-001"]),  # already under way
        feature("BIL-006", status="blocked", depends_on=["BIL-001"]),
    ]
    before = [feature("BIL-001", status="in_progress"), feature("BIL-007", status="in_progress"), *waiting]
    after = [feature("BIL-001", status="done"), feature("BIL-007", status="done"), *waiting]
    done = moves_of(view_of(two_states(tmp_path, git_environ, before, after), git_environ, DAY), "done")
    assert {feature_id: move["next"] for feature_id, move in done.items()} == {"BIL-001": "BIL-002, BIL-006 can start", "BIL-007": None}


def test_digest_show__when_a_task_is_started__then_next_names_the_acceptance_items_not_passed_by_then(tmp_path, git_environ):
    started = [
        feature("BIL-001", status="in_progress", artifact_rev="abc1234", acceptance=["AC-BIL-1: a", "AC-BIL-2: b", "AC-BIL-3: c"]),
        feature("BIL-002", status="in_progress", artifact_rev="abc1234", acceptance=["AC-BIL-4: d"]),
    ]
    evidence = {
        f"modules/{MODULE}/evidence/EV-billing-{number:04d}.md": evidence_text(f"EV-billing-{number:04d}", moment, criterion, result)
        for number, (moment, criterion, result) in enumerate([
            (RECORDED, "AC-BIL-1", "pass"), (RECORDED, "AC-BIL-2", "fail"), ("2026-11-07T00:00:00Z", "AC-BIL-3", "pass"),
            (RECORDED, "AC-BIL-4", "pass"),
        ], start=1)
    }
    before = [feature("BIL-001"), feature("BIL-002")]
    project = two_states(tmp_path, git_environ, before, started, evidence)
    moves = moves_of(view_of(project, git_environ, DAY), "started")
    assert {feature_id: move["next"] for feature_id, move in moves.items()} == {
        "BIL-001": "AC-BIL-2, AC-BIL-3 not passed yet", "BIL-002": None,
    }


def test_digest_show__when_leads_wrote_progress_blocks__then_each_shows_its_last_block_of_the_week(tmp_path, git_environ):
    def block(heading: str, next_line: str) -> str:
        return f"## {heading}\n- Rev: kit 1111111 → 2222222\n- Next: {next_line}\n\n"

    project = dated_project(tmp_path, git_environ, BEFORE, {
        ROADMAP: roadmap_of(feature("BIL-001"), feature("BIL-002")),
        f"modules/{OTHER_MODULE}/roadmap.json": roadmap_text(roadmap([feature("OPS-001")], OTHER_MODULE, "OPS")),
        f"modules/{MODULE}/progress.md": (
            block("2026-10-30 · Stale lead · claude-code", "BIL-001")               # older than the seven days
            + block("2026-10-31 · Edge lead · claude-code", "BIL-001")
            + block("2026-11-04 · [04.11.2026][LEAD] Billing (session 0a1b2c3d)", "BIL-001")
            + block("2026-11-05 (late) · Billing lead · claude-code", "BIL-002")
            + block("2026-11-05 · Shared lead · claude-code", "BIL-001")
            + block("2026-11-07 · Billing lead · claude-code", "BIL-001")           # after the day
            + block("2026-11-05 a note, not a block heading", "BIL-001")
        ),
        f"modules/{OTHER_MODULE}/progress.md": (
            block("2026-11-05 · Shared lead · claude-code", "OPS-001")              # the later module wins a tie
            + block("2026-11-05 · Ops lead · claude-code", "the owner's answer")
            + block("2026-11-05 · Void lead · claude-code", "BIL-999 after D-T-0001")
        ),
        DIGEST: digest_text(DAY),
    })
    rows = view_of(project, git_environ, DAY)["next"]
    assert [(row["lead"], row["feature"], row["title"]) for row in rows] == [
        ("Billing", "BIL-002", "Title of BIL-002"),
        ("Edge", "BIL-001", "Title of BIL-001"),
        ("Ops", None, None),
        ("Shared", "OPS-001", "Title of OPS-001"),
        ("Void", "BIL-999", None),
    ]


def test_digest_show__when_the_file_lists_owner_records__then_details_show_them_as_written_without_the_words_of_a_chat_or_a_comment(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, BEFORE, {
        ROADMAP: roadmap_of(),
        DIGEST: digest_text(
            DAY,
            escalations=[("E-0001", MODULE, "none", "adviser-conflict", MODULE), ("E-0002", MODULE, "none", "adviser-conflict", MODULE)],
            owner_records=[
                ("D-T-0001", "decision", "helm-chat", "Keep a \\| b.", "a1b2c3d4e"),
                ("Q-billing-0001", "conversation", "control-pane", "2 turn(s): Secret title", "b2c3d4e5f"),
                ("Q-billing-0002", "conversation", "other (flagged)", "anna · Q-billing-0002 conversation: Secret title", "c3d4e5f6a"),
                ("Q-billing-0003", "comment", "control-pane", "billing: Q-billing-0003 comment — Secret words", "e4f5a6b7c"),
            ],
        ),
    })
    finished = show(project, git_environ, DAY, "--json")
    view = json.loads(finished.stdout)
    assert [row["words"] for row in view["details"]] == ["Keep a | b.", "2 turn(s)", "", ""]
    assert "Secret title" not in finished.stdout and "Secret words" not in finished.stdout
    assert view["counts"]["open_escalations"] == 2


def refusal_line(project: Path, environ: Mapping[str, str]) -> str:
    finished = show(project, environ, DAY, "--json")
    assert finished.exit_code == 1, finished
    assert len(finished.stderr.splitlines()) == 1, finished.stderr
    line = finished.stderr.strip()
    assert line.startswith(f"refused: the digest of {DAY} cannot be shown ("), line
    assert line.endswith("); try again, and run harness doctor if it stays"), line
    return line


def test_digest_show__when_the_days_file_is_not_utf_8__then_it_is_refused_naming_the_file_and_other_days_open(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, BEFORE, {ROADMAP: roadmap_of(), PREVIOUS_DIGEST: digest_text(PREVIOUS_DAY)})
    (project / MEMORY_FOLDER / DIGEST).write_bytes(digest_text(DAY).encode() + b"\xff")
    assert f"(digest/{DAY}.md is not UTF-8 text)" in refusal_line(project, git_environ)
    assert view_of(project, git_environ, PREVIOUS_DAY)["day"] == PREVIOUS_DAY


def without_a_repository(tmp_path: Path, project: Path, environ: Mapping[str, str]) -> Mapping[str, str]:
    shutil.rmtree(project / MEMORY_FOLDER / ".git")
    return environ


def with_a_slow_git(tmp_path: Path, project: Path, environ: Mapping[str, str]) -> Mapping[str, str]:
    slow_git = git_shim(tmp_path / "slow-git", environ, f'case "$*" in *rev-list*) sleep {SLOWER_THAN_THE_TIMEOUT_SECONDS} ;; esac')
    return {**environ, **GIT_TIMEOUT_ONE_SECOND, "PATH": os.pathsep.join([str(slow_git), environ["PATH"]])}


@pytest.mark.parametrize(
    ("break_git", "reason"),
    [
        pytest.param(without_a_repository, "is not in a git repository", id="no-repository"),
        pytest.param(with_a_slow_git, "git rev-list timed out after 1s", id="past-its-time-limit"),
    ],
)
def test_digest_show__when_git_cannot_answer__then_it_is_refused_in_one_line_with_the_reason(tmp_path, git_environ, break_git, reason):
    project = dated_project(tmp_path, git_environ, BEFORE, {ROADMAP: roadmap_of(), DIGEST: digest_text(DAY)})
    assert reason in refusal_line(project, break_git(tmp_path, project, git_environ))
