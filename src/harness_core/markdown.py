"""What a `#` heading and a code fence are in a brief's file, by CommonMark's rules for those two: the one rule for doctor and
the Control Plane. It takes text and opens nothing, and it imports no pydantic, which the CLI starts without."""

from __future__ import annotations

import re

HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]|$)")
FENCE = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
# str.splitlines also breaks at a form feed and other separators, which end no line in CommonMark.
LINE_END = re.compile(r"\r\n|\r|\n")


def split_lines(text: str) -> list[str]:
    return LINE_END.split(text)


def heading_levels(lines: list[str]) -> list[int | None]:
    """For each line its heading level, 1 to 6; 0 when it is no heading; None when it is fenced code, the fences included."""
    levels: list[int | None] = []
    open_run = ""  # the run of ` or ~ that opened the block the line stands in
    for line in lines:
        fence = FENCE.match(line)
        run, after_run = fence.groups() if fence else ("", "")
        if open_run:
            levels.append(None)
            if run.startswith(open_run) and not after_run.strip(" \t"):
                open_run = ""
        elif run and not (run.startswith("`") and "`" in after_run):  # with a backtick after it, a backtick run is inline code
            levels.append(None)
            open_run = run
        else:
            heading = HEADING.match(line)
            levels.append(len(heading.group(1)) if heading else 0)
    return levels
