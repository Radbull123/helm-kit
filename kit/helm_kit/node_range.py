"""Whether a node version satisfies the Node range a release's front end states in its `engines.node`.

This is the one reading of that range, shared by the kit's preflight, `harness web check` and the Control Plane's
launcher, so the three never disagree about which Node a release runs on. It reads a small grammar on purpose, terms
`^X.Y.Z` or `>=X.Y.Z` joined by `||`, and calls anything else unreadable rather than guessing what npm would mean by it.
Standard library only: the harness imports it on every start.
"""

from __future__ import annotations

import re

TERM_SEPARATOR = "||"
TERM = re.compile(r"^(\^|>=)(\d+)\.(\d+)\.(\d+)$")
CARET = "^"
REPORTED_VERSION = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)")
# A caret range below major 1 means something else to npm (`^0.Y.Z` pins the minor), which no release needs.
LOWEST_CARET_MAJOR = 1

Version = tuple[int, int, int]


class UnreadableRange(ValueError):
    """The range is outside the grammar this module reads."""


def _terms(engines: str) -> list[re.Match[str]]:
    terms = [TERM.match(term.strip()) for term in engines.split(TERM_SEPARATOR)]
    if any(term is None or (term[1] == CARET and _lowest(term)[0] < LOWEST_CARET_MAJOR) for term in terms):
        raise UnreadableRange(engines)
    return terms


def _lowest(term: re.Match[str]) -> Version:
    return int(term[2]), int(term[3]), int(term[4])


def is_readable(engines: str) -> bool:
    try:
        _terms(engines)
    except UnreadableRange:
        return False
    return True


def allows(engines: str, version: str) -> bool:
    """Whether `version` (`X.Y.Z`) lies inside one of the range's terms; raises `UnreadableRange` for a range outside
    the grammar."""
    major, minor, patch = (int(part) for part in version.split("."))
    candidate = (major, minor, patch)
    for term in _terms(engines):
        lowest = _lowest(term)
        below_next_major = candidate < (lowest[0] + 1, 0, 0)
        if candidate >= lowest and (term[1] != CARET or below_next_major):
            return True
    return False


def version_of(reported: str) -> str | None:
    """`X.Y.Z` from what `node --version` printed (`v22.12.0`), or None when it printed no version."""
    matched = REPORTED_VERSION.match(reported.strip())
    return ".".join(matched.groups()) if matched else None
