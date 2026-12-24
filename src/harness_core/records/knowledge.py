"""Where a knowledge claim (`harness learn`) goes: its line above a topic file's Sources, its id into the row and the range of the domain INDEX.
It works on text and opens no file."""

from __future__ import annotations

import re

from harness_core.memory.repository import record_number
from harness_core.records.models import IndexRow
from harness_core.text import UNESCAPED_PIPE_PATTERN

CLAIM_NUMBER_WIDTH = 3
CLAIM_ANCHOR_PATTERN = re.compile(r'<a id="(K-[0-9]+)"></a>')
# A K-id or a range of them in a domain INDEX row: "K-nnn", "K-nnn–K-mmm", "K-nnn…K-mmm".
CLAIM_RANGE_SEPARATOR = r"(?:–|…|—|\.\.\.|-)"
CLAIM_SPAN = rf"K-[0-9]+(?:{CLAIM_RANGE_SEPARATOR}K-[0-9]+)?"
CLAIM_SPAN_PATTERN = re.compile(rf"(?<![A-Za-z])K-([0-9]+)(?:({CLAIM_RANGE_SEPARATOR})K-([0-9]+))?")
# The claim list opens a parenthesis and ends at its close or at a "; note".
CLAIM_LIST_PATTERN = re.compile(rf"\(({CLAIM_SPAN}(?:, {CLAIM_SPAN})*)(?=[);])")
CLAIM_RANGE_LINE_PATTERN = re.compile(r"\((K-[0-9]+) to K-([0-9]+)\)")
FIRST_SECTION_PATTERN = re.compile(r"^## ", re.MULTILINE)
DEFAULT_CLAIM_RANGE_SEPARATOR = "–"
SHORTEST_LISTED_CLAIM_RANGE = 3
DOMAIN_INDEX_HOLDS_CELL = 2


def listed_claim_numbers(text: str) -> set[int]:
    numbers: set[int] = set()
    for match in CLAIM_SPAN_PATTERN.finditer(text):
        first = int(match.group(1))
        numbers.update(range(first, int(match.group(3) or first) + 1))
    return numbers


def row_claim_numbers(holds: str) -> set[int]:
    """The claims a row's Holds cell lists in its claim lists; ids named in notes do not count."""
    return {number for claim_list in CLAIM_LIST_PATTERN.finditer(holds) for number in listed_claim_numbers(claim_list.group(1))}


def index_scope_end(index_text: str) -> int:
    """Where the scope paragraph, which holds the claim range line, ends: at the first section heading."""
    first_section = FIRST_SECTION_PATTERN.search(index_text)
    return first_section.start() if first_section else len(index_text)


def render_claim_list(numbers: set[int], separator: str) -> str:
    """Runs of three or more consecutive claims become a range, as the domain INDEX files write them."""
    runs: list[list[int]] = []
    for number in sorted(numbers):
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    spans = []
    for run in runs:
        if len(run) >= SHORTEST_LISTED_CLAIM_RANGE:
            spans.append(f"K-{run[0]:0{CLAIM_NUMBER_WIDTH}d}{separator}K-{run[-1]:0{CLAIM_NUMBER_WIDTH}d}")
        else:
            spans.extend(f"K-{number:0{CLAIM_NUMBER_WIDTH}d}" for number in run)
    return ", ".join(spans)


def find_index_row(lines: list[str], topic: str) -> IndexRow | None:
    for line_number, line in enumerate(lines):
        cells = UNESCAPED_PIPE_PATTERN.split(line)
        if line.startswith("|") and len(cells) > DOMAIN_INDEX_HOLDS_CELL + 1 and f"]({topic})" in cells[1]:
            return IndexRow(line_number, cells)
    return None


def index_with_claim(index_text: str, topic: str, claim_id: str) -> str | None:
    """The domain INDEX with claim_id in the topic's row and in the claim range line; None when the topic has no row."""
    lines = index_text.splitlines()
    row = find_index_row(lines, topic)
    if row is None:
        return None
    holds = row.cells[DOMAIN_INDEX_HOLDS_CELL]
    claim_lists = list(CLAIM_LIST_PATTERN.finditer(holds))
    if claim_lists:
        claim_list = claim_lists[-1]
        separator = next((match.group(2) for match in CLAIM_SPAN_PATTERN.finditer(claim_list.group(1)) if match.group(2)), DEFAULT_CLAIM_RANGE_SEPARATOR)
        rendered = render_claim_list(listed_claim_numbers(claim_list.group(1)) | {record_number(claim_id)}, separator)
        holds = f"{holds[: claim_list.start(1)]}{rendered}{holds[claim_list.end(1) :]}"
    else:
        holds = f"{holds.rstrip()} ({claim_id}) "
    row.cells[DOMAIN_INDEX_HOLDS_CELL] = holds
    lines[row.line_number] = "|".join(row.cells)

    def extend_range(match: re.Match[str]) -> str:
        last = max(int(match.group(2)), record_number(claim_id))
        return f"({match.group(1)} to K-{last:0{CLAIM_NUMBER_WIDTH}d})"

    updated_text = "\n".join(lines) + "\n"
    scope_end = index_scope_end(updated_text)
    return CLAIM_RANGE_LINE_PATTERN.sub(extend_range, updated_text[:scope_end]) + updated_text[scope_end:]


def insert_before_sources(lines: list[str], new_line: str) -> list[str]:
    """A topic file ends with its Sources line; a new claim goes above it."""
    sources_index = next((index for index in range(len(lines) - 1, -1, -1) if lines[index].startswith("Sources:")), None)
    if sources_index is None:
        return [*lines, new_line]
    if sources_index > 0 and not lines[sources_index - 1].strip():
        return [*lines[: sources_index - 1], new_line, *lines[sources_index - 1 :]]
    return [*lines[:sources_index], new_line, "", *lines[sources_index:]]
