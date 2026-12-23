"""The digest reads over a real memory: the day list, one day as harness prints it, and what a day that is not there or cannot be
read answers. Every expected value is written by hand from digest_memory.py."""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import threading
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, api_client, memory_locations
from control_plane.tests.digest_memory import (DIGEST_DATE_ENVIRON, DIGEST_MEMORY_FILES, NEWER_DAY, OLDER_DAY, PLANTED_EMAIL,
                                               SETTLED_ID, WAITING_ID, digest_text)
from control_plane.tests.loop_runs import in_own_loop
from harness_control_plane.memory.harness_digests import HarnessDigests
from harness_control_plane.memory.redact import scrub_value
from harness_core.harness import Memory
from helm_kit.runner import ToolRunner
from kit.tests.roadmap_runs import harness_project

FAR_FUTURE_DAY, ELSEWHERE_DAY = "2099-01-01", "2026-11-04"


def digest_project(tmp_path: Path, git_environ: dict[str, str], files: dict[str, str] = DIGEST_MEMORY_FILES) -> Path:
    return harness_project(tmp_path, {**git_environ, **DIGEST_DATE_ENVIRON}, files)


def page_client(project: Path, **chosen: object) -> TestClient:
    return api_client(memory_locations(project, project / MEMORY_FOLDER), **chosen)


def test_digests__when_memory_holds_two_days__then_each_is_listed_newest_first_with_how_many_still_wait(tmp_path, git_environ):
    reply = page_client(digest_project(tmp_path, git_environ)).get("/api/digests")

    assert (reply.status_code, reply.json()) == (200, {"items": [{"day": NEWER_DAY, "label": "Fri 6 Nov", "waits": 1},
                                                                 {"day": OLDER_DAY, "label": "Thu 5 Nov", "waits": 0}]})


def test_digest_day__when_the_day_has_a_digest__then_the_reply_is_harness_s_own_view_scrubbed(tmp_path, git_environ):
    project = digest_project(tmp_path, git_environ)
    # Not run_harness: its python -S hides pydantic, which digest show needs.
    command = [sys.executable, str(project / "harness" / "bin" / "harness.py"), "digest", "show", "--date", NEWER_DAY, "--json"]
    shown = ToolRunner(git_environ).run(command, cwd=project)

    reply = page_client(project).get(f"/api/digests/{NEWER_DAY}")

    assert shown.exit_code == 0, shown.stderr
    assert (reply.status_code, reply.json()) == (200, scrub_value(json.loads(shown.stdout)))
    assert (PLANTED_EMAIL in reply.text, "[email]" in reply.text) == (False, True)


@pytest.mark.parametrize("day", ["yesterday", FAR_FUTURE_DAY, ELSEWHERE_DAY],
                         ids=["not a date", "a future day with a file", "a day whose only file lies outside digest"])
def test_digest_day__when_the_day_is_no_digest_day__then_it_is_not_found(tmp_path, git_environ, day):
    files = {**DIGEST_MEMORY_FILES, f"digest/{FAR_FUTURE_DAY}.md": digest_text(FAR_FUTURE_DAY, WAITING_ID),
             f"archive/{ELSEWHERE_DAY}.md": digest_text(ELSEWHERE_DAY, WAITING_ID)}
    client = page_client(digest_project(tmp_path, git_environ, files))

    reply = client.get(f"/api/digests/{day}")
    held = client.get(f"/api/digests/{NEWER_DAY}")  # a digest day: a server that finds nothing at all must not pass

    assert (reply.status_code, reply.json()) == (404, {"type": "about:blank", "title": "Not Found", "status": 404})
    assert held.status_code != HTTPStatus.NOT_FOUND


def test_digest_day__when_it_is_just_past_midnight_east_of_utc__then_that_day_is_not_read_as_the_future(tmp_path, git_environ):
    files = {**DIGEST_MEMORY_FILES, f"digest/{FAR_FUTURE_DAY}.md": digest_text(FAR_FUTURE_DAY, WAITING_ID)}
    # 00:30 on 1 January for an owner at UTC+13, still 31 December in the container's UTC.
    just_past_midnight = datetime(2098, 12, 31, 11, 30, tzinfo=UTC)
    client = page_client(digest_project(tmp_path, git_environ, files), clock=just_past_midnight.timestamp)

    reply = client.get(f"/api/digests/{FAR_FUTURE_DAY}")

    assert reply.status_code == HTTPStatus.OK


def test_digest_day__when_two_days_are_asked_at_once__then_they_are_read_side_by_side(tmp_path, git_environ):
    memory = digest_project(tmp_path, git_environ) / MEMORY_FOLDER
    both_reading = threading.Barrier(2, timeout=5)

    def met_memory(root: Path) -> Memory:
        both_reading.wait()  # gives up unless the other day's read gets this far too
        return Memory(root)

    reader = HarnessDigests(SimpleNamespace(Memory=met_memory), memory)

    async def both_days() -> list[dict | None]:
        return await asyncio.gather(reader.day(NEWER_DAY), reader.day(OLDER_DAY))

    assert [view["day"] for view in in_own_loop(both_days())] == [NEWER_DAY, OLDER_DAY]


def test_digest_day__when_one_digest_cannot_be_read__then_only_its_own_day_is_closed(tmp_path, git_environ, caplog):
    # Here the older day's decision is the one that waits, so the other reads have a count to get wrong.
    files = {**DIGEST_MEMORY_FILES, f"digest/{OLDER_DAY}.md": digest_text(OLDER_DAY, WAITING_ID),
             f"digest/{NEWER_DAY}.md": digest_text(NEWER_DAY, SETTLED_ID)}
    project = digest_project(tmp_path, git_environ, files)
    with (project / MEMORY_FOLDER / "digest" / f"{NEWER_DAY}.md").open("ab") as digest:
        digest.write(b"\xff\xfe\n")
    client = page_client(project)

    with caplog.at_level(logging.WARNING):
        closed = client.get(f"/api/digests/{NEWER_DAY}")
    listed = client.get("/api/digests")
    older = client.get(f"/api/digests/{OLDER_DAY}")

    assert closed.status_code == 503
    assert f"harness digest show --date {NEWER_DAY}" in closed.json()["detail"]
    assert "harness stopped with" in caplog.text and "UTF-8" not in caplog.text + closed.text
    assert (listed.status_code, listed.json()) == (200, {"items": [{"day": NEWER_DAY, "label": "Fri 6 Nov", "waits": 0},
                                                                   {"day": OLDER_DAY, "label": "Thu 5 Nov", "waits": 1}]})
    assert (older.status_code, older.json()["counts"]["waits"]) == (200, 1)


def test_digests__when_a_waiting_decision_record_is_damaged__then_both_digest_reads_answer_503(tmp_path, git_environ, caplog):
    project = digest_project(tmp_path, git_environ)
    (project / MEMORY_FOLDER / "decisions" / f"{WAITING_ID}.md").write_text("no front matter\n")
    client = page_client(project)

    with caplog.at_level(logging.WARNING):
        listed = client.get("/api/digests")
        day = client.get(f"/api/digests/{NEWER_DAY}")

    assert (listed.status_code, day.status_code) == (503, 503)
    assert "harness doctor" in listed.json()["detail"]
    # The day read lists every decision, where harness refuses by SystemExit and not by an error.
    assert "harness stopped with SystemExit" in caplog.text
