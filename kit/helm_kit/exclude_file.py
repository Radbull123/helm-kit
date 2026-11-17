"""The kit's marked block in a host repo's .git/info/exclude, which hides the kit's paths from `git status`.

One block per project: the project's place inside the host repo is part of both marker lines, so two projects of
one host repo never touch each other's lines.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path

BLOCK_START = "# >>> helm-kit {project_prefix} (written by helm-kit; rewritten on upgrade, removed on uninstall)"
BLOCK_END = "# <<< helm-kit {project_prefix}"
GITIGNORE_SPECIAL_CHARACTER = re.compile(r"([\\*?\[\]])")
ESCAPED_TRAILING_SPACE = "\\ "
# The host's own lines pass through unchanged: bytes that are not UTF-8 survive, and no line end is translated,
# so a line that ends in \r\n keeps its \r.
AS_THE_HOST_WROTE_IT = {"encoding": "utf-8", "errors": "surrogateescape", "newline": ""}


def exclude_pattern(repo_path: str) -> str:
    """A path as a gitignore pattern that matches exactly that path."""
    pattern = GITIGNORE_SPECIAL_CHARACTER.sub(r"\\\1", repo_path)
    return pattern[:-1] + ESCAPED_TRAILING_SPACE if pattern.endswith(" ") else pattern


def read_lines(exclude_file: Path) -> list[str]:
    if not exclude_file.exists():
        return []
    with exclude_file.open(**AS_THE_HOST_WROTE_IT) as file:
        lines = file.read().split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def write_lines(exclude_file: Path, lines: Sequence[str]) -> None:
    with exclude_file.open("w", **AS_THE_HOST_WROTE_IT) as file:
        file.write("".join(f"{line}\n" for line in lines))


def lines_outside_block(lines: Sequence[str], project_prefix: str) -> list[str]:
    block_start = BLOCK_START.format(project_prefix=project_prefix)
    block_end = BLOCK_END.format(project_prefix=project_prefix)
    kept_lines = []
    inside_block = False
    for line in lines:
        if line == block_start:
            inside_block = True
        elif line == block_end and inside_block:
            inside_block = False
        elif not inside_block:
            kept_lines.append(line)
    return kept_lines


def write_block(exclude_file: Path, project_prefix: str, block_lines: Sequence[str]) -> None:
    """Replaces this project's block, or appends it after the lines already in the file."""
    other_lines = lines_outside_block(read_lines(exclude_file), project_prefix)
    exclude_file.parent.mkdir(parents=True, exist_ok=True)
    block = [
        BLOCK_START.format(project_prefix=project_prefix),
        *block_lines,
        BLOCK_END.format(project_prefix=project_prefix),
    ]
    write_lines(exclude_file, [*other_lines, *block])


def remove_block(exclude_file: Path, project_prefix: str) -> None:
    """Takes this project's block out; a file without the block is not rewritten."""
    lines = read_lines(exclude_file)
    if BLOCK_START.format(project_prefix=project_prefix) in lines:
        write_lines(exclude_file, lines_outside_block(lines, project_prefix))
