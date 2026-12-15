"""A task or a question names its brief by a pointer it carries, and the pointer is untrusted: it is never joined into a path.
It must match one pattern, name a listed domain file of the record's own module and the record's own id, and that file is
opened only at the exact real path the pointer names inside the memory's real root."""

from __future__ import annotations

import re

from harness_control_plane.memory.redact import scrub

# A CommonMark ATX heading line; group 1's length is its level.
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]|$)")
FENCE_OPEN = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
ANCHOR_TAG = re.compile(r'<a id="([^"]+)"></a>')
# An ATX heading's optional closing run of #s. One blank before it, not a run: a run backtracks quadratically on a long
# blank line, and the title's strip() removes the rest.
CLOSING_SEQUENCE = re.compile(r"(?:^|[ \t])#+[ \t]*$")
BACKTICK = "`"


def fence_closer(line: str) -> re.Pattern[str] | None:
    """The line that closes the fenced block this line opens, or None when it opens none; a backtick run whose info string
    holds a backtick opens none, as CommonMark reads it."""
    opened = FENCE_OPEN.match(line)
    if opened is None or (opened.group(1)[0] == BACKTICK and BACKTICK in opened.group(2)):
        return None
    run = opened.group(1)
    return re.compile(rf" {{0,3}}{re.escape(run[0])}{{{len(run)},}}[ \t]*")


def finished_text(lines: list[str]) -> str:
    return scrub("\n".join(lines).strip())


def sections_of(text: str) -> dict[str, str]:
    """Each anchor a heading line outside a fenced block holds, and its brief: that heading without its marks and anchors,
    then every line up to the next such heading of the same or a higher level, or the end of the file; the first wins."""
    finished: dict[str, str] = {}
    lines_of: dict[str, list[str]] = {}
    level_of: dict[str, int] = {}
    closer: re.Pattern[str] | None = None
    for line in text.splitlines():
        if closer is not None:
            if closer.fullmatch(line):
                closer = None
        elif (opened := fence_closer(line)) is not None:
            closer = opened
        elif (heading := HEADING.match(line)) is not None:
            level = len(heading.group(1))
            for anchor in [anchor for anchor, open_level in level_of.items() if open_level >= level]:
                finished[anchor] = finished_text(lines_of.pop(anchor))
                del level_of[anchor]
            for lines in lines_of.values():
                lines.append(line)
            # The closing #s go first, so a # the anchor stood against stays in the title as CommonMark keeps it.
            title = ANCHOR_TAG.sub("", CLOSING_SEQUENCE.sub("", line[heading.end():])).strip()
            for anchor in ANCHOR_TAG.findall(line):
                if anchor not in finished and anchor not in level_of:
                    lines_of[anchor], level_of[anchor] = [title], level
            continue
        for lines in lines_of.values():
            lines.append(line)
    return {**finished, **{anchor: finished_text(lines) for anchor, lines in lines_of.items()}}
