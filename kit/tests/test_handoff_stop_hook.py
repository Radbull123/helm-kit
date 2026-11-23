"""What the Stop hook asks of a session whose context is large, run as Claude Code runs it."""

import pytest

from kit.tests.compaction_runs import LOWERED_NUMBERS, Conversation
from kit.tests.hook_runs import installed_project

DEFAULT_SOFT_LIMIT = 600_000


# Red when, in a scratch copy, `decide` ignores its soft limit argument: the lowered-limit case.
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
    assert outcome.output.get("decision") == ("block" if blocks else None)
    if blocks:
        assert "HANDOFF-<slug>-<YYYY-MM-DD>.md" in outcome.output["reason"] and "full id" in outcome.output["reason"]
