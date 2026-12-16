#!/usr/bin/env python3
"""PostToolUse check of direct writes under the memory's modules/.

Checks the dossier (STANDARD 6.8), roadmap.json (6.10) and the domain INDEX (6.9).

The write has already happened, so this never blocks: problems go back to the agent as additional context.
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from memory_paths import (
    MODULES_FOLDER,
    ROADMAP_FILE_NAME,
    edited_file_path,
    memory_root,
    module_file,
    read_hook_payload,
    relative_to_memory,
    resolve_path,
)

DOSSIER_FILE_NAME = "dossier.md"
DOMAIN_FOLDER = "domain"
DOMAIN_INDEX_NAME = "INDEX.md"
EXTENSIONS_FOLDER = "ext"
FRONTMATTER_FENCE = "---"

DOSSIER_FIELDS = ("module", "schema_version", "team", "owner", "status", "updated", "extensions", "contracts")
DOSSIER_SECTIONS = ("Files", "Constraints", "Sources")
DOSSIER_STATUS = "active"
SCHEMA_VERSION_PATTERN = re.compile(r"^\d+\.\d+$")
OWNER_PATTERN = re.compile(r"^human:\S+$")
DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TOP_LEVEL_FIELD = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):\s*(.*)$")
EXTENSION_PATH_LINE = re.compile(r"^\s*-?\s*path:\s*(.+?)\s*$")

ROADMAP_FIELDS = ("schema_version", "module", "feature_prefix", "summary", "iterations", "features")
ITERATION_FIELDS = ("id", "goal", "done_when")
FEATURE_FIELDS = (
    "id",
    "iteration",
    "title",
    "status",
    "priority",
    "depends_on",
    "parallel_with",
    "acceptance",
    "decision_refs",
    "passes_review",
    "artifact_rev",
)
FEATURE_STATUSES = ("pending", "in_progress", "blocked", "done", "retired")
ACCEPTANCE_ITEM = re.compile(r"^(AC-[^:\s]+): \S")
FEATURE_NUMBER_DIGITS = 3


@dataclass
class Frontmatter:
    """Top-level YAML fields as raw text, plus the indented lines under each one."""

    fields: dict[str, str] = field(default_factory=dict)
    nested_lines: dict[str, list[str]] = field(default_factory=dict)
    body: str = ""


@dataclass(frozen=True)
class FileCheck:
    """The STANDARD section a file follows and what is wrong with it."""

    standard_section: str
    problems: list[str]


def strip_quotes(value: str) -> str:
    return value.strip().strip("\"'")


def parse_frontmatter(text: str) -> Frontmatter | None:
    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONTMATTER_FENCE:
        return None
    try:
        closing_index = next(index for index in range(1, len(lines)) if lines[index].strip() == FRONTMATTER_FENCE)
    except StopIteration:
        return None
    frontmatter = Frontmatter(body="\n".join(lines[closing_index + 1 :]))
    current_field: str | None = None
    for line in lines[1:closing_index]:
        field_match = TOP_LEVEL_FIELD.match(line)
        if field_match:
            current_field = field_match.group(1)
            frontmatter.fields[current_field] = field_match.group(2).split(" #")[0].strip()
            frontmatter.nested_lines[current_field] = []
        elif current_field and line.strip():
            frontmatter.nested_lines[current_field].append(line)
    return frontmatter


def listed_extension_paths(frontmatter: Frontmatter) -> list[str]:
    return [
        strip_quotes(path_match.group(1))
        for line in frontmatter.nested_lines.get("extensions", [])
        if (path_match := EXTENSION_PATH_LINE.match(line))
    ]


def dossier_field_problems(frontmatter: Frontmatter, module: str) -> list[str]:
    fields = frontmatter.fields
    problems = [f"missing {name}" for name in DOSSIER_FIELDS if name not in fields]
    value_checks = {
        "module": (strip_quotes(fields.get("module", module)) == module, f"module must be {module!r}, the folder name"),
        "schema_version": (
            bool(SCHEMA_VERSION_PATTERN.match(strip_quotes(fields.get("schema_version", "1.0")))),
            "schema_version must be MAJOR.MINOR",
        ),
        "owner": (
            bool(OWNER_PATTERN.match(strip_quotes(fields.get("owner", "human:x")))),
            "owner must be human:<name>",
        ),
        "status": (
            strip_quotes(fields.get("status", DOSSIER_STATUS)) == DOSSIER_STATUS,
            f"status must be {DOSSIER_STATUS}",
        ),
        "updated": (
            bool(DATE_PATTERN.match(strip_quotes(fields.get("updated", "2000-01-01")))),
            "updated must be YYYY-MM-DD",
        ),
    }
    problems.extend(message for is_valid, message in value_checks.values() if not is_valid)
    return problems


def dossier_extension_problems(frontmatter: Frontmatter, module_dir: Path) -> list[str]:
    listed_paths = set(listed_extension_paths(frontmatter))
    extension_dir = module_dir / EXTENSIONS_FOLDER
    present_paths = (
        {
            str(PurePosixPath(EXTENSIONS_FOLDER) / extension_file.relative_to(extension_dir).as_posix())
            for extension_file in extension_dir.rglob("*")
            if extension_file.is_file() and not extension_file.name.startswith(".")
        }
        if extension_dir.is_dir()
        else set()
    )
    problems = [
        f"{path} is not listed in extensions, so other sessions cannot see it"
        for path in sorted(present_paths - listed_paths)
    ]
    problems.extend(f"extensions lists {path}, which does not exist" for path in sorted(listed_paths - present_paths))
    return problems


def dossier_problems(dossier_path: Path, module: str) -> list[str]:
    frontmatter = parse_frontmatter(dossier_path.read_text())
    if frontmatter is None:
        return ["no YAML frontmatter between --- lines at the top of the file"]
    problems = dossier_field_problems(frontmatter, module)
    problems.extend(dossier_extension_problems(frontmatter, dossier_path.parent))
    section_titles = {line[3:].strip() for line in frontmatter.body.splitlines() if line.startswith("## ")}
    problems.extend(
        f"body has no '## {section}' section" for section in DOSSIER_SECTIONS if section not in section_titles
    )
    return problems


def acceptance_problems(owner_id: str, acceptance: object) -> list[str]:
    if not isinstance(acceptance, list):
        return [f"{owner_id}: acceptance must be a list"]
    return [
        f"{owner_id}: acceptance item {item!r} is not '<AC-id>: <text>'"
        for item in acceptance
        if not (isinstance(item, str) and ACCEPTANCE_ITEM.match(item))
    ]


def iteration_problems(iteration: dict) -> list[str]:
    iteration_id = iteration.get("id", "?")
    problems = [f"iteration {iteration_id}: missing {name}" for name in ITERATION_FIELDS if name not in iteration]
    if "acceptance" in iteration:
        problems.extend(acceptance_problems(iteration_id, iteration["acceptance"]))
        if "artifact_rev" not in iteration:
            problems.append(f"{iteration_id}: acceptance without artifact_rev")
    return problems


def feature_problems(
    feature: dict, feature_prefix: str, iterations: dict[str, dict], feature_ids: set[str]
) -> list[str]:
    feature_id = feature.get("id", "?")
    problems = [f"{feature_id}: missing {name}" for name in FEATURE_FIELDS if name not in feature]
    if not re.fullmatch(rf"{re.escape(feature_prefix)}-\d{{{FEATURE_NUMBER_DIGITS}}}", str(feature_id)):
        problems.append(f"{feature_id}: id must be {feature_prefix}-nnn")
    if "status" in feature and feature["status"] not in FEATURE_STATUSES:
        problems.append(f"{feature_id}: status {feature['status']!r} is not one of {', '.join(FEATURE_STATUSES)}")
    if "priority" in feature and (isinstance(feature["priority"], bool) or not isinstance(feature["priority"], int)):
        problems.append(f"{feature_id}: priority must be an integer")
    if "passes_review" in feature and not isinstance(feature["passes_review"], bool):
        problems.append(f"{feature_id}: passes_review must be true or false")
    iteration = iterations.get(str(feature.get("iteration")))
    if "iteration" in feature and iteration is None:
        problems.append(f"{feature_id}: iteration {feature['iteration']} does not exist")
    for link_field in ("depends_on", "parallel_with"):
        unknown_ids = [linked for linked in feature.get(link_field) or [] if linked not in feature_ids]
        problems.extend(f"{feature_id}: {link_field} names unknown feature {linked}" for linked in unknown_ids)
    feature_acceptance = feature.get("acceptance", [])
    problems.extend(acceptance_problems(feature_id, feature_acceptance))
    if iteration is not None and isinstance(feature_acceptance, list):
        iteration_acceptance = iteration.get("acceptance") or []
        # An item whose id the iteration does not hold is the feature's own (STANDARD §6.10), so it repeats nothing.
        held_ids = {str(held).split(":")[0] for held in iteration_acceptance}
        problems.extend(
            f"{feature_id}: {str(item).split(':')[0]} does not repeat its iteration's text verbatim"
            for item in feature_acceptance
            if str(item).split(":")[0] in held_ids and item not in iteration_acceptance
        )
    return problems


def roadmap_problems(roadmap_path: Path, module: str) -> list[str]:
    try:
        roadmap = json.loads(roadmap_path.read_text())
    except (json.JSONDecodeError, ValueError) as parse_error:
        return [f"roadmap.json does not parse: {parse_error}"]
    if not isinstance(roadmap, dict):
        return ["roadmap.json must be a JSON object"]
    problems = [f"missing top-level {name}" for name in ROADMAP_FIELDS if name not in roadmap]
    if roadmap.get("module", module) != module:
        problems.append(f"module must be {module!r}, the folder name")
    iterations = [iteration for iteration in roadmap.get("iterations") or [] if isinstance(iteration, dict)]
    features = [feature for feature in roadmap.get("features") or [] if isinstance(feature, dict)]
    iterations_by_id = {str(iteration.get("id")): iteration for iteration in iterations}
    feature_ids = [str(feature.get("id")) for feature in features]
    problems.extend(
        f"duplicate feature id {feature_id}"
        for feature_id in sorted({repeated for repeated in feature_ids if feature_ids.count(repeated) > 1})
    )
    for iteration in iterations:
        problems.extend(iteration_problems(iteration))
    feature_prefix = str(roadmap.get("feature_prefix", ""))
    for feature in features:
        problems.extend(feature_problems(feature, feature_prefix, iterations_by_id, set(feature_ids)))
    return problems


def domain_index_problems(domain_dir: Path) -> list[str]:
    index_path = domain_dir / DOMAIN_INDEX_NAME
    if not index_path.is_file():
        return [f"{DOMAIN_INDEX_NAME} is missing; every domain folder has one"]
    index_text = index_path.read_text()
    topic_paths = sorted(
        topic_file.relative_to(domain_dir).as_posix()
        for topic_file in domain_dir.rglob("*")
        if topic_file.is_file() and topic_file.name != DOMAIN_INDEX_NAME and not topic_file.name.startswith(".")
    )
    return [
        f"{topic_path} is not listed in {DOMAIN_INDEX_NAME}"
        for topic_path in topic_paths
        if topic_path not in index_text
    ]


def check_file(relative_path: PurePosixPath, root: Path) -> FileCheck | None:
    located = module_file(relative_path)
    if located is None:
        return None
    module_dir = root / MODULES_FOLDER / located.module
    if located.inner_key == DOSSIER_FILE_NAME:
        return FileCheck("§6.8", dossier_problems(module_dir / DOSSIER_FILE_NAME, located.module))
    if located.inner_key == ROADMAP_FILE_NAME:
        return FileCheck("§6.10", roadmap_problems(module_dir / ROADMAP_FILE_NAME, located.module))
    if located.inner_key.split("/")[0] == DOMAIN_FOLDER:
        return FileCheck("§6.9", domain_index_problems(module_dir / DOMAIN_FOLDER))
    return None


def report(relative_path: PurePosixPath, file_check: FileCheck) -> None:
    problem_lines = "\n".join(f"- {problem}" for problem in file_check.problems)
    message = (
        f"memory_frontmatter: {relative_path} has problems (STANDARD {file_check.standard_section}). "
        f"Fix them now:\n{problem_lines}"
    )
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}}))


def main() -> None:
    payload = read_hook_payload()
    if payload is None:
        return
    tool_input = payload.get("tool_input") or {}
    raw_path = edited_file_path(tool_input) if isinstance(tool_input, dict) else ""
    if not raw_path:
        return
    root = memory_root()
    relative_path = relative_to_memory(resolve_path(raw_path, str(payload.get("cwd") or os.getcwd())), root)
    if relative_path is None or not (root / relative_path).exists():
        return
    file_check = check_file(relative_path, root)
    if file_check is not None and file_check.problems:
        report(relative_path, file_check)


if __name__ == "__main__":
    try:
        main()
    except Exception as unexpected:
        print(f"memory_frontmatter: internal error, file not checked: {unexpected!r}", file=sys.stderr)
