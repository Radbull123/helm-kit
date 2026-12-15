"""A task or a question names its brief by a pointer it carries, and the pointer is untrusted: it is never joined into a path.
It must match one pattern, name a listed domain file of the record's own module and the record's own id, and that file is
opened only at the exact real path the pointer names inside the memory's real root."""

from __future__ import annotations

import re

from harness_control_plane.memory.redact import scrub
from harness_control_plane.models import FrozenModel

# A CommonMark ATX heading line; group 1's length is its level.
HEADING = re.compile(r" {0,3}(#{1,6})(?:[ \t]|$)")
FENCE_OPEN = re.compile(r" {0,3}(`{3,}|~{3,})(.*)")
ANCHOR_TAG = re.compile(r'<a id="([^"]+)"></a>')
# An ATX heading's optional closing run of #s. One blank before it, not a run: a run backtracks quadratically on a long
# blank line, and the title's strip() removes the rest.
CLOSING_SEQUENCE = re.compile(r"(?:^|[ \t])#+[ \t]*$")
BACKTICK = "`"
# The only line endings CommonMark knows; str.splitlines() also splits on a form feed and other characters.
LINE_ENDING = re.compile(r"\r\n|\r|\n")


def fence_closer(line: str) -> re.Pattern[str] | None:
    """The line that closes the fenced block this line opens, or None when it opens none; a backtick run whose info string
    holds a backtick opens none, as CommonMark reads it."""
    opened = FENCE_OPEN.match(line)
    if opened is None or (opened.group(1)[0] == BACKTICK and BACKTICK in opened.group(2)):
        return None
    run = opened.group(1)
    return re.compile(rf" {{0,3}}{re.escape(run[0])}{{{len(run)},}}[ \t]*")


class HeadingBrief(FrozenModel):
    """A heading line whose anchors opened a brief: one text, shared by every anchor on that line."""

    level: int
    anchors: list[str]
    lines: list[str]


def finished_text(lines: list[str]) -> str:
    return scrub("\n".join(lines).strip())


def sections_of(text: str) -> dict[str, str]:
    """Each anchor a heading line outside a fenced block holds, and its brief: that heading without its marks and anchors,
    then every line up to the next such heading of the same or a higher level, or the end of the file; the first wins."""
    claimed: set[str] = set()
    every_brief: list[HeadingBrief] = []
    open_briefs: list[HeadingBrief] = []
    closer: re.Pattern[str] | None = None
    for line in LINE_ENDING.split(text):
        if closer is not None:
            if closer.fullmatch(line):
                closer = None
        elif (opened := fence_closer(line)) is not None:
            closer = opened
        elif (heading := HEADING.match(line)) is not None:
            level = len(heading.group(1))
            open_briefs = [brief for brief in open_briefs if brief.level < level]
            for brief in open_briefs:
                brief.lines.append(line)
            new_anchors = [anchor for anchor in dict.fromkeys(ANCHOR_TAG.findall(line)) if anchor not in claimed]
            if new_anchors:
                claimed.update(new_anchors)
                # The closing #s go first, so a # the anchor stood against stays in the title as CommonMark keeps it.
                title = ANCHOR_TAG.sub("", CLOSING_SEQUENCE.sub("", line[heading.end():])).strip()
                brief = HeadingBrief(level=level, anchors=new_anchors, lines=[title])
                every_brief.append(brief)
                open_briefs.append(brief)
            continue
        for brief in open_briefs:
            brief.lines.append(line)
    finished: dict[str, str] = {}
    for brief in every_brief:
        finished.update(dict.fromkeys(brief.anchors, finished_text(brief.lines)))
    return finished
