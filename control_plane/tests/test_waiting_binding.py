"""What a waiting item binds an owner write to. The CLI refuses a write whose record or rec tag is not the one it checks,
and a verdict whose decision no digest lists with an empty Verdict cell, so the server must name the same ones."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, REPOSITORY_ROOT, control_plane_app, shown_text
from control_plane.tests.read_memory import READ_MEMORY_FILES, memory_locations, record_text
from harness_control_plane.layout import ProjectLocations
from helm_kit.runner import ToolRunner

OPEN_QUESTION_OUTSIDE_WAITING = {"inbox/helm/Q-shipping-0008.md": record_text(
    {"id": "Q-shipping-0008", "status": "open", "module": "shipping", "recorded_at": "2026-11-06T09:00:00Z"},
    "Q-shipping-0008 · Which printer prints the returns label?", {"Question": "Old or new?", "What the team would do": "Use the new printer."})}


def api_client(locations: ProjectLocations) -> TestClient:
    return TestClient(control_plane_app(locations), base_url=f"http://127.0.0.1:{PUBLIC_PORT}")


def cli_rec_tag(tmp_path: Path, home: str, memory: Path, record_id: str) -> str:
    """`harness rectag` from a copy of the CLI with no project around it, so it reads only this memory."""
    cli = tmp_path / "cli" / "harness" / "bin" / "harness.py"
    if not cli.exists():
        cli.parent.mkdir(parents=True)
        shutil.copy2(REPOSITORY_ROOT / "bin" / "harness.py", cli)
    finished = ToolRunner({"PATH": os.environ["PATH"], "HOME": home, "HARNESS_MEMORY_ROOT": str(memory)}).run([sys.executable, str(cli), "rectag", record_id])
    assert finished.ok, finished.stderr
    return finished.stdout.strip()


@pytest.mark.parametrize(("record_id", "waiting_type", "bound_id", "bound_text"), [
    pytest.param("Q-billing-0001", "escalation", "E-0001", "Euro only; ask [email] first.", id="an escalated question: its escalation, scrubbed"),
    pytest.param("Q-billing-0002", "held-default", "D-CTO-0003", "Retry three times, a day apart.", id="a held default: the lead's decision"),
    pytest.param("Q-billing-0005", "lead-answer", "Q-billing-0005", "Skip review under ten euros.", id="a lead answer: the question itself"),
    pytest.param("Q-shipping-0008", "open-question", "Q-shipping-0008", "Use the new printer.", id="an open question Waiting does not list: itself"),
])
def test_reply_item__when_a_record_is_opened__then_it_binds_to_the_record_and_rec_tag_the_cli_checks(
    tmp_path, git_environ, record_id, waiting_type, bound_id, bound_text
):
    locations = memory_locations(tmp_path, git_environ, {**READ_MEMORY_FILES, **OPEN_QUESTION_OUTSIDE_WAITING})
    item = api_client(locations).get(f"/api/questions/{record_id}").json()["view"]["reply"]
    shown = next(shown_text(section["tokens"]) for section in item["sections"] if section["name"] == item["bound_section"])
    assert (item["type"], item["bound_id"], item["rec_tag"], shown) == (
        waiting_type, bound_id, cli_rec_tag(tmp_path, git_environ["HOME"], locations.memory_dir, bound_id), bound_text)


@pytest.mark.parametrize(("collection", "record_id"), [
    pytest.param("questions", "Q-helm-0003", id="a helm question"),
    pytest.param("escalations", "E-0001", id="an escalation, by its own id"),
    pytest.param("questions", "Q-billing-0002", id="a held default, by its question"),
    pytest.param("decisions", "D-CTO-0007", id="a decision pending review"),
])
def test_reply_item__when_the_record_is_listed_in_waiting__then_it_is_the_item_waiting_lists(read_memory_project, collection, record_id):
    client = api_client(read_memory_project)
    listed = [item for item in client.get("/api/waiting").json()["view"]["items"] if record_id in (item["id"], item["bound_id"])]
    assert [client.get(f"/api/{collection}/{record_id}").json()["view"]["reply"]] == listed


def digest_text(day: str, verdicts: dict[str, str]) -> str:
    """A digest as `harness digest build` writes it: one row per pending decision, its Verdict cell as given."""
    rows = [f"| {decision_id} | A decision | lead | none | {day} | {verdict} |" for decision_id, verdict in verdicts.items()]
    return "\n".join([f"# Digest {day}", "", "## Decisions pending review", "| Id | Title | By | Question | Recorded | Verdict |",
                      "|---|---|---|---|---|---|", *rows, ""])


WITHOUT_DIGESTS = {path: text for path, text in READ_MEMORY_FILES.items() if not path.startswith("digest/")}
THIRD_PENDING_DECISION = {"decisions/D-CTO-0008.md": record_text(
    {"id": "D-CTO-0008", "status": "pending-review", "decided_by": "lead", "recorded_at": "2026-11-05T13:00:00Z"},
    "D-CTO-0008 · Send reminders weekly", {"Decision": "Weekly."})}
# D-CTO-0007 is open in both digests; D-CTO-0003 only in the older one; D-CTO-0008 has a verdict wherever it is listed.
TWO_DIGESTS = {"digest/2026-11-05.md": digest_text("2026-11-05", {"D-CTO-0007": "", "D-CTO-0003": "", "D-CTO-0008": "ok"}),
               "digest/2026-11-07.md": digest_text("2026-11-07", {"D-CTO-0007": "", "D-CTO-0003": "ok"})}


@pytest.mark.parametrize(("digests", "digest_days"), [
    pytest.param(TWO_DIGESTS, {"D-CTO-0003": "2026-11-05", "D-CTO-0007": "2026-11-07", "D-CTO-0008": ""}, id="two digests"),
    pytest.param({}, {"D-CTO-0003": "", "D-CTO-0007": "", "D-CTO-0008": ""}, id="no digest folder"),
])
def test_digest_day__when_a_waiting_item_binds_a_decision__then_it_is_the_newest_digest_whose_verdict_cell_for_it_is_empty(
    tmp_path, git_environ, digests, digest_days
):
    locations = memory_locations(tmp_path, git_environ, {**WITHOUT_DIGESTS, **THIRD_PENDING_DECISION, **digests})
    items = api_client(locations).get("/api/waiting").json()["view"]["items"]
    assert {item["bound_id"]: item["digest_day"] for item in items if item["bound_id"].startswith("D-")} == digest_days
