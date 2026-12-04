"""The hand-off of an owner write from the API to `harness web` on the host: the API's half through the owner route, the host's half on a real folder."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import TEST_OWNER_KEY
from control_plane.tests.owner_page import unlocked_page
from harness_control_plane.owner.keys import OwnerKey
from harness_control_plane.owner.relay import BEAT_FILE, CALL_SUFFIX, MARKER_SUFFIX, RESULT_SUFFIX, OwnerCall, OwnerRelay, RelayRunner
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
# A mebibyte of the blanks JSON ignores after a valid call: some ten times the longest call the API can write.
OVERSIZE_PADDING = " " * 2**20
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


def relay_over(tmp_path: Path) -> OwnerRelay:
    """A relay on a fresh folder, whose harness.py records every start; both paths hold a space on purpose."""
    harness_py = tmp_path / "recording harness.py"
    harness_py.write_text(RECORDING_HARNESS)
    relay = OwnerRelay(tmp_path / "owner calls", tmp_path / "memory", harness_py)
    relay.clear()
    return relay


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


def test_relay__when_a_call_file_cannot_be_read__then_it_answers_refused_and_runs_nothing(tmp_path):
    relay = relay_over(tmp_path)
    send(relay, "a1", json.dumps({"tokens": [1], "dry_run": False, "proof": PROOF}))  # a token that is not a string

    relay.serve_once()

    answer = result_of(relay, "a1")
    assert answer.status == "refused"
    assert "could not be read" in answer.reason
    assert starts(relay) == []
    assert sorted(path.name for path in relay.calls.iterdir()) == ["a1.result"]


def test_relay__when_two_calls_carry_one_proof__then_the_cli_runs_once_and_the_repeat_is_refused(tmp_path):
    relay = relay_over(tmp_path)
    for call_id in ("b1", "b2"):
        send(relay, call_id, a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))

    relay.serve_once()

    answers = [result_of(relay, call_id) for call_id in ("b1", "b2")]
    assert sorted(answer.status for answer in answers) == ["preview", "refused"]
    (refused,) = [answer for answer in answers if answer.status == "refused"]
    assert "already run" in refused.reason
    assert len(starts(relay)) == 1


def test_relay__when_the_owner_s_words_are_not_ascii__then_the_cli_gets_them_unchanged(tmp_path):
    relay = relay_over(tmp_path)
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
        tmp_path, planted_names, written_name, act):
    relay = relay_over(tmp_path)
    outside = tmp_path / "outside.txt"
    outside.write_text(OUTSIDE_BYTES)
    for name in planted_names:
        (relay.calls / name).symlink_to(outside)

    act(relay)

    assert outside.read_text() == OUTSIDE_BYTES
    assert not (relay.calls / written_name).is_symlink()
    assert (relay.calls / written_name).is_file()


def test_relay__when_a_call_is_longer_than_any_the_api_writes__then_it_answers_refused_and_runs_nothing(tmp_path):
    relay = relay_over(tmp_path)
    send(relay, "f1", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d") + OVERSIZE_PADDING)

    relay.serve_once()

    answer = result_of(relay, "f1")
    assert answer.status == "refused"
    assert "could not be read" in answer.reason
    assert starts(relay) == []


@pytest.mark.parametrize("planted_name", ["d1.call", "d1.sent", "d1.result", BEAT_FILE])
def test_relay__when_the_container_plants_a_directory_at_a_name_the_host_removes_or_replaces__then_the_next_call_is_still_served(
        tmp_path, planted_name):
    relay = relay_over(tmp_path)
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


def test_relay__when_a_call_is_a_fifo__then_serve_once_returns_and_still_serves_the_next_call(tmp_path):
    relay = relay_over(tmp_path)
    os.mkfifo(relay.calls / "e1.call")
    (relay.calls / "e1.sent").write_text("")
    send(relay, "e2", a_call("answer", "Q-billing-0001", "--mode=approve", "--rec-tag=rec:0a1b2c3d"))

    serving = threading.Thread(target=relay.serve_once, daemon=True)
    serving.start()
    serving.join(SERVE_BOUND_SECONDS)

    assert not serving.is_alive()
    assert result_of(relay, "e2").status == "preview"
