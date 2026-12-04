"""The owner CLI as an owner write reaches it: the API's RelayRunner hands the call to the host's OwnerRelay over a real calls
folder, as the container hands it to `harness web`. Against a stand-in harness.py: how the CLI is started, what environment it
gets, the proof it carries, and what an attempt ends as when the CLI cannot start or does not answer; then once against the real CLI."""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
import sys
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import CLI_PROOF_CONTRACT_LABEL, MEMORY_FOLDER, TEST_OWNER_KEY, control_plane_project
from control_plane.tests.owner_memory import OWNER_MEMORY_FILES, SHOWN_TAG, VERDICT_ON
from harness_control_plane.owner.forms import AnswerAction, OwnerAction, VerdictAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.relay import RELAY_POLL_SECONDS, OwnerRelay, RelayRunner
from harness_control_plane.owner.runner import CliResult

STUB_CLI = Path(__file__).with_name("stub_cli.py")
# A shell would run, split or expand each of these; the CLI must get them as one word, as typed.
HOSTILE_WORDS = 'x"; rm -rf ~ $(id)\n`whoami` --words=-x'
NOW = 1_762_700_000
CLI_ENVIRONMENT_NAMES = {"PATH", "HOME", "LANG", "HARNESS_MEMORY_ROOT", "HARNESS_JOB", "HARNESS_OWNER_PROOF"}
MACOS_ADDED_NAMES = {"__CF_USER_TEXT_ENCODING"}  # set by macOS in every process it starts
TOOL_OUTPUT = "Traceback: boom"
QUESTION_ANSWER = AnswerAction(kind="answer", question_id="Q-helm-0004", mode="answer", rec_tag="rec:38e98268", words=HOSTILE_WORDS)
VERDICT = VerdictAction(kind="verdict", decision_id="D-CTO-0004", verdict="no", rec_tag="rec:ac1fee99", words="Use 9000")
STACK = "helm-cp-0123456789ab"
JOIN_SECONDS = 5.0  # far above one turn of the relay


def contract_proof(key_text: str, timestamp: int, signed_tokens: list[str]) -> str:
    cli_key = hmac.new(key_text.encode("utf-8"), CLI_PROOF_CONTRACT_LABEL, hashlib.sha256).digest()
    canonical = json.dumps([timestamp, signed_tokens], ensure_ascii=True, separators=(",", ":")).encode("ascii")
    return f"v1.{timestamp}.{hmac.new(cli_key, canonical, hashlib.sha256).hexdigest()}"


class RelayedRunner:
    """The API's half and the host's half of an owner write on one real calls folder, the host serving in a thread as
    `harness web` serves while its stack runs; `close` stops serving and lets the folder go."""

    def __init__(self, state: Path, memory: Path, harness_py: Path, clock: Callable[[], float]) -> None:
        state.mkdir(parents=True, exist_ok=True)
        calls = state / "control-pane" / "owner-calls" / STACK
        self.relay = OwnerRelay(state, calls, memory, harness_py)
        self.relay.clear()
        owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
        assert owner_key is not None
        self.api = RelayRunner(owner_key, calls, STACK, clock=clock)
        self.stopping = threading.Event()
        self.serving = threading.Thread(target=self._serve, daemon=True)
        self.serving.start()

    def _serve(self) -> None:
        while not self.stopping.wait(RELAY_POLL_SECONDS):
            self.relay.beat()
            self.relay.serve_once()

    def run(self, action: OwnerAction, dry_run: bool) -> CliResult:
        return self.api.run(action, dry_run)

    def close(self) -> None:
        self.stopping.set()
        self.serving.join(JOIN_SECONDS)
        self.relay.close()


class StubCli:
    """A folder holding the stand-in harness.py, the memory it is pointed at, and the calls it recorded."""

    def __init__(self, folder: Path) -> None:
        self.harness_py = folder / "harness.py"
        shutil.copyfile(STUB_CLI, self.harness_py)
        self.memory = folder / "memory"
        self.memory.mkdir()
        self.calls_file = folder / "calls.jsonl"
        self.relayed = RelayedRunner(folder / "state", self.memory, self.harness_py, clock=lambda: NOW)

    def runner(self) -> RelayedRunner:
        return self.relayed

    def calls(self) -> list[dict[str, object]]:
        if not self.calls_file.exists():
            return []
        return [json.loads(line) for line in self.calls_file.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def stub_cli(tmp_path: Path) -> Iterator[StubCli]:
    made = StubCli(tmp_path)
    yield made
    made.relayed.close()


@pytest.mark.parametrize(("dry_run", "flags"), [(True, ["--json", "--dry-run"]), (False, ["--json"])], ids=["a preview", "a write"])
def test_cli_runner__when_it_starts_the_cli__then_python_runs_isolated_on_the_fixed_script_with_the_words_as_one_token(
    stub_cli, dry_run, flags
):
    stub_cli.runner().run(QUESTION_ANSWER, dry_run=dry_run)

    (call,) = stub_cli.calls()
    assert call["orig_argv"] == [sys.executable, "-I", str(stub_cli.harness_py), "owner", "answer", "Q-helm-0004", "--mode=answer",
                                 "--rec-tag=rec:38e98268", f"--words={HOSTILE_WORDS}", *flags]
    assert call["isolated"] == 1


def test_cli_runner__when_the_server_holds_the_owner_key__then_the_cli_gets_a_fresh_environment_without_it(stub_cli, monkeypatch):
    monkeypatch.setenv(KEY_NAME, TEST_OWNER_KEY)
    monkeypatch.setenv("SOME_SERVER_VARIABLE", "from the server's environment")

    stub_cli.runner().run(VERDICT, dry_run=True)

    (call,) = stub_cli.calls()
    environment = call["env"]
    assert set(environment) - MACOS_ADDED_NAMES == CLI_ENVIRONMENT_NAMES
    assert (environment["HARNESS_MEMORY_ROOT"], environment["HARNESS_JOB"]) == (str(stub_cli.memory), "control-pane")
    assert TEST_OWNER_KEY not in json.dumps(environment)


def test_cli_runner__when_it_signs_a_call__then_the_proof_is_the_one_the_cli_contract_computes(stub_cli):
    stub_cli.runner().run(VERDICT, dry_run=True)

    (call,) = stub_cli.calls()
    # Every word but --json is signed, --dry-run included, so a preview's proof cannot run a write.
    signed_tokens = ["verdict", "D-CTO-0004", "--verdict=no", "--rec-tag=rec:ac1fee99", "--words=Use 9000", "--dry-run"]
    assert call["env"]["HARNESS_OWNER_PROOF"] == contract_proof(TEST_OWNER_KEY, NOW, signed_tokens)


def no_python_on_this_machine(stub_cli: StubCli, monkeypatch: pytest.MonkeyPatch) -> AnswerAction:
    monkeypatch.setattr(sys, "executable", str(stub_cli.harness_py.with_name("no-such-python")))
    return QUESTION_ANSWER


def a_nul_in_the_words(stub_cli: StubCli, monkeypatch: pytest.MonkeyPatch) -> AnswerAction:
    # The form refuses a NUL, so only an action built past its validation can carry one.
    return AnswerAction.model_construct(kind="answer", question_id="Q-helm-0004", mode="answer", rec_tag="rec:38e98268", words="a\x00b")


@pytest.mark.parametrize("case", [no_python_on_this_machine, a_nul_in_the_words], ids=["no python", "a NUL in the words"])
def test_cli_runner__when_the_cli_cannot_start__then_even_a_write_is_refused(stub_cli, monkeypatch, case):
    action = case(stub_cli, monkeypatch)

    result = stub_cli.runner().run(action, dry_run=False)

    assert (result.status, stub_cli.calls()) == ("refused", [])
    assert "could not start, so nothing was written" in result.reason


@pytest.mark.parametrize(("dry_run", "status"), [(True, "refused"), (False, "stopped")], ids=["a preview", "a write"])
def test_cli_runner__when_the_cli_answers_no_json__then_the_attempt_ends_without_showing_its_output(stub_cli, dry_run, status):
    stub_cli.harness_py.write_text(f"import sys\nprint({TOOL_OUTPUT!r})\nsys.exit(2)\n", encoding="utf-8")

    result = stub_cli.runner().run(QUESTION_ANSWER, dry_run=dry_run)

    assert result.status == status
    assert "exit 2" in result.reason
    assert TOOL_OUTPUT not in result.model_dump_json()


# The CLI keeps a line's words as typed; a newline it would fold into a space, so these hostile words stay on one line.
REAL_CLI_WORDS = 'x"; rm -rf ~ $(id) `whoami` --words=-x'
REJECTION_DECISION = Path("decisions") / "D-T-0001.md"  # every decision the memory holds is in the fixture range, so the CLI numbers the new one 0001
UNKNOWN_TAG = "rec:00000000"


def test_cli_runner__when_the_real_cli_rejects_a_decision_with_hostile_words__then_the_new_decision_holds_them_as_typed(
    tmp_path, git_environ, monkeypatch, request
):
    project = control_plane_project(tmp_path, git_environ, memory_files=OWNER_MEMORY_FILES)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git commits with the test's identity, never the developer's
    runner = RelayedRunner(project / ".harness" / "state", project / MEMORY_FOLDER, project / "harness" / "bin" / "harness.py",
                           clock=time.time)
    request.addfinalizer(runner.close)
    asked = VerdictAction(kind="verdict", decision_id=VERDICT_ON, verdict="no", rec_tag=UNKNOWN_TAG, words=REAL_CLI_WORDS)
    preview = runner.run(asked, dry_run=True)  # the CLI refuses the stale tag and names the tag the bound text has now

    result = runner.run(asked.model_copy(update={"rec_tag": preview.current_rec_tag}), dry_run=False)

    assert (preview.status, preview.current_rec_tag) == ("refused", SHOWN_TAG)

    assert result.status == "written", result.reason
    assert f"## Decision\n{REAL_CLI_WORDS}\n" in (project / MEMORY_FOLDER / REJECTION_DECISION).read_text()
