"""What the Stop hook asks of a session whose context is large, run as Claude Code runs it."""

from datetime import timedelta
from typing import NamedTuple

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
FRESH_MINUTES = 30


class Relay(NamedTuple):
    outcome: HookOutcome
    asks: bool


def a_handoff_from_before_the_crossing(c: Conversation) -> Relay:
    crossing = c.context(630_000, 30)
    c.handoff(crossing - SECOND)
    assert c.compact().exit_code == 2
    return Relay(c.stop(), asks=True)


def a_handoff_that_counts(c: Conversation) -> Relay:
    crossing = c.context(630_000, 30)
    assert c.compact().exit_code == 2
    c.handoff(crossing + 10 * SECOND)
    return Relay(c.stop(), asks=False)


def a_block_last_recorded_minutes_ago(c: Conversation, minutes: int, asks: bool) -> Relay:
    crossing = c.context(630_000, 30)
    c.handoff(crossing - SECOND)
    assert c.compact().exit_code == 2
    c.edit_state(lambda record: record["blocked"].update(last_at=utc_text(now() - timedelta(minutes=minutes))))
    return Relay(c.stop(), asks)


def a_block_last_recorded_29_minutes_ago(c: Conversation) -> Relay:
    return a_block_last_recorded_minutes_ago(c, FRESH_MINUTES - 1, asks=True)


def a_block_last_recorded_31_minutes_ago(c: Conversation) -> Relay:
    return a_block_last_recorded_minutes_ago(c, FRESH_MINUTES + 1, asks=False)


RELAY_SCENARIOS = [
    a_handoff_from_before_the_crossing,
    a_handoff_that_counts,
    a_block_last_recorded_29_minutes_ago,
    a_block_last_recorded_31_minutes_ago,
]


# Red when, in a scratch copy, `relay_reason` returns None (the asking cases end with no block), or its freshness
# window is shrunk below 29 minutes or stretched past 31.
@pytest.mark.parametrize("scenario", RELAY_SCENARIOS, ids=[scenario.__name__.replace("_", " ") for scenario in RELAY_SCENARIOS])
def test_stop__when_a_compaction_was_blocked_for_want_of_a_handoff__then_it_asks_until_one_counts(conversation, scenario):
    relay = scenario(conversation)
    if relay.asks:
        assert relay.outcome.output["decision"] == "block"
        assert all(fragment in relay.outcome.output["reason"] for fragment in ("automatic compaction", "HANDOFF-<slug>-<YYYY-MM-DD>.md", "full id"))
    else:
        assert relay.outcome.output == {}


# Red when, in a scratch copy, the relay no longer checks `stop_hook_active`: the hook would then block again and loop.
def test_stop__when_the_stop_hook_is_already_active__then_it_allows_even_with_a_pending_block(conversation):
    crossing = conversation.context(630_000, 30)
    conversation.handoff(crossing - SECOND)
    assert conversation.compact().exit_code == 2
    assert conversation.stop(stop_hook_active=True).output == {}
