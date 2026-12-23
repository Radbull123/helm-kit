"""A task's status and its checklist changed in place, and a comment on a record: the change door through the real app, over a real memory, on the owner host, with a scripted
`harness owner` above the CLI boundary; the real-CLI tests at the end of this file cross it."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Mapping
from pathlib import Path
from typing import NamedTuple

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, NEVER_DUE_SECONDS, PUBLIC_PORT, TEST_OWNER_KEY, control_plane_project, memory_locations
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, OWNER_QUESTION, owner_question
from control_plane.tests.owner_runs import (
    CHANGES,
    READ_ON_EVERY_REQUEST,
    MovableClock,
    ScriptedRunner,
    attempt_lines,
    attempt_results,
    log_in,
    owner_app,
    owner_client,
    post_form,
)
from control_plane.tests.owner_runs import owner_key_set  # noqa: F401 - a fixture registers by being imported
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.main import create_app
from harness_control_plane.owner.keys import KEY_NAME
from harness_control_plane.owner.runner import NOT_STARTED_REASON, TIMEOUT_REASON
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.settings import WebSettings
from harness_core.harness import OwnerStep, commit_stopped_text
from helm_kit.runner import ToolRunner
from kit.tests import roadmap_runs
from kit.tests.helm_kit_runs import make_repo

MODULE, FEATURE = "billing", "BIL-9201"  # in 9000-9999, the range the CLI keeps for fixtures
ROADMAP_FILE = f"modules/{MODULE}/roadmap.json"


def roadmap_text(status: str) -> str:
    return json.dumps({"module": MODULE, "features": [{"id": FEATURE, "title": "Number invoices per year", "status": status}]}) + "\n"


STATUS_MEMORY_FILES = {**OWNER_MEMORY_FILES, f"modules/{MODULE}/dossier.md": f"# {MODULE}\n", ROADMAP_FILE: roadmap_text("in_progress")}
STALE_REASON = f"{FEATURE} is blocked, not in_progress: it changed after the page showed it; reload and choose again"
WRITTEN = CliResult(status="written", commits=["c0ffee2"], current_status="done")
STALE = CliResult(status="refused", refusal="stale", reason=STALE_REASON, current_status="blocked")
STOPPED = CliResult(status="stopped", reason=TIMEOUT_REASON)
COMMENT = "Start with the command line half.\nThe page can wait."
COMMENTED = CliResult(status="written", commits=["c0ffee3"])
REFUSED_QUOTING = CliResult(status="refused", refusal="other", reason=f"the memory's pre-commit check refused the commit: {COMMENT}")
# The CLI's own sentence for a commit that may have landed, over a git failure that quotes the comment.
HEAD_MOVED_REASON = commit_stopped_text(OwnerStep(label="comment", build=lambda: None, planned_from={}), Exception(f"git commit exited with -9: {COMMENT}"),
                                        head_moved=True)
MAY_BE_WRITTEN = CliResult(status="refused", refusal="other", reason=HEAD_MOVED_REASON)
NOT_STARTED = CliResult(status="refused", reason=NOT_STARTED_REASON)
STATUS_FIELDS = {"kind": "status", "module": MODULE, "feature_id": FEATURE, "to": "done", "from_status": "in_progress"}
COMMENT_FIELDS = {"kind": "comment", "record_id": FEATURE, "turn_id": "3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7", "text": COMMENT}
ITEM = "AC-BIL-9303"
ITEM_FIELDS = {"module": MODULE, "feature_id": FEATURE, "item_id": ITEM, "tag": "t1f0c9a7e"}
FIELDS_OF_KIND = {"comment": COMMENT_FIELDS, "approve": ITEM_FIELDS, "reject": ITEM_FIELDS, "add": {"module": MODULE, "feature_id": FEATURE, "text": "Paper copies are kept"}}
# The feature as the real CLI's checklist tests hold it. The first proposed item's tag is all digits, t54320734, which a scrub of
# eight digits standing alone would hide; two items wait on the question, so one click never settles it.
KEPT, LATE = "Numbers restart each year", "A late invoice says so"
LOCKED_LINE, OTHER_PROPOSED = "A paid invoice keeps line 1", "A refund names its invoice"
CHECKLIST_ROADMAP = roadmap_runs.roadmap_text(roadmap_runs.roadmap([roadmap_runs.feature(
    FEATURE, status="in_progress", acceptance=[f"AC-BIL-9301: {KEPT}", f"AC-BIL-9302: {LATE}"],
    proposed_acceptance=[{"item": f"{ITEM}: {LOCKED_LINE}", "question": OWNER_QUESTION}, {"item": f"AC-BIL-9304: {OTHER_PROPOSED}", "question": OWNER_QUESTION}])]))
CHECKLIST_FILES = {ROADMAP_FILE: CHECKLIST_ROADMAP, f"inbox/helm/{OWNER_QUESTION}.md": owner_question(
    OWNER_QUESTION, "Two more items?", "Should these join the checklist?", "Add them.", {"from": MODULE, "category": "product"})}
HOSTILE_TEXT = '--seen=$(id);"y"'  # as a word of its own it is an option, and a shell would run it; no space, since argparse takes any word with one as a value
# A post-commit hook that kills the git that ran it: the commit has landed, and git still exits as failed.
KILL_GIT_AFTER_ITS_COMMIT = '#!/bin/sh\nkill -KILL "$PPID"\n'
EXECUTABLE_MODE = 0o755


@pytest.fixture
def status_project(tmp_path, git_environ) -> ProjectLocations:
    workspace = tmp_path / "project"
    return memory_locations(workspace, make_repo(workspace / MEMORY_FOLDER, git_environ, STATUS_MEMORY_FILES))


def change_fields(csrf: str, /, **changed: str) -> dict[str, str]:
    """What the page posts to move the task from in_progress, the status it showed, to done; or, with another kind, that change."""
    return {**FIELDS_OF_KIND.get(changed.get("kind", ""), STATUS_FIELDS), "csrf": csrf, **changed}


@pytest.mark.parametrize(("changed", "with_login", "status", "reason"), [
    pytest.param({}, False, 403, "session", id="no login cookie"),
    pytest.param({"csrf": "0" * 64}, True, 403, "csrf", id="a CSRF token that is not this login's"),
    pytest.param({"to": "finished"}, True, 400, "form", id="a status the CLI does not know"),
    pytest.param({"to": "in_progress"}, True, 400, "form", id="the status the page showed"),
    pytest.param({"feature_id": "--to=retired"}, True, 400, "form", id="a feature id the CLI would read as a flag"),
    pytest.param({"module": "-x"}, True, 400, "form", id="a module name the CLI would read as a flag"),
    pytest.param({"words": "Shipped."}, True, 400, "form", id="words, which a status change does not take"),
    pytest.param({"confirm": "1.2.3"}, True, 400, "form", id="a confirmation, which a change does not take"),
    pytest.param({"kind": "comment", "record_id": "--text=x"}, True, 400, "form", id="a record id the CLI would read as a flag"),
    pytest.param({"kind": "comment", "turn_id": "--json"}, True, 400, "form", id="a turn id the CLI would read as a flag"),
    pytest.param({"kind": "comment", "text": " \n"}, True, 400, "form", id="a blank comment"),
    pytest.param({"kind": "comment", "text": "a" * 2001}, True, 400, "form", id="a comment of 2001 characters"),
    pytest.param({"kind": "approve", "item_id": "--add=x"}, True, 400, "form", id="an item id the CLI would read as a flag"),
    pytest.param({"kind": "approve", "tag": "rec:1f0c9a7e"}, True, 400, "form", id="an item with a decision text's tag"),
    pytest.param({"kind": "add", "text": " "}, True, 400, "form", id="a blank item"),
    pytest.param({"kind": "add", "text": "Paper copies\u2028are kept"}, True, 400, "form", id="an item of two lines"),
    pytest.param({"kind": "add", "text": "a" * 2001}, True, 400, "form", id="an item of 2001 characters"),
])
def test_change__when_the_gate_or_the_form_refuses_it__then_the_cli_never_runs_and_one_log_line_names_the_check(
    status_project, owner_key_set, changed, with_login, status, reason
):
    runner = ScriptedRunner(written=WRITTEN)
    client = owner_client(owner_app(status_project, runner=runner))
    login = log_in(client, time.time())
    lines_before = len(attempt_results(status_project))

    refused = post_form(client, CHANGES, change_fields(login.csrf, **changed), login.headers() if with_login else None)

    assert (refused.status_code, refused.json().get("reason"), runner.calls) == (status, reason, [])
    assert attempt_results(status_project)[lines_before:] == [f"refused: {reason}"]


@pytest.mark.parametrize(("changed", "answer", "named"), [
    pytest.param({}, WRITTEN, {"result": "written", "kind": "status", "to": "done", "commits": ["c0ffee2"]}, id="a written move, with its commit"),
    pytest.param({}, STALE, {"result": f"refused: {STALE_REASON}", "kind": "status", "to": "done"}, id="a move the CLI refused"),
    pytest.param({"kind": "comment"}, COMMENTED, {"result": "written", "kind": "comment", "commits": ["c0ffee3"]}, id="a written comment"),
    pytest.param({"kind": "comment"}, REFUSED_QUOTING, {"result": "refused: other", "kind": "comment"}, id="a comment, refused with a reason that quotes it"),
    pytest.param({"kind": "comment"}, MAY_BE_WRITTEN, {"result": "refused: may be written", "kind": "comment"}, id="a comment whose commit may have landed"),
    pytest.param({"kind": "comment"}, NOT_STARTED, {"result": "refused: not started", "kind": "comment"}, id="a comment, its CLI not started"),
    pytest.param({"kind": "approve"}, COMMENTED, {"result": "written", "kind": "approve", "item": ITEM, "commits": ["c0ffee3"]}, id="a written approval"),
    pytest.param({"kind": "add"}, REFUSED_QUOTING, {"result": "refused: other", "kind": "add"}, id="an added item, refused with a reason that quotes words"),
])
def test_change__when_the_gate_admits_it__then_one_log_line_names_what_was_asked_and_the_commits_and_never_the_owner_s_words(
    status_project, owner_key_set, changed, answer, named
):
    client = owner_client(owner_app(status_project, runner=ScriptedRunner(written=answer)))
    login = log_in(client, time.time())
    lines_before = len(attempt_lines(status_project))

    post_form(client, CHANGES, change_fields(login.csrf, **changed), login.headers())

    logged = [{name: value for name, value in line.items() if name != "at"} for line in attempt_lines(status_project)[lines_before:]]
    assert logged == [{"route": CHANGES, "id": FEATURE, "rec_tag": "", "to": "", "item": "", "commits": [], **named}]


@pytest.mark.parametrize(("answer", "status_after", "reply_shows"), [
    pytest.param(WRITTEN, "done", (200, "", "done"), id="written"),
    pytest.param(STALE, "blocked", (409, "stale", "blocked"), id="refused because the feature had moved"),
    pytest.param(STOPPED, "done", (200, "", ""), id="stopped, its outcome unknown"),
])
def test_change__when_the_cli_has_run__then_the_reply_and_the_next_read_show_the_status_as_the_cli_left_it(
    status_project, owner_key_set, answer, status_after, reply_shows
):
    roadmap = status_project.memory_dir / ROADMAP_FILE
    runner = ScriptedRunner(written=answer, on_write=lambda: roadmap.write_text(roadmap_text(status_after)))
    client = owner_client(owner_app(status_project, runner=runner, refresh_seconds=NEVER_DUE_SECONDS))
    login = log_in(client, time.time())

    reply = post_form(client, CHANGES, change_fields(login.csrf), login.headers())

    shown = (reply.status_code, reply.json().get("refusal"), reply.json().get("current_status"))
    assert (shown, client.get(f"/api/tasks/{FEATURE}").json()["status"]) == (reply_shows, status_after)


class RealCliApp(NamedTuple):
    """A project whose harness is a copy of this tree, the real app over it, and the clock that app reads."""

    project: Path
    client: TestClient
    clock: MovableClock


def real_cli_client(tmp_path: Path, git_environ: dict[str, str], monkeypatch: pytest.MonkeyPatch, status: str,
                    files: Mapping[str, str] | None = None) -> RealCliApp:
    """The real app over a project whose harness is a copy of this tree, its runner starting that copy's harness.py."""
    project = control_plane_project(tmp_path, git_environ, memory_files={**STATUS_MEMORY_FILES, ROADMAP_FILE: roadmap_text(status), **(files or {})})
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git commits with the test's identity, never the developer's
    clock = MovableClock()
    settings = WebSettings(project=memory_locations(project, project / MEMORY_FOLDER), port=PUBLIC_PORT, refresh_seconds=READ_ON_EVERY_REQUEST)
    return RealCliApp(project, owner_client(create_app(settings, layout=HarnessLayout(root=project / "harness"), clock=clock)), clock)


def memory_git(project: Path, git_environ: dict[str, str], *arguments: str) -> str:
    return ToolRunner(git_environ).run(["git", "-C", str(project / MEMORY_FOLDER), *arguments]).stdout


def test_change__when_the_real_cli_writes_it__then_memory_holds_the_status_in_one_control_pane_commit(tmp_path, git_environ, monkeypatch, owner_key_set):
    project, client, clock = real_cli_client(tmp_path, git_environ, monkeypatch, "in_progress")
    login = log_in(client, clock.now)
    head_before = memory_git(project, git_environ, "rev-parse", "HEAD").strip()

    reply = post_form(client, CHANGES, change_fields(login.csrf), login.headers())

    feature = json.loads((project / MEMORY_FOLDER / ROADMAP_FILE).read_text())["features"][0]
    message = memory_git(project, git_environ, "log", "-1", "--format=%B").splitlines()
    assert (reply.status_code, reply.json().get("status"), feature["status"]) == (200, "written", "done"), reply.text
    assert memory_git(project, git_environ, "rev-list", "--count", f"{head_before}..HEAD").strip() == "1"
    assert message[0] == f"{MODULE}: {FEATURE} status — in_progress → done"  # CONTRACT.md's Owner status write row: the subject a pane write is known by
    assert {"Channel: control-pane", "Status: in_progress → done", f"Record: {ROADMAP_FILE}#{FEATURE}"} <= set(message)


def test_change__when_the_feature_moved_since_the_page_loaded__then_the_real_cli_writes_nothing_and_the_reply_names_the_status_now(
    tmp_path, git_environ, monkeypatch, owner_key_set
):
    project, client, clock = real_cli_client(tmp_path, git_environ, monkeypatch, "blocked")  # the page still shows in_progress
    login = log_in(client, clock.now)
    head_before = memory_git(project, git_environ, "rev-parse", "HEAD")

    refused = post_form(client, CHANGES, change_fields(login.csrf), login.headers())

    assert (refused.status_code, refused.json().get("refusal"), refused.json().get("current_status")) == (409, "stale", "blocked"), refused.text
    assert memory_git(project, git_environ, "rev-parse", "HEAD") == head_before


def test_change__when_the_real_cli_cannot_tell_whether_its_commit_landed__then_the_reply_names_no_status_and_says_it_may_be_written(
    tmp_path, git_environ, monkeypatch, owner_key_set
):
    project, client, clock = real_cli_client(tmp_path, git_environ, monkeypatch, "in_progress")
    hook = project / MEMORY_FOLDER / ".git" / "hooks" / "post-commit"
    hook.write_text(KILL_GIT_AFTER_ITS_COMMIT)
    hook.chmod(EXECUTABLE_MODE)
    login = log_in(client, clock.now)

    unknown = post_form(client, CHANGES, change_fields(login.csrf), login.headers())

    assert (unknown.status_code, unknown.json().get("refusal"), unknown.json().get("current_status")) == (409, "other", ""), unknown.text
    assert "the status may be written" in unknown.json().get("detail", ""), unknown.text


def test_change__when_the_real_cli_writes_a_comment__then_one_commit_holds_it_and_the_next_read_shows_it_as_the_owner_s(
    tmp_path, git_environ, monkeypatch, owner_key_set
):
    project, client, clock = real_cli_client(tmp_path, git_environ, monkeypatch, "in_progress")
    login = log_in(client, clock.now)
    head_before = memory_git(project, git_environ, "rev-parse", "HEAD").strip()

    # The second send is the page's own when the first one's outcome is unknown: the same words with the same turn id.
    replies = [post_form(client, CHANGES, change_fields(login.csrf, kind="comment"), login.headers()) for _ in range(2)]

    assert [(reply.status_code, reply.json().get("status")) for reply in replies] == [(200, "written")] * 2, replies[0].text
    assert memory_git(project, git_environ, "rev-list", "--count", f"{head_before}..HEAD").strip() == "1"
    entries = client.get(f"/api/records/{FEATURE}/thread").json()["entries"]
    assert [(entry["author"]["kind"], entry["entry_kind"], entry["text"]) for entry in entries] == [("owner", "comment", COMMENT)]


def shown_checklist(client: TestClient) -> list[dict]:
    return client.get(f"/api/tasks/{FEATURE}", params={"checklist": "true"}).json()["checklist"]


def item_click(client: TestClient, kind: str, item_id: str) -> dict[str, str]:
    """The fields a click on the item's row posts, its tag as the page was given it."""
    return {"kind": kind, "item_id": item_id, "tag": next(row["tag"] for row in shown_checklist(client) if row["id"] == item_id)}


@pytest.mark.parametrize(("kind", "item_id", "tag_shape", "texts_after"), [
    pytest.param("approve", ITEM, r"t[0-9]{8}", [KEPT, LATE, LOCKED_LINE, None, OTHER_PROPOSED], id="an approval, its tag all digits"),
    pytest.param("reject", "AC-BIL-9302", r"t[0-9a-f]{8}", [KEPT, None, LOCKED_LINE, OTHER_PROPOSED], id="a rejection of an approved item"),
    pytest.param("add", "", "", [KEPT, LATE, HOSTILE_TEXT, None, LOCKED_LINE, OTHER_PROPOSED], id="an added item, its text like an option and a command"),
])
def test_change__when_the_real_cli_writes_a_checklist_click__then_the_next_read_shows_it_and_memory_has_one_commit_more(
    tmp_path, git_environ, monkeypatch, owner_key_set, kind, item_id, tag_shape, texts_after
):
    """In texts_after, None parts the approved items from the waiting ones."""
    project, client, clock = real_cli_client(tmp_path, git_environ, monkeypatch, "in_progress", CHECKLIST_FILES)
    login = log_in(client, clock.now)
    head_before = memory_git(project, git_environ, "rev-parse", "HEAD").strip()
    click = item_click(client, kind, item_id) if item_id else {"kind": kind, "text": HOSTILE_TEXT}
    assert re.fullmatch(tag_shape, click.get("tag", "")), click

    reply = post_form(client, CHANGES, change_fields(login.csrf, **click), login.headers())

    rows = [(row["text"].partition(": ")[2], row["state"] is None) for row in shown_checklist(client)]
    assert (reply.status_code, reply.json().get("status")) == (200, "written"), reply.text
    assert [text for text, waits in rows if not waits] + [None] + [text for text, waits in rows if waits] == texts_after
    assert memory_git(project, git_environ, "rev-list", "--count", f"{head_before}..HEAD").strip() == "1"


def test_change__when_the_item_was_reworded_since_the_page_was_read__then_the_real_cli_writes_nothing_and_the_refusal_is_stale(
    tmp_path, git_environ, monkeypatch, owner_key_set
):
    project, client, clock = real_cli_client(tmp_path, git_environ, monkeypatch, "in_progress", CHECKLIST_FILES)
    login = log_in(client, clock.now)
    click = item_click(client, "approve", ITEM)
    (project / MEMORY_FOLDER / ROADMAP_FILE).write_text(CHECKLIST_ROADMAP.replace(LOCKED_LINE, "A paid invoice keeps line 2"))
    memory_git(project, git_environ, "commit", "--quiet", "--all", "-m", "reword an item")
    head_before = memory_git(project, git_environ, "rev-parse", "HEAD")

    refused = post_form(client, CHANGES, change_fields(login.csrf, **click), login.headers())

    assert (refused.status_code, refused.json().get("refusal")) == (409, "stale"), refused.text
    assert memory_git(project, git_environ, "rev-parse", "HEAD") == head_before
