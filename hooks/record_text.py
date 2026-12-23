"""Reads a record file's frontmatter exactly as the harness CLI does (parse_record_text in src/harness_core/memory/repository.py), and also reports
every key the header names more than once, so a hook never reads a record differently from the system of record.

The four parsing functions are copied from src/harness_core/memory/; tests/test_record_text.py checks parity against the live
CLI on the same texts. Text from git is bytes: decode it as UTF-8 and translate line ends the way Path.read_text()
does (CRLF and lone CR become LF), because the CLI reads records with read_text(). Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

INTEGER_TEXT = re.compile(r"-?[0-9]+")
FRONTMATTER_FENCE = "---\n"
CLOSING_FENCE = "\n---\n"


class RecordTextError(ValueError):
    """The text is not a record the CLI can read."""


@dataclass(frozen=True)
class RecordText:
    fields: dict
    body: str
    repeated_keys: tuple[str, ...]


def split_flow_items(inner: str) -> list[str]:
    items: list[str] = []
    depth, in_quotes, current = 0, False, ""
    for index, character in enumerate(inner):
        if character == '"' and (index == 0 or inner[index - 1] != "\\"):
            in_quotes = not in_quotes
        if not in_quotes and character in "[{":
            depth += 1
        elif not in_quotes and character in "]}":
            depth -= 1
        if character == "," and depth == 0 and not in_quotes:
            items.append(current.strip())
            current = ""
            continue
        current += character
    items.append(current.strip())
    return items


def parse_yaml_value(raw_value: str) -> object:
    text = raw_value.strip()
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        return [parse_yaml_value(item) for item in split_flow_items(inner)] if inner else []
    if text.startswith("{") and text.endswith("}"):
        inner = text[1:-1].strip()
        return (
            {
                key.strip(): parse_yaml_value(item)
                for key, _, item in (entry.partition(":") for entry in split_flow_items(inner))
            }
            if inner
            else {}
        )
    if text.startswith('"'):
        return json.loads(text)
    if text.startswith("'") and text.endswith("'"):
        return text[1:-1].replace("''", "'")
    if text in ("", "null", "~"):
        return None
    if text in ("true", "false"):
        return text == "true"
    if INTEGER_TEXT.fullmatch(text):
        return int(text)
    return re.split(r"\s+#", text, maxsplit=1)[0]


def parse_frontmatter(header: str) -> tuple[dict, tuple[str, ...]]:
    """The CLI's parse_frontmatter, plus the keys it assigned more than once (the CLI silently keeps the last)."""
    fields: dict = {}
    seen: set[str] = set()
    repeated: list[str] = []
    block_list_key: str | None = None
    for line in header.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if block_list_key and stripped.startswith("- "):
            fields[block_list_key].append(parse_yaml_value(stripped[2:]))
            continue
        key, _, value = line.partition(":")
        if line.startswith((" ", "\t")):
            continue
        block_list_key = key.strip() if not value.strip() else None
        if key.strip() in seen and key.strip() not in repeated:
            repeated.append(key.strip())
        seen.add(key.strip())
        fields[key.strip()] = [] if block_list_key else parse_yaml_value(value)
    return fields, tuple(repeated)


def cli_text(raw: bytes) -> str:
    """What Path.read_text() hands the CLI: UTF-8, with universal newlines."""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise RecordTextError(f"not UTF-8 ({error})") from error
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_record_text(text: str) -> RecordText:
    if not text.startswith(FRONTMATTER_FENCE):
        raise RecordTextError("no frontmatter")
    header, separator, body = text[len(FRONTMATTER_FENCE) :].partition(CLOSING_FENCE)
    if not separator:
        header, separator, body = text[len(FRONTMATTER_FENCE) :].partition(FRONTMATTER_FENCE)
    if not separator:
        raise RecordTextError("no closing frontmatter line")
    try:
        fields, repeated = parse_frontmatter(header)
    except (ValueError, IndexError) as error:
        raise RecordTextError(f"frontmatter unreadable ({error})") from error
    return RecordText(fields, body, repeated)
