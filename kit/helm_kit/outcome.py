"""How a command ends: done, refused before it wrote anything, or failed and undone."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2


class StepFailed(Exception):
    """One step of a command failed; the command undoes what it wrote."""


@dataclass(frozen=True)
class Refusal:
    reason: str


class Refused(Exception):
    """A check found reasons to stop before the first write."""

    def __init__(self, refusals: Sequence[Refusal]) -> None:
        super().__init__("; ".join(refusal.reason for refusal in refusals))
        self.refusals = tuple(refusals)


def refusing(reason: str) -> Refused:
    """One reason to stop, ready to raise."""
    return Refused([Refusal(reason)])


def refuse_if_any(refusals: Sequence[Refusal]) -> None:
    if refusals:
        raise Refused(refusals)


@dataclass(frozen=True)
class Result:
    exit_code: int
    lines: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return self.exit_code == EXIT_OK

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def completed(*lines: str) -> Result:
    return Result(EXIT_OK, lines)


def failed(*lines: str) -> Result:
    return Result(EXIT_FAILED, lines)


def refused(refusals: Sequence[Refusal]) -> Result:
    return Result(EXIT_REFUSED, ("refused:", *(f"- {refusal.reason}" for refusal in refusals)))


def refused_because(reason: str) -> Result:
    return refused([Refusal(reason)])
