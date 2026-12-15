"""The lanes script folds a PR review's lane scores into the verdict a merge may rely on.

Each test pipes an invented lanes table to the shipped script, run as a skill runs it: by its path, on the bare
interpreter, so a third-party import fails here as it would on a project's python3.
"""

from __future__ import annotations

import sys
from collections.abc import Sequence

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT

LANES_SCRIPT = REPOSITORY_ROOT / "core" / "skills" / "ai-development-workflow" / "scripts" / "review_lanes.py"
LANES = ("goal", "architecture", "correctness", "conventions", "tests")
WITH_DESIGN = (*LANES, "design")
HEADER = "| Lane | Quality | Why | Risk | Why |\n|---|---|---|---|---|\n"
GOOD_QUALITY, LOW_RISK = "4", "2"
APPROVE, CHANGES_NEEDED, PERSON = "approve", "changes needed", "a person must look"
EXIT_APPROVED, EXIT_NOT_APPROVED = 0, 1
# The lead re-runs the fold on the Lanes: block as pasted: prose around it, indented, CRLF, no header, no end pipe.
PASTED_LOOSELY = "Lanes:\r\n" + "".join(f"  | {lane} | 4 | fine | 2 | loud\r\n" for lane in LANES) + "Score: …\r\n"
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


def assert_folded(folded: CommandResult, verdict: str, named: Sequence[str]) -> list[str]:
    """The verdict line and its exit code, and a reason line naming each of `named`; no reason at all on approve."""
    lines = folded.stdout.splitlines()
    reasons = [line for line in lines if line.startswith("- ")]
    assert lines[:1] == [f"verdict: {verdict}"], folded
    assert folded.exit_code == (EXIT_APPROVED if verdict == APPROVE else EXIT_NOT_APPROVED), folded
    assert all(any(lane in reason for reason in reasons) for lane in named), folded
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
    ],
)
def test_lanes_fold__when_the_lanes_are_not_the_expected_ones_once_each__then_a_person_must_look(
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
