"""The YAML head and the Markdown sections of a record, as text only. A record the CLI rewrites must keep its bytes, which a YAML
library does not promise, so the small part of YAML that records use is read and written here."""

from __future__ import annotations

import json
import re

from harness_core.text import as_list

TARGET_TAG_PREFIX = "target:"
MAYBE_ANSWERED_TAG_PREFIX = "maybe-answered:"
RECORD_ID_TAG_PREFIXES = (MAYBE_ANSWERED_TAG_PREFIX, TARGET_TAG_PREFIX)
PLAIN_YAML_TEXT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:/@+-]*")
YAML_RESERVED_WORDS = ("null", "true", "false", "yes", "no", "on", "off", "~")
INTEGER_TEXT = re.compile(r"-?[0-9]+")
# YAML 1.1 and 1.2 readers turn these into numbers, so such text is always quoted.
NUMBER_LIKE_TEXT = re.compile(r"[-+]?(\.[0-9]+|[0-9][0-9_]*(\.[0-9_]*)?)([eE][-+]?[0-9]+)?|0x[0-9A-Fa-f]+|0o[0-7]+|[0-9]+(:[0-9]+)+")
NONE_GIVEN = "none"


def yaml_value(value: object) -> str:
    """One-line YAML for the values records hold; anything not plainly safe is written as a JSON (YAML double-quoted) string."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, list):
        return "[" + ", ".join(yaml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{key}: {yaml_value(item)}" for key, item in value.items()) + "}"
    text = str(value)
    plain = PLAIN_YAML_TEXT.fullmatch(text) and not NUMBER_LIKE_TEXT.fullmatch(text)
    if plain and text.lower() not in YAML_RESERVED_WORDS and not text.endswith(":"):
        return text
    return json.dumps(text, ensure_ascii=False)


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
        return {key.strip(): parse_yaml_value(item) for key, _, item in (entry.partition(":") for entry in split_flow_items(inner))} if inner else {}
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


def parse_frontmatter(header: str) -> dict:
    fields: dict = {}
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
        fields[key.strip()] = [] if block_list_key else parse_yaml_value(value)
    return fields


def normalised_tag(tag: object) -> str:
    """A tag that names a record (maybe-answered:K-nnn, target:D-T-nnnn) keeps the id's case; only its prefix is folded."""
    trimmed = str(tag).strip()
    for prefix in RECORD_ID_TAG_PREFIXES:
        if trimmed.casefold().startswith(prefix):
            return prefix + trimmed[len(prefix):]
    return trimmed.casefold()


def normalised_tag_list(tags: object) -> list[str]:
    """The one form tags are stored in: trimmed, case-folded except a record id after a RECORD_ID_TAG_PREFIXES prefix, a list (a scalar becomes one item), duplicates dropped, first-seen order kept."""
    normalised = (normalised_tag(tag) for tag in as_list(tags))
    return list(dict.fromkeys(tag for tag in normalised if tag))


def render_record(fields: dict, body: str) -> str:
    """Every record the CLI writes passes here, so its tags are always stored in one form."""
    stored = {**fields, "tags": normalised_tag_list(fields["tags"])} if fields.get("tags") is not None else fields
    header = "".join(f"{key}: {yaml_value(value)}\n" for key, value in stored.items())
    return f"---\n{header}---\n{body}"


def section_text(body: str, heading: str) -> str:
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^## |\Z)", body, re.DOTALL | re.MULTILINE)
    return match.group(1).strip() if match else ""


def replace_section(body: str, heading: str, new_text: str) -> str:
    pattern = re.compile(rf"(^## {re.escape(heading)}\n)(.*?)(?=^## |\Z)", re.DOTALL | re.MULTILINE)
    if pattern.search(body):
        return pattern.sub(lambda match: f"{match.group(1)}{new_text}\n\n" if match.end() < len(body) else f"{match.group(1)}{new_text}\n", body, count=1)
    return f"{body.rstrip()}\n\n## {heading}\n{new_text}\n"


def body_title(body: str) -> str:
    for line in body.splitlines():
        if line.startswith("# "):
            return line.partition(" · ")[2] or line[2:]
    return ""


def bullet_list(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else NONE_GIVEN
