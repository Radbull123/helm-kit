"""The guard's refusals, pinned through the one door Claude Code uses: a guard that stops refusing still exits 0
and allows the call, so only a test that sends it real tool calls notices.

`role_guard.py` has no entry point of its own and loads inside `memory_guard.py`, the PreToolUse hook Claude Code runs.
Its rules are therefore tested through that door.
"""

import shlex
import shutil

import pytest

from kit.tests.hook_runs import (
    DEFAULT_STATE_FOLDER,
    HELM_AGENT,
    HELM_SESSION_ID,
    LEAD_AGENT,
    MEMORY_FOLDER,
    ROLE_FILE_NAME,
    denial,
    installed_project,
    main_agent_fields,
    project_layout,
    run_hook,
    template_entries,
    tool_call,
)

GUARD_HOOK = "memory_guard.py"
HELM_ONLY_COMMAND = "harness answer Q-billing-0001 --answer x"
GUARD_MATCHER = "Write|Edit|MultiEdit|NotebookEdit|Bash"
STATE_FOLDER = "helm-state"
TEAM_ROLE = "team:billing"
NUL_BYTE = "\0"
UNPAIRED_SURROGATE = "\ud800"
# U+DC80 to U+DCFF is how Python holds a byte it could not decode, so a path can hold it, unlike U+D800.
ESCAPED_BYTE = "\udc80"
# Each but `typed plainly` runs `{command}` where reading the top-level words alone would miss it; the guard must judge
# what will run. A command filled in must hold no single quote and no double quote: the wrappers quote it by hand.
SHELL_WRAPPERS = {
    "typed plainly": "{command}",
    "sh -c": "sh -c '{command}'",
    "bash -c": "bash -c '{command}'",
    "eval": "eval '{command}'",
    "env -S": "env -S '{command}'",
    "heredoc": "bash <<EOF\n{command}\nEOF",
    "pipe into sh": "echo '{command}' | sh",
    # Each substitution on a line is read, and a body ends at its own ")", not at the first one.
    "command substitution in double quotes": 'echo "$(date)" "$(echo $(date) && {command})"',
    "backticks in double quotes": 'echo "`{command}`"',
    "process substitution": "cat <({command})",
    "output process substitution": "echo x > >({command})",
}
# Innermost first: the three levels the guard reads.
NESTING_SHELLS = ("bash -c", "sh -c", "eval")


def bash(project, command, **who):
    return tool_call(project, "Bash", {"command": command}, **who)


def write(project, path, **who):
    return tool_call(project, "Write", {"file_path": str(path), "content": "x"}, **who)


# Red when, in a scratch copy, R5 is deleted: all 13 refused cases. Each R13 form on its own (`sed w`, `find -delete`,
# `find -exec rm`, and each of the eight names in `EXTRA_OPERAND_WRITERS`) turns exactly its own case red.
@pytest.mark.parametrize(("tool_name", "tool_input", "denied"), [
    ("Write", {"file_path": "{project}/.harness/project.json", "content": "x"}, True),
    ("Write", {"file_path": "{project}/.harness/state/notes.md", "content": "x"}, True),
    ("Bash", {"command": "sed -n 'w .harness/copy' README.md"}, True),
    ("Bash", {"command": "find .harness -name '*.json' -delete"}, True),
    ("Bash", {"command": "find .harness -type f -exec rm {} +"}, True),
    ("Bash", {"command": "chmod 600 .harness/project.json"}, True),
    ("Bash", {"command": "chown anna .harness/project.json"}, True),
    ("Bash", {"command": "chgrp staff .harness/project.json"}, True),
    ("Bash", {"command": "chflags uchg .harness/project.json"}, True),
    ("Bash", {"command": "touch .harness/stamp"}, True),
    ("Bash", {"command": "mkdir .harness/extra"}, True),
    ("Bash", {"command": "rmdir .harness/state"}, True),
    ("Bash", {"command": "unlink .harness/project.json"}, True),
    ("Write", {"file_path": "{project}/notes.md", "content": "x"}, False),
], ids=["write tool", "beside the role file", "sed w", "find delete", "find exec rm", "chmod", "chown", "chgrp", "chflags", "touch",
        "mkdir", "rmdir", "unlink", "outside the folder"])
def test_write__when_it_lands_in_a_control_folder__then_denied(hook_project, git_environ, tool_name, tool_input, denied):
    filled = {key: value.replace("{project}", str(hook_project)) for key, value in tool_input.items()}
    reason = denial(run_hook(hook_project, GUARD_HOOK, tool_call(hook_project, tool_name, filled), git_environ))
    assert (reason is not None) is denied
    assert not denied or "only helm-kit and the lead write it" in reason


# Red when, in a scratch copy, R6 is deleted: the 3 refused cases. `own_module`'s Helm-sub-agent branch deleted turns
# the `Helm sub-agent, other module` case red.
@pytest.mark.parametrize(("memory_path", "who", "own_module"), [
    ("modules/billing/notes.md", {"role": TEAM_ROLE}, None),
    ("modules/ops/notes.md", {"role": TEAM_ROLE}, "modules/billing/"),
    ("principles.md", {"role": TEAM_ROLE}, "modules/billing/"),
    ("modules/helm/notes.md", {"agent_id": "a1"}, None),
    ("modules/billing/notes.md", {"agent_id": "a1"}, "modules/helm/"),
], ids=["team, own module", "team, other module", "team, memory root", "Helm sub-agent, helm", "Helm sub-agent, other module"])
def test_bound_write__when_outside_the_sessions_own_module__then_denied_naming_it(hook_project, git_environ, memory_path, who, own_module):
    environ = {**git_environ, **({"HARNESS_ROLE": who["role"]} if "role" in who else {})}
    session = {"session_id": HELM_SESSION_ID, "agent_id": who["agent_id"]} if "agent_id" in who else {}
    call = write(hook_project, hook_project / MEMORY_FOLDER / memory_path, **session)
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, environ))
    assert (reason is not None) is (own_module is not None)
    assert own_module is None or own_module in reason


# Red when, in a scratch copy, R1 is deleted (the 5 refused cases), or when `harness_calls` or the `harness-web` loop of
# `owner_only_call` reads only the command itself (the wrapped case of each).
@pytest.mark.parametrize(("command", "named_call"), [
    ("harness owner approve Q-billing-0001", "harness owner"),
    ("sh -c 'harness owner approve Q-billing-0001'", "harness owner"),
    ("harness web unlock", "harness web unlock"),
    ("harness-web unlock", "harness web unlock"),
    ("sh -c 'harness-web unlock'", "harness web unlock"),
    ("harness status helm", None),
], ids=["harness owner", "harness owner, sh -c", "harness web unlock", "harness-web unlock", "harness-web unlock, sh -c",
        "any other harness call"])
def test_owner_only_call__when_even_helms_main_thread_runs_it__then_denied_naming_the_call(hook_project, git_environ, command, named_call):
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command, session_id=HELM_SESSION_ID), git_environ))
    assert (reason is not None) is (named_call is not None)
    assert named_call is None or named_call in reason


# Red when, in a scratch copy, R2 is deleted: the 2 refused cases.
@pytest.mark.parametrize(("session_id", "agent_id", "role", "denied"), [
    ("s1", None, TEAM_ROLE, True),
    (HELM_SESSION_ID, "a1", None, True),
    (HELM_SESSION_ID, None, None, False),
], ids=["a team session", "a sub-agent of Helm", "Helm's main thread"])
def test_helm_only_command__when_not_run_by_helms_main_thread__then_denied_naming_harness_ask(hook_project, git_environ, session_id, agent_id, role, denied):
    environ = {**git_environ, **({"HARNESS_ROLE": role} if role else {})}
    call = bash(hook_project, HELM_ONLY_COMMAND, session_id=session_id, agent_id=agent_id)
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, environ))
    assert (reason is not None) is denied
    assert not denied or "harness ask" in reason


# Red when `decide` returns to the Helm-only list (the lead's case), or a name leaves that list (its own case).
@pytest.mark.parametrize(("command", "session_id", "agent_type", "denied"), [
    ("harness decide billing --statement x", "s1", None, False),
    ("harness decide billing --statement x", HELM_SESSION_ID, "helm:helm", False),
    ("harness answer Q-billing-0001 --answer x", "s1", None, True),
    ("harness claim Q-billing-0001", "s1", None, True),
    ("harness escalate billing --question Q-billing-0001", "s1", None, True),
    ("harness recategorise D-T-0001 --category process", "s1", None, True),
    ("harness verdict D-CTO-0001 ok", "s1", None, True),
    ("harness digest build", "s1", None, True),
], ids=["a lead decides", "Helm decides", "answer", "claim", "escalate", "recategorise", "verdict", "digest"])
def test_record_command__when_a_main_session_runs_it__then_a_lead_gets_decide_alone(hook_project, git_environ, command, session_id, agent_type, denied):
    call = bash(hook_project, command, session_id=session_id)
    if agent_type:
        call["agent_type"] = agent_type
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or "only Helm's main thread" in reason


# Red when the `agent_id` check on `decide` is deleted: both.
@pytest.mark.parametrize("session_id", ["s1", HELM_SESSION_ID], ids=["a lead's sub-agent", "Helm's sub-agent"])
def test_decide__when_a_sub_agent_runs_it__then_denied_naming_the_lead(hook_project, git_environ, session_id):
    call = bash(hook_project, "harness decide billing --statement x", session_id=session_id, agent_id="a1")
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))
    assert reason is not None and "Report the decision to your lead" in reason


# The one test over every wrapper: each rule that unwraps a command reads them through the same `nested_shell_commands`.
# Red when, in a scratch copy, `harness_calls` reads only the command itself: the 10 refused cases not typed plainly.
# Reading no substitution body turns the last four of them red.
@pytest.mark.parametrize(("command", "session_id", "role", "denied"), [
    *((wrapper.format(command=HELM_ONLY_COMMAND), "s1", TEAM_ROLE, True) for wrapper in SHELL_WRAPPERS.values()),
    (f"sh -c '{HELM_ONLY_COMMAND}'", HELM_SESSION_ID, None, False),
    (f"eval 'echo {HELM_ONLY_COMMAND}'", "s1", TEAM_ROLE, False),
], ids=[*SHELL_WRAPPERS, "Helm's main thread", "the words echoed"])
def test_helm_only_command__when_handed_to_another_shell__then_judged_as_if_typed(hook_project, git_environ, command, session_id, role, denied):
    environ = {**git_environ, **({"HARNESS_ROLE": role} if role else {})}
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command, session_id=session_id), environ))
    assert (reason is not None) is denied
    assert not denied or "harness ask" in reason


# Red when, in a scratch copy, NESTED_COMMAND_DEPTH is below 3.
def test_helm_only_command__when_nested_three_shells_deep__then_denied(hook_project, git_environ):
    command = HELM_ONLY_COMMAND
    for shell in NESTING_SHELLS:
        command = f"{shell} {shlex.quote(command)}"
    environ = {**git_environ, "HARNESS_ROLE": TEAM_ROLE}
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command), environ))
    assert reason is not None and "harness ask" in reason


# Red when, in a scratch copy, the substitution reading ignores quotes: the first four cases. Reading <(…) inside "…"
# turns the `process substitution in double quotes` case red, and keeping heredoc bodies turns the last case red.
@pytest.mark.parametrize("command", [
    f'echo "\\$({HELM_ONLY_COMMAND})"',
    f"echo '`{HELM_ONLY_COMMAND}`'",
    f'echo "<({HELM_ONLY_COMMAND})"',
    f"""git commit -m 'fix: echo "$({HELM_ONLY_COMMAND})" is refused'""",
    f"git commit -m \"$(cat <<'EOF'\nfix: `{HELM_ONLY_COMMAND}` is refused\nEOF\n)\"",
], ids=["an escaped dollar", "backticks in single quotes", "process substitution in double quotes",
        "a commit message quoting it", "a commit message from a quoted heredoc"])
def test_command_substitution__when_the_shell_would_not_expand_it__then_not_refused(hook_project, git_environ, command):
    environ = {**git_environ, "HARNESS_ROLE": TEAM_ROLE}
    assert run_hook(hook_project, GUARD_HOOK, bash(hook_project, command), environ).output == {}


# Red when, in a scratch copy, `bash_write_targets` reads only the command itself, not `nested_shell_commands`: the four
# wrapped cases, one for each way a wrapper is read: a shell's string, its stdin, a substitution, backticks. Run from
# Helm's main thread, bound by no module.
@pytest.mark.parametrize(("command", "named_command"), [
    (f"echo x > {MEMORY_FOLDER}/modules/billing/qa.md", "harness qa"),
    (f"echo x > {MEMORY_FOLDER}/modules/billing/evidence/EV-0001.md", "harness evidence"),
    (f"echo x > {MEMORY_FOLDER}/modules/billing/roadmap.json", "harness feature"),
    (f"echo x > {MEMORY_FOLDER}/decisions/D-T-9001.md", "harness decide"),
    (f"sh -c 'echo x > {MEMORY_FOLDER}/decisions/D-T-9001.md'", "harness decide"),
    (f"bash <<EOF\necho x > {MEMORY_FOLDER}/decisions/D-T-9001.md\nEOF", "harness decide"),
    (f'echo "$(echo x > {MEMORY_FOLDER}/decisions/D-T-9001.md)"', "harness decide"),
    (f'echo "`echo x > {MEMORY_FOLDER}/decisions/D-T-9001.md`"', "harness decide"),
    (f"echo x > {MEMORY_FOLDER}/modules/billing/notes.md", None),
], ids=["a qa.md", "a record in a module's folder", "the roadmap", "a decision", "a decision, sh -c", "a decision, heredoc", "a decision, command substitution",
        "a decision, backticks", "a note beside the records"])
def test_memory_record_write__when_a_command_makes_it__then_denied_naming_the_command(hook_project, git_environ, command, named_command):
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command, session_id=HELM_SESSION_ID), git_environ))
    assert (reason is not None) is (named_command is not None)
    assert named_command is None or named_command in reason


# Red when, in a scratch copy, `segment_write_targets` loses the branch that reads the program, or `tee` leaves
# `OPERAND_WRITERS`: its own case. The copy out of the memory only reads the record.
@pytest.mark.parametrize(("command", "denied"), [
    ("rm {record}", True),
    ("echo x | tee {record}", True),
    ("sed -i '' 's/a/b/' {record}", True),
    ("cp notes.md {record}", True),
    ("mv {record} notes.md", True),
    ("dd if=notes.md of={record}", True),
    ("cp {record} notes.md", False),
], ids=["rm", "tee", "sed -i", "cp", "mv", "dd", "cp out of the memory"])
def test_memory_record__when_a_program_would_change_it__then_denied_naming_the_command(hook_project, git_environ, command, denied):
    record = hook_project / MEMORY_FOLDER / "decisions" / "D-T-9001.md"
    record.parent.mkdir()
    record.write_text("a decision\n")
    call = bash(hook_project, command.format(record=record), session_id=HELM_SESSION_ID)
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or "harness decide" in reason


# Observed in a scratch copy: resolving a path that holds either character raised, and the guard's last-resort handler
# then let the whole call through, a Helm-only command in it included. Red when the refusal is deleted, and the
# `an escaped byte` case turns red when the refusal reaches the whole surrogate range.
@pytest.mark.parametrize(("character", "named"), [
    (NUL_BYTE, "NUL byte"),
    (UNPAIRED_SURROGATE, "unpaired surrogate"),
    (ESCAPED_BYTE, None),
], ids=["a NUL byte", "an unpaired surrogate", "an escaped byte"])
def test_bash_command__when_it_holds_a_character__then_denied_only_when_no_path_can_hold_it(hook_project, git_environ, character, named):
    environ = {**git_environ, "HARNESS_ROLE": TEAM_ROLE}
    command = f"echo x > notes{character}.md"
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command), environ))
    assert (reason is not None) is (named is not None)
    assert named is None or named in reason


# Observed in a scratch copy: a file tool's path with either character crashed the guard, which allowed the call.
# Red when the refusal reads only a Bash command, or when a tool leaves `WRITING_TOOLS` (its own case).
@pytest.mark.parametrize(("tool_name", "path_key", "character", "named"), [
    ("Edit", "file_path", NUL_BYTE, "NUL byte"),
    ("MultiEdit", "file_path", UNPAIRED_SURROGATE, "unpaired surrogate"),
    ("NotebookEdit", "notebook_path", NUL_BYTE, "NUL byte"),
], ids=["Edit", "MultiEdit", "NotebookEdit"])
def test_file_tool__when_its_path_holds_a_character_no_path_can_hold__then_denied(hook_project, git_environ, tool_name, path_key, character, named):
    environ = {**git_environ, "HARNESS_ROLE": TEAM_ROLE}
    call = tool_call(hook_project, tool_name, {path_key: f"{hook_project}/notes{character}.md"})
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, environ))
    assert reason is not None and named in reason


# Red when, in a scratch copy, R3 is deleted: the 4 refused cases. A name that leaves the pattern turns its own cases
# red, and an assignment read only where a command starts, with `export` forgotten, the `export` case.
@pytest.mark.parametrize(("command", "variable"), [
    ("HARNESS_ROLE=team:ops harness status helm", "HARNESS_ROLE"),
    ("export CLAUDE_CODE_SESSION_ID=x", "CLAUDE_CODE_SESSION_ID"),
    ('echo "$(CLAUDE_CODE_SESSION_ID=x harness status helm)"', "CLAUDE_CODE_SESSION_ID"),
    ("unset CLAUDECODE", "CLAUDECODE"),
    ('echo "$HARNESS_ROLE $CLAUDE_CODE_SESSION_ID $CLAUDECODE"', None),
], ids=["assignment", "export the session id", "the session id in a substitution", "unset the mark", "reading them"])
def test_session_variable__when_a_command_sets_it__then_denied_naming_it(hook_project, git_environ, command, variable):
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command), git_environ))
    assert (reason is not None) is (variable is not None)
    assert variable is None or f"may not set {variable};" in reason


# Red when, in a scratch copy, R14 is deleted: the 2 refused cases.
@pytest.mark.parametrize(("command", "denied"), [
    ("rg --pre cat needle .", True),
    ("rg --pre=cat needle .", True),
    ("rg needle .", False),
], ids=["separate value", "joined value", "plain search"])
def test_ripgrep__when_given_a_preprocessor__then_denied(hook_project, git_environ, command, denied):
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command), git_environ))
    assert (reason is not None) is denied
    assert not denied or "rg --pre" in reason


# Red when, in a scratch copy, R11 is deleted: the 2 refused cases.
@pytest.mark.parametrize(("command", "session_id", "role", "denied"), [
    ("harness ask ops Q-ops-0001 --question y", "s1", TEAM_ROLE, True),
    ("harness ask billing Q-billing-0001 --question y", "s1", TEAM_ROLE, False),
    ("harness ask ops Q-ops-0001 --question y", HELM_SESSION_ID, None, True),
    ("harness ask ops Q-ops-0001 --add-tag owner --approved-by D-T-9001", HELM_SESSION_ID, None, False),
], ids=["team, other team's", "team, its own", "Helm, other team's", "Helm, owner backfill"])
def test_question_revision__when_it_is_another_teams_question__then_denied_naming_it(hook_project, git_environ, command, session_id, role, denied):
    environ = {**git_environ, **({"HARNESS_ROLE": role} if role else {})}
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command, session_id=session_id), environ))
    assert (reason is not None) is denied
    assert not denied or "Q-ops-0001" in reason


# Red when the guard refuses the Write tool on the role file, lets a shell write of it through, or loses a guarded
# project's role file.
@pytest.mark.parametrize(("state_dir", "target", "tool", "denied"), [
    (DEFAULT_STATE_FOLDER, "project", "Write", False),
    (DEFAULT_STATE_FOLDER, "project", "Bash", True),
    (STATE_FOLDER, "other", "Bash", True),
], ids=["write tool", "redirect", "redirect, a guarded project's own state folder"])
def test_role_file__when_a_session_writes_it__then_only_a_file_tool_is_let_through(tmp_path, git_environ, state_dir, target, tool, denied):
    other = project_layout(tmp_path / "other", state_dir=state_dir)
    project = installed_project(tmp_path / "project", state_dir=state_dir, guarded_projects=[str(other)])
    path = {"project": project, "other": other}[target] / state_dir / ROLE_FILE_NAME
    call = bash(project, f"echo x > {path}") if tool == "Bash" else write(project, path)
    reason = denial(run_hook(project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or "Use the Write tool" in reason


# Red when, in a scratch copy, the `guarded_roots=` argument in `settings_from_file` is deleted: this case, plus the
# guarded-project cases of the role-file, broken-settings, installed-release and chat-queue tests. `memory_guard`
# ignoring other memories turns the `listed` case red.
@pytest.mark.parametrize("listed", [True, False], ids=["listed in guarded_projects", "not listed"])
def test_other_memory__when_its_project_is_guarded__then_its_records_are_guarded_too(tmp_path, git_environ, listed):
    other = project_layout(tmp_path / "other")
    project = installed_project(tmp_path / "project", **({"guarded_projects": [str(other)]} if listed else {}))
    record = other / MEMORY_FOLDER / "decisions" / "D-T-9001.md"
    reason = denial(run_hook(project, GUARD_HOOK, write(project, record), git_environ))
    assert (reason is not None) is listed
    assert not listed or "harness decide" in reason


# Red when, in a scratch copy, `memory_guard`'s broken-settings refusal is deleted: both refused cases. The `wiring=`
# argument in `settings_from_file` deleted turns the `a bad wiring` case red.
@pytest.mark.parametrize(("broken", "tool", "named_field"), [
    ({}, "Write", None),
    ({"wiring": "nonsense"}, "Write", "wiring"),
    ({"guarded_projects": "x"}, "Bash", "guarded_projects"),
], ids=["sound settings", "a bad wiring, a write", "a bad guarded_projects, a command"])
def test_any_call__when_the_project_settings_are_broken__then_denied_naming_the_field(tmp_path, git_environ, broken, tool, named_field):
    project = installed_project(tmp_path / "project", **broken)
    call = bash(project, "ls") if tool == "Bash" else write(project, project / "notes.md")
    reason = denial(run_hook(project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is (named_field is not None)
    assert named_field is None or named_field in reason


# Red when, in a scratch copy, `memory_guard`'s fallback is deleted (`return fallback_helm_only_refusal(…)` becomes
# `return None`): the 4 refused cases. The fallback reading only the command itself turns the `sh -c` one red.
@pytest.mark.parametrize(("command", "denied"), [
    (HELM_ONLY_COMMAND, True),
    ("harness decide billing --statement x", True),
    ("harness owner approve Q-billing-0001", True),
    (f"sh -c '{HELM_ONLY_COMMAND}'", True),
    ("harness status helm", False),
], ids=["a Helm-only command", "decide", "an owner-only command", "a Helm-only command, sh -c", "any other command"])
def test_helm_only_command__when_the_role_guard_cannot_load__then_denied_even_to_helm(hook_project, git_environ, command, denied):
    (hook_project / "harness" / "hooks" / "role_guard.py").unlink()
    reason = denial(run_hook(hook_project, GUARD_HOOK, bash(hook_project, command, session_id=HELM_SESSION_ID), git_environ))
    assert (reason is not None) is denied
    assert not denied or "ROLE GUARD MISSING" in reason


# Red when, in a scratch copy, `Bash` is dropped from the template's matcher.
def test_guard_matcher__when_read_from_the_template__then_it_is_exactly_the_calls_the_guard_reads():
    """Compared whole: it must still send the guard every file write by a tool and every Bash command."""
    matchers = [matcher for matcher, command in template_entries("PreToolUse") if GUARD_HOOK in command]
    assert matchers == [GUARD_MATCHER]


def hooks_belong_to(project, workspace):
    """Lets `project` run the hooks of `workspace`: the hooks find their workspace from where their own files resolve."""
    shutil.rmtree(project / "harness" / "hooks")
    (project / "harness" / "hooks").symlink_to(workspace / "harness" / "hooks")


# Red when, in a scratch copy, the new check in `target_refusal` is deleted: the 5 refused cases. Taking the hooks' own
# workspace out of `guarded_scopes` turns the `hooks' own workspace` case red, taking guarded projects out turns the
# `a guarded project's release` case red, and dropping `inside`'s case folding turns the `another letter case` case red.
@pytest.mark.parametrize(("target", "denied"), [
    ("a hook file, write tool", True),
    ("a hook file, redirect", True),
    ("a guarded project's release", True),
    ("the hooks' own workspace's release", True),
    ("a release reached by another letter case", True),
    ("a folder merely named harness", False),
    ("uv sync in the release", False),
])
def test_write__when_it_lands_in_an_installed_release__then_denied_naming_the_upgrade(tmp_path, git_environ, target, denied):
    other = project_layout(tmp_path / "other")
    workspace = installed_project(tmp_path / "workspace")
    project = installed_project(tmp_path / "project", guarded_projects=[str(other)])
    if target == "the hooks' own workspace's release":
        hooks_belong_to(project, workspace)
    call = {
        "a hook file, write tool": write(project, project / "harness" / "hooks" / "role_guard.py"),
        "a hook file, redirect": bash(project, "echo x >> harness/hooks/memory_guard.py"),
        "a guarded project's release": write(project, other / "harness" / "bin" / "harness.py"),
        "the hooks' own workspace's release": write(project, workspace / "harness" / "hooks" / "role_guard.py"),
        "a release reached by another letter case": write(project, project / "Harness" / "hooks" / "role_guard.py"),
        "a folder merely named harness": write(project, project / "src" / "harness" / "runner.py"),
        "uv sync in the release": bash(project, "cd harness && uv sync --locked"),
    }[target]
    reason = denial(run_hook(project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or "helm-kit upgrade" in reason


# A write under conversations/ is refused, and a folder merely named conversations deeper in a module is not.
@pytest.mark.parametrize(("tool", "target", "denied"), [
    ("Write", "conversations/Q-billing-0001/20261216T100000Z.md", True),
    ("Bash", "conversations/Q-billing-0001/20261216T100000Z.md", True),
    ("Write", "conversations/Q-billing-0001/thread.jsonl", True),
    ("Write", "modules/billing/ext/conversations/notes.md", False),
], ids=["write tool", "redirect", "a record's thread", "a folder merely named conversations"])
def test_write__when_it_lands_under_conversations__then_denied_naming_the_command_that_writes_it(hook_project, git_environ, tool, target, denied):
    path = hook_project / MEMORY_FOLDER / target
    call = bash(hook_project, f"echo x > {path}") if tool == "Bash" else write(hook_project, path)
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or all(named in reason for named in ("conversations/Q-billing-0001", "harness thread add", "harness owner converse"))


# The state folder lies outside `.harness/`, so only the queue check refuses a write there, in this project and in a guarded one.
@pytest.mark.parametrize(("project_of", "tool", "target", "denied"), [
    ("own", "Write", "queue/3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7.reply.json", True),
    ("own", "Bash", "queue/3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7.reply.json", True),
    ("other", "Write", "queue/3f2a9c0e5b7d41a6a2c4e8f0b1d3c5e7.reply.json", True),
    ("own", "Write", "worker.log", False),
], ids=["own, write tool", "own, redirect", "a guarded project's", "a file beside the queue"])
def test_write__when_it_lands_in_the_chat_queue__then_denied_naming_the_path(tmp_path, git_environ, project_of, tool, target, denied):
    other = project_layout(tmp_path / "other", state_dir=STATE_FOLDER)
    project = installed_project(tmp_path / "project", state_dir=STATE_FOLDER, guarded_projects=[str(other)])
    state = (project if project_of == "own" else other) / STATE_FOLDER / "control-pane" / "chat"
    path = state / target
    call = bash(project, f"echo x > {path}") if tool == "Bash" else write(project, path)
    reason = denial(run_hook(project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or all(named in reason for named in (path.name, "chat's queue"))


# Red when, in a scratch copy, the sub-agent check of `decide` also reads `agent_type` (the first case), when
# `is_helm_main_thread` also refuses a payload that holds it (the `new id recorded` case), or takes an agent's name in
# place of the recorded id (the last case).
@pytest.mark.parametrize(("command", "session_id", "recorded_id", "agent", "denied"), [
    ("harness decide billing --statement x", "s1", HELM_SESSION_ID, LEAD_AGENT, False),
    (HELM_ONLY_COMMAND, "after-clear", "after-clear", HELM_AGENT, False),
    (HELM_ONLY_COMMAND, "after-clear", HELM_SESSION_ID, HELM_AGENT, True),
], ids=["the lead agent runs decide", "after a clear, the new id recorded", "after a clear, the old id recorded"])
def test_harness_call__when_a_main_session_agent_makes_it__then_it_is_judged_as_a_plain_main_thread(
    hook_project, git_environ, command, session_id, recorded_id, agent, denied
):
    (hook_project / DEFAULT_STATE_FOLDER / ROLE_FILE_NAME).write_text(recorded_id + "\n")
    call = {**bash(hook_project, command, session_id=session_id), **main_agent_fields(agent)}
    reason = denial(run_hook(hook_project, GUARD_HOOK, call, git_environ))
    assert (reason is not None) is denied
    assert not denied or "harness ask" in reason
