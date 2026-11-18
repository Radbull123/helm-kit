"""How memory is read: the day each record was created, what the next read serves after memory changes, files that move
or are malformed, and how text taken from memory is linked and scrubbed before a view shows it."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from control_plane.tests.control_plane_runs import PUBLIC_PORT, checked_by_hand, control_plane_app, run_the_refreshers_check, shown_text
from control_plane.tests.list_memory import dated
from control_plane.tests.read_memory import READ_MEMORY_FILES, READ_MEMORY_FOLDER, memory_locations, record_text
from harness_control_plane.layout import ProjectLocations
from harness_control_plane.memory import loader as loader_module
from harness_control_plane.memory.created import FeatureDates, created_date
from harness_control_plane.memory.graph import MemoryIndex, build
from harness_control_plane.memory.loader import IndexLoader
from harness_control_plane.memory.records import Record, Section
from harness_control_plane.memory.redact import scrub
from harness_control_plane.memory.sources import list_sources
from harness_control_plane.settings import IdVocabulary, WebSettings
from harness_control_plane.snapshot import IndexCache
from harness_control_plane.views.tokens import split
from helm_kit.runner import ToolRunner, git_output
from kit.tests.helm_kit_runs import write_files

PAY_ROADMAP = "modules/pay/roadmap.json"
FIRST_COMMIT_MOMENT = "2026-10-01T12:00:00+00:00"
LATE_EVENING_COMMIT_MOMENT = "2026-10-15T23:30:00-05:00"  # the next day in UTC
STANDARD_FILE = {"STANDARD.md": "# STANDARD\n"}


def roadmap_text(module: str, features: list[dict[str, object]]) -> str:
    return json.dumps({"module": module, "features": features}) + "\n"


def evidence(record_id: str, feature: str, recorded_at: str) -> dict[str, str]:
    return {f"modules/pay/evidence/{record_id}.md": record_text(
        {"id": record_id, "feature": feature, "criterion": "it works", "result": "pass", "recorded_at": recorded_at}, record_id, {"Text": "Checked."})}


def commit_all(memory: Path, git_environ: Mapping[str, str], moment: str) -> None:
    git_output(ToolRunner(dated(git_environ, moment)), memory, "commit", "--quiet", "--all", "-m", "next")


def api_client(app: FastAPI) -> TestClient:
    return TestClient(app, base_url=f"http://127.0.0.1:{PUBLIC_PORT}")


def created_days(client: TestClient, task_ids: list[str]) -> dict[str, str]:
    return {task_id: client.get(f"/api/tasks/{task_id}").json()["view"]["created"] for task_id in task_ids}


@pytest.mark.parametrize(("timestamp", "day"), [
    pytest.param("2026-11-01T10:00:00Z", "2026-11-01", id="Z"),
    pytest.param("2026-10-15T23:30:00-05:00", "2026-10-16", id="late evening at -05:00 is the next UTC day"),
    pytest.param("last tuesday", "", id="unreadable"),
    pytest.param("", "", id="blank"),
])
def test_created_date__when_read_from_a_timestamp__then_it_is_the_utc_calendar_day(timestamp, day):
    assert created_date(timestamp) == day


FEATURE_DAY_FIRST_TASKS = [{"id": "PAY-001", "title": "Bill the customer", "status": "pending"}]
FEATURE_DAY_SECOND_TASKS = [{"id": "PAY-001", "title": "Bill the customer monthly", "status": "pending"},
                            {"id": "PAY-002", "title": "Audit the bill", "status": "pending"}]
FEATURE_DAY_ON_DISK_TASKS = [*FEATURE_DAY_SECOND_TASKS, {"id": "PAY-003", "title": "Refund", "status": "pending"},
                             {"id": "PAY-004", "title": "Export", "status": "pending"}]
# PAY-001's evidence is older than its roadmap commit; PAY-003's later evidence file is listed first.
COMMITTED_EVIDENCE = evidence("EV-pay-0001", "PAY-001", "2026-09-20T10:00:00Z")
FEATURE_DAY_EVIDENCE = {**COMMITTED_EVIDENCE, **evidence("EV-pay-0002", "PAY-003", "2026-11-05T09:00:00Z"), **evidence("EV-pay-0003", "PAY-003", "2026-11-03T10:00:00Z")}


def memory_in_git(root: Path, git_environ: Mapping[str, str]) -> ProjectLocations:
    """PAY-001 committed first, PAY-002 added (and PAY-001 edited) late one evening, PAY-003 and PAY-004 never committed."""
    locations = memory_locations(root, dated(git_environ, FIRST_COMMIT_MOMENT), {
        **STANDARD_FILE, PAY_ROADMAP: roadmap_text("pay", FEATURE_DAY_FIRST_TASKS), **COMMITTED_EVIDENCE})
    write_files(locations.memory_dir, {PAY_ROADMAP: roadmap_text("pay", FEATURE_DAY_SECOND_TASKS)})
    commit_all(locations.memory_dir, git_environ, LATE_EVENING_COMMIT_MOMENT)
    write_files(locations.memory_dir, {PAY_ROADMAP: roadmap_text("pay", FEATURE_DAY_ON_DISK_TASKS), **FEATURE_DAY_EVIDENCE})
    return locations


def memory_without_git(root: Path, git_environ: Mapping[str, str]) -> ProjectLocations:
    workspace = root / "project"
    write_files(workspace / READ_MEMORY_FOLDER, {**STANDARD_FILE, PAY_ROADMAP: roadmap_text("pay", FEATURE_DAY_ON_DISK_TASKS), **FEATURE_DAY_EVIDENCE})
    return ProjectLocations(workspace_root=workspace, memory_dir=workspace / READ_MEMORY_FOLDER, state_dir=workspace / ".harness" / "state")


@pytest.mark.parametrize(("make_memory", "days"), [
    pytest.param(memory_in_git, {"PAY-001": "2026-10-01", "PAY-002": "2026-10-16", "PAY-003": "2026-11-03", "PAY-004": ""}, id="a git memory"),
    pytest.param(memory_without_git, {"PAY-001": "2026-09-20", "PAY-002": "", "PAY-003": "2026-11-03", "PAY-004": ""}, id="a memory that is not a repository"),
])
def test_feature_day__when_shown__then_it_is_the_first_roadmap_commit_adding_it_else_its_first_evidence_else_empty(
    tmp_path, git_environ, monkeypatch, make_memory, days
):
    # git must not find a repository above tmp_path, or the memory that is not one would read its history
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    client = api_client(control_plane_app(make_memory(tmp_path, git_environ)))
    assert created_days(client, list(days)) == days


def test_feature_day__when_history_is_rewritten_without_the_commit_that_added_it__then_the_feature_loses_that_day(tmp_path, git_environ):
    locations = memory_in_git(tmp_path, git_environ)
    client = api_client(control_plane_app(locations))
    before = created_days(client, ["PAY-002"])

    git_output(ToolRunner(dict(git_environ)), locations.memory_dir, "reset", "--quiet", "--mixed", "HEAD~1")

    assert (before, created_days(client, ["PAY-002"])) == ({"PAY-002": "2026-10-16"}, {"PAY-002": ""})


UNCOMMITTED_SHIPPING_TASKS = [{"id": "SHP-001", "title": "Print the label", "status": "done", "iteration": "it-1"},
                              {"id": "SHP-002", "title": "Track the parcel", "status": "pending"}]
NO_FILE_CHANGE_COMMIT_MOMENT = "2026-11-06T09:00:00+00:00"
NEW_DECISION = "decisions/D-T-0009.md"
Probe = Callable[[TestClient], object]
Change = Callable[[Path, Mapping[str, str]], None]


def record_status(record_path: str) -> Probe:
    """`record_path` is `<collection>/<id>`."""
    return lambda client: client.get(f"/api/{record_path}").status_code


def record_title(record_path: str) -> Probe:
    return lambda client: shown_text(client.get(f"/api/{record_path}").json()["view"]["title"])


def answered_by(question_id: str) -> Probe:
    return lambda client: client.get(f"/api/questions/{question_id}").json()["view"]["answer"]["by"]


def created_day(task_id: str) -> Probe:
    return lambda client: created_days(client, [task_id])[task_id]


def rewritten(relative_path: str, old: str, new: str) -> Change:
    def change(memory: Path, git_environ: Mapping[str, str]) -> None:
        text = (memory / relative_path).read_text()
        assert old in text, f"the fixture no longer holds {old!r}"
        (memory / relative_path).write_text(text.replace(old, new, 1))

    return change


def added_decision(memory: Path, git_environ: Mapping[str, str]) -> None:
    write_files(memory, {NEW_DECISION: record_text({"id": "D-T-0009", "status": "active"}, "D-T-0009 · Bill in arrears", {"Decision": "In arrears."})})


def removed_action(memory: Path, git_environ: Mapping[str, str]) -> None:
    (memory / "modules/billing/actions/A-billing-0001.md").unlink()


def committed_without_a_file_change(memory: Path, git_environ: Mapping[str, str]) -> None:
    commit_all(memory, git_environ, NO_FILE_CHANGE_COMMIT_MOMENT)


RENAMED_QUESTION = rewritten("inbox/helm/Q-helm-0003.md", "Which digest day", "Which weekday")


@pytest.mark.parametrize(("reads_on_every_request", "change", "probe", "before", "after"), [
    pytest.param(False, RENAMED_QUESTION, record_title("questions/Q-helm-0003"), "Which digest day suits the owner?", "Which weekday suits the owner?",
                 id="a changed record"),
    pytest.param(False, added_decision, record_status("decisions/D-T-0009"), 404, 200, id="an added record"),
    pytest.param(False, removed_action, record_status("actions/A-billing-0001"), 200, 404, id="a removed record"),
    pytest.param(False, rewritten("outbox/helm/Q-shipping-0004.answered.md", "answered_by: human:owner", "answered_by: human:mira"),
                 answered_by("Q-shipping-0004"), "human:owner", "human:mira", id="an answer note"),
    pytest.param(False, rewritten("modules/billing/roadmap.json", "Retry a failed payment", "Retry a declined payment"),
                 record_title("tasks/BIL-002"), "Retry a failed payment", "Retry a declined payment", id="a roadmap"),
    pytest.param(False, committed_without_a_file_change, created_day("SHP-002"), "", "2026-11-06", id="a commit that changes no file"),
    pytest.param(True, RENAMED_QUESTION, record_title("questions/Q-helm-0003"), "Which digest day suits the owner?",
                 "Which weekday suits the owner?", id="refresh_seconds=0, with no check run"),
])
def test_memory_read__when_memory_changed_since_the_last_read__then_the_next_read_serves_the_change(
    tmp_path, git_environ, reads_on_every_request, change, probe, before, after
):
    locations = memory_locations(tmp_path, git_environ, READ_MEMORY_FILES)
    write_files(locations.memory_dir, {"modules/shipping/roadmap.json": roadmap_text("shipping", UNCOMMITTED_SHIPPING_TASKS)})
    app = control_plane_app(locations) if reads_on_every_request else checked_by_hand(locations)
    client = api_client(app)
    served_before = probe(client)

    change(locations.memory_dir, git_environ)
    if not reads_on_every_request:
        run_the_refreshers_check(app)

    assert (served_before, probe(client)) == (before, after)


HELD_RELOAD_GUARD_SECONDS = 10.0  # a bound on waiting for a condition, never a pause
REFRESH_SECONDS = 2.0
STARTED_AT = 1000.0


class SettableClock:
    def __init__(self, now: float) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now


class HeldLoader:
    """The real loader, held inside a load once `hold()` is called, until the test releases it."""

    def __init__(self, loader: IndexLoader) -> None:
        self.loader = loader
        self.holding = False
        self.started = threading.Event()
        self.released = threading.Event()

    def hold(self) -> None:
        self.holding = True

    def fingerprint(self) -> object:
        return self.loader.fingerprint()

    def load(self, full: bool = False) -> MemoryIndex:
        if self.holding:
            self.started.set()
            self.released.wait(HELD_RELOAD_GUARD_SECONDS)
        return self.loader.load(full)


def index_loader(locations: ProjectLocations) -> IndexLoader:
    settings = WebSettings(project=locations)
    return IndexLoader(settings.memory_root, IdVocabulary.from_settings(settings), FeatureDates(settings.git_timeout_seconds))


def test_snapshot__when_a_request_finds_it_due_while_a_reload_runs__then_it_gets_the_last_snapshot_without_waiting(read_memory_project):
    clock = SettableClock(STARTED_AT)
    held = HeldLoader(index_loader(read_memory_project))
    cache = IndexCache(WebSettings(project=read_memory_project, refresh_seconds=REFRESH_SECONDS), loader=held, clock=clock)
    added_decision(read_memory_project.memory_dir, {})
    held.hold()
    reload = threading.Thread(target=cache.refresh_now)
    request = ThreadPoolExecutor(max_workers=1)
    reload.start()
    try:
        assert held.started.wait(HELD_RELOAD_GUARD_SECONDS)
        clock.now += REFRESH_SECONDS
        served_during = request.submit(cache.current).result(timeout=HELD_RELOAD_GUARD_SECONDS)
    finally:
        held.released.set()
        reload.join()
        request.shutdown()

    assert (served_during.repository.get("D-T-0009") is not None, cache.current().repository.get("D-T-0009") is not None) == (False, True)


OPEN_QUESTION = "inbox/helm/Q-helm-0003.md"
CLOSED_QUESTION = "inbox/helm/archive/Q-helm-0003.md"


def listing_that_moves_the_question(memory: Path, every_time: bool) -> Callable[[Path], object]:
    """Lists the files as the loader does, then moves Q-helm-0003 to the archive as the CLI does on an answer: once, or after
    every listing (put back first), so it is never where the listing said."""
    listings = 0

    def list_then_move(root: Path) -> object:
        nonlocal listings
        listings += 1
        if every_time and (memory / CLOSED_QUESTION).exists():
            (memory / CLOSED_QUESTION).rename(memory / OPEN_QUESTION)
        listed = list_sources(root)
        if every_time or listings == 1:
            (memory / OPEN_QUESTION).rename(memory / CLOSED_QUESTION)
        return listed

    return list_then_move


def place_or_error(loader: IndexLoader, record_id: str) -> str:
    try:
        return loader.load().records[record_id].front["place"]
    except FileNotFoundError as error:
        return type(error).__name__


@pytest.mark.parametrize(("every_time", "outcome"), [
    pytest.param(False, "closed", id="moved once: read at its new place"),
    pytest.param(True, "FileNotFoundError", id="moved after every listing: the load fails"),
])
def test_index_load__when_a_file_moves_between_listing_and_reading__then_it_is_read_at_its_new_place_unless_it_keeps_moving(
    read_memory_project, monkeypatch, every_time, outcome
):
    loader = index_loader(read_memory_project)
    monkeypatch.setattr(loader_module, "list_sources", listing_that_moves_the_question(read_memory_project.memory_dir, every_time))
    assert place_or_error(loader, "Q-helm-0003") == outcome


SHIPPING_ONLY = {**STANDARD_FILE, "modules/shipping/roadmap.json": roadmap_text("shipping", [{"id": "SHP-001", "title": "Print the label", "status": "done"}])}
BILLING_ROADMAP = "modules/billing/roadmap.json"


def served_tasks(client: TestClient) -> dict[str, dict[str, str]]:
    """Each module the home view lists, and the title of every task on its board."""
    modules = [module["module"] for module in client.get("/api/home").json()["view"]["modules"]]
    return {module: {card["id"]: shown_text(card["title"]) for column in client.get(f"/api/modules/{module}/board").json()["view"]["columns"] for card in column["cards"]}
            for module in modules}


def served_with_billing_roadmap(root: Path, git_environ: Mapping[str, str], billing_roadmap: str | bytes) -> dict[str, dict[str, str]]:
    locations = memory_locations(root, git_environ, SHIPPING_ONLY)
    (locations.memory_dir / BILLING_ROADMAP).parent.mkdir(parents=True)
    if isinstance(billing_roadmap, bytes):
        (locations.memory_dir / BILLING_ROADMAP).write_bytes(billing_roadmap)
    else:
        (locations.memory_dir / BILLING_ROADMAP).write_text(billing_roadmap)
    return served_tasks(api_client(control_plane_app(locations)))


@pytest.mark.parametrize(("billing_roadmap", "tasks"), [
    pytest.param(roadmap_text("billing", [{"title": "No id", "status": "pending"}, {"id": "BIL-001", "title": "Send", "status": "pending"}]),
                 {"billing": {"BIL-001": "Send"}, "shipping": {"SHP-001": "Print the label"}}, id="a feature with no id"),
    pytest.param('{"features": [', {"shipping": {"SHP-001": "Print the label"}}, id="a roadmap that is not JSON"),
    pytest.param(b"\xff\xfe\x00bad", {"shipping": {"SHP-001": "Print the label"}}, id="a roadmap that is not UTF-8"),
])
def test_memory_read__when_a_roadmap_or_one_of_its_features_is_malformed__then_it_is_skipped_and_the_rest_is_served(
    tmp_path, git_environ, billing_roadmap, tasks
):
    assert served_with_billing_roadmap(tmp_path, git_environ, billing_roadmap) == tasks


def test_memory_read__when_a_features_title_is_null__then_the_feature_is_served_with_a_blank_title(tmp_path, git_environ):
    billing_roadmap = roadmap_text("billing", [{"id": "BIL-001", "title": None, "status": "pending"}])
    assert served_with_billing_roadmap(tmp_path, git_environ, billing_roadmap) == {"billing": {"BIL-001": ""}, "shipping": {"SHP-001": "Print the label"}}


TEXT_HOLDER = "Q-pay-0001"
KNOWN_TASKS = ["PAY-001", "CRM-003"]


def index_with_text(tmp_path: Path, text: str, **chosen: object) -> MemoryIndex:
    """An index of two tasks and one question whose only section is `text`, read with the id vocabulary `chosen` sets."""
    memory = tmp_path / "helm-memory"
    write_files(memory, STANDARD_FILE)
    settings = WebSettings(project=ProjectLocations(workspace_root=tmp_path, memory_dir=memory, state_dir=tmp_path / "state"), **chosen)
    tasks = [Record(id=task_id, kind="task", module="pay", title="Task", status="pending", recorded_at="") for task_id in KNOWN_TASKS]
    holder = Record(id=TEXT_HOLDER, kind="question", module="pay", title="Question", status="open", recorded_at="", sections=[Section(name="Text", text=text)])
    return build([*tasks, holder], {}, IdVocabulary.from_settings(settings))


@pytest.mark.parametrize(("chosen", "text", "tokens", "prs"), [
    pytest.param({"feature_prefixes": ("PAY",)}, "PAY-001 and CRM-003", [{"id": "PAY-001", "kind": "task"}, {"text": " and CRM-003"}], [], id="a configured prefix"),
    pytest.param({}, "PAY-001 and CRM-003", [{"id": "PAY-001", "kind": "task"}, {"text": " and "}, {"id": "CRM-003", "kind": "task"}], [], id="no prefix set"),
    pytest.param({"pr_repo_name": "webapp"}, "webapp#7400, other#7401", [{"text": "webapp"}, {"pr": 7400}, {"text": ", other#7401"}], [7400], id="repo#N"),
    pytest.param({"pr_repo_name": "webapp"}, "https://github.com/o/webapp/pull/7358", [{"text": "https://github.com/o/webapp/pull/7358"}], [7358],
                 id="/pull/N: listed, the link left whole"),
    pytest.param({}, "PR #7359.", [{"text": "PR "}, {"pr": 7359}, {"text": "."}], [7359], id="#N"),
    pytest.param({}, "see PAY-999", [{"text": "see PAY-999"}], [], id="an id no record has"),
    pytest.param({}, "token 2fa-v1", [{"text": "token 2fa-v1"}], [], id="2fa-v1"),
])
def test_memory_text__when_shown__then_only_known_ids_and_pr_references_are_recognised(tmp_path, chosen, text, tokens, prs):
    index = index_with_text(tmp_path, text, **chosen)
    assert ([token.model_dump() for token in split(index, text)], index.prs[TEXT_HOLDER]) == (tokens, prs)


@pytest.mark.parametrize(("raw", "shown"), [
    pytest.param("mail ops@example.com", "mail [email]", id="email"),
    pytest.param("jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl", "jwt [token]", id="JWT"),
    pytest.param("key sk-ant-api03-abcdefghijklmnop", "key [token]", id="sk- key"),
    pytest.param("key pk_abcdefghijkl0", "key [token]", id="pk_ key"),
    pytest.param("token ghp_abcdefghijklmnopqrstuvwx", "token [token]", id="GitHub token"),
    pytest.param("token github_pat_11ABCDEFG0123456789_abcdefghijk", "token [token]", id="GitHub fine-grained token"),
    pytest.param("db npg_AbCdEf123456", "db [token]", id="Neon password"),
    pytest.param("bot xoxb-1234567890-abc", "bot [token]", id="Slack token"),
    pytest.param("aws AKIAABCDEFGHIJKLMNOP", "aws [token]", id="AWS key"),
    pytest.param("IBAN GB82 WEST 1234 5698 7654 32", "IBAN [iban]", id="IBAN"),
    pytest.param("card 1234 5678 9012 3456", "card [number]", id="card"),
    pytest.param("call +44 20 7946 0958", "call [phone]", id="international phone"),
    pytest.param("call (555) 123-4567", "call [phone]", id="phone with an area code in brackets"),
    pytest.param("call 555-123-4567", "call [phone]", id="phone"),
    pytest.param("account 12345678", "account [number]", id="an eight-digit number"),
    pytest.param("on 2026-10-28 at 12:00", "on 2026-10-28 at 12:00", id="kept: a date and a time"),
    pytest.param("PR #7358", "PR #7358", id="kept: a PR number"),
    pytest.param("ticket 1234567", "ticket 1234567", id="kept: a seven-digit number"),
    pytest.param("sha 9225d4965377", "sha 9225d4965377", id="kept: a short sha"),
    pytest.param("pkg-pane-control-plane", "pkg-pane-control-plane", id="kept: a word that starts like a key"),
])
def test_scrub__when_text_holds_a_secret_or_contact_format__then_it_is_hidden_and_dates_prs_and_short_numbers_stay(raw, shown):
    assert scrub(raw) == shown
