"""rec-tag-v1: the short hash of the one section an owner write binds to, computed from the raw file text (before any scrub)."""

from __future__ import annotations

import hashlib
import re
import unicodedata

FRONT_MATTER_FENCE = "---"
NO_TAG = "rec:none"
TAG_PREFIX = "rec:"
TAG_HEX_LENGTH = 8
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
ASCII_WHITESPACE_RUN = re.compile(r"[ \t\n\r\f\v]+")
OWN_SECTION_OF_KIND = {"question": "What the team would do", "escalation": "Recommendation", "decision": "Decision"}


def without_front_matter(text: str) -> str:
    """The same cut as the CLI's: everything after the first newline followed by the closing fence."""
    if not text.startswith(FRONT_MATTER_FENCE):
        return text
    _, separator, body = text[len(FRONT_MATTER_FENCE) :].partition(f"\n{FRONT_MATTER_FENCE}")
    return body if separator else text


def section_of(text: str, name: str) -> str:
    """The text under the first `## <name>…` heading up to the next `## ` heading or the end; empty when there is none (the CLI's rule)."""
    pattern = re.compile(rf"^## {re.escape(name)}[^\n]*\n(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE)
    match = pattern.search(without_front_matter(text))
    return match.group(1) if match else ""


def rec_tag_of(section: str) -> str:
    normalised = HTML_COMMENT.sub("", section.replace("\r\n", "\n"))
    normalised = ASCII_WHITESPACE_RUN.sub(" ", unicodedata.normalize("NFC", normalised)).strip()
    if not normalised:
        return NO_TAG
    return TAG_PREFIX + hashlib.sha256(normalised.encode("utf-8")).hexdigest()[:TAG_HEX_LENGTH]


def own_tag_of(kind: str, text: str) -> str:
    """The tag of a record's own section (question, escalation, decision); empty for kinds an owner never binds to."""
    section_name = OWN_SECTION_OF_KIND.get(kind)
    return rec_tag_of(section_of(text, section_name)) if section_name else ""
