#!/usr/bin/env python3
"""Fold the lane scores of a PR review into the verdict a merge may rely on.

The review's passes score each lane's quality and risk from 1 to 5 in one markdown table. A model that adds
them up in its head can round, skip a lane or read an off-scale number as a score, so this script applies the
fold the same way every time: the first rule that holds decides, and text it cannot read goes to a person.
It runs on the python3 found on PATH, so it imports the standard library only.

Usage:
    python3 -I review_lanes.py [--design] <<'EOF'
    | Lane | Quality | Why | Risk | Why |
    |---|---|---|---|---|
    | correctness | 4 | one nit in the error text | 2 | a wrong path fails loudly |
    EOF

With --comment the same table prints the round's PR comment instead, its numbers the fold's own:
    python3 -I review_lanes.py --comment FINDINGS --previous COMMENTS --sha SHA --review approve|request-changes
FINDINGS holds one line per finding, `- P2 · what breaks · where · **open**` (or fixed, or refuted); COMMENTS holds
the bodies of your earlier comments on the PR, empty before the first. Exit 0: printed. Exit 2: refused, see stderr.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from typing import NamedTuple

LANES = ("goal", "architecture", "correctness", "conventions", "tests")
DESIGN_LANE = "design"
HEADER_CELLS = ["Lane", "Quality", "Why", "Risk", "Why"]
HEADER_LANE = HEADER_CELLS[0]
ROW_CELLS = 5
QUALITY_CELL, WHY_CELL, RISK_CELL = 1, 2, 3
SCORE = re.compile(r"[1-5]")
SEPARATOR_ROW = re.compile(r"[|:\-\s]+")
BLOCK_QUALITY = 2
ELEVATED_RISK = 4
ESCALATE_RISK = 5
ELEVATED_LANES_FOR_A_STEP_UP = 2
HUNDREDTHS = 100
NOT_SCORED = "none"
APPROVE = "approve"
CHANGES_NEEDED = "changes needed"
PERSON_MUST_LOOK = "a person must look"
EXIT_APPROVED, EXIT_NOT_APPROVED = 0, 1
EXIT_PRINTED, EXIT_REFUSED = 0, 2
REVIEW_VERDICTS = {"approve": APPROVE, "request-changes": CHANGES_NEEDED}
STRICTNESS = (APPROVE, PERSON_MUST_LOOK, CHANGES_NEEDED)
HEADINGS = {APPROVE: "Approve", PERSON_MUST_LOOK: "A person must look", CHANGES_NEEDED: "Request changes"}
QUALITY_WORDS = ("wrong-approach", "defect", "fixes", "nits", "clean")
RISK_WORDS = ("none", "loud", "visible", "quiet", "irreversible")
FIXES_QUALITY = 3
CHECK_MARKER = "Check:"
# The comment's last line, which the next round and any script read through GitHub's API.
HIDDEN_PREFIX, HIDDEN_SUFFIX = "<!-- helm-review", "-->"
FINDING = re.compile(r"- P[0-4] · .+ · \*\*(?:fixed|open|refuted)\*\*.*")
FULL_SHA = re.compile(r"[0-9a-f]{40}")


class Lane(NamedTuple):
    name: str
    quality: int | None
    risk: int | None
    why: str = ""


class Fold(NamedTuple):
    verdict: str
    mean_quality: str
    composite_risk: int | None
    reasons: list[str]


class Previous(NamedTuple):
    """What the next comment needs from the last posted one."""

    number: int
    mean: float
    qualities: dict[str, int]


class ReviewRound(NamedTuple):
    sha: str
    review: str
    findings: list[str]
    previous: Previous | None


class Unprintable(Exception):
    """An input the comment cannot be printed from."""


def score(cell: str) -> int | None:
    """A cell is a score only when it holds exactly one digit from 1 to 5."""
    return int(cell) if SCORE.fullmatch(cell) else None


def table_rows(table: str) -> list[list[str]]:
    """The cells of every table row but the separator, each stripped of spaces and nothing else."""
    rows = []
    for line in table.splitlines():
        row = line.strip()
        if row.startswith("|") and not SEPARATOR_ROW.fullmatch(row):
            rows.append([cell.strip() for cell in row.removeprefix("|").removesuffix("|").split("|")])
    return rows


def header_problems(table: str) -> list[str]:
    """Scores are read by column, so the table must carry exactly one header in the order Appendix C gives."""
    headers = [cells for cells in table_rows(table) if cells[0] == HEADER_LANE]
    if len(headers) == 1 and headers[0] == HEADER_CELLS:
        return []
    return [f"the table needs one header row, | {' | '.join(HEADER_CELLS)} |: put it above the lanes, then fold again."]


def read_lanes(table: str) -> list[Lane]:
    """Every row of the table but its header and separator; a row of the wrong width has no score at all."""
    lanes = []
    for cells in table_rows(table):
        if cells[0] == HEADER_LANE:
            continue
        if len(cells) == ROW_CELLS:
            lanes.append(Lane(cells[0], score(cells[QUALITY_CELL]), score(cells[RISK_CELL]), cells[WHY_CELL]))
        else:
            lanes.append(Lane(cells[0], None, None))
    return lanes


def lane_problems(lanes: list[Lane], expected: tuple[str, ...]) -> list[str]:
    """Whatever keeps the table from holding exactly one usable row for each expected lane."""
    rows_per_lane = Counter(lane.name for lane in lanes)
    problems = [
        f"lane {name} was not scored: score it, then fold the table again." for name in expected if name not in rows_per_lane
    ]
    problems += [
        f"lane {name} was scored {count} times: keep one row for it, then fold the table again."
        for name, count in rows_per_lane.items()
        if name in expected and count > 1
    ]
    problems += [
        f"lane {name} is not a lane of this review: remove its row, or pass --design when the PR touches a UI path."
        for name in rows_per_lane
        if name not in expected
    ]
    problems += [
        f"lane {lane.name} has no usable quality or risk: score each 1 to 5, then fold the table again."
        for lane in lanes
        if lane.name in expected and (lane.quality is None or lane.risk is None)
    ]
    return problems


def composite_risk(risks: list[int]) -> int | None:
    """The highest lane risk, one step higher when two or more lanes are at elevated risk."""
    if not risks:
        return None
    elevated = sum(risk >= ELEVATED_RISK for risk in risks)
    return max(risks) + (1 if elevated >= ELEVATED_LANES_FOR_A_STEP_UP else 0)


def floored_mean(qualities: list[int]) -> str:
    """The exact mean cut, never rounded, to two places, so it never reads higher than it is."""
    if not qualities:
        return NOT_SCORED
    hundredths = math.floor(Fraction(sum(qualities), len(qualities)) * HUNDREDTHS)
    return f"{hundredths // HUNDREDTHS}.{hundredths % HUNDREDTHS:02d}"


def fold(lanes: list[Lane], expected: tuple[str, ...], header_problems: list[str]) -> Fold:
    """The first rule that holds decides the verdict; every rule that holds gives its reason."""
    counted = [lane for lane in lanes if lane.name in expected]
    qualities = [lane.quality for lane in counted if lane.quality is not None]
    risks = [lane.risk for lane in counted if lane.risk is not None]
    low_quality = [
        f"lane {lane.name} has quality {lane.quality}, so the PR does not merge: fix what its reason names."
        for lane in counted
        if lane.quality is not None and lane.quality <= BLOCK_QUALITY
    ]
    problems = header_problems + lane_problems(lanes, expected)
    composite = composite_risk(risks)
    escalated = []
    if composite is not None and composite >= ESCALATE_RISK:
        risky = [lane.name for lane in counted if lane.risk is not None and lane.risk >= ELEVATED_RISK]
        noun = "lane" if len(risky) == 1 else "lanes"
        escalated.append(
            f"composite risk {composite} comes from {noun} {', '.join(risky)}: a person must look before it merges."
        )
    if low_quality:
        verdict = CHANGES_NEEDED
    elif problems or escalated:
        verdict = PERSON_MUST_LOOK
    else:
        verdict = APPROVE
    return Fold(verdict, floored_mean(qualities), composite, low_quality + problems + escalated)


def finding_lines(path: Path) -> list[str]:
    """The findings as the comment shows them; a line in another shape is refused, never reworded."""
    findings = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        finding = line.strip()
        if not finding:
            continue
        if not FINDING.fullmatch(finding):
            raise Unprintable(
                f"line {number} of {path} is not a finding: write it as "
                "- P2 · what breaks · `file:line` · **open**, with fixed, open or refuted."
            )
        findings.append(finding)
    return findings


def previous_round(path: Path) -> Previous | None:
    """The numbers of the last hidden line in the earlier comments; None before the first one."""
    hidden = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(HIDDEN_PREFIX)]
    if not hidden:
        return None
    try:
        posted = json.loads(hidden[-1].strip().removeprefix(HIDDEN_PREFIX).removesuffix(HIDDEN_SUFFIX))
        qualities = {name: scores[0] for name, scores in posted["lanes"].items()}
        return Previous(int(posted["round"]), float(posted["mean"]), qualities)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as error:
        raise Unprintable(
            f"the last helm-review line in {path} is damaged: correct it in that file from its comment's "
            "numbers, then print again."
        ) from error


def scored(value: int, words: tuple[str, ...]) -> str:
    return f"{value}/5 {words[value - 1]}"


def lane_line(lane: Lane) -> str:
    """The lane's mark, the reviewer's sentence and what a person should look at."""
    mark = "❌" if lane.quality <= BLOCK_QUALITY else "🟡" if lane.quality == FIXES_QUALITY else "✅"
    sentence, marker, check = lane.why.partition(CHECK_MARKER)
    ending = f"**{CHECK_MARKER}** {check.strip()}" if marker else "_Nothing to check._"
    return f"- {mark} **{lane.name}**: {sentence.strip().rstrip('.')}. {ending}"


def comment(lanes: list[Lane], expected: tuple[str, ...], result: Fold, this_round: ReviewRound) -> str:
    """The round's comment, from a table with no problem; its verdict is the stricter of the script's and the review's."""
    by_name = {lane.name: lane for lane in lanes}
    rows = [by_name[name] for name in expected]
    previous = this_round.previous
    number = previous.number + 1 if previous else 1
    verdict = max(result.verdict, this_round.review, key=STRICTNESS.index)
    was = f" (was {previous.mean:.2f})" if previous else ""
    lines = [f"### AI review · round {number} · {HEADINGS[verdict]} · **{result.mean_quality}/5**{was}", ""]
    if verdict != result.verdict:
        lines += [f"The lanes script says {result.verdict}; a finding forces request changes.", ""]
    lines += ["| Lane | Quality | Risk |", "|---|---|---|"]
    for lane in rows:
        quality = scored(lane.quality, QUALITY_WORDS)
        before = previous.qualities.get(lane.name) if previous else None
        if before is not None and before != lane.quality:
            quality += f" _(was {before})_"
        lines.append(f"| {lane.name} | {quality} | {scored(lane.risk, RISK_WORDS)} |")
    risk = min(result.composite_risk, ESCALATE_RISK)
    lines += ["", f"**Composite risk: {risk}/5**: a person is called at {ESCALATE_RISK}/5.", ""]
    lines += [lane_line(lane) for lane in rows]
    lines += ["", "**Findings**", *(this_round.findings or ["- none"]), ""]
    hidden = {
        "round": number,
        "sha": this_round.sha,
        "verdict": HEADINGS[verdict].lower().replace(" ", "-"),
        "mean": float(result.mean_quality),
        "risk": result.composite_risk,
        "lanes": {lane.name: [lane.quality, lane.risk] for lane in rows},
    }
    lines.append(f"Reviewed at {this_round.sha}.")
    lines.append(f"{HIDDEN_PREFIX} {json.dumps(hidden, separators=(',', ':'))} {HIDDEN_SUFFIX}")
    return "\n".join(lines)


def print_comment(
    arguments: argparse.Namespace, lanes: list[Lane], expected: tuple[str, ...], result: Fold, problems: list[str]
) -> int:
    try:
        if None in (arguments.previous, arguments.sha, arguments.review):
            raise Unprintable("--comment needs --previous, --sha and --review: pass all three.")
        if not FULL_SHA.fullmatch(arguments.sha):
            raise Unprintable(f"--sha takes the full 40-character commit sha the review read, not {arguments.sha!r}.")
        if problems:
            raise Unprintable(problems[0])
        this_round = ReviewRound(
            arguments.sha,
            REVIEW_VERDICTS[arguments.review],
            finding_lines(arguments.comment),
            previous_round(arguments.previous),
        )
    except (Unprintable, OSError) as error:
        print(f"review_lanes.py: {error}", file=sys.stderr)
        return EXIT_REFUSED
    print(comment(lanes, expected, result, this_round))
    return EXIT_PRINTED


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fold a review's lanes table, read on stdin, into a verdict.")
    parser.add_argument("--design", action="store_true", help="the PR touches a UI path: the design lane is expected")
    parser.add_argument("--comment", type=Path, metavar="FINDINGS", help="print the round's PR comment instead")
    parser.add_argument("--previous", type=Path, metavar="COMMENTS", help="with --comment: your earlier comments on the PR")
    parser.add_argument("--sha", help="with --comment: the full commit sha the review read")
    parser.add_argument("--review", choices=REVIEW_VERDICTS, help="with --comment: the reviewer's verdict")
    arguments = parser.parse_args(argv)
    expected = (*LANES, DESIGN_LANE) if arguments.design else LANES
    table = sys.stdin.read()
    lanes, problems = read_lanes(table), header_problems(table)
    result = fold(lanes, expected, problems)
    if arguments.comment:
        return print_comment(arguments, lanes, expected, result, problems + lane_problems(lanes, expected))
    print(f"verdict: {result.verdict}")
    print(f"mean quality: {result.mean_quality}")
    print(f"composite risk: {NOT_SCORED if result.composite_risk is None else result.composite_risk}")
    for reason in result.reasons:
        print(f"- {reason}")
    return EXIT_APPROVED if result.verdict == APPROVE else EXIT_NOT_APPROVED


if __name__ == "__main__":
    sys.exit(main())
