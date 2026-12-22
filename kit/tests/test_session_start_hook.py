"""What the session-start hook tells the model and the owner, run as Claude Code runs it."""

from datetime import timedelta
from pathlib import Path

import pytest

from kit.tests.compaction_runs import Conversation, now, utc_text
from kit.tests.helm_kit_runs import REPOSITORY_ROOT
from kit.tests.hook_runs import (
    HELM_AGENT,
    HELM_SESSION_ID,
    HOW_WE_WORK,
    LEAD_AGENT,
    MEMORY_FOLDER,
    give_environment,
    installed_project,
    main_agent_fields,
    run_hook,
    run_shell,
    template_entries,
)

SESSION_START_HOOK = "helm_session_start.py"
QUESTION = "---\nid: Q-billing-0001\nstatus: open\n---\n# A question\n"
REMINDER_OPENING = "If you lead a module, you still do"


def start(session_id="sess-42", **more):
    return {"session_id": session_id, "source": "startup", **more}


def session_start_command() -> str:
    return next(command for _, command in template_entries("SessionStart") if SESSION_START_HOOK in command)


# Red when, in a scratch copy, the session line, `principles_summary` or `inbox_summary` is deleted (each alone).
def test_session_start__when_it_starts__then_the_model_gets_the_session_principles_and_open_questions(hook_project, git_environ):
    memory = hook_project / MEMORY_FOLDER
    (memory / "principles.md").write_text("- Prefer the smallest change that works\n")
    (memory / "inbox" / "helm").mkdir(parents=True)
    (memory / "inbox" / "helm" / "Q-billing-0001.md").write_text(QUESTION)
    outcome = run_hook(hook_project, SESSION_START_HOOK, start(cwd=str(hook_project)), git_environ)
    context = outcome.output["hookSpecificOutput"]["additionalContext"]
    assert "sess-42" in context and "Prefer the smallest change that works" in context and "1 open questions" in context


# Red when, in a scratch copy, the input-error line or the `if visible: output["systemMessage"]` branch is deleted: the
# `unreadable input` case.
@pytest.mark.parametrize(("stdin", "message"), [
    (None, None),
    ("{", "could not read its input"),
], ids=["a readable start", "unreadable input"])
def test_session_start__when_it_cannot_read_its_input__then_the_owner_sees_why(hook_project, git_environ, stdin, message):
    outcome = run_hook(hook_project, SESSION_START_HOOK, start(cwd=str(hook_project)) if stdin is None else stdin, git_environ)
    shown = outcome.output.get("systemMessage")
    assert (shown is not None) is (message is not None)
    assert message is None or message in shown


# Red when, in a scratch copy, the owner-visible list is `loud` alone (the broken-settings line then reaches the model only).
def test_session_start__when_the_project_settings_are_broken__then_the_owner_sees_which_field(tmp_path, git_environ):
    project = installed_project(tmp_path / "project", wiring="nonsense")
    outcome = run_hook(project, SESSION_START_HOOK, start(cwd=str(project)), git_environ)
    assert "wiring" in outcome.output["systemMessage"]


# Red when, in a scratch copy, the ritual line is deleted: both `Helm's main thread` cases; when it is limited to
# `source != "resume"`: the resume case.
@pytest.mark.parametrize(("session_id", "agent_id", "source", "told"), [
    (HELM_SESSION_ID, None, "startup", True),
    (HELM_SESSION_ID, None, "resume", True),
    ("s1", None, "startup", False),
    (HELM_SESSION_ID, "a1", "startup", False),
], ids=["Helm's main thread", "Helm's main thread, resumed", "another session", "a sub-agent of Helm"])
def test_session_start__when_helms_main_thread_starts__then_it_is_told_to_run_the_ritual(hook_project, git_environ, session_id, agent_id, source, told):
    payload = start(session_id, cwd=str(hook_project), source=source, **({"agent_id": agent_id} if agent_id else {}))
    context = run_hook(hook_project, SESSION_START_HOOK, payload, git_environ).output["hookSpecificOutput"]["additionalContext"]
    assert ("helm-ritual" in context) is told


# Red when, in a scratch copy, an apostrophe is added to the new text in the template: both cases.
@pytest.mark.parametrize(("hook_text", "cause"), [
    (None, "hook file missing"),
    ("raise SystemExit(3)\n", "exit 3"),
], ids=["file missing", "hook fails"])
def test_session_start_command__when_the_hook_cannot_run__then_the_owner_is_told_why(tmp_path, git_environ, hook_text, cause):
    project = tmp_path / "project"
    hook_file = project / "harness" / "hooks" / SESSION_START_HOOK
    hook_file.parent.mkdir(parents=True)
    if hook_text is not None:
        hook_file.write_text(hook_text)
        give_environment(project)
    message = run_shell(session_start_command(), project, git_environ).output["systemMessage"]
    assert cause in message and str(hook_file) in message


# Red when, in a scratch copy, `checked_auto_compact` is deleted: every refused case then starts without a warning.
@pytest.mark.parametrize(("block", "fragment"), [
    ({"soft_limit_tokens": 50_000, "compaction_point_tokens": 66_999}, "at least 67000"),
    ({"soft_limit_tokens": 50_000, "compaction_point_tokens": 67_000}, None),
    ({"soft_limit_tokens": 620_000}, "620000 / 620000 / 660000"),
    ({"ceiling_tokens": 620_000}, "600000 / 620000 / 620000"),
    ({"enable": True}, "holds enable"),
    (5, "must be an object"),
    ({"enabled": "yes"}, "auto_compact.enabled"),
    ({"ceiling_tokens": True}, "whole number"),
    ({"soft_limit_tokens": 0}, "needs soft_limit_tokens"),
    (None, "must be an object"),
], ids=["a point whose window is below 100,000", "the lowest point whose window is 100,000", "a point at the soft limit", "a ceiling at the point", "an unknown key",
        "a block that is no object", "a switch that is no boolean", "a boolean where a number belongs", "a soft limit of zero", "a block that is null"])
def test_session_start__when_the_auto_compact_block_is_malformed__then_the_owner_sees_which_field(tmp_path, git_environ, block, fragment):
    project = installed_project(tmp_path / "project", auto_compact=block)
    outcome = run_hook(project, SESSION_START_HOOK, start(cwd=str(project)), git_environ)
    shown = outcome.output.get("systemMessage")
    if fragment is None:
        assert shown is None
    else:
        assert shown is not None, "the broken block was not reported"
        assert "auto_compact" in shown and fragment in shown


SECOND = timedelta(seconds=1)
RESUME_BLOCK = "Automatic compaction under the hand-off rule just ran"


def let_through_with_a_handoff(c: Conversation) -> str:
    """The session wrote its handoff and the gate let its compaction through; returns the handoff's path."""
    crossing = c.context(630_000, 30)
    path = c.handoff(crossing + SECOND)
    assert c.compact().exit_code == 0
    return str(path)


def context_of(outcome) -> str:
    return outcome.output["hookSpecificOutput"]["additionalContext"]


def the_first_start_after_a_compaction(c: Conversation) -> bool:
    path = let_through_with_a_handoff(c)
    context = context_of(c.resume())
    return RESUME_BLOCK in context and path in context


def the_second_start_after_a_compaction(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    c.resume()
    return RESUME_BLOCK in context_of(c.resume())


def a_start_with_no_compaction_before(c: Conversation) -> bool:
    return RESUME_BLOCK in context_of(c.resume())


def the_first_start_after_a_compaction_of_a_lead_agent(c: Conversation) -> bool:
    path = let_through_with_a_handoff(c)
    context = context_of(c.resume(**main_agent_fields(LEAD_AGENT)))
    return RESUME_BLOCK in context and path in context


def a_start_of_another_session(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    return RESUME_BLOCK in context_of(c.resume(session_id="another-session"))


def a_start_31_minutes_after_the_compaction(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    c.edit_state(lambda record: record["allowed"].update(at=utc_text(now() - timedelta(minutes=31))))
    return RESUME_BLOCK in context_of(c.resume())


def a_start_that_is_a_resumed_session(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    return RESUME_BLOCK in context_of(c.resume(source="resume"))


def a_start_of_a_sub_agent(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    return RESUME_BLOCK in context_of(c.resume(agent_id="agent-1"))


RESUME_SCENARIOS = [
    (the_first_start_after_a_compaction, True),
    (the_first_start_after_a_compaction_of_a_lead_agent, True),
    (the_second_start_after_a_compaction, False),
    (a_start_with_no_compaction_before, False),
    (a_start_of_another_session, False),
    (a_start_31_minutes_after_the_compaction, False),
    (a_start_that_is_a_resumed_session, False),
    (a_start_of_a_sub_agent, False),
]


# Red when, in a scratch copy, `take_resume` does not set `resumed_at`, or does not check the 30 minutes.
@pytest.mark.parametrize(
    ("scenario", "resumes"), RESUME_SCENARIOS, ids=[scenario.__name__.replace("_", " ") for scenario, _ in RESUME_SCENARIOS]
)
def test_session_start__when_it_follows_an_automatic_compaction__then_the_resume_names_the_handoff_once_for_the_session_in_time(
    conversation, scenario, resumes
):
    assert scenario(conversation) is resumes


@pytest.mark.parametrize(("session_id", "ritual", "lead"), [
    (HELM_SESSION_ID, "helm-ritual", "team-start"),
    ("sess-lead", "team-start", "helm-ritual"),
], ids=["Helm's main thread", "another main thread"])
def test_session_start__when_an_automatic_compaction_ran__then_helm_resumes_its_ritual_and_a_lead_its_team_start_before_the_handoff(
    tmp_path, git_environ, session_id, ritual, lead
):
    conversation = Conversation(installed_project(tmp_path / "project"), git_environ, session_id=session_id)
    path = let_through_with_a_handoff(conversation)
    context = context_of(conversation.resume())
    assert lead not in context and REMINDER_OPENING not in context
    assert 0 <= context.index(ritual) < context.index(path)
    assert "without asking the owner" in context


# What the loop line must carry, lower-cased: the tool, that it holds only for a session that had a loop, and the
# exemption for a loop stopped before the compaction.
LOOP_RULE_WORDS = ["schedulewakeup", "if you were in a loop", "stopped"]


# Red when, in a scratch copy, `KEEP_THE_LOOP` is dropped from `resume_lines`, is added for Helm's thread only, is
# appended in the compact branch of `start_lines` outside `resume_lines` (the last case: a compact start the gate never let
# through), loses its "If you were in a loop" opening, or loses the clause that leaves a stopped loop stopped.
@pytest.mark.parametrize(("session_id", "compacts_first", "told"), [
    (HELM_SESSION_ID, True, True),
    ("sess-lead", True, True),
    ("sess-lead", False, False),
], ids=["Helm's main thread after an allowed compaction", "a lead's main thread after an allowed compaction", "a compact start with no allowed compaction"])
def test_session_start__when_it_follows_an_allowed_compaction__then_it_is_told_to_schedule_its_next_wakeup(
    tmp_path, git_environ, session_id, compacts_first, told
):
    conversation = Conversation(installed_project(tmp_path / "project"), git_environ, session_id=session_id)
    if compacts_first:
        let_through_with_a_handoff(conversation)
    context = context_of(conversation.resume()).lower()
    assert [word for word in LOOP_RULE_WORDS if word in context] == (LOOP_RULE_WORDS if told else [])


def a_file_that_is_no_handoff(c: Conversation, handoff: str) -> str:
    return "/etc/hosts"


def a_path_with_a_nul_byte(c: Conversation, handoff: str) -> str:
    return f"{c.project}/tmp/REL-1/HANDOFF-\x00.md"


def a_real_handoff_that_names_another_session(c: Conversation, handoff: str) -> str:
    Path(handoff).write_text("Handoff of another session\nthe critical path\n")
    return handoff


FORGED_PATHS = [a_file_that_is_no_handoff, a_path_with_a_nul_byte, a_real_handoff_that_names_another_session]


# Red when, in a scratch copy, `usable_handoff` echoes any recorded path, catches only OSError (the NUL case crashes the
# hook), or drops the check of the session id.
@pytest.mark.parametrize("forge", FORGED_PATHS, ids=[forge.__name__.replace("_", " ") for forge in FORGED_PATHS])
def test_session_start__when_the_state_record_names_a_path_that_is_no_usable_handoff__then_the_resume_never_echoes_it(conversation, forge):
    forged = forge(conversation, let_through_with_a_handoff(conversation))
    conversation.edit_state(lambda record: record["allowed"].update(handoff=forged))
    context = context_of(conversation.resume())
    assert forged not in context and "/etc/hosts" not in context
    assert "continue the loop the summary names" in context


# Red when, in a scratch copy, `how_we_work()` leaves `start_lines` (all four) or runs for one source only (the others), or sits in
# `resume_lines` (every case; behind `take_resume` it would come once).
@pytest.mark.parametrize("sources", [["startup"], ["resume"], ["clear"], ["compact"] * 3], ids=["startup", "resume", "clear", "three compactions in a row"])
def test_session_start__when_a_main_session_starts__then_the_model_gets_the_shared_text(hook_project, git_environ, sources):
    front_matter, text = (REPOSITORY_ROOT / HOW_WE_WORK / "SKILL.md").read_text().split("\n---\n", 1)
    for source in sources:
        context = context_of(run_hook(hook_project, SESSION_START_HOOK, start(source=source), git_environ))
        assert text.strip() in context and front_matter not in context


# Red when, in a scratch copy, HOW_WE_WORK_MISSING leaves the `visible` line of `main`.
def test_session_start__when_the_shared_text_is_missing__then_the_owner_gets_the_fix_and_the_session_starts(hook_project, git_environ):
    (hook_project / "harness" / HOW_WE_WORK / "SKILL.md").unlink()
    outcome = run_hook(hook_project, SESSION_START_HOOK, start(), git_environ)
    shown = outcome.output["systemMessage"]
    assert "how-we-work/SKILL.md" in shown and "checkout -f" in shown and "sess-42" in context_of(outcome)


# Red when, in a scratch copy, `is_helm_main_thread` also refuses a payload that holds `agent_type`: all 4 cases.
@pytest.mark.parametrize("source", ["startup", "resume", "clear", "compact"])
def test_session_start__when_helm_runs_as_the_helm_agent__then_it_is_told_to_run_the_ritual(hook_project, git_environ, source):
    payload = start(HELM_SESSION_ID, cwd=str(hook_project), source=source, **main_agent_fields(HELM_AGENT))
    assert "helm-ritual" in context_of(run_hook(hook_project, SESSION_START_HOOK, payload, git_environ))


# Red when, in a scratch copy, `REMINDED_SOURCES` is empty (the 4 told cases) or also holds `startup` or `fork`, when
# the reminder ignores `agent_id` or `is_helm` (the last two cases), or takes `agent_type` for a sub-agent mark (the
# `lead agent` case).
@pytest.mark.parametrize(("source", "session_id", "fields", "told"), [
    ("resume", "sess-lead", {}, True),
    ("clear", "sess-lead", {}, True),
    ("compact", "sess-lead", {}, True),
    ("clear", "sess-lead", main_agent_fields(LEAD_AGENT), True),
    ("startup", "sess-lead", {}, False),
    ("fork", "sess-lead", {}, False),
    ("resume", "sess-lead", {"agent_id": "a1"}, False),
    ("resume", HELM_SESSION_ID, {}, False),
], ids=["resume", "clear", "a compaction with no resume lines", "clear, the lead agent", "startup", "fork", "a sub-agent", "Helm"])
def test_session_start__when_a_main_thread_other_than_helm_is_reopened_or_cut__then_it_is_told_to_run_team_start(
    hook_project, git_environ, source, session_id, fields, told
):
    payload = start(session_id, cwd=str(hook_project), source=source, **fields)
    context = context_of(run_hook(hook_project, SESSION_START_HOOK, payload, git_environ))
    assert (REMINDER_OPENING in context) is told
    assert not told or ("helm:team-start" in context and "helm:ask-desk" in context)
