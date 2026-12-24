"""Small text helpers, the one refusal form, and what a short text a person reads first may be, such as a record's bottom line. Every
area writes with them, so its messages, tables and refusals look the same."""

from __future__ import annotations

import re
import textwrap
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict

BOTTOM_LINE_MAX_CHARACTERS = 300
BOTTOM_LINE_MAX_SENTENCES = 3
# A sentence ends at . ! or ?, maybe closed by quotes or brackets, before a space or the end (not inside 1.5 or file.md).
# A lone digit or capital before the mark is a list marker ("1.", "Б."), not an end, in a typed --bottom-line too.
SENTENCE_END = re.compile(r"(?<!^[\dA-ZА-ЯІЇЄҐ])(?<!\s[\dA-ZА-ЯІЇЄҐ])[.!?]+[\"'”’)\]]*(?=\s|$)")
LETTER_OR_DIGIT = re.compile(r"[^\W_]")
SENTENCE_RULE = "a sentence ends at . ! or ? before a space"
CUT_MARK = "…"
END_MARKS = (".", "!", "?")
UNESCAPED_PIPE_PATTERN = re.compile(r"(?<!\\)\|")


class ShortTextRule(BaseModel):
    """The limits of one kind of short text, and the flag and words its refusal uses."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    flag: str
    max_characters: int
    max_sentences: int
    form: str


BOTTOM_LINE_RULE = ShortTextRule(
    flag="--bottom-line",
    max_characters=BOTTOM_LINE_MAX_CHARACTERS,
    max_sentences=BOTTOM_LINE_MAX_SENTENCES,
    form=f"1 to {BOTTOM_LINE_MAX_SENTENCES} sentences of at most {BOTTOM_LINE_MAX_CHARACTERS} characters that a person reads first: "
    "the verdict first, in plain words, readable without any other record (STANDARD §5)",
)


def utc_now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def comma_list(raw: str | None) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()] if raw else []


def as_list(value: object) -> list[str]:
    if value in (None, ""):
        return []
    return [str(item) for item in value] if isinstance(value, list) else [str(value)]


def universal_newlines(text: str) -> str:
    """`text` as `read_text` returns it: every CRLF and lone CR is an LF."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def one_line(text: str) -> str:
    return " ".join(text.split())


def table_row(*cells: object) -> str:
    return "| " + " | ".join(str(cell) for cell in cells) + " |"


def table_cell(text: str) -> str:
    """Keep a markdown table row on one line and its columns intact."""
    return one_line(text).replace("|", "\\|")


def refuse(message: str) -> SystemExit:
    return SystemExit(f"refused: {message}")


def sentences(text: str) -> list[str]:
    """The sentences of a folded text; a piece with no letter or digit is no sentence."""
    pieces, start = [], 0
    for sentence_end in SENTENCE_END.finditer(text):
        pieces.append(text[start:sentence_end.end()])
        start = sentence_end.end()
    pieces.append(text[start:])
    return [piece.strip() for piece in pieces if LETTER_OR_DIGIT.search(piece)]


def with_sentence_end(text: str) -> str:
    """The text with a full stop when it has no end mark, so what is written after it does not run into it."""
    return text if text.endswith(END_MARKS) else f"{text}."


def short_text_problem(text: str | None, rule: ShortTextRule, required: bool) -> str | None:
    """The refusal sentence for a text outside the rule, naming the first fault; None when it fits or may be absent."""
    if text is None:
        return f"{rule.flag} is missing, and this command writes a new record; give {rule.form}" if required else None
    measured = one_line(text)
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


def fitted_short_text(lead: str, words: str, rule: ShortTextRule) -> str:
    """A text that fits the rule by construction, for a writer who gave none. When it does not fit whole, it keeps the
    leading whole sentences that do and ends with " …", so a reader sees something was dropped; else it cuts inside the
    first one, at a word unless that would keep nothing after the lead. It is the lead alone only when there are no words."""
    whole_text = one_line(lead + words)
    all_sentences = sentences(whole_text)
    if len(all_sentences) <= rule.max_sentences and len(whole_text) <= rule.max_characters:
        return whole_text
    kept_sentences: list[str] = []
    for sentence in all_sentences[: rule.max_sentences]:
        if len(" ".join([*kept_sentences, sentence, CUT_MARK])) > rule.max_characters:
            break
        kept_sentences.append(sentence)
    if kept_sentences:
        return " ".join([*kept_sentences, CUT_MARK])
    # The whole text, not the first sentence: one that leaves no room for " …" must still be cut, or it ends unmarked.
    at_a_word = textwrap.shorten(whole_text, rule.max_characters, placeholder=CUT_MARK)
    if len(at_a_word.removesuffix(CUT_MARK)) > len(one_line(lead)):
        return at_a_word
    return whole_text[: rule.max_characters - len(CUT_MARK)] + CUT_MARK
