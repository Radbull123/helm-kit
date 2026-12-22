"""A task's status changed in place: the change door through the real app, over a real memory, on the owner host, with a scripted
`harness owner` above the CLI boundary; the real-CLI tests at the end of this file cross it."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import NamedTuple

import pytest
from fastapi.testclient import TestClient

from control_plane.tests.control_plane_runs import MEMORY_FOLDER, NEVER_DUE_SECONDS, PUBLIC_PORT, TEST_OWNER_KEY, control_plane_project, memory_locations
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES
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
from harness_control_plane.owner.runner import TIMEOUT_REASON
from harness_control_plane.services.owner_port import CliResult
from harness_control_plane.settings import WebSettings
from helm_kit.runner import ToolRunner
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
# A post-commit hook that kills the git that ran it: the commit has landed, and git still exits as failed.
KILL_GIT_AFTER_ITS_COMMIT = '#!/bin/sh\nkill -KILL "$PPID"\n'
EXECUTABLE_MODE = 0o755


@pytest.fixture
def status_project(tmp_path, git_environ) -> ProjectLocations:
    workspace = tmp_path / "project"
    return memory_locations(workspace, make_repo(workspace / MEMORY_FOLDER, git_environ, STATUS_MEMORY_FILES))


def change_fields(csrf: str, /, **changed: str) -> dict[str, str]:
    """What the page posts to move the task from in_progress, the status it showed, to done."""
    return {"kind": "status", "module": MODULE, "feature_id": FEATURE, "to": "done", "from_status": "in_progress", "csrf": csrf, **changed}


@pytest.mark.parametrize(("changed", "with_login", "status", "reason"), [
    pytest.param({}, False, 403, "session", id="no login cookie"),
    pytest.param({"csrf": "0" * 64}, True, 403, "csrf", id="a CSRF token that is not this login's"),
    pytest.param({"to": "finished"}, True, 400, "form", id="a status the CLI does not know"),
    pytest.param({"to": "in_progress"}, True, 400, "form", id="the status the page showed"),
    pytest.param({"feature_id": "--to=retired"}, True, 400, "form", id="a feature id the CLI would read as a flag"),
    pytest.param({"module": "-x"}, True, 400, "form", id="a module name the CLI would read as a flag"),
    pytest.param({"words": "Shipped."}, True, 400, "form", id="a comment, which a change does not take"),
    pytest.param({"confirm": "1.2.3"}, True, 400, "form", id="a confirmation, which a change does not take"),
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


@pytest.mark.parametrize(("answer", "result", "commits"), [
    pytest.param(WRITTEN, "written", ["c0ffee2"], id="a written change, with its commit"),
    pytest.param(STALE, f"refused: {STALE_REASON}", [], id="a change the CLI refused"),
])
def test_change__when_the_gate_admits_it__then_one_log_line_names_the_feature_the_status_asked_and_the_commits(
    status_project, owner_key_set, answer, result, commits
):
    client = owner_client(owner_app(status_project, runner=ScriptedRunner(written=answer)))
    login = log_in(client, time.time())
    lines_before = len(attempt_lines(status_project))

    post_form(client, CHANGES, change_fields(login.csrf), login.headers())

    logged = [{name: value for name, value in line.items() if name != "at"} for line in attempt_lines(status_project)[lines_before:]]
    assert logged == [{"route": CHANGES, "result": result, "kind": "status", "id": FEATURE, "rec_tag": "", "to": "done", "commits": commits}]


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


def real_cli_client(tmp_path: Path, git_environ: dict[str, str], monkeypatch: pytest.MonkeyPatch, status: str) -> RealCliApp:
    """The real app over a project whose harness is a copy of this tree, its runner starting that copy's harness.py."""
    project = control_plane_project(tmp_path, git_environ, memory_files={**STATUS_MEMORY_FILES, ROADMAP_FILE: roadmap_text(status)})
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
