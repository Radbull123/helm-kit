"""What the Stop hook asks of a session whose context is large, run as Claude Code runs it."""

from datetime import timedelta

import pytest

from kit.tests.compaction_runs import LOWERED_NUMBERS, Conversation, now, utc_text
from kit.tests.hook_runs import HookOutcome, installed_project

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


SECOND = timedelta(seconds=1)


def a_handoff_from_before_the_crossing(c: Conversation) -> tuple[HookOutcome, bool]:
    crossing = c.context(630_000, 30)
    c.handoff(crossing - SECOND)
    assert c.compact().exit_code == 2
    return c.stop(), True


def a_handoff_that_counts(c: Conversation) -> tuple[HookOutcome, bool]:
    crossing = c.context(630_000, 30)
    assert c.compact().exit_code == 2
    c.handoff(crossing + 10 * SECOND)
    return c.stop(), False


def a_block_last_recorded_31_minutes_ago(c: Conversation) -> tuple[HookOutcome, bool]:
    crossing = c.context(630_000, 30)
    c.handoff(crossing - SECOND)
    assert c.compact().exit_code == 2
    c.edit_state(lambda record: record["blocked"].update(last_at=utc_text(now() - timedelta(minutes=31))))
    return c.stop(), False


RELAY_SCENARIOS = [a_handoff_from_before_the_crossing, a_handoff_that_counts, a_block_last_recorded_31_minutes_ago]


# Red when, in a scratch copy, `relay_reason` returns None: the first case then ends with no block.
@pytest.mark.parametrize("scenario", RELAY_SCENARIOS, ids=[scenario.__name__.replace("_", " ") for scenario in RELAY_SCENARIOS])
def test_stop__when_a_compaction_was_blocked_for_want_of_a_handoff__then_it_asks_until_one_counts(conversation, scenario):
    outcome, asks = scenario(conversation)
    if asks:
        assert outcome.output["decision"] == "block"
        assert all(fragment in outcome.output["reason"] for fragment in ("automatic compaction", "HANDOFF-<slug>-<YYYY-MM-DD>.md", "full id"))
    else:
        assert outcome.output == {}
