"""The one interpreter this repository runs on, so no command depends on which python3 a shell happened to resolve.

A release once passed on a tree that a second shell failed on an hour later: one shell's `python3` was 3.15, the
other's was 3.12, and nothing in the repository said which was meant. The version lives here, `.python-version` and
`pyproject.toml` declare it to uv, and `uv sync --group dev` makes the environment that the launcher re-executes into
and the tests run on.
"""

from __future__ import annotations

PINNED_PYTHON = (3, 12)
REPORT_VERSION_SCRIPT = "import sys; print('%d.%d' % sys.version_info[:2])"


def pinned_version() -> str:
    """The pinned version as it is written down: `3.12`."""
    return ".".join(str(part) for part in PINNED_PYTHON)
