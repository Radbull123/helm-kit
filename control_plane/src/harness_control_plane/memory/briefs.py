"""A task or a question names its brief by a pointer it carries, and the pointer is untrusted: nothing is opened until it
matches one pattern and names a listed domain file of the record's own module and the record's own id, and that file is
opened only at the exact real path the pointer names inside the memory's real root, never through a link at the file's own name."""

from __future__ import annotations

import json
import os
import re
from functools import partial
from pathlib import Path

from pydantic import BaseModel

from harness_control_plane.memory.redact import scrub
from harness_control_plane.memory.sources import FileMemo, Source
from harness_control_plane.services.memory_port import Brief, BriefPointer, BriefReason, BriefShown, BriefUnresolved, Record

BRIEF_KEY = "brief"
MODULES_FOLDER = "modules"
DOMAIN_FOLDER = "domain"
POINTER = re.compile(r"modules/(?P<module>[^/]+)/domain/(?P<name>[^/]+\.md)#(?P<anchor>[^#]+)")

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


class HeadingBrief(BaseModel):
    """A heading line whose anchors opened a brief: one text, shared by every anchor on that line, its lines growing as the scan reads on."""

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


def read_sections(real_path: str) -> dict[str, str]:
    """Opened at its real path; a link put at that name after the check is not followed, and a folder raises."""
    with open(real_path, encoding="utf-8", errors="replace", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW)) as domain_file:
        return sections_of(domain_file.read())


def unresolved(file: str, anchor: str, own_module: str, reason: BriefReason) -> BriefUnresolved:
    return BriefUnresolved(state="unresolved", file=scrub(file), anchor=scrub(anchor), module=scrub(own_module), reason=reason)


def question_module(front: dict[str, object]) -> str:
    """A question's own module is its module field when that is text; a list, or no field, names none."""
    module = front.get("module")
    return module if isinstance(module, str) else ""


class BriefReader:
    """One load's domain files, keyed as a pointer names them, read through the load's memo. A pointer is matched as read from
    its file, before the scrub, so a name the scrubber would change still resolves; only what a reply echoes is scrubbed."""

    def __init__(self, memory: Path, memo: FileMemo, domain_sources: list[Source]) -> None:
        self.real_root = os.path.realpath(memory)
        self.memo = memo
        self.locations = {f"{MODULES_FOLDER}/{source.module_hint}/{DOMAIN_FOLDER}/{os.path.basename(source.location)}": source.location
                          for source in domain_sources}

    def with_brief(self, record: Record) -> Record:
        """Only an absent key means no brief; a key present, even null or empty, resolves or says why it does not."""
        if record.brief_pointer is None:
            return record
        return record.model_copy(update={"brief": self.brief_of(record.brief_pointer)})

    def brief_of(self, brief_pointer: BriefPointer) -> Brief:
        own_module = brief_pointer.module
        if not isinstance(brief_pointer.value, str):
            return unresolved(json.dumps(brief_pointer.value), "", own_module, "elsewhere")
        pointer = POINTER.fullmatch(brief_pointer.value)
        if pointer is None:
            return unresolved(brief_pointer.value, "", own_module, "elsewhere")
        name, anchor = pointer["name"], pointer["anchor"]
        file = f"{MODULES_FOLDER}/{pointer['module']}/{DOMAIN_FOLDER}/{name}"
        if pointer["module"] != own_module or anchor != brief_pointer.record_id:
            return unresolved(file, anchor, own_module, "elsewhere")
        sections = self.sections_in(file, own_module, name)
        if sections is None:
            return unresolved(file, anchor, own_module, "no-file")
        text = sections.get(anchor)
        if text is None:
            return unresolved(file, anchor, own_module, "no-anchor")
        if not text:
            return unresolved(file, anchor, own_module, "empty")
        return BriefShown(state="shown", file=scrub(file), anchor=scrub(anchor), text=text)

    def sections_in(self, file: str, own_module: str, name: str) -> dict[str, str] | None:
        """None unless the listed file's real path is exactly the one the pointer names inside the real root; an error is
        never kept in the memo."""
        location = self.locations.get(file)
        real_path = os.path.join(self.real_root, MODULES_FOLDER, own_module, DOMAIN_FOLDER, name)
        if location is None or os.path.realpath(location) != real_path:
            return None
        try:
            return self.memo.read(location, partial(read_sections, real_path))
        except OSError:
            return None
