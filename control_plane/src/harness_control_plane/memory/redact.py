"""Hides secrets and personal data in text taken from memory before any screen shows it."""

from __future__ import annotations

import re
from typing import Any, NamedTuple


class ScrubRule(NamedTuple):
    pattern: re.Pattern[str]
    replacement: str


SCRUB_RULES: list[ScrubRule] = [
    ScrubRule(re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    ScrubRule(re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]+"), "[token]"),
    ScrubRule(re.compile(r"\b(?:sk-[\w-]{12,}|pk_[\w]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|npg_[A-Za-z0-9]{8,}|xox[bap]-[\w-]{10,}|AKIA[A-Z0-9]{12,})"), "[token]"),
    ScrubRule(re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){2,7}(?: ?[A-Z0-9]{1,4})?\b"), "[iban]"),
    ScrubRule(re.compile(r"\b\d{4}(?:[ -]\d{4}){2,}\b"), "[number]"),
    ScrubRule(re.compile(r"\+\d[\d ()-]{8,}\d"), "[phone]"),
    ScrubRule(re.compile(r"\(\d{3}\)\s?\d{3}-\d{4}"), "[phone]"),
    ScrubRule(re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b"), "[phone]"),
    ScrubRule(re.compile(r"\b\d{8,}\b"), "[number]"),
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
