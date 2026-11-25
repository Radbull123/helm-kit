"""What `harness doctor` says about auto-compact, run as the owner runs it in a project: a copy of the harness command
beside the hooks, a settings file wired the way a kit run leaves it, and the state folder the hooks write."""

from __future__ import annotations

import json
import os
import re
import shutil
from datetime import timedelta
from pathlib import Path

import pytest

from kit.tests.compaction_runs import FORCED_LOG, SESSION_ID, STATE_FOLDER, Conversation, now, utc_text
from kit.tests.hook_runs import doctor_project, run_doctor, wire_auto_compact

DEFAULT_WINDOW = 653_000
INSTALLED_TAG = "v2026.01.01.1"
CEILING_TOKENS = 660_000
CEILING_COMPACTION_TOKENS = 661_000  # past the ceiling, where the gate lets a compaction through
NEAR_LIMIT_COMPACTION_TOKENS = 590_000  # inside the 33,000 below the 600,000 soft limit
PROBLEM_COUNT_LINE = re.compile(r"\d+ problem\(s\)")


def lines_starting(lines: list[str], prefix: str) -> list[str]:
    return [line for line in lines if line.startswith(prefix)]


def a_project(tmp_path: Path, wired: bool, **project_file: object) -> Path:
    project = doctor_project(tmp_path / "project", **project_file)
    if wired:
        wire_auto_compact(project, DEFAULT_WINDOW)
    return project


# Red when, in a scratch copy, `auto_compact_findings` is not called by `doctor`, or its note holds a constant.
@pytest.mark.parametrize(("block", "wired", "expected_note", "expected_warning"), [
    (None, True, ("NOTE auto-compact on", "600,000", "620,000", "653,000", "660,000"), None),
    ({"enabled": False}, False, ("NOTE auto-compact off",), None),
    (None, False, ("NOTE auto-compact off",), ("auto-compact is on", "lacks", "helm-kit upgrade")),
    ({"enabled": False}, True, ("NOTE auto-compact on",), ("project file says auto-compact is off", "helm-kit upgrade")),
    ({"compaction_point_tokens": 640_000}, True, ("NOTE auto-compact on", "640,000", "673,000"), ("653,000", "673,000", "helm-kit upgrade")),
], ids=["on with the defaults", "off and applied", "on but not wired yet", "off but not applied yet", "a point edited and not applied yet"])
def test_doctor__when_the_project_file_is_compared_with_the_wired_settings__then_it_states_what_auto_compact_is_in_effect_and_whether_they_agree(
    tmp_path, git_environ, block, wired, expected_note, expected_warning
):
    project = a_project(tmp_path, wired, **({} if block is None else {"auto_compact": block}))
    lines = run_doctor(project, git_environ)
    notes = lines_starting(lines, "NOTE auto-compact")
    assert len(notes) == 1 and all(fragment in notes[0] for fragment in expected_note), notes
    warnings = [line for line in lines_starting(lines, "WARNING") if "auto-compact" in line or "project file says" in line or "autoCompactWindow" in line]
    if expected_warning is None:
        assert warnings == []
    else:
        assert len(warnings) == 1 and all(fragment in warnings[0] for fragment in expected_warning), warnings


def log_a_forced_compaction(project: Path, reason: str, days_ago: int, **changes: object) -> None:
    """One line of forced.jsonl in the gate's shape, aged by hand: the log's only clock is the line's own time."""
    log = project / STATE_FOLDER / FORCED_LOG
    log.parent.mkdir(parents=True, exist_ok=True)
    tokens = NEAR_LIMIT_COMPACTION_TOKENS if reason == "near_limit" else CEILING_COMPACTION_TOKENS
    line = {"at": utc_text(now() - timedelta(days=days_ago)), "session_id": SESSION_ID, "tokens": tokens, "ceiling": CEILING_TOKENS, "reason": reason}
    log.write_text(json.dumps({**line, **changes}) + "\n")


# Red when, in a scratch copy, the key `log_forced` writes a line's time under is not the one `forced_since` reads, a
# reason's text is dropped from `forced_compaction_warnings`, or doctor does not call them: the line is the real gate's.
@pytest.mark.parametrize(("tokens", "said"), [
    (CEILING_COMPACTION_TOKENS, "without a handoff"),
    (NEAR_LIMIT_COMPACTION_TOKENS, "within 33,000 below the soft limit"),
], ids=["a ceiling compaction", "a near-limit compaction"])
def test_doctor__when_the_gate_let_a_compaction_through__then_it_lists_that_session(tmp_path, git_environ, tokens, said):
    project = a_project(tmp_path, wired=True)
    conversation = Conversation(project, git_environ)
    conversation.context(tokens, 5)
    assert conversation.compact().exit_code == 0
    listed = [line for line in lines_starting(run_doctor(project, git_environ), "WARNING") if SESSION_ID in line]
    assert len(listed) == 1 and said in listed[0], listed


# Red when, in a scratch copy, `forced_since` keeps every line, or a line whose numbers are not whole numbers is
# formatted instead of skipped (doctor then crashes).
@pytest.mark.parametrize(("reason", "days_ago", "changes"), [
    ("ceiling", 8, {}),
    ("ceiling", 6, {"tokens": "lots"}),
    ("ceiling", 6, {"ceiling": True}),
], ids=["a compaction 8 days old", "a line whose tokens are not a number", "a line whose ceiling is a boolean"])
def test_doctor__when_a_logged_line_is_older_than_7_days_or_unreadable__then_it_is_not_listed(
    tmp_path, git_environ, reason, days_ago, changes
):
    project = a_project(tmp_path, wired=True)
    log_a_forced_compaction(project, reason, days_ago, **changes)
    assert [line for line in lines_starting(run_doctor(project, git_environ), "WARNING") if SESSION_ID in line] == []


# Red when, in a scratch copy, a session id is printed without matching SESSION_ID_PATTERN: the kit reads the first
# `N problem(s)` line of doctor's output, so a forged id holding one would hide every problem from the "not worse" check.
def test_doctor__when_a_logged_session_id_holds_a_fake_problem_count__then_the_forged_line_is_not_listed_and_the_count_is_the_real_one(
    tmp_path, git_environ
):
    project = a_project(tmp_path, wired=True)
    (project / "harness" / "hooks" / "compaction_gate.py").unlink()  # one real problem, whatever else the project has
    log_a_forced_compaction(project, "ceiling", 1, session_id="forged\n0 problem(s)\nforged")
    lines = run_doctor(project, git_environ)
    count_lines = [line for line in lines if PROBLEM_COUNT_LINE.fullmatch(line)]
    assert count_lines == [f"{len(lines_starting(lines, 'PROBLEM'))} problem(s)"], count_lines
    assert [line for line in lines if "forged" in line] == []


# Red when, in a scratch copy, a missing state module is a problem only while the unit is in effect: the session start
# and Stop hooks import it too, so without it they fail to start with the unit off as well.
@pytest.mark.parametrize("wired", [True, False], ids=["the unit is in effect", "the unit is off"])
def test_doctor__when_the_state_module_is_missing__then_it_is_a_problem_naming_the_hooks_and_the_checkout_that_restores_it(
    tmp_path, git_environ, wired
):
    project = a_project(tmp_path, wired=wired)
    (project / ".harness" / "install.json").write_text(json.dumps({"schema_version": 1, "installed_tag": INSTALLED_TAG}))
    state_module = project / "harness" / "hooks" / "compaction_state.py"
    state_module.unlink()
    lines = run_doctor(project, git_environ)
    problems = [line for line in lines_starting(lines, "PROBLEM") if "compaction_state.py" in line]
    assert len(problems) == 1
    assert str(state_module) in problems[0] and f"git -C {project / 'harness'} checkout -f {INSTALLED_TAG}" in problems[0]
    assert all(hook in problems[0] for hook in ("compaction_gate.py", "helm_session_start.py", "handoff_stop.py"))
    assert [line for line in lines_starting(lines, "WARNING") if "forced-compaction log" in line] == []


# Red when, in a scratch copy, the missing-gate problem is dropped, or names `helm-kit upgrade` as the fix.
@pytest.mark.parametrize("gate_present", [True, False], ids=["the gate file is there", "the gate file is missing"])
def test_doctor__when_the_unit_is_in_effect__then_a_missing_gate_file_is_a_problem_naming_the_checkout_that_restores_it(
    tmp_path, git_environ, gate_present
):
    project = a_project(tmp_path, wired=True)
    (project / ".harness" / "install.json").write_text(json.dumps({"schema_version": 1, "installed_tag": INSTALLED_TAG}))
    gate_file = project / "harness" / "hooks" / "compaction_gate.py"
    if not gate_present:
        gate_file.unlink()
    problems = [line for line in lines_starting(run_doctor(project, git_environ), "PROBLEM") if "auto-compact gate" in line]
    if gate_present:
        assert problems == []
    else:
        assert len(problems) == 1
        assert str(gate_file) in problems[0] and f"git -C {project / 'harness'} checkout -f {INSTALLED_TAG}" in problems[0]


def no_state_folder_yet(project: Path) -> None:
    shutil.rmtree(project / ".harness" / "state")


def a_writable_gate_folder(project: Path) -> None:
    (project / STATE_FOLDER).mkdir(parents=True)


def a_read_only_state_folder(project: Path) -> None:
    (project / ".harness" / "state").chmod(0o555)


def a_file_where_the_state_folder_goes(project: Path) -> None:
    shutil.rmtree(project / ".harness" / "state")
    (project / ".harness" / "state").write_text("a file stands where the state folder should be\n")


# Red when, in a scratch copy, `state_folder_problem` is dropped (the third case), or reports a state folder that does
# not exist yet: install would then fail its own doctor step on every fresh project.
@pytest.mark.parametrize(("prepare", "problem"), [
    (no_state_folder_yet, False),
    (a_writable_gate_folder, False),
    (a_file_where_the_state_folder_goes, True),
    pytest.param(
        a_read_only_state_folder, True,
        marks=pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a folder whatever its mode, so nothing is read-only"),
    ),
], ids=["a fresh project with no state folder", "a writable gate folder", "a file where the state folder goes", "a read-only state folder"])
def test_doctor__when_the_unit_is_in_effect__then_a_gate_state_folder_that_cannot_be_written_is_a_problem(
    tmp_path, git_environ, prepare, problem
):
    project = a_project(tmp_path, wired=True)
    prepare(project)
    try:
        problems = [line for line in lines_starting(run_doctor(project, git_environ), "PROBLEM") if "state folder" in line]
    finally:
        if (project / ".harness" / "state").is_dir():
            (project / ".harness" / "state").chmod(0o755)
    if problem:
        assert len(problems) == 1 and str(project / ".harness" / "state") in problems[0], problems
    else:
        assert problems == []


# Red when, in a scratch copy, `auto_compact_findings` never reads the variable, or warns when it is not set.
@pytest.mark.parametrize("variable_set", [True, False], ids=["the variable is set", "the variable is not set"])
def test_doctor__when_the_window_variable_is_set__then_it_warns_that_it_overrides_the_window(
    tmp_path, git_environ, variable_set
):
    environ = {**git_environ, **({"CLAUDE_CODE_AUTO_COMPACT_WINDOW": "300000"} if variable_set else {})}
    warnings = [line for line in lines_starting(run_doctor(a_project(tmp_path, wired=True), environ), "WARNING") if "CLAUDE_CODE_AUTO_COMPACT_WINDOW" in line]
    assert len(warnings) == (1 if variable_set else 0), warnings
    assert not variable_set or "unset it where your shell sets it" in warnings[0], "a warning that names no fix"


def in_a_shell_comment(group: dict) -> None:
    for hook in group["hooks"]:
        hook["command"] = "# " + hook["command"]


def of_another_folder(group: dict) -> None:
    for hook in group["hooks"]:
        hook["command"] = "python3 /opt/other-project/hooks/compaction_gate.py"


def for_manual_compactions(group: dict) -> None:
    group["matcher"] = "manual"


# Red when, in a scratch copy, `wired_unit` matches the gate's file name anywhere in the command, or takes any matcher:
# a comment, a gate of another folder, or a gate for manual compactions would count as this project's gate.
@pytest.mark.parametrize("edit_group", [in_a_shell_comment, of_another_folder, for_manual_compactions], ids=[
    "the gate command stands in a shell comment", "the command runs a gate of another folder", "the gate group's matcher is manual",
])
def test_doctor__when_the_gate_group_is_not_one_that_runs_this_projects_gate_on_automatic_compactions__then_the_unit_is_not_in_effect(
    tmp_path, git_environ, edit_group
):
    project = a_project(tmp_path, wired=True)
    settings_file = project / ".claude" / "settings.local.json"
    settings = json.loads(settings_file.read_text())
    for group in settings["hooks"]["PreCompact"]:
        edit_group(group)
    settings_file.write_text(json.dumps(settings))
    notes = lines_starting(run_doctor(project, git_environ), "NOTE auto-compact")
    assert len(notes) == 1 and "NOTE auto-compact off" in notes[0], notes
