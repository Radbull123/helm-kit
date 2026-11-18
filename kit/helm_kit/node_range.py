"""Whether a node version satisfies the Node range a release's front end states in its `engines.node`.

This is the one reading of that range, so that whatever asks which Node a release runs on gets one answer: the kit's
preflight reads it today, and `harness web check` and the Control Plane's launcher are to read it too. It reads a small
grammar on purpose, terms `^X.Y.Z` or `>=X.Y.Z` joined by `||`, and calls anything else unreadable rather than guessing
what npm would mean by it. Standard library only, because the harness will import it when it starts.
"""

from __future__ import annotations

import re

TERM_SEPARATOR = "||"
TERM = re.compile(r"^(?P<operator>\^|>=)(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)$")
CARET = "^"
# What node reports, `v22.12.0` or a pre-release such as `v22.12.0-rc.1`; the `v` is not part of the version.
REPORTED_VERSION = re.compile(r"^v?(?P<version>\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)$")
VERSION = re.compile(r"^(?P<major>\d+)\.(?P<minor>\d+)\.(?P<patch>\d+)(?P<prerelease>-[0-9A-Za-z.-]+)?$")
# A caret range below major 1 means something else to npm (`^0.Y.Z` pins the minor), which no release needs.
LOWEST_CARET_MAJOR = 1

Version = tuple[int, int, int]


class UnreadableRange(ValueError):
    """The range, or the version asked about, is outside the grammar this module reads."""


def _release_of(matched: re.Match[str]) -> Version:
    return int(matched["major"]), int(matched["minor"]), int(matched["patch"])


def _terms(engines: str) -> list[re.Match[str]]:
    terms = [TERM.match(term.strip()) for term in engines.split(TERM_SEPARATOR)]
    if any(
        term is None or (term["operator"] == CARET and _release_of(term)[0] < LOWEST_CARET_MAJOR) for term in terms
    ):
        raise UnreadableRange(engines)
    return terms


def is_readable(engines: str) -> bool:
    try:
        _terms(engines)
    except UnreadableRange:
        return False
    return True


def allows(engines: str, version: str) -> bool:
    """Whether `version` (`X.Y.Z`) lies inside one of the range's terms; raises `UnreadableRange` for a range or a
    version outside the grammar.

    A pre-release is never inside: npm lets one through only for a term that names a pre-release, and no term here can.
    """
    matched = VERSION.match(version)
    if matched is None:
        raise UnreadableRange(version)
    candidate = _release_of(matched)
    terms = _terms(engines)
    if matched["prerelease"]:
        return False
    for term in terms:
        lowest = _release_of(term)
        below_next_major = candidate < (lowest[0] + 1, 0, 0)
        if candidate >= lowest and (term["operator"] != CARET or below_next_major):
            return True
    return False


def version_of(reported: str) -> str | None:
    """`X.Y.Z`, with any pre-release tag, from what `node --version` printed (`v22.12.0`), or None when it printed no
    version."""
    matched = REPORTED_VERSION.match(reported.strip())
    return matched["version"] if matched else None
