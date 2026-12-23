"""Which days' decisions still wait, as the Control Plane's day list asks it."""

from __future__ import annotations

from kit.tests.digest_runs import dated_project, decision_row, decision_text, digest_text, waits_by_day
from kit.tests.roadmap_runs import MEMORY_FOLDER

FIRST_DAY = "2026-11-05"
SECOND_DAY = "2026-11-06"
RECORDED = "2026-11-05T10:00:00Z"


def test_digest_waits__when_a_decision_no_longer_waits__then_it_is_not_counted(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, "2026-11-05T12:00:00Z", {
        "decisions/D-CTO-0001.md": decision_text("D-CTO-0001", RECORDED),
        "decisions/D-CTO-0002.md": decision_text("D-CTO-0002", RECORDED, status="active"),
        "decisions/D-CTO-0003.md": decision_text("D-CTO-0003", RECORDED),
        "decisions/D-CTO-0004.md": decision_text("D-CTO-0004", RECORDED),
        "decisions/D-CTO-0006.md": decision_text("D-CTO-0006", RECORDED),
        f"digest/{FIRST_DAY}.md": digest_text(FIRST_DAY, decisions=[
            decision_row("D-CTO-0001"),                 # listed open again by the next day
            decision_row("D-CTO-0002"),                 # settled since
            decision_row("D-CTO-0004", verdict="ok"),   # its cell is filled
            decision_row("D-CTO-0005"),                 # no decision file
            decision_row("D-CTO-0006"),
        ]),
        f"digest/{SECOND_DAY}.md": digest_text(SECOND_DAY, decisions=[decision_row("D-CTO-0001"), decision_row("D-CTO-0003")]),
        "digest/notes.md": "not a digest\n",
    })
    assert waits_by_day(project) == {FIRST_DAY: 1, SECOND_DAY: 2}


def test_digest_waits__when_a_digest_file_is_not_utf_8__then_every_day_is_still_listed(tmp_path, git_environ):
    project = dated_project(tmp_path, git_environ, "2026-11-05T12:00:00Z", {
        "decisions/D-CTO-0001.md": decision_text("D-CTO-0001", RECORDED),
        "decisions/D-CTO-0002.md": decision_text("D-CTO-0002", RECORDED),
        f"digest/{SECOND_DAY}.md": digest_text(SECOND_DAY, decisions=[decision_row("D-CTO-0002")]),
    })
    broken = digest_text(FIRST_DAY, decisions=[decision_row("D-CTO-0001", answer="An answer \x00.")]).encode()
    (project / MEMORY_FOLDER / "digest" / f"{FIRST_DAY}.md").write_bytes(broken.replace(b"\x00", b"\xff"))
    assert waits_by_day(project) == {FIRST_DAY: 1, SECOND_DAY: 1}
