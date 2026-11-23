"""What the Stop hook asks of a session whose context is large, run as Claude Code runs it."""

import pytest

from kit.tests.compaction_runs import LOWERED_NUMBERS, Conversation
from kit.tests.hook_runs import installed_project

DEFAULT_SOFT_LIMIT = 600_000


# Red when, in a scratch copy, `decide` ignores its soft limit argument (the lowered-limit case), prints the default
# limit in its reason, or the hook crashes on a typo (the allow case).
@pytest.mark.parametrize(("project_file", "tokens", "blocks"), [
    ({}, DEFAULT_SOFT_LIMIT - 1, False),
    ({}, DEFAULT_SOFT_LIMIT, True),
    ({"auto_compact": LOWERED_NUMBERS}, LOWERED_NUMBERS["soft_limit_tokens"], True),
], ids=["one token under the default limit", "at the default limit", "at a lowered limit"])
def test_stop__when_the_context_reaches_the_projects_soft_limit__then_the_session_is_asked_for_its_handoff(
    tmp_path, git_environ, project_file, tokens, blocks
):
    conversation = Conversation(installed_project(tmp_path / "project", **project_file), git_environ)
    conversation.context(tokens)
    outcome = conversation.stop()
    if not blocks:
        # A clean allow prints nothing: a crashed hook prints a systemMessage and would otherwise read as an allow.
        assert outcome.output == {}
        return
    reason = outcome.output["reason"]
    assert outcome.output["decision"] == "block"
    # Each blocking case's context equals the project's limit, so the reason must name that number as the limit.
    assert f"past the {tokens:,} soft limit" in reason
    assert "HANDOFF-<slug>-<YYYY-MM-DD>.md" in reason and "full id" in reason
