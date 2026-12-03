"""The hand-off of an owner write from the API to `harness web` on the host: the API's half through the owner route, the host's half on a real folder."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from control_plane.tests.control_plane_runs import TEST_OWNER_KEY
from control_plane.tests.owner_page import unlocked_page
from harness_control_plane.owner.keys import OwnerKey
from harness_control_plane.owner.relay import BEAT_FILE, OwnerCall, OwnerRelay, RelayRunner
from harness_control_plane.owner.runner import CliResult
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


@contextmanager
def beating(calls: Path) -> Iterator[None]:
    """Rewrites the beat file as a live relay does, taking no call."""
    stop = threading.Event()

    def keep_beating() -> None:
        count = 0
        while not stop.wait(BEAT_PERIOD_SECONDS):
            count += 1
            (calls / BEAT_FILE).write_text(str(count))

    thread = threading.Thread(target=keep_beating, daemon=True)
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


def test_owner_write__when_the_host_never_answers_a_call__then_the_page_says_nothing_is_known_about_the_attempt(memory_project, tmp_path):
    calls = tmp_path / "owner calls"
    calls.mkdir()
    page = unlocked_page(memory_project, RelayRunner(OWNER_KEY, calls, STACK, result_seconds=0.5))

    with beating(calls):  # a relay that beats and then never takes the call
        reply = page.post("/owner/preview", {**PREVIEW_FIELDS, "csrf": page.csrf()})

    assert "nothing is known about this attempt" in reply.text
    assert "nothing was written" not in reply.text


def relay_over(tmp_path: Path) -> OwnerRelay:
    """A relay on a fresh folder, whose harness.py records every start; both paths hold a space on purpose."""
    harness_py = tmp_path / "recording harness.py"
    harness_py.write_text(RECORDING_HARNESS)
    relay = OwnerRelay(tmp_path / "owner calls", tmp_path / "memory", harness_py)
    relay.clear()
    return relay


def send(relay: OwnerRelay, call_id: str, text: str) -> None:
    """A call as the API leaves it: the call, then its marker."""
    (relay.calls / f"{call_id}.call").write_text(text, encoding="utf-8")
    (relay.calls / f"{call_id}.sent").write_text("")


def result_of(relay: OwnerRelay, call_id: str) -> CliResult:
    return CliResult.model_validate_json((relay.calls / f"{call_id}.result").read_text(encoding="utf-8"))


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
    assert (answer.status, "could not be read" in answer.reason) == ("refused", True)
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
