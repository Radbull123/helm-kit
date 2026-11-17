"""Why the kit's sentences, not pydantic's, reach the owner: a refusal is a full sentence that names the fix, and
pydantic's own error text reads as a schema complaint about a field path.

A validator that enforces a rule of the kit raises `KitRule` with the sentence; anything else pydantic reports (a wrong
type, a missing key) is the file being malformed, which one fixed sentence per file says.
"""

from __future__ import annotations

from pydantic import ValidationError


class KitRule(ValueError):
    """A rule of the kit's own, raised by a validator; its text is the sentence the owner reads."""


def reasons_from(error: ValidationError, when_malformed: str) -> list[str]:
    """The kit's rules the value broke, in pydantic's order; `when_malformed` alone when it broke any other."""
    causes = [details.get("ctx", {}).get("error") for details in error.errors()]
    if not all(isinstance(cause, KitRule) for cause in causes):
        return [when_malformed]
    return [str(cause) for cause in causes]
