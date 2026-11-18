"""Hides secrets and personal data in text taken from memory before any screen shows it."""

from __future__ import annotations

import re
from typing import Any

from harness_control_plane.models import FrozenModel


class ScrubRule(FrozenModel):
    pattern: re.Pattern[str]
    replacement: str


SCRUB_RULES: list[ScrubRule] = [
    ScrubRule(pattern=re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), replacement="[email]"),
    ScrubRule(pattern=re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"), replacement="[token]"),
    ScrubRule(pattern=re.compile(r"\b(?:sk-[\w-]{12,}|pk_[\w]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|npg_[A-Za-z0-9]{8,}|xox[bap]-[\w-]{10,}|AKIA[A-Z0-9]{12,})"), replacement="[token]"),
    ScrubRule(pattern=re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b"), replacement="[iban]"),
    ScrubRule(pattern=re.compile(r"\b\d{4}(?:[ -]\d{4}){2,}\b"), replacement="[number]"),
    ScrubRule(pattern=re.compile(r"\+\d[\d ()-]{8,}\d"), replacement="[phone]"),
    ScrubRule(pattern=re.compile(r"\(\d{3}\)\s?\d{3}-\d{4}"), replacement="[phone]"),
    ScrubRule(pattern=re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b"), replacement="[phone]"),
    ScrubRule(pattern=re.compile(r"\b\d{8,}\b"), replacement="[number]"),
]


def scrub(text: str) -> str:
    for rule in SCRUB_RULES:
        text = rule.pattern.sub(rule.replacement, text)
    return text


def scrub_value(value: Any) -> Any:
    """Scrubs a front-matter value: a string, or every string inside a list."""
    if isinstance(value, str):
        return scrub(value)
    if isinstance(value, list):
        return [scrub_value(item) for item in value]
    return value
