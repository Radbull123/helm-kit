"""The CLI runner against a stand-in harness.py: how the CLI is started, what environment it gets, the proof it carries,
and what an attempt ends as when the CLI cannot start or does not answer."""

from __future__ import annotations

import hashlib
import hmac
import json
import shutil
import sys
from pathlib import Path

import pytest

from control_plane.tests.control_plane_runs import CLI_PROOF_CONTRACT_LABEL, MEMORY_FOLDER, TEST_OWNER_KEY, control_plane_project
from control_plane.tests.read_memory import READ_MEMORY_FILES
from harness_control_plane.owner.forms import AnswerAction, VerdictAction
from harness_control_plane.owner.keys import KEY_NAME, OwnerKey
from harness_control_plane.owner.runner import CliRunner

STUB_CLI = Path(__file__).with_name("stub_cli.py")
# A shell would run, split or expand each of these; the CLI must get them as one word, as typed.
HOSTILE_WORDS = 'x"; rm -rf ~ $(id)\n`whoami` --words=-x'
NOW = 1_762_700_000
CLI_ENVIRONMENT_NAMES = {"PATH", "HOME", "LANG", "HARNESS_MEMORY_ROOT", "HARNESS_JOB", "HARNESS_OWNER_PROOF"}
MACOS_ADDED_NAMES = {"__CF_USER_TEXT_ENCODING"}  # set by macOS in every process it starts
TOOL_OUTPUT = "Traceback: boom"
QUESTION_ANSWER = AnswerAction(kind="answer", question_id="Q-helm-0004", mode="answer", rec_tag="rec:38e98268", words=HOSTILE_WORDS)
VERDICT = VerdictAction(kind="verdict", decision_id="D-CTO-0004", verdict="no", rec_tag="rec:ac1fee99", words="Use 9000")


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
    signed_tokens = ["verdict", "D-CTO-0004", "--verdict=no", "--rec-tag=rec:ac1fee99", "--words=Use 9000"]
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
# D-CTO-0007 waits in read_memory.py's open digest; a category lets the CLI record a rejection of it.
VERDICT_MEMORY = {**READ_MEMORY_FILES, "decisions/D-CTO-0007.md": READ_MEMORY_FILES["decisions/D-CTO-0007.md"].replace(
    "decided_by: default:policy", "decided_by: default:policy\ncategory: product")}
REJECTION_DECISION = Path("decisions") / "D-T-0002.md"  # the memory holds D-T-0001 only, so the CLI numbers the new one 0002
UNKNOWN_TAG = "rec:00000000"


def test_cli_runner__when_the_real_cli_rejects_a_decision_with_hostile_words__then_the_new_decision_holds_them_as_typed(
    tmp_path, git_environ, monkeypatch
):
    project = control_plane_project(tmp_path, git_environ, memory_files=VERDICT_MEMORY)
    (project / ".env").write_text(f"{KEY_NAME}={TEST_OWNER_KEY}\n")  # harness owner reads the key from the project's .env alone
    monkeypatch.setenv("HOME", git_environ["HOME"])  # the CLI's git commits with the test's identity, never the developer's
    owner_key = OwnerKey.from_text(TEST_OWNER_KEY)
    assert owner_key is not None
    runner = CliRunner(owner_key, project / MEMORY_FOLDER, harness_py=project / "harness" / "bin" / "harness.py")
    asked = VerdictAction(kind="verdict", decision_id="D-CTO-0007", verdict="no", rec_tag=UNKNOWN_TAG, words=REAL_CLI_WORDS)
    current_tag = runner.run(asked, dry_run=True).current_rec_tag  # the CLI names the tag the bound text has now

    result = runner.run(asked.model_copy(update={"rec_tag": current_tag}), dry_run=False)

    assert result.status == "written", result.reason
    assert f"## Decision\n{REAL_CLI_WORDS}\n" in (project / MEMORY_FOLDER / REJECTION_DECISION).read_text()
