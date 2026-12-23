"""The one check of the project file's `auto_compact` block, with its defaults, limits and sentences.

The kit's pydantic model and `hooks/project_settings.py` both call it. Standard library only: the hooks' reader is also
loaded by the `python3` found on PATH, which has no third-party package.
"""

from __future__ import annotations

from typing import Any

# The hand-off rule asks at the soft limit, a session compacts itself at the compaction point, and the ceiling lets a
# session through without a handoff.
DEFAULT_ENABLED = True
DEFAULT_SOFT_LIMIT_TOKENS = 600_000
DEFAULT_COMPACTION_POINT_TOKENS = 620_000
DEFAULT_CEILING_TOKENS = 660_000
NUMBER_DEFAULTS = {
    "soft_limit_tokens": DEFAULT_SOFT_LIMIT_TOKENS,
    "compaction_point_tokens": DEFAULT_COMPACTION_POINT_TOKENS,
    "ceiling_tokens": DEFAULT_CEILING_TOKENS,
}
DEFAULTS = {"enabled": DEFAULT_ENABLED, **NUMBER_DEFAULTS}
# Claude Code compacts this far below the window it is given (read in 2.1.329 and 2.1.330, measured live on 2.1.330),
# so the window the kit writes into the settings file is the compaction point plus this.
WINDOW_OFFSET_TOKENS = 33_000
MINIMUM_WINDOW_TOKENS = 100_000

KEY_NAMES = "enabled, soft_limit_tokens, compaction_point_tokens and ceiling_tokens"
UNKNOWN_KEYS = "auto_compact holds {names}, which it does not read; it takes only " + KEY_NAMES
NUMBERS_NOT_IN_ORDER = (
    "auto_compact needs soft_limit_tokens < compaction_point_tokens < ceiling_tokens, not {soft} / {point} / "
    "{ceiling}; set compaction_point_tokens above {soft} and below {ceiling} (at install, "
    "--compaction-point-tokens); to widen the numbers, install at the default, edit auto_compact in "
    ".harness/project.json and run helm-kit upgrade"
)
WINDOW_TOO_SMALL = (
    "auto_compact.compaction_point_tokens must be at least {least}, so that its window is at least {minimum}, the "
    "smallest Claude Code takes, not {point}"
)


class AutoCompactRule(ValueError):
    """A rule broken by values of the right types; its text is the sentence the owner reads."""


def checked_auto_compact(block: object) -> dict[str, Any]:
    """Every key of the block, with the default where it holds none. A broken rule raises `AutoCompactRule`, and a
    wrong type a plain `ValueError`."""
    if not isinstance(block, dict):
        raise ValueError(f"auto_compact must be an object holding {KEY_NAMES}")
    unknown = sorted(set(block) - set(DEFAULTS))
    if unknown:  # a typo such as `enable` must not silently leave the switch on
        raise AutoCompactRule(UNKNOWN_KEYS.format(names=", ".join(unknown)))
    checked = {**DEFAULTS, **block}
    if not isinstance(checked["enabled"], bool):
        raise ValueError(f"auto_compact.enabled must be true or false, not {checked['enabled']!r}")
    for key in NUMBER_DEFAULTS:
        if isinstance(checked[key], bool) or not isinstance(checked[key], int):
            raise ValueError(f"auto_compact.{key} must be a whole number of tokens, not {checked[key]!r}")
    soft, point, ceiling = (checked[key] for key in NUMBER_DEFAULTS)
    if not 0 < soft < point < ceiling:
        raise AutoCompactRule(NUMBERS_NOT_IN_ORDER.format(soft=soft, point=point, ceiling=ceiling))
    if point + WINDOW_OFFSET_TOKENS < MINIMUM_WINDOW_TOKENS:
        least = MINIMUM_WINDOW_TOKENS - WINDOW_OFFSET_TOKENS
        raise AutoCompactRule(WINDOW_TOO_SMALL.format(least=least, minimum=MINIMUM_WINDOW_TOKENS, point=point))
    return checked
