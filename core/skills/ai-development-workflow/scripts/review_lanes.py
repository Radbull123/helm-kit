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
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from collections import Counter
from fractions import Fraction
from typing import NamedTuple

LANES = ("goal", "architecture", "correctness", "conventions", "tests")
DESIGN_LANE = "design"
HEADER_LANE = "Lane"
ROW_CELLS = 5
QUALITY_CELL, RISK_CELL = 1, 3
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


class Lane(NamedTuple):
    name: str
    quality: int | None
    risk: int | None


class Fold(NamedTuple):
    verdict: str
    mean_quality: str
    composite_risk: int | None
    reasons: list[str]


def score(cell: str) -> int | None:
    """A cell is a score only when it holds exactly one digit from 1 to 5."""
    return int(cell) if SCORE.fullmatch(cell) else None


def read_lanes(table: str) -> list[Lane]:
    """Every row of the table but its header and separator; a row of the wrong width has no score at all."""
    lanes = []
    for line in table.splitlines():
        row = line.strip()
        if not row.startswith("|") or SEPARATOR_ROW.fullmatch(row):
            continue
        cells = [cell.strip() for cell in row.removeprefix("|").removesuffix("|").split("|")]
        if cells[0] == HEADER_LANE:
            continue
        if len(cells) == ROW_CELLS:
            lanes.append(Lane(cells[0], score(cells[QUALITY_CELL]), score(cells[RISK_CELL])))
        else:
            lanes.append(Lane(cells[0], None, None))
    return lanes


def lane_problems(lanes: list[Lane], expected: tuple[str, ...]) -> list[str]:
    """Whatever keeps the table from holding exactly one usable row for each expected lane."""
    named = Counter(lane.name for lane in lanes)
    problems = [
        f"lane {name} was not scored: score it, then fold the table again." for name in expected if name not in named
    ]
    problems += [
        f"lane {name} was scored {count} times: keep one row for it, then fold the table again."
        for name, count in named.items()
        if name in expected and count > 1
    ]
    problems += [
        f"lane {name} is not a lane of this review: remove its row, or pass --design when the PR touches a UI path."
        for name in named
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


def fold(lanes: list[Lane], expected: tuple[str, ...]) -> Fold:
    """The first rule that holds decides the verdict; every rule that holds gives its reason."""
    counted = [lane for lane in lanes if lane.name in expected]
    qualities = [lane.quality for lane in counted if lane.quality is not None]
    risks = [lane.risk for lane in counted if lane.risk is not None]
    low_quality = [
        f"lane {lane.name} has quality {lane.quality}, so the PR does not merge: fix what its reason names."
        for lane in counted
        if lane.quality is not None and lane.quality <= BLOCK_QUALITY
    ]
    problems = lane_problems(lanes, expected)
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fold a review's lanes table, read on stdin, into a verdict.")
    parser.add_argument("--design", action="store_true", help="the PR touches a UI path: the design lane is expected")
    expected = (*LANES, DESIGN_LANE) if parser.parse_args(argv).design else LANES
    result = fold(read_lanes(sys.stdin.read()), expected)
    print(f"verdict: {result.verdict}")
    print(f"mean quality: {result.mean_quality}")
    print(f"composite risk: {NOT_SCORED if result.composite_risk is None else result.composite_risk}")
    for reason in result.reasons:
        print(f"- {reason}")
    return EXIT_APPROVED if result.verdict == APPROVE else EXIT_NOT_APPROVED


if __name__ == "__main__":
    sys.exit(main())
