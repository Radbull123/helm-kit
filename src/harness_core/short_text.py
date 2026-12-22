"""One place states what a short human-facing text may be, so a record's bottom line (and later its short title) is
refused by one sentence wherever it is given, and the rule can be checked without starting the CLI. Each kind of text
is one ShortTextRule value: the functions take their limits from it. Standard library only: the harness runs under
`python -S`."""

from __future__ import annotations

import re
from typing import NamedTuple

BOTTOM_LINE_MAX_CHARACTERS = 300
BOTTOM_LINE_MAX_SENTENCES = 3
# A sentence ends at . ! or ?, maybe closed by quotes or brackets, before a space or the end: 1.5, v1.8 and file.md are no ends.
SENTENCE_END = re.compile(r"[.!?]+[\"'”’)\]]*(?=\s|$)")
LETTER_OR_DIGIT = re.compile(r"[^\W_]")
SENTENCE_RULE = "a sentence ends at . ! or ? before a space"


class ShortTextRule(NamedTuple):
    """The limits of one kind of short text, and the flag and words its refusal uses."""

    flag: str
    max_characters: int
    max_sentences: int
    form: str


BOTTOM_LINE_RULE = ShortTextRule(
    "--bottom-line",
    BOTTOM_LINE_MAX_CHARACTERS,
    BOTTOM_LINE_MAX_SENTENCES,
    f"1 to {BOTTOM_LINE_MAX_SENTENCES} sentences of at most {BOTTOM_LINE_MAX_CHARACTERS} characters that a person reads first: "
    "the verdict first, in plain words, readable without any other record (STANDARD §5)",
)


def folded(text: str) -> str:
    """The text on one line: what is measured, and what is stored."""
    return " ".join(text.split())


def sentences(text: str) -> list[str]:
    """The sentences of a folded text; a piece with no letter or digit is no sentence."""
    pieces, start = [], 0
    for sentence_end in SENTENCE_END.finditer(text):
        pieces.append(text[start:sentence_end.end()])
        start = sentence_end.end()
    pieces.append(text[start:])
    return [piece.strip() for piece in pieces if LETTER_OR_DIGIT.search(piece)]


def short_text_problem(text: str | None, rule: ShortTextRule, required: bool) -> str | None:
    """The refusal sentence for a text outside the rule, naming the first fault; None when it fits or may be absent."""
    if text is None:
        return f"{rule.flag} is missing, and this command writes a new record; give {rule.form}" if required else None
    measured = folded(text)
    sentence_count = len(sentences(measured))
    if not measured:
        fault = "is empty"
    elif not sentence_count:
        fault = "has no words"
    elif len(measured) > rule.max_characters:
        fault = f"is {len(measured)} characters"
    elif sentence_count > rule.max_sentences:
        fault = f"has {sentence_count} sentences ({SENTENCE_RULE})"
    else:
        return None
    return f"{rule.flag} {fault}; give {rule.form}"
