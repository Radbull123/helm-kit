"""What a command says as it goes: one line per step, a mark, a short label and the fact that step established.

A person watching a long sync needs to see which step is running and what each one did; a log needs plain lines. Both
come from the same calls, and the difference is decided once, in `report_for`, so no other place asks whether the
output is a terminal.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TextIO

ESTABLISHED_MARK = "✓"
CAUTION_MARK = "!"
FAILED_MARK = "✗"
UNDONE_MARK = "↩"
GREEN = "\x1b[32m"
RED = "\x1b[31m"
YELLOW = "\x1b[33m"
RESET = "\x1b[0m"
ERASE_LINE = "\r\x1b[K"
LABEL_WIDTH = 14
NO_COLOR_VARIABLE = "NO_COLOR"
RUNNING = "  {label} …"
UNDO_LABEL = "undo"


class Caution(str):
    """A fact that is true and is not good news: a step that returns one is reported with a `!`, not a tick."""


class Report:
    """Says what each step established. A Report with no stream says nothing, which is what the tests want.

    On a terminal the running step's label stands on the line its result then replaces, because a silent run was once
    cancelled as hung. Colour is a second choice: a terminal without it still shows the label. With neither, lines are
    plain, with no escape sequence and no carriage return, so a log reads as a terminal without colour does.
    """

    def __init__(self, stream: TextIO | None = None, terminal: bool = False, coloured: bool = False) -> None:
        self.stream = stream
        self.terminal = terminal
        self.coloured = coloured

    def started(self, label: str) -> None:
        if self.stream is None or not self.terminal:
            return
        self.stream.write(RUNNING.format(label=label))
        self.stream.flush()

    def established(self, label: str, fact: str) -> None:
        self._line(ESTABLISHED_MARK, GREEN, label, fact)

    def cautioned(self, label: str, fact: str) -> None:
        self._line(CAUTION_MARK, YELLOW, label, fact)

    def failed(self, label: str, reason: str) -> None:
        """One line: the reason's first, because the closing lines carry the rest."""
        self._line(FAILED_MARK, RED, label, reason.split("\n", 1)[0])

    def undone(self, fact: str) -> None:
        self._line(UNDONE_MARK, YELLOW, UNDO_LABEL, fact)

    def _line(self, mark: str, colour: str, label: str, text: str) -> None:
        if self.stream is None:
            return
        shown_mark = f"{colour}{mark}{RESET}" if self.coloured else mark
        self.stream.write(f"{ERASE_LINE if self.terminal else ''}{shown_mark} {label.ljust(LABEL_WIDTH)}{text}\n")
        self.stream.flush()


def report_for(stream: TextIO | None, environ: Mapping[str, str]) -> Report:
    """A terminal gets the running label; colour is added unless `NO_COLOR` is set to something (no-color.org).

    A closed standard output is `None`: nothing is written to it, as `terminal_question()` counts it as no terminal.
    """
    if stream is None:
        return Report()
    terminal = stream.isatty()
    return Report(stream, terminal=terminal, coloured=terminal and not environ.get(NO_COLOR_VARIABLE))
