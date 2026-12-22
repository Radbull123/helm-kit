"""The two pure rules of a digest day: where its window starts and what its title says."""

from __future__ import annotations

from datetime import date

import pytest

from harness_core.digest.rules import day_title, day_window


@pytest.mark.parametrize(
    ("digest_days", "since"),
    [
        pytest.param([date(2026, 11, 5), date(2026, 11, 6)], date(2026, 11, 6), id="the-day-before"),
        pytest.param([date(2026, 11, 1), date(2026, 11, 3), date(2026, 11, 8)], date(2026, 11, 4), id="days-back"),
        pytest.param([date(2026, 11, 6), date(2026, 11, 8)], date(2026, 10, 31), id="no-earlier-digest"),
    ],
)
def test_day_window__when_a_digest_precedes_the_day_or_none_does__then_it_starts_after_it_or_six_days_back(digest_days, since):
    assert day_window(date(2026, 11, 6), digest_days).since == since


@pytest.mark.parametrize(
    ("decision_count", "wait_count", "words"),
    [
        (0, 0, "0 decisions, none waits"),
        (1, 1, "1 decision, one waits"),
        (2, 2, "2 decisions, 2 wait"),
    ],
)
def test_day_title__when_counts_differ__then_the_words_match_them(decision_count, wait_count, words):
    assert day_title(date(2026, 11, 6), decision_count, wait_count) == f"Friday 6 November: {words} for your ok"
