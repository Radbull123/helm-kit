"""The CLI runner against a stand-in harness.py: how the CLI is started, what environment it gets, the proof it carries, and what
an attempt ends as when the CLI cannot start, gives no readable answer or writes a byte that is not UTF-8; then once against the real CLI."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import os
import shutil
import signal
import sys
from collections.abc import Coroutine, Iterator
from pathlib import Path
from typing import Any

import pytest

from control_plane.tests.control_plane_runs import CLI_PROOF_CONTRACT_LABEL, MEMORY_FOLDER, TEST_OWNER_KEY, control_plane_project
from control_plane.tests.loop_runs import SlowCli, eventually, in_own_loop, is_running
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, SHOWN_TAG, VERDICT_ON
from harness_control_plane.models import FrozenModel
from harness_control_plane.owner.forms import AnswerAction, CommentAction, StatusAction, VerdictAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import KILL_WAIT_SECONDS, CliRunner
from harness_control_plane.services.owner_port import CliResult, CliStatus, ConverseCall

STUB_CLI = Path(__file__).with_name("stub_cli.py")
# A shell would run, split or expand each of these; the CLI must get them as one word, as typed.
HOSTILE_WORDS = 'x"; rm -rf ~ $(id)\n`whoami` --words=-x'
NOW = 1_762_700_000
CLI_ENVIRONMENT_NAMES = {"PATH", "HOME", "LANG", "HARNESS_MEMORY_ROOT", "HARNESS_JOB", "HARNESS_OWNER_PROOF"}
MACOS_ADDED_NAMES = {"__CF_USER_TEXT_ENCODING"}  # set by macOS in every process it starts
TOOL_OUTPUT = "Traceback: boom"
UNDECODABLE = b"\xff"  # not valid UTF-8, the encoding the gateway reads the CLI's output in
WRITTEN_ANSWER = '{"status": "written", "commits": ["c0ffee1"]}'
WRITTEN_ANSWER_ECHOING_A_BAD_BYTE = b'{"status": "written", "commits": ["c0ffee1"], "echo": "Use ' + UNDECODABLE + b' 9000"}\n'
ANSWER_BROKEN_BY_A_BAD_BYTE = b'{"status": "written", ' + UNDECODABLE + b'"commits": ["c0ffee1"]}\n'
QUESTION_ANSWER = AnswerAction(kind="answer", question_id="Q-helm-0004", mode="answer", rec_tag="rec:38e98268", words=HOSTILE_WORDS)
VERDICT = VerdictAction(kind="verdict", decision_id="D-CTO-0004", verdict="no", rec_tag="rec:ac1fee99", words="Use 9000")
STATUS_CHANGE = StatusAction(kind="status", module="billing", feature_id="BIL-9201", to="done", from_status="in_progress")
QUESTION_TOKENS = ["answer", "Q-helm-0004", "--mode=answer", "--rec-tag=rec:38e98268", f"--words={HOSTILE_WORDS}"]
STATUS_TOKENS = ["status", "billing", "BIL-9201", "--to=done", "--from=in_progress"]  # a status change carries no --words
TURN_ID = "3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7"
TURN_BLOCK = f"<!-- turn {TURN_ID} -->\n**Owner** · 2026-12-16T10:02:11Z\n\nСкільки рахунків чекають?\n\n".encode()
TURN_DIGEST = hashlib.sha256(TURN_BLOCK).hexdigest()
COMMENT = CommentAction(kind="comment", record_id="Q-billing-9101", turn_id=TURN_ID, text=HOSTILE_WORDS)
COMMENT_TOKENS = ["comment", "Q-billing-9101", f"--turn-id={TURN_ID}", f"--text={HOSTILE_WORDS}"]
CONVERSE = ConverseCall(record_id="Q-billing-9101", turn_id=TURN_ID, body_sha256=TURN_DIGEST, new=True, title="How many invoices wait?")
FOLLOW_UP_CONVERSE = ConverseCall(record_id="Q-billing-9101", turn_id=TURN_ID, body_sha256=TURN_DIGEST, new=False)
RUNNER_LIMIT_SECONDS = 120  # the runner's limit, written out so a changed constant in the code goes red here


def contract_proof(key_text: str, timestamp: int, signed_tokens: list[str]) -> str:
    cli_key = hmac.new(key_text.encode("utf-8"), CLI_PROOF_CONTRACT_LABEL, hashlib.sha256).digest()
    canonical = json.dumps([timestamp, signed_tokens], ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return f"v1.{timestamp}.{hmac.new(cli_key, canonical, hashlib.sha256).hexdigest()}"


class StubCli:
    """A folder holding the stand-in harness.py, the memory it is pointed at, and the calls it recorded."""

    def __init__(self, folder: Path) -> None:
        self.harness_py = folder / "harness.py"
        shutil.copyfile(STUB_CLI, self.harness_py)
        self.memory = folder / "memory"
        self.memory.mkdir()
        self.calls_file = folder / "calls.jsonl"

    def runner(self) -> CliRunner:
        key = OwnerKey.from_text(TEST_OWNER_KEY)
        assert key is not None
        return CliRunner(key, self.memory, harness_py=self.harness_py, clock=lambda: NOW)

    def calls(self) -> list[dict[str, object]]:
        if not self.calls_file.exists():
            return []
        return [json.loads(line) for line in self.calls_file.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def stub_cli(tmp_path: Path) -> StubCli:
    return StubCli(tmp_path)


@pytest.mark.parametrize(
    ("action", "tokens", "dry_run", "flags"),
    [
        (QUESTION_ANSWER, QUESTION_TOKENS, True, ["--json", "--dry-run"]),
        (QUESTION_ANSWER, QUESTION_TOKENS, False, ["--json"]),
        (STATUS_CHANGE, STATUS_TOKENS, False, ["--json"]),
        (COMMENT, COMMENT_TOKENS, False, ["--json"]),
    ],
    ids=["an answer, a preview", "an answer, a write", "a status change, a write", "a comment, a write"],
)
def test_cli_runner__when_it_starts_the_cli__then_python_runs_isolated_on_the_fixed_script_with_each_option_as_one_token(
    stub_cli, action, tokens, dry_run, flags
):
    in_own_loop(stub_cli.runner().run(action, dry_run=dry_run))

    (call,) = stub_cli.calls()
    assert call["orig_argv"] == [sys.executable, "-I", str(stub_cli.harness_py), "owner", *tokens, *flags]
    assert call["isolated"] == 1


@pytest.mark.parametrize("server_key", [TEST_OWNER_KEY, None], ids=["the key in the server's environment", "no key there"])
def test_cli_runner__when_it_starts_the_cli__then_its_environment_is_the_fixed_set_plus_the_server_s_key_when_it_holds_one(
    stub_cli, monkeypatch, server_key
):
    if server_key is None:
        monkeypatch.delenv(KEY_NAME, raising=False)
    else:
        monkeypatch.setenv(KEY_NAME, server_key)
    monkeypatch.setenv("SOME_SERVER_VARIABLE", "from the server's environment")

    in_own_loop(stub_cli.runner().run(VERDICT, dry_run=True))

    (call,) = stub_cli.calls()
    environment = call["env"]
    assert set(environment) - MACOS_ADDED_NAMES == CLI_ENVIRONMENT_NAMES | ({KEY_NAME} if server_key else set())
    assert environment.get(KEY_NAME) == server_key
    assert (environment["HARNESS_MEMORY_ROOT"], environment["HARNESS_JOB"]) == (str(stub_cli.memory), "control-pane")


def test_cli_runner__when_it_signs_a_call__then_the_proof_is_the_one_the_cli_contract_computes(stub_cli):
    in_own_loop(stub_cli.runner().run(VERDICT, dry_run=True))

    (call,) = stub_cli.calls()
    signed_tokens = ["verdict", "D-CTO-0004", "--verdict=no", "--rec-tag=rec:ac1fee99", "--words=Use 9000"]
    assert call["env"]["HARNESS_OWNER_PROOF"] == contract_proof(TEST_OWNER_KEY, NOW, signed_tokens)


@pytest.mark.parametrize(("converse", "conversation_words"), [
    pytest.param(CONVERSE, ["--new", "--title=How many invoices wait?"], id="a turn that starts a conversation"),
    pytest.param(FOLLOW_UP_CONVERSE, [], id="a follow-up, with neither --new nor --title"),
])
def test_cli_runner__when_it_runs_a_converse_call__then_it_signs_the_digest_and_its_kill_time_and_sends_the_block_on_stdin(
    stub_cli, converse, conversation_words
):
    in_own_loop(stub_cli.runner().run(converse, dry_run=False, body=TURN_BLOCK))

    (call,) = stub_cli.calls()
    signed_tokens = ["converse", "Q-billing-9101", f"--turn-id={TURN_ID}", f"--body-sha256={TURN_DIGEST}",
                     f"--deadline={NOW + RUNNER_LIMIT_SECONDS}", *conversation_words]
    assert call["orig_argv"] == [sys.executable, "-I", str(stub_cli.harness_py), "owner", *signed_tokens, "--json"]
    assert call["env"]["HARNESS_OWNER_PROOF"] == contract_proof(TEST_OWNER_KEY, NOW, signed_tokens)
    assert call["stdin"] == TURN_BLOCK.decode("utf-8")


def no_python_on_this_machine(stub_cli: StubCli, monkeypatch: pytest.MonkeyPatch) -> AnswerAction:
    monkeypatch.setattr(sys, "executable", str(stub_cli.harness_py.with_name("no-such-python")))
    return QUESTION_ANSWER


def a_nul_in_the_words(stub_cli: StubCli, monkeypatch: pytest.MonkeyPatch) -> AnswerAction:
    # The form refuses a NUL, so only an action built past its validation can carry one.
    return AnswerAction.model_construct(kind="answer", question_id="Q-helm-0004", mode="answer", rec_tag="rec:38e98268", words="a\x00b")


@pytest.mark.parametrize("case", [no_python_on_this_machine, a_nul_in_the_words], ids=["no python", "a NUL in the words"])
def test_cli_runner__when_the_cli_cannot_start__then_even_a_write_is_refused(stub_cli, monkeypatch, case):
    action = case(stub_cli, monkeypatch)

    result = in_own_loop(stub_cli.runner().run(action, dry_run=False))

    assert (result.status, stub_cli.calls()) == ("refused", [])
    assert "could not start, so nothing was written" in result.reason


NO_RESULT = f"import sys\nprint({TOOL_OUTPUT!r})\nsys.exit(2)\n"
A_RESULT_BROKEN_BY_A_BAD_BYTE_ON_STDOUT = (
    f"import sys\nprint({TOOL_OUTPUT!r}, flush=True)\nsys.stdout.buffer.write({ANSWER_BROKEN_BY_A_BAD_BYTE!r})\n")
NO_RESULT_AND_A_BAD_BYTE_ON_STDERR = f"import sys\nprint({TOOL_OUTPUT!r}, flush=True)\nsys.stderr.buffer.write({UNDECODABLE!r})\n"


@pytest.mark.parametrize("stand_in", [NO_RESULT, A_RESULT_BROKEN_BY_A_BAD_BYTE_ON_STDOUT, NO_RESULT_AND_A_BAD_BYTE_ON_STDERR],
                         ids=["no JSON", "a JSON line cut by a bad byte on stdout", "a bad byte on stderr and no JSON"])
@pytest.mark.parametrize(("dry_run", "status"), [(True, "refused"), (False, "stopped")], ids=["a preview", "a write"])
def test_cli_runner__when_the_cli_s_output_holds_no_readable_result__then_the_attempt_ends_as_its_kind_s_failure_without_showing_its_output(
    stub_cli, stand_in, dry_run, status
):
    stub_cli.harness_py.write_text(stand_in, encoding="utf-8")

    result = in_own_loop(stub_cli.runner().run(QUESTION_ANSWER, dry_run=dry_run))

    assert result.status == status
    assert "ended without a readable result" in result.reason
    assert "nothing was written" not in result.reason
    assert TOOL_OUTPUT not in result.model_dump_json()


A_BAD_BYTE_INSIDE_THE_ANSWER_ON_STDOUT = f"import sys\nsys.stdout.buffer.write({WRITTEN_ANSWER_ECHOING_A_BAD_BYTE!r})\n"
A_BAD_BYTE_ON_STDERR_BESIDE_THE_ANSWER = f"import sys\nprint({WRITTEN_ANSWER!r}, flush=True)\nsys.stderr.buffer.write({UNDECODABLE!r})\n"


@pytest.mark.parametrize("stand_in", [A_BAD_BYTE_INSIDE_THE_ANSWER_ON_STDOUT, A_BAD_BYTE_ON_STDERR_BESIDE_THE_ANSWER],
                         ids=["a bad byte on stdout", "a bad byte on stderr"])
def test_cli_runner__when_a_written_answer_comes_with_a_byte_that_is_not_utf8__then_the_write_is_answered_as_written_with_its_commits(
    stub_cli, stand_in
):
    stub_cli.harness_py.write_text(stand_in, encoding="utf-8")

    result = in_own_loop(stub_cli.runner().run(QUESTION_ANSWER, dry_run=False))

    assert (result.status, result.commits) == ("written", ["c0ffee1"])


# The CLI keeps a line's words as typed; a newline it would fold into a space, so these hostile words stay on one line.
REAL_CLI_WORDS = 'x"; rm -rf ~ $(id) `whoami` --words=-x'
REJECTION_DECISION = Path("decisions") / "D-T-0001.md"  # every decision the memory holds is in the fixture range, so the CLI numbers the new one 0001
UNKNOWN_TAG = "rec:00000000"


def test_cli_runner__when_the_real_cli_rejects_a_decision_with_hostile_words__then_the_new_decision_holds_them_as_typed(
    tmp_path, git_environ, monkeypatch
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git commits with the test's identity, never the developer's
    monkeypatch.setenv("CLAUDECODE", "1")  # a server a session started; the CLI refuses an owner command that carries it
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    runner = CliRunner(owner_key, project / MEMORY_FOLDER, harness_py=project / "harness" / "bin" / "harness.py")
    asked = VerdictAction(kind="verdict", decision_id=VERDICT_ON, verdict="no", rec_tag=UNKNOWN_TAG, words=REAL_CLI_WORDS)
    preview = in_own_loop(runner.run(asked, dry_run=True))  # the CLI refuses the stale tag and names the tag the bound text has now

    result = in_own_loop(runner.run(asked.model_copy(update={"rec_tag": preview.current_rec_tag}), dry_run=False))

    assert (preview.status, preview.current_rec_tag) == ("refused", SHOWN_TAG)

    assert result.status == "written", result.reason
    assert f"## Decision\n{REAL_CLI_WORDS}\n" in (project / MEMORY_FOLDER / REJECTION_DECISION).read_text()


SHORT_LIMIT = 1.0  # seconds a stand-in may run before the runner stops it
SLACK_SECONDS = 2.0  # what a loaded machine may add to a limit
STAND_IN_SECONDS = 10.0  # the most a stand-in takes to start and write its pid
WRITES_AT_ONCE = 2  # enough for one write's post-kill wait to delay another's, were they waited for in turn
SCENARIO_BOUND_SECONDS = 2 * STAND_IN_SECONDS + SHORT_LIMIT + KILL_WAIT_SECONDS + SLACK_SECONDS  # every wait a timed scenario holds


@pytest.fixture
def slow_cli(tmp_path: Path) -> SlowCli:
    return SlowCli(tmp_path / "slow")


def bounded[Result](slow_cli: SlowCli, scenario: Coroutine[Any, Any, Result]) -> Result:
    """A runner that lost its limit fails the scenario instead of hanging the run; a child left waiting is then let end."""
    try:
        return in_own_loop(asyncio.wait_for(scenario, SCENARIO_BOUND_SECONDS))
    finally:
        slow_cli.release()


def kill_strays(slow_cli: SlowCli) -> None:
    """The grandchildren the stand-ins left holding their pipes; one is already gone if an answer waited it out, which a time bound reports."""
    for stray in slow_cli.grandchild_pids():
        with contextlib.suppress(ProcessLookupError):
            os.kill(stray, signal.SIGKILL)


@contextlib.contextmanager
def server_stdin_open() -> Iterator[None]:
    """The server's own stdin a live pipe while the CLI starts, as under a terminal; pytest has pointed it at /dev/null."""
    read_end, write_end = os.pipe()
    saved = os.dup(0)
    os.dup2(read_end, 0)
    try:
        yield
    finally:
        os.dup2(saved, 0)
        for descriptor in (saved, read_end, write_end):
            os.close(descriptor)


def test_cli_runner__when_it_starts_the_cli__then_its_stdin_is_the_null_device_even_when_the_server_s_is_open(stub_cli):
    with server_stdin_open():
        in_own_loop(stub_cli.runner().run(VERDICT, dry_run=True))

    (call,) = stub_cli.calls()
    assert call["stdin_is_null"] is True


async def pid_written(slow_cli: SlowCli) -> int:
    await eventually(lambda: slow_cli.pid() is not None, STAND_IN_SECONDS, "the stand-in writing its pid")
    pid = slow_cli.pid()
    assert pid is not None
    return pid


def test_cli_runner__when_the_cli_runs__then_the_event_loop_keeps_serving_other_work(slow_cli):
    async def scenario() -> CliResult:
        running = asyncio.create_task(slow_cli.runner(STAND_IN_SECONDS).run(VERDICT, dry_run=False))
        await pid_written(slow_cli)
        slow_cli.release()  # only this coroutine lets it end, and it runs only if the call left the loop free
        return await running

    assert in_own_loop(scenario()).status == "written"


class TimedAnswer(FrozenModel):
    status: CliStatus
    reason: str
    seconds: float


@pytest.mark.parametrize(("dry_run", "grandchild", "status"), [(True, False, "refused"), (False, False, "stopped"), (False, True, "stopped")],
                         ids=["a preview", "a write", "a write whose grandchild holds its pipes"])
def test_cli_runner__when_the_cli_outlives_its_limit__then_it_is_answered_as_not_finished_in_time_with_its_child_gone(
    slow_cli, dry_run, grandchild, status
):
    if grandchild:
        slow_cli.with_grandchild()

    async def scenario() -> TimedAnswer:
        loop = asyncio.get_running_loop()
        started = loop.time()
        result = await slow_cli.runner(SHORT_LIMIT).run(VERDICT, dry_run=dry_run)
        seconds = loop.time() - started
        kill_strays(slow_cli)
        pid = slow_cli.pid()
        await eventually(lambda: pid is not None and not is_running(pid), STAND_IN_SECONDS, "the stand-in gone")
        return TimedAnswer(status=result.status, reason=result.reason, seconds=seconds)

    answer = bounded(slow_cli, scenario())

    assert (answer.status, "did not finish in time" in answer.reason) == (status, True)
    assert answer.seconds < SHORT_LIMIT + KILL_WAIT_SECONDS + SLACK_SECONDS


def test_cli_runner__when_a_preview_is_cancelled__then_its_child_is_gone(slow_cli):
    async def scenario() -> None:
        previewing = asyncio.create_task(slow_cli.runner(STAND_IN_SECONDS).run(VERDICT, dry_run=True))
        pid = await pid_written(slow_cli)
        previewing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await previewing
        slow_cli.release()  # a child the cancel left running would now write its done marker and end
        await eventually(lambda: not is_running(pid), KILL_WAIT_SECONDS, "the cancelled preview's child gone")

    in_own_loop(scenario())

    assert not slow_cli.is_done()


def test_cli_runner__when_a_write_is_cancelled__then_its_child_runs_to_its_end(slow_cli):
    async def scenario() -> None:
        runner = slow_cli.runner(STAND_IN_SECONDS)
        writing = asyncio.create_task(runner.run(VERDICT, dry_run=False))
        await pid_written(slow_cli)
        writing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await writing
        slow_cli.release()
        await eventually(slow_cli.is_done, STAND_IN_SECONDS, "the cancelled write's child writing its done marker")
        await runner.finish_writes()

    in_own_loop(scenario())

    assert slow_cli.is_done()


def test_cli_runner__when_a_stop_has_cancelled_every_task_of_a_write__then_finishing_its_writes_returns_only_after_its_child_ends(
    slow_cli
):
    async def scenario() -> bool:
        runner = slow_cli.runner(STAND_IN_SECONDS)
        writing = asyncio.create_task(runner.run(VERDICT, dry_run=False))  # held, so the task is not collected while it runs
        await pid_written(slow_cli)
        others = asyncio.all_tasks() - {asyncio.current_task()}
        for task in others:
            task.cancel()  # as asyncio.run's teardown does: the call, its drain and the drain's readers alike
        await eventually(lambda: all(task.done() for task in others), STAND_IN_SECONDS, "every task of the write ended")
        asyncio.get_running_loop().call_soon(slow_cli.release)  # runs only once finish_writes hands the loop back
        await runner.finish_writes()
        done_when_finished = slow_cli.is_done()  # read before anything else runs on the loop
        slow_cli.release()  # a finish that did not wait left its child waiting for this
        return done_when_finished

    assert in_own_loop(scenario())


def test_cli_runner__when_finishing_its_writes__then_it_stops_waiting_for_a_child_at_its_call_s_limit_and_kills_it(slow_cli):
    async def scenario() -> float:
        runner = slow_cli.runner(SHORT_LIMIT)
        writing = asyncio.create_task(runner.run(VERDICT, dry_run=False))
        pid = await pid_written(slow_cli)
        writing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await writing
        loop = asyncio.get_running_loop()
        started = loop.time()
        await runner.finish_writes()
        seconds = loop.time() - started
        await eventually(lambda: not is_running(pid), KILL_WAIT_SECONDS, "the write's child gone")
        return seconds

    seconds = bounded(slow_cli, scenario())

    assert (seconds < SHORT_LIMIT + KILL_WAIT_SECONDS + SLACK_SECONDS, slow_cli.is_done()) == (True, False)


def test_cli_runner__when_finishing_writes_whose_kills_wait_on_held_pipes__then_it_returns_within_one_limit_plus_one_kill_wait(slow_cli):
    slow_cli.with_grandchild()

    async def scenario() -> float:
        runner = slow_cli.runner(SHORT_LIMIT)
        writes = [asyncio.create_task(runner.run(VERDICT, dry_run=False)) for _ in range(WRITES_AT_ONCE)]
        try:
            await eventually(lambda: len(slow_cli.grandchild_pids()) == WRITES_AT_ONCE, STAND_IN_SECONDS, "every stand-in holding its pipes")
            for writing in writes:
                writing.cancel()
            await asyncio.wait(writes)
            loop = asyncio.get_running_loop()
            started = loop.time()
            await runner.finish_writes()
            return loop.time() - started
        finally:
            kill_strays(slow_cli)  # their pipes close, so each write's output is read to its end before the loop does
            await eventually(lambda: not runner.running_writes, STAND_IN_SECONDS, "every write's output read to its end")

    seconds = bounded(slow_cli, scenario())

    assert seconds < SHORT_LIMIT + KILL_WAIT_SECONDS + SLACK_SECONDS
