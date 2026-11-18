"""Splits a text into plain, id and PR tokens, so every screen links ids the same way; unknown ids stay plain text."""

from __future__ import annotations

from harness_control_plane.memory.graph import MemoryIndex
from harness_control_plane.memory.records import Kind
from harness_control_plane.models import FrozenModel


class TextToken(FrozenModel):
    text: str


class IdToken(FrozenModel):
    id: str
    kind: Kind


class PrToken(FrozenModel):
    pr: int


Token = TextToken | IdToken | PrToken


def split(index: MemoryIndex, text: str) -> list[Token]:
    pieces: list[Token] = []

    def add_text(fragment: str) -> None:
        if not fragment:
            return
        if pieces and isinstance(pieces[-1], TextToken):
            pieces[-1] = TextToken(text=pieces[-1].text + fragment)
        else:
            pieces.append(TextToken(text=fragment))

    position = 0
    for match in index.vocabulary.token.finditer(text):
        found_id, pr_number = match.group("id"), match.group("pr")
        if found_id and found_id not in index.records:
            continue
        add_text(text[position : match.start()])
        if found_id:
            pieces.append(IdToken(id=found_id, kind=index.records[found_id].kind))
        else:
            add_text(text[match.start() : match.start("pr") - 1])
            pieces.append(PrToken(pr=int(pr_number)))
        position = match.end()
    add_text(text[position:])
    return pieces
