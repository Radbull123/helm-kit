"""Knowledge claims (`harness learn`): a line in a topic file and its place in the domain INDEX, written together so the index never lags."""

from __future__ import annotations

import argparse
import re
from dataclasses import dataclass
from pathlib import Path

from harness_core.memory.git import memory_repo_root, run_git
from harness_core.memory.models import FileChange, GitFailure, GitNotFound
from harness_core.memory.repository import MIGRATION_STANDARD_VERSION, Memory, next_record_number, record_number, uncommitted_states
from harness_core.records.models import CommitDetails, RecordWrite
from harness_core.records.rules import default_author, reason_text
from harness_core.text import UNESCAPED_PIPE_PATTERN, one_line, refuse, utc_now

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
DOMAIN_INDEX_ROW_FORM = "| [{topic}]({topic}) | what it holds | open it when | date |"
UNTRACKED_STATUS = "??"


@dataclass
class IndexRow:
    """A topic file's row in a domain INDEX table, split on its pipes."""

    line_number: int
    cells: list[str]


def claim_anchors(memory: Memory, module: str) -> dict[str, list[Path]]:
    anchors: dict[str, list[Path]] = {}
    for path in memory.domain_files(module):
        for claim_id in CLAIM_ANCHOR_PATTERN.findall(path.read_text()):
            anchors.setdefault(claim_id, []).append(path)
    return anchors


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


def adds_only_the_topic_row(memory: Memory, index_path: Path, topic: str) -> bool:
    """The INDEX diff against HEAD adds one line, the topic's row, and removes nothing."""
    try:
        repo_root = memory_repo_root(memory.root)
        diff = run_git(repo_root, "diff", "HEAD", "--unified=0", "--", str(index_path.resolve().relative_to(repo_root)))
    except (GitFailure, GitNotFound, ValueError):
        return False
    changed = [line for line in diff.splitlines() if line[:1] in "+-" and not line.startswith(("+++", "---"))]
    return len(changed) == 1 and changed[0].startswith("+") and find_index_row([changed[0][1:]], topic) is not None


def new_topic_steps(memory: Memory, topic_path: Path, index_path: Path, states: dict[Path, str]) -> set[Path]:
    """The steps the missing-topic refusal prescribes are this claim's own: an untracked new topic file, and an INDEX diff that only adds its row."""
    accepted = {topic_path} if states.get(topic_path) == UNTRACKED_STATUS else set()
    if index_path in states and states[index_path] != UNTRACKED_STATUS and adds_only_the_topic_row(memory, index_path, topic_path.name):
        accepted.add(index_path)
    return accepted


def refuse_uncommitted_prose(memory: Memory, paths: list[Path], states: dict[Path, str], record_label: str, accepted: set[Path]) -> None:
    """A commit stages whole files, so a file that already holds uncommitted prose (perhaps another session's) is refused, never swept into this record."""
    for path in paths:
        if path in states and path not in accepted:
            raise refuse(
                f"{memory.relative(path)} has uncommitted changes, perhaps another session's prose; {record_label} would commit them as its own. "
                "Let the session that wrote them commit them (its Stop hook), or commit them with their own why, then run learn again"
            )


def build_claim(memory: Memory, module: str, args: argparse.Namespace) -> RecordWrite:
    if not args.topic:
        raise refuse(f"claims live in topic files since STANDARD v{MIGRATION_STANDARD_VERSION}. Use: harness learn {module} --topic <file> --claim … --source …")
    domain = memory.module_dir(module) / "domain"
    if Path(args.topic).name != args.topic or args.topic == "INDEX.md":
        raise refuse(f"--topic must name a topic file inside modules/{module}/domain/, not {args.topic!r}")
    topic_path = domain / args.topic
    if not topic_path.is_file():
        raise refuse(
            f"no topic file modules/{module}/domain/{args.topic}; create it directly, add its row to domain/INDEX.md "
            f"({DOMAIN_INDEX_ROW_FORM.format(topic=args.topic)}), then run learn again: the new file and its row are committed with the claim (STANDARD §6.9)"
        )
    anchors = claim_anchors(memory, module)
    claim_id = f"K-{next_record_number([record_number(anchor) for anchor in anchors]):0{CLAIM_NUMBER_WIDTH}d}"
    index_path = domain / "INDEX.md"
    index_text = index_with_claim(index_path.read_text(), args.topic, claim_id) if index_path.is_file() else None
    if index_text is None:
        raise refuse(f"modules/{module}/domain/INDEX.md has no row for {args.topic}; add it ({DOMAIN_INDEX_ROW_FORM.format(topic=args.topic)}), then run learn again (STANDARD §6.9)")
    texts = {path: path.read_text() for path in memory.domain_files(module)}
    if args.supersedes:
        if args.supersedes not in anchors:
            raise refuse(f"unknown claim {args.supersedes} in modules/{module}/domain/")
        old_path = anchors[args.supersedes][0]
        anchor_text = f'<a id="{args.supersedes}"></a>'
        old_lines = texts[old_path].splitlines()
        old_index = next(index for index, line in enumerate(old_lines) if anchor_text in line)
        if "~~" in old_lines[old_index]:
            raise refuse(f"{args.supersedes} is already replaced")
        bullet, claim_text = ("- ", old_lines[old_index][2:]) if old_lines[old_index].startswith("- ") else ("", old_lines[old_index])
        link = f"#{claim_id}" if old_path == topic_path else f"{args.topic}#{claim_id}"
        old_lines[old_index] = f"{bullet}~~{claim_text}~~ Replaced by [{claim_id}]({link})."
        texts[old_path] = "\n".join(old_lines) + "\n"
    observed = f"; observed at `{args.observed_rev}`" if args.observed_rev else ""
    claim_line = f'- <a id="{claim_id}"></a>**{claim_id}** {one_line(args.claim)} (source: {args.source}{observed}; {utc_now()[:10]})'
    texts[topic_path] = "\n".join(insert_before_sources(texts[topic_path].splitlines(), claim_line)) + "\n"
    changed_paths = [topic_path] + ([anchors[args.supersedes][0]] if args.supersedes and anchors[args.supersedes][0] != topic_path else [])
    checked_paths = [*changed_paths, index_path]
    states = uncommitted_states(memory, checked_paths)
    refuse_uncommitted_prose(memory, checked_paths, states, claim_id, new_topic_steps(memory, topic_path, index_path, states))
    commit = CommitDetails(
        owner=module, record_label=f"{claim_id} knowledge", summary=args.claim, record_path=f"modules/{module}/domain/{args.topic}#{claim_id}", modules=[module],
        author=default_author(), attribution="", reason=reason_text(args.why), source=args.source,
    )
    return RecordWrite(claim_id, [FileChange(path=path, text=texts[path]) for path in changed_paths] + [FileChange(path=index_path, text=index_text)], commit, claim_id)
