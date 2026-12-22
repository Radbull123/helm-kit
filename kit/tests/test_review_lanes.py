"""The lanes script folds a PR review's lane scores into the verdict a merge may rely on.

Each test pipes an invented lanes table to the shipped script, run as a skill runs it: by its path, on the bare
interpreter, so a third-party import fails here as it would on a project's python3.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Sequence
from pathlib import Path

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


HEAD_SHA = "1a2b3c4d5e" * 4
FIRST_ROUND_TABLE = HEADER + (
    "| goal | 5 | every item is met | 2 | a miss shows at once |\n"
    "| architecture | 5 | one function and no new module | 2 | small |\n"
    "| correctness | 4 | odd input is refused. Check: the refusal text. | 3 | seen in review |\n"
    "| conventions | 4 | names follow the house style | 1 | none |\n"
    "| tests | 5 | each rule fails on the old code. | 1 | none |\n"
)
FIRST_FINDING = "- P3 · the help text names the wrong file · `tool/report.py:12` · **open**\n"
FIRST_ROUND_COMMENT = f"""### AI review · round 1 · Approve · **4.60/5**

| Lane | Quality | Risk |
|---|---|---|
| goal | 5/5 clean | 2/5 loud |
| architecture | 5/5 clean | 2/5 loud |
| correctness | 4/5 nits | 3/5 visible |
| conventions | 4/5 nits | 1/5 none |
| tests | 5/5 clean | 1/5 none |

**Composite risk: 3/5**: a person is called at 5/5.

- ✅ **goal**: every item is met. _Nothing to check._
- ✅ **architecture**: one function and no new module. _Nothing to check._
- ✅ **correctness**: odd input is refused. **Check:** the refusal text.
- ✅ **conventions**: names follow the house style. _Nothing to check._
- ✅ **tests**: each rule fails on the old code. _Nothing to check._

**Findings**
{FIRST_FINDING}
Reviewed at {HEAD_SHA}.
<!-- helm-review {{"round":1,"sha":"{HEAD_SHA}","verdict":"approve","mean":4.6,"risk":3,"lanes":{{"goal":[5,2],"architecture":[5,2],"correctness":[4,3],"conventions":[4,1],"tests":[5,1]}}}} -->
"""
OLDER_HIDDEN_LINE = '<!-- helm-review {"round":7,"sha":"old","verdict":"approve","mean":1.0,"risk":1,"lanes":{}} -->'
LATER_ROUND_TABLE = HEADER + (
    "| goal | 5 | every item is still met | 2 | loud |\n"
    "| architecture | 5 | unchanged | 2 | loud |\n"
    "| correctness | 5 | the refusal now names the fix | 3 | visible |\n"
    "| conventions | 4 | one long line is left | 1 | none |\n"
    "| tests | 3 | the empty input has no test. Check: an empty file by hand. | 4 | quiet |\n"
)
LATER_FINDINGS = (
    "- P3 · the help text names the wrong file · `tool/report.py:12` · **fixed** in 9f8e7d6\n\n"
    "- P2 · no test runs the empty input · `tool/tests/test_report.py` · **open**: the next round adds it\n"
)
LATER_ROUND_COMMENT = f"""### AI review · round 2 · Approve · **4.40/5** (was 4.60)

| Lane | Quality | Risk |
|---|---|---|
| goal | 5/5 clean | 2/5 loud |
| architecture | 5/5 clean | 2/5 loud |
| correctness | 5/5 clean _(was 4)_ | 3/5 visible |
| conventions | 4/5 nits | 1/5 none |
| tests | 3/5 fixes _(was 5)_ | 4/5 quiet |

**Composite risk: 4/5**: a person is called at 5/5.

- ✅ **goal**: every item is still met. _Nothing to check._
- ✅ **architecture**: unchanged. _Nothing to check._
- ✅ **correctness**: the refusal now names the fix. _Nothing to check._
- ✅ **conventions**: one long line is left. _Nothing to check._
- 🟡 **tests**: the empty input has no test. **Check:** an empty file by hand.

**Findings**
- P3 · the help text names the wrong file · `tool/report.py:12` · **fixed** in 9f8e7d6
- P2 · no test runs the empty input · `tool/tests/test_report.py` · **open**: the next round adds it

Reviewed at {HEAD_SHA}.
<!-- helm-review {{"round":2,"sha":"{HEAD_SHA}","verdict":"approve","mean":4.4,"risk":4,"lanes":{{"goal":[5,2],"architecture":[5,2],"correctness":[5,3],"conventions":[4,1],"tests":[3,4]}}}} -->
"""


def print_comment(
    folder: Path, table: str, findings: str, earlier_comments: str, review: str = "approve", sha: str = HEAD_SHA
) -> CommandResult:
    """The comment the script prints for a round, its two files written as the lead writes them."""
    findings_file, comments_file = folder / "findings.md", folder / "comments.md"
    findings_file.write_text(findings, encoding="utf-8")
    comments_file.write_text(earlier_comments, encoding="utf-8")
    options = ["--comment", str(findings_file), "--previous", str(comments_file), "--sha", sha, "--review", review]
    return fold(table, *options)


def test_comment__when_no_earlier_comment_carries_a_hidden_line__then_the_first_round_is_printed_uncompared(tmp_path):
    printed = print_comment(tmp_path, FIRST_ROUND_TABLE, FIRST_FINDING, "Ready for a look.\n")

    assert (printed.exit_code, printed.stdout) == (0, FIRST_ROUND_COMMENT), printed


def test_comment__when_earlier_comments_carry_hidden_lines__then_the_round_is_compared_with_the_last_one(tmp_path):
    earlier_comments = f"{OLDER_HIDDEN_LINE}\n{FIRST_ROUND_COMMENT}".replace("\n", "\r\n")

    printed = print_comment(tmp_path, LATER_ROUND_TABLE, LATER_FINDINGS, earlier_comments)

    assert (printed.exit_code, printed.stdout) == (0, LATER_ROUND_COMMENT), printed


@pytest.mark.parametrize(
    ("table", "script_verdict"),
    [(lanes_table(), APPROVE), (lanes_table(goal=("4", "5")), PERSON)],
    ids=["over approve", "over a person must look"],
)
def test_comment__when_the_review_is_stricter_than_the_script__then_one_line_under_the_heading_says_so(
    tmp_path, table, script_verdict
):
    findings = "- P1 · the empty input crashes · `tool/report.py:40` · **open**\n"

    printed = print_comment(tmp_path, table, findings, "", review="request-changes")

    lines = printed.stdout.splitlines()
    assert lines[0].startswith("### AI review · round 1 · Request changes · "), printed
    assert lines[2] == f"The lanes script says {script_verdict}; a finding forces request changes.", printed
    assert '"verdict":"request-changes"' in lines[-1], printed


@pytest.mark.parametrize(
    ("changed", "named"),
    [
        ({"findings": "- P2 · the empty input crashes · `tool/report.py:40`\n"}, "line 1 of"),
        ({"earlier_comments": '<!-- helm-review {"round":1, -->\n'}, "helm-review line"),
        ({"table": FIRST_ROUND_TABLE.replace(HEADER_ROW, SWAPPED_HEADER)}, "header row"),
        ({"sha": "1a2b3c4"}, "full 40-character"),
        ({"table": FIRST_ROUND_TABLE + "| goal | 2 | again | 2 | loud |\n"}, "scored 2 times"),
    ],
    ids=["finding without an outcome", "damaged hidden line", "swapped header", "short sha", "lane scored twice"],
)
def test_comment__when_an_input_cannot_be_copied_faithfully__then_nothing_is_printed_and_the_fix_is_named(
    tmp_path, changed, named
):
    inputs = {"table": FIRST_ROUND_TABLE, "findings": FIRST_FINDING, "earlier_comments": ""} | changed

    printed = print_comment(tmp_path, **inputs)

    assert (printed.exit_code, printed.stdout) == (2, ""), printed
    assert named in printed.stderr, printed


def test_comment__when_the_script_is_stricter_than_the_review__then_the_heading_takes_the_scripts_verdict(tmp_path):
    printed = print_comment(tmp_path, lanes_table(correctness=("2", "2")), "", "")

    lines = printed.stdout.splitlines()
    assert lines[0].startswith("### AI review · round 1 · Request changes · "), printed
    assert lines[2] == "| Lane | Quality | Risk |", printed
    assert any(line.startswith("- ❌ **correctness**: ") for line in lines), printed
    assert lines[lines.index("**Findings**") + 1] == "- none", printed


def test_comment__when_the_composite_risk_passes_the_scale__then_only_the_visible_line_is_capped(tmp_path):
    printed = print_comment(tmp_path, lanes_table(goal=("4", "5"), tests=("4", "5")), "", "")

    assert "**Composite risk: 5/5**: a person is called at 5/5." in printed.stdout.splitlines(), printed
    assert '"risk":6' in printed.stdout, printed
