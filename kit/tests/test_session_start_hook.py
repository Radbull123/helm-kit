"""What the session-start hook tells the model and the owner, run as Claude Code runs it."""

from datetime import timedelta

import pytest

from kit.tests.compaction_runs import Conversation, now, utc_text
from kit.tests.hook_runs import HELM_SESSION_ID, MEMORY_FOLDER, installed_project, run_hook, run_shell, template_entries

SESSION_START_HOOK = "helm_session_start.py"
QUESTION = "---\nid: Q-billing-0001\nstatus: open\n---\n# A question\n"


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


# Red when, in a scratch copy, the ritual line is deleted: the `Helm's main thread` case.
@pytest.mark.parametrize(("session_id", "agent_id", "told"), [
    (HELM_SESSION_ID, None, True),
    ("s1", None, False),
    (HELM_SESSION_ID, "a1", False),
], ids=["Helm's main thread", "another session", "a sub-agent of Helm"])
def test_session_start__when_helms_main_thread_starts__then_it_is_told_to_run_the_ritual(hook_project, git_environ, session_id, agent_id, told):
    payload = start(session_id, cwd=str(hook_project), **({"agent_id": agent_id} if agent_id else {}))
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


def a_start_of_another_session(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    return RESUME_BLOCK in context_of(c.resume(session_id="another-session"))


def a_start_31_minutes_after_the_compaction(c: Conversation) -> bool:
    let_through_with_a_handoff(c)
    c.edit_state(lambda record: record["allowed"].update(at=utc_text(now() - timedelta(minutes=31))))
    return RESUME_BLOCK in context_of(c.resume())


RESUME_SCENARIOS = [
    (the_first_start_after_a_compaction, True),
    (the_second_start_after_a_compaction, False),
    (a_start_with_no_compaction_before, False),
    (a_start_of_another_session, False),
    (a_start_31_minutes_after_the_compaction, False),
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
    assert lead not in context
    assert 0 <= context.index(ritual) < context.index(path)
    assert "without asking the owner" in context


# Red when, in a scratch copy, `usable_handoff` echoes any recorded path, or catches only OSError (the NUL case crashes the hook).
@pytest.mark.parametrize("forged_path", ["/etc/hosts", "{project}/tmp/REL-1/HANDOFF-\x00.md"], ids=["a file that is no handoff", "a path with a NUL byte"])
def test_session_start__when_the_state_record_names_a_path_that_is_no_usable_handoff__then_the_resume_never_echoes_it(conversation, forged_path):
    let_through_with_a_handoff(conversation)
    forged = forged_path.format(project=conversation.project)
    conversation.edit_state(lambda record: record["allowed"].update(handoff=forged))
    context = context_of(conversation.resume())
    assert forged not in context and "/etc/hosts" not in context
    assert "continue the loop the summary names" in context
