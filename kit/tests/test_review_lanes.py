"""The lanes script folds a PR review's lane scores into the verdict a merge may rely on.

Each test pipes an invented lanes table to the shipped script, run as a skill runs it: by its path, on the bare
interpreter, so a third-party import fails here as it would on a project's python3.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT

LANES_SCRIPT = REPOSITORY_ROOT / "core" / "skills" / "ai-development-workflow" / "scripts" / "review_lanes.py"
LANES = ("goal", "architecture", "correctness", "conventions", "tests")
WITH_DESIGN = (*LANES, "design")
HEADER_ROW = "| Lane | Quality | Why | Risk | Why |"
HEADER = HEADER_ROW + "\n|---|---|---|---|---|\n"
SWAPPED_HEADER = "| Lane | Risk | Why | Quality | Why |"
GOOD_QUALITY, LOW_RISK = "4", "2"
APPROVE, CHANGES_NEEDED, PERSON = "approve", "changes needed", "a person must look"
EXIT_APPROVED, EXIT_NOT_APPROVED = 0, 1
# The lead re-runs the fold on the Lanes: block as pasted: prose around it, indented, CRLF, no header, no end pipe.
PASTED_LOOSELY = "Lanes:\r\n  " + HEADER_ROW.removesuffix("|") + "\r\n" + "".join(f"  | {lane} | 4 | fine | 2 | loud\r\n" for lane in LANES) + "Score: …\r\n"
PIPE_IN_A_REASON = "| tests | 4 | covers the rule | 2 | fails loudly | or not |\n"


def lanes_table(lanes: Sequence[str] = LANES, **scores: tuple[str, str]) -> str:
    """A header and one row per lane at quality 4 and risk 2, unless `scores` gives that lane's (quality, risk)."""
    rows = []
    for lane in lanes:
        quality, risk = scores.get(lane, (GOOD_QUALITY, LOW_RISK))
        rows.append(f"| {lane} | {quality} | reads well — one nit | {risk} | a wrong path fails loudly |\n")
    return HEADER + "".join(rows)


def fold(table: str, *options: str) -> CommandResult:
    return ToolRunner().run([sys.executable, "-I", "-S", str(LANES_SCRIPT), *options], stdin_text=table)


def reason_lanes(reason: str) -> set[str]:
    """The lanes a reason line is about: the one a lane reason starts with, or those a composite reason comes from."""
    single = re.match(r"- lane (\w+) ", reason)
    listed = re.search(r"comes from lanes? ([\w, ]+):", reason)
    return {single.group(1)} if single else set(listed.group(1).split(", ")) if listed else set()


def assert_folded(folded: CommandResult, verdict: str, named: Sequence[str]) -> list[str]:
    """The verdict line and its exit code, and a reason line about each lane of `named`; no reason at all on approve."""
    lines = folded.stdout.splitlines()
    reasons = [line for line in lines if line.startswith("- ")]
    assert lines[:1] == [f"verdict: {verdict}"], folded
    assert folded.exit_code == (EXIT_APPROVED if verdict == APPROVE else EXIT_NOT_APPROVED), folded
    assert set(named) <= set().union(*map(reason_lanes, reasons)), folded
    assert bool(reasons) == (verdict != APPROVE), folded
    return lines


@pytest.mark.parametrize(
    ("table", "options", "verdict", "named"),
    [
        (lanes_table(LANES[:4]), [], PERSON, ["tests"]),
        ("", [], PERSON, LANES),
        (lanes_table((*LANES, "goal")), [], PERSON, ["goal"]),
        (lanes_table(WITH_DESIGN), [], PERSON, ["design"]),
        (lanes_table(), ["--design"], PERSON, ["design"]),
        (
            lanes_table(("goal", "architecture", "corectness", "conventions", "tests")),
            [],
            PERSON,
            ["corectness", "correctness"],
        ),
        (lanes_table(), [], APPROVE, []),
        (lanes_table(WITH_DESIGN), ["--design"], APPROVE, []),
        (PASTED_LOOSELY, [], APPROVE, []),
        (lanes_table().replace(HEADER_ROW, SWAPPED_HEADER), [], PERSON, []),
        (lanes_table().removeprefix(HEADER).replace("|---|---|---|---|---|\n", ""), [], PERSON, []),
    ],
    ids=[
        "tests missing",
        "empty",
        "goal twice",
        "design not expected",
        "design expected not given",
        "misspelled lane",
        "five lanes",
        "six with design",
        "pasted loosely",
        "swapped header",
        "no header",
    ],
)
def test_lanes_fold__when_the_lanes_are_the_expected_ones_once_each__then_approve_else_a_person_must_look(
    table, options, verdict, named
):
    assert_folded(fold(table, *options), verdict, named)


@pytest.mark.parametrize(
    ("table", "verdict", "named"),
    [
        (lanes_table(correctness=("0", "2")), PERSON, ["correctness"]),
        (lanes_table(tests=("4", "6")), PERSON, ["tests"]),
        (lanes_table(goal=("3.5", "2")), PERSON, ["goal"]),
        (lanes_table(goal=("four", "2")), PERSON, ["goal"]),
        (lanes_table(goal=("**4**", "2")), PERSON, ["goal"]),
        (lanes_table(LANES[:4]) + PIPE_IN_A_REASON, PERSON, ["tests"]),
        (lanes_table(goal=("5", "1")), APPROVE, []),
    ],
    ids=["quality 0", "risk 6", "3.5", "four", "bold", "pipe in a reason", "quality 5 risk 1"],
)
def test_lanes_fold__when_a_score_cell_is_not_exactly_1_to_5__then_a_person_must_look(table, verdict, named):
    assert_folded(fold(table), verdict, named)


@pytest.mark.parametrize(
    ("table", "verdict", "named"),
    [
        (lanes_table(correctness=("2", "2")), CHANGES_NEEDED, ["correctness"]),
        (lanes_table(correctness=("3", "2")), APPROVE, []),
        (lanes_table(LANES[:4], correctness=("2", "2")), CHANGES_NEEDED, ["correctness", "tests"]),
        (lanes_table(correctness=("2", "4"), tests=("4", "4")), CHANGES_NEEDED, ["correctness", "tests"]),
        (lanes_table(correctness=("2", "6")), CHANGES_NEEDED, ["correctness"]),
        (lanes_table(WITH_DESIGN, design=("1", "2")), PERSON, ["design"]),
    ],
    ids=[
        "quality 2",
        "quality 3",
        "and tests missing",
        "and composite risk 5",
        "and risk off-scale",
        "design row at quality 1 not expected",
    ],
)
def test_lanes_fold__when_a_valid_lane_quality_is_2_or_less__then_changes_are_needed_whatever_else_holds(
    table, verdict, named
):
    assert_folded(fold(table), verdict, named)


def composite_reason_lanes(lines: Sequence[str]) -> set[str]:
    """The lanes the composite-risk reason names, empty when there is no such reason."""
    return set().union(*(reason_lanes(line) for line in lines if line.startswith("- composite risk")))


@pytest.mark.parametrize(
    ("table", "verdict", "composite", "named"),
    [
        (lanes_table(goal=("4", "3"), tests=("4", "3")), APPROVE, "3", []),
        (lanes_table(tests=("4", "4")), APPROVE, "4", []),
        (lanes_table(correctness=("4", "4"), tests=("4", "4")), PERSON, "5", ["correctness", "tests"]),
        (lanes_table(goal=("4", "5")), PERSON, "5", ["goal"]),
    ],
    ids=["two lanes at 3", "one lane at 4", "two lanes at 4", "one lane at 5"],
)
def test_lanes_fold__when_the_composite_risk_is_5_or_more__then_a_person_must_look(table, verdict, composite, named):
    lines = assert_folded(fold(table), verdict, named)

    assert f"composite risk: {composite}" in lines, lines
    assert composite_reason_lanes(lines) == set(named), lines


@pytest.mark.parametrize(
    ("table", "options", "mean"),
    [
        (lanes_table(goal=("5", "2"), architecture=("5", "2"), tests=("5", "2")), [], "4.60"),
        (lanes_table(WITH_DESIGN, design=("5", "2")), ["--design"], "4.16"),
        (lanes_table(), [], "4.00"),
    ],
    ids=["23 over 5, where a float gives 4.59", "25 over 6, where rounding gives 4.17", "whole"],
)
def test_lanes_fold__when_the_qualities_are_folded__then_the_mean_is_the_exact_mean_floored_to_two_places(
    table, options, mean
):
    lines = assert_folded(fold(table, *options), APPROVE, [])

    assert f"mean quality: {mean}" in lines, lines
