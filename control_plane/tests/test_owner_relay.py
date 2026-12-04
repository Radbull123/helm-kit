"""The hand-off of an owner write from the API to `harness web` on the host: the API's half through the owner route, the host's half on a real folder."""

from __future__ import annotations

import json
import os
import shutil
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import TEST_OWNER_KEY
from control_plane.tests.owner_page import unlocked_page
from harness_control_plane.owner.keys import OwnerKey
from harness_control_plane.owner.relay import (
    BEAT_FILE,
    CALL_SUFFIX,
    MARKER_SUFFIX,
    MAX_CALL_BYTES,
    RESULT_SUFFIX,
    CallsFolderNotCleared,
    OwnerCall,
    OwnerRelay,
    RelayRunner,
)
from harness_control_plane.owner.runner import CliPreview, CliResult
from kit.tests.helm_kit_runs import git_lines

OWNER_KEY = OwnerKey.from_text(TEST_OWNER_KEY)
STACK = "helm-cp-0123456789ab"
PREVIEW_FIELDS = {"kind": "answer", "question_id": "Q-billing-0001", "mode": "approve", "rec_tag": "rec:0a1b2c3d"}
PROOF = "v1.1700000000." + "a" * 64
# Stands in for bin/harness.py: it records every start next to itself and answers as a preview does.
RECORDING_HARNESS = """import json, sys
from pathlib import Path

with Path(__file__).with_name("started.jsonl").open("a", encoding="utf-8") as started:
    started.write(json.dumps(sys.argv[1:]) + "\\n")
print(json.dumps({"status": "preview"}))
"""
BEAT_PERIOD_SECONDS = 0.02
SERVE_BOUND_SECONDS = 5.0  # far above one turn of the relay, which takes milliseconds here
OUTSIDE_BYTES = "a host file the container cannot reach\n"
STATE_FOLDER_NAME = "project state"  # the space is on purpose
CALLS_UNDER_STATE = Path("control-pane", "owner-calls", STACK)  # where harness web keeps this stack's calls
PREVIEW_ANSWER = CliResult(status="preview", preview=CliPreview(statement="Approve the recommendation as written."))


@contextmanager
def host_answering_previews_only(calls: Path) -> Iterator[None]:
    """Beats as a live relay does and answers each preview call, but never a write call: a host that dies once the owner confirms."""
    stop = threading.Event()

    def play_the_host() -> None:
        count = 0
        while not stop.wait(BEAT_PERIOD_SECONDS):
            count += 1
            (calls / BEAT_FILE).write_text(str(count))
            for marker in calls.glob(f"*{MARKER_SUFFIX}"):
                result_file = marker.with_suffix(RESULT_SUFFIX)
                if not result_file.exists() and OwnerCall.model_validate_json(marker.with_suffix(CALL_SUFFIX).read_text(encoding="utf-8")).dry_run:
                    result_file.write_text(PREVIEW_ANSWER.model_dump_json(), encoding="utf-8")

    thread = threading.Thread(target=play_the_host, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()


def test_owner_write__when_the_app_has_an_owner_key_but_no_runner__then_writes_are_off_as_without_a_key(memory_project):
    page = unlocked_page(memory_project, None)

    reply = page.post("/owner/preview", {**PREVIEW_FIELDS, "csrf": page.csrf()})

    assert reply.status_code == 405
    assert reply.headers["allow"] == "GET"


def test_owner_write__when_harness_web_does_not_beat__then_it_is_refused_and_nothing_is_sent(memory_project, git_environ, tmp_path):
    calls = tmp_path / "owner calls"
    calls.mkdir()
    (calls / BEAT_FILE).write_text("41")  # the beat a killed relay left behind, which no longer changes
    page = unlocked_page(memory_project, RelayRunner(OWNER_KEY, calls, STACK, beat_seconds=0.5))
    head_before = git_lines(memory_project.memory_dir, git_environ, "rev-parse", "HEAD")

    reply = page.post("/owner/preview", {**PREVIEW_FIELDS, "csrf": page.csrf()})

    assert reply.status_code == 409
    assert "harness web is not taking owner writes" in reply.text
    assert f"docker compose -p {STACK} down" in reply.text
    assert [path.name for path in calls.iterdir()] == [BEAT_FILE]
    assert git_lines(memory_project.memory_dir, git_environ, "rev-parse", "HEAD") == head_before


def test_owner_write__when_the_host_never_answers_the_write__then_the_page_says_it_stopped_and_nothing_is_known(memory_project, tmp_path):
    calls = tmp_path / "owner calls"
    calls.mkdir()
    page = unlocked_page(memory_project, RelayRunner(OWNER_KEY, calls, STACK, result_seconds=0.5))

    with host_answering_previews_only(calls):
        confirm_page = page.post("/owner/preview", {**PREVIEW_FIELDS, "csrf": page.csrf()})
        reply = page.post("/owner/write", page.write_fields(confirm_page.text))

    assert "nothing is known about this attempt" in reply.text
    assert "Stopped part-way" in reply.text
    assert "nothing was written" not in reply.text.lower()


@pytest.fixture
def relay(tmp_path: Path) -> Iterator[OwnerRelay]:
    """A relay on a fresh calls folder laid out as harness web lays it out, whose harness.py records every start."""
    state = tmp_path / STATE_FOLDER_NAME
    state.mkdir()
    harness_py = tmp_path / "recording harness.py"
    harness_py.write_text(RECORDING_HARNESS)
    made = OwnerRelay(state, state / CALLS_UNDER_STATE, tmp_path / "memory", harness_py)
    made.clear()
    yield made
    made.close()


def send(relay: OwnerRelay, call_id: str, text: str) -> None:
    """A call as the API leaves it: the call, then its marker."""
    (relay.calls / f"{call_id}{CALL_SUFFIX}").write_text(text, encoding="utf-8")
    (relay.calls / f"{call_id}{MARKER_SUFFIX}").write_text("")


def result_of(relay: OwnerRelay, call_id: str) -> CliResult:
    return CliResult.model_validate_json((relay.calls / f"{call_id}{RESULT_SUFFIX}").read_text(encoding="utf-8"))


def starts(relay: OwnerRelay) -> list[list[str]]:
    record = relay.harness_py.with_name("started.jsonl")
    return [json.loads(line) for line in record.read_text(encoding="utf-8").splitlines()] if record.exists() else []


def a_call(*tokens: str) -> str:
    return OwnerCall(tokens=list(tokens), dry_run=False, proof=PROOF).model_dump_json()


def test_relay__when_a_call_file_cannot_be_read__then_it_answers_refused_and_runs_nothing(relay):
    send(relay, "a1", json.dumps({"tokens": [1], "dry_run": False, "proof": PROOF}))  # a token that is not a string

    relay.serve_once()

    answer = result_of(relay, "a1")
    assert answer.status == "refused"
    assert "could not be read" in answer.reason
    assert starts(relay) == []
    assert sorted(path.name for path in relay.calls.iterdir()) == ["a1.result"]


def test_relay__when_two_calls_carry_one_proof__then_the_cli_runs_once_and_the_repeat_is_refused(relay):
    for call_id in ("b1", "b2"):
        send(relay, call_id, a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))

    relay.serve_once()

    answers = [result_of(relay, call_id) for call_id in ("b1", "b2")]
    assert sorted(answer.status for answer in answers) == ["preview", "refused"]
    (refused,) = [answer for answer in answers if answer.status == "refused"]
    assert "already run" in refused.reason
    assert len(starts(relay)) == 1


def test_relay__when_a_served_call_is_sent_again_in_a_later_turn__then_the_repeat_is_refused_and_the_cli_runs_once(relay):
    call = a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d")
    send(relay, "h1", call)
    relay.serve_once()

    send(relay, "h2", call)  # the same call copied back into the folder after its result was written
    relay.serve_once()

    repeat = result_of(relay, "h2")
    assert (repeat.status, "already run" in repeat.reason) == ("refused", True)
    assert len(starts(relay)) == 1


def test_relay__when_a_call_is_a_link_to_a_host_file_holding_a_valid_call__then_it_answers_refused_and_runs_nothing(relay, tmp_path):
    host_file = tmp_path / "a host file.json"
    host_file.write_text(a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))
    (relay.calls / f"k1{CALL_SUFFIX}").symlink_to(host_file)
    (relay.calls / f"k1{MARKER_SUFFIX}").write_text("")

    relay.serve_once()

    assert result_of(relay, "k1").status == "refused"
    assert starts(relay) == []


def test_relay__when_the_owner_s_words_are_not_ascii__then_the_cli_gets_them_unchanged(relay):
    words = "--words=Поки що ні: спершу перевірте рахунок №7 — дякую"
    send(relay, "c1", a_call("answer", "Q-billing-0001", "--mode=answer", "--rec-tag=rec:0a1b2c3d", words))

    relay.serve_once()

    assert starts(relay) == [["owner", "answer", "Q-billing-0001", "--mode=answer", "--rec-tag=rec:0a1b2c3d", words, "--json"]]


def serve_the_unreadable_call_d1(relay: OwnerRelay) -> None:
    send(relay, "d1", "not a call")
    relay.serve_once()


@pytest.mark.parametrize(("planted_names", "written_name", "act"), [
    (["d1.result", "d1.result.part"], "d1.result", serve_the_unreadable_call_d1),
    ([BEAT_FILE], BEAT_FILE, OwnerRelay.beat),
], ids=["result", "beat"])
def test_relay__when_the_container_leaves_a_link_where_the_host_writes__then_the_file_outside_keeps_its_bytes(
        relay, tmp_path, planted_names, written_name, act):
    outside = tmp_path / "outside.txt"
    outside.write_text(OUTSIDE_BYTES)
    for name in planted_names:
        (relay.calls / name).symlink_to(outside)

    act(relay)

    assert outside.read_text() == OUTSIDE_BYTES
    assert not (relay.calls / written_name).is_symlink()
    assert (relay.calls / written_name).is_file()


def call_of_size(size: int) -> str:
    """A valid call padded with the blanks JSON ignores to exactly `size` bytes."""
    call = a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d")
    return call + " " * (size - len(call.encode()))


def test_relay__when_a_call_is_as_long_as_the_cap__then_the_cli_runs_it(relay):
    send(relay, "f1", call_of_size(MAX_CALL_BYTES))

    relay.serve_once()

    assert result_of(relay, "f1").status == "preview"
    assert len(starts(relay)) == 1


def test_relay__when_a_call_is_one_byte_over_the_cap__then_it_answers_refused_and_runs_nothing(relay):
    send(relay, "f2", call_of_size(MAX_CALL_BYTES + 1))

    relay.serve_once()

    answer = result_of(relay, "f2")
    assert (answer.status, "could not be read" in answer.reason) == ("refused", True)
    assert starts(relay) == []


@pytest.mark.parametrize("planted_name", ["d1.call", "d1.sent", "d1.result", BEAT_FILE])
def test_relay__when_the_container_plants_a_directory_at_a_name_the_host_removes_or_replaces__then_the_next_call_is_still_served(
        relay, planted_name):
    send(relay, "d1", "not a call")
    planted = relay.calls / planted_name
    planted.unlink(missing_ok=True)
    planted.mkdir()
    send(relay, "e2", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))

    relay.beat()
    relay.serve_once()

    assert result_of(relay, "e2").status == "preview"
    # a fresh file the relay could not move into place must go too, or every turn would add one to the folder
    assert {path.name for path in relay.calls.iterdir()} <= {"d1.call", "d1.sent", "d1.result", BEAT_FILE, "e2.result"}


def test_relay__when_a_call_is_a_fifo__then_serve_once_returns_and_still_serves_the_next_call(relay):
    os.mkfifo(relay.calls / "e1.call")
    (relay.calls / "e1.sent").write_text("")
    send(relay, "e2", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))

    serving = threading.Thread(target=relay.serve_once, daemon=True)
    serving.start()
    serving.join(SERVE_BOUND_SECONDS)

    assert not serving.is_alive()
    assert result_of(relay, "e2").status == "preview"


def files_under(folder: Path) -> dict[str, bytes | None]:
    """Every entry under `folder` with its bytes, None for a folder: what must not change when the relay is lured outside."""
    return {path.relative_to(folder).as_posix(): None if path.is_dir() else path.read_bytes() for path in folder.rglob("*")}


def host_files_named_like_calls(folder: Path) -> None:
    """A host folder holding what the relay acts on, a complete call, its marker and a result, none of them the relay's."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"notes{CALL_SUFFIX}").write_text(a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))
    (folder / f"notes{MARKER_SUFFIX}").write_text("")
    (folder / f"STANDARD{RESULT_SUFFIX}").write_text(OUTSIDE_BYTES)


def move_away(calls: Path) -> None:
    calls.rename(calls.with_name("calls moved away"))


def remove(calls: Path) -> None:
    for entry in calls.iterdir():
        entry.unlink()
    calls.rmdir()


def test_relay_clear__when_an_earlier_run_left_a_call__then_it_is_never_run(relay):
    send(relay, "g1", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))

    relay.clear()
    relay.serve_once()

    assert starts(relay) == []
    assert list(relay.calls.iterdir()) == []


@pytest.mark.parametrize("take_away", [move_away, remove], ids=["moved away", "removed"])
def test_relay__when_the_container_swaps_the_calls_folder_for_a_link_between_turns__then_nothing_outside_changes(
        relay, tmp_path, take_away):
    outside = tmp_path / "outside"
    host_files_named_like_calls(outside)
    before = files_under(outside)
    relay.beat()
    relay.serve_once()
    take_away(relay.calls)
    relay.calls.symlink_to(outside)

    relay.beat()
    relay.serve_once()

    assert files_under(outside) == before


@pytest.mark.parametrize("planted_part", [CALLS_UNDER_STATE, Path(CALLS_UNDER_STATE.parts[0])], ids=["calls folder", "control-pane"])
def test_relay_clear__when_a_link_stands_where_the_calls_folder_is_made__then_it_is_replaced_not_followed(relay, tmp_path, planted_part):
    planted = relay.state / planted_part
    outside = tmp_path / "outside"
    host_files_named_like_calls(outside / relay.calls.relative_to(planted))
    before = files_under(outside)
    planted.rename(tmp_path / "moved away")
    planted.symlink_to(outside)

    relay.clear()
    send(relay, "e2", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))
    relay.beat()
    relay.serve_once()

    assert files_under(outside) == before
    assert result_of(relay, "e2").status == "preview"


def test_relay_clear__when_the_container_left_a_directory_at_a_name_the_host_writes__then_it_is_gone_and_the_next_call_is_served(
        relay, tmp_path):
    outside = tmp_path / "outside"
    host_files_named_like_calls(outside)
    before = files_under(outside)
    (relay.calls / BEAT_FILE).mkdir()
    (relay.calls / BEAT_FILE / "link to outside").symlink_to(outside, target_is_directory=True)

    relay.clear()
    send(relay, "e2", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))
    relay.beat()
    relay.serve_once()

    assert files_under(outside) == before
    assert result_of(relay, "e2").status == "preview"
    assert (relay.calls / BEAT_FILE).is_file()


def test_relay_clear__when_directories_cannot_be_removed_without_following_links__then_it_refuses_naming_the_entry(
        relay, monkeypatch):
    monkeypatch.setattr(shutil.rmtree, "avoids_symlink_attacks", False)
    (relay.calls / "planted").mkdir()

    with pytest.raises(CallsFolderNotCleared, match="planted"):
        relay.clear()

    assert (relay.calls / "planted").is_dir()


@pytest.mark.skipif(
    os.geteuid() == 0, reason="REL-045 quality review: chmod does not deny root, so this test would not remove the permission it needs"
)
def test_relay_clear__when_a_planted_directory_cannot_be_removed_for_another_reason__then_it_gives_the_systems_reason(relay):
    planted = relay.calls / "planted"
    planted.mkdir()
    (planted / "inside").write_text("held by a folder nothing can be removed from")
    planted.chmod(0o500)

    try:
        with pytest.raises(CallsFolderNotCleared, match="Permission denied") as refused:
            relay.clear()
    finally:
        planted.chmod(0o700)

    assert "following a link" not in str(refused.value)


def test_relay_clear__when_a_folder_became_a_link_after_it_was_seen__then_it_refuses_with_the_link_sentence_not_a_missing_reason(relay):
    (relay.calls / "swapped").symlink_to(relay.state, target_is_directory=True)

    with pytest.raises(CallsFolderNotCleared, match="following a link") as refused:
        relay._remove_folder("swapped")

    assert "None" not in str(refused.value)
    assert (relay.calls / "swapped").is_symlink()
