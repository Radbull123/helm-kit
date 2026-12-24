"""The classifier command, entered by its own door with only the model call scripted: `ask` plays what the Agent SDK
delivers. The live evals are the test that crosses the real boundary."""

import io
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from claude_agent_sdk import ResultError, ResultMessage

from kit.classifier.__main__ import main
from kit.tests.hook_runs import project_layout

REPOSITORY_ROOT = Path(__file__).parents[2]
WORK = {"task": "review the signature guard", "risk_zone": "none", "acceptance": "an unsigned call is refused"}


class Haiku:
    """Stands in for the SDK's `query`: one answer, or a failed run's result and then its error; it keeps what the call got."""

    def __init__(self, model="opus", effort="high", why="It reviews a guard.", error=None):
        self.answer, self.error, self.calls = {"why": why, "model": model, "effort": effort}, error, []

    async def __call__(self, *, prompt, options):
        self.calls.append((os.environ.get("CLAUDE_CONFIG_DIR"), prompt, options))
        yield ResultMessage(
            subtype=self.error or "success", duration_ms=1, duration_api_ms=1, is_error=bool(self.error), num_turns=1,
            session_id="scripted", structured_output=None if self.error else self.answer,
        )
        if self.error:
            raise ResultError(f"error result: {self.error}", data={"subtype": self.error}, exit_code=1)


@pytest.fixture
def run(monkeypatch, capsys, tmp_path):
    """Runs the command: its exit code, its stdout and its stderr."""

    def run_command(haiku, root=tmp_path, **fields):
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps({**WORK, **fields}).encode())))
        return main(["--root", str(root)], ask=haiku), *capsys.readouterr()

    return run_command


@pytest.mark.parametrize(
    ("zone", "chosen", "expected"),
    [
        ("security", ("haiku", "xhigh"), ("opus", "xhigh")),
        ("irreversible-data", ("fable", "low"), ("fable", "high")),
        ("hooks", ("haiku", "low"), ("haiku", "low")),
    ],
)
def test_classifier__when_the_work_is_security_or_irreversible_data__then_it_is_never_below_opus_high(run, zone, chosen, expected):
    exit_code, stdout, _ = run(Haiku(*chosen), risk_zone=zone)

    assert (exit_code, json.loads(stdout)) == (0, dict(zip(("model", "effort"), expected)))


def test_classifier__when_the_model_answers__then_stdout_holds_the_answer_alone_and_stderr_one_line_why(run):
    assert run(Haiku(why="It reviews a guard.\nshop/guard.py holds it.")) == (
        0, '{"model":"opus","effort":"high"}\n', "why: It reviews a guard. shop/guard.py holds it.\n"
    )


def test_classifier__when_the_search_stops_at_its_turn_cap__then_the_answer_is_opus_high_and_stderr_says_so(run):
    exit_code, stdout, stderr = run(Haiku(error="error_max_turns"))

    assert (exit_code, json.loads(stdout)) == (0, {"model": "opus", "effort": "high"})
    assert "cut short at its cap" in stderr


@pytest.mark.parametrize(("haiku", "fault"), [(Haiku(model="opus-5"), "opus-5"), (Haiku(effort="extreme"), "extreme"), (Haiku(error="error_during_execution"), "error_during_execution")])
def test_classifier__when_there_is_no_answer_in_the_shape__then_it_fails_and_prints_none(run, haiku, fault):
    exit_code, stdout, stderr = run(haiku, risk_zone="security")

    assert (exit_code, stdout) == (1, ""), stderr
    assert fault in stderr


@pytest.mark.parametrize("wrong", [{"task": " "}, {"risk_zone": "high"}, {"model": "opus"}])
def test_classifier__when_the_input_is_out_of_shape__then_it_is_refused_naming_the_field_before_any_call(run, wrong):
    haiku = Haiku()

    exit_code, stdout, stderr = run(haiku, **wrong)

    assert (exit_code, stdout, haiku.calls) == (2, "", []), stderr
    assert next(iter(wrong)) in stderr


def test_classifier__when_its_process_is_given_a_wrong_input__then_it_exits_2_with_nothing_on_stdout():
    ran = subprocess.run([sys.executable, "-m", "kit.classifier"], cwd=REPOSITORY_ROOT, input="{}", capture_output=True, text=True)

    assert (ran.returncode, ran.stdout) == (2, ""), ran.stderr


@pytest.mark.parametrize(
    ("first", "expected"),
    [("~/.claude-work", "{home}/.claude-work"), ("~/.claude", None), (None, "{home}/.claude-caller")],
    ids=["another folder", "the default one, left unnamed", "no project file, the caller's own"],
)
def test_classifier__when_the_caller_is_on_another_profile__then_the_call_runs_on_the_projects_first(run, monkeypatch, tmp_path, first, expected):
    home, project = tmp_path / "home", tmp_path / "shop"
    # A login is filed under the profile's path as written, so a folder that is a link must be passed on unresolved.
    (home / "kept-elsewhere").mkdir(parents=True)
    (home / ".claude-work").symlink_to(home / "kept-elsewhere")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home / ".claude-caller"))
    if first:
        project_layout(project, profiles=[first, "~/.claude-spare"])
    (project / "worktree").mkdir(parents=True)
    haiku = Haiku()

    assert run(haiku, root=project / "worktree")[0] == 0

    [(profile, _, _)] = haiku.calls
    assert profile == (expected and expected.format(home=home))


def test_classifier__when_the_model_is_called__then_it_gets_the_work_and_the_rule_and_nothing_else(run, tmp_path):
    haiku = Haiku()

    run(haiku, risk_zone="guards")

    [(_, prompt, options)] = haiku.calls
    assert all(part in prompt for part in (WORK["task"], WORK["acceptance"], "<risk_zone>guards</risk_zone>")), prompt
    assert all(part in options.system_prompt for part in ("# Which model and which effort", "<example>"))
    assert options.output_format["schema"]["required"] == ["why", "model", "effort"]
    assert options.cwd == str(tmp_path) and options.max_turns
    assert (options.setting_sources, options.skills, options.strict_mcp_config) == ([], [], True)
    assert json.loads(options.settings) == {"autoMemoryEnabled": False}
    assert options.extra_args == {"no-session-persistence": None}
    assert options.tools == options.allowed_tools == ["Grep", "Glob", "Read"]


def test_classifier__when_the_project_file_cannot_be_read__then_it_is_refused_before_any_call(run, tmp_path):
    (tmp_path / ".harness").mkdir()
    (tmp_path / ".harness" / "project.json").write_text("{")
    haiku = Haiku()

    exit_code, stdout, stderr = run(haiku)

    assert (exit_code, stdout, haiku.calls) == (2, "", []), stderr
    assert "project.json: not valid JSON" in stderr
