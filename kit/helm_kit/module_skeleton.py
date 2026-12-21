"""The five files an empty module starts with in a project's memory; no harness command creates them."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

MODULE_NAME = re.compile(r"[a-z][a-z0-9-]*")
FEATURE_PREFIX = re.compile(r"[A-Z][A-Z0-9]*")
MODULE_OPTION_SEPARATOR = "="
MODULES_FOLDER = "modules"
SCHEMA_VERSION_KEY = "schema_version"
SCHEMA_VERSION_PATTERN = re.compile(r"[0-9]+\.[0-9]+")
FRONT_MATTER_FENCE = "---"
VERSION_COMMENT_MARK = " #"
ROADMAP_INDENT = 2
FIRST_ITERATION = {"id": "v0", "goal": "First iteration: not planned yet.", "done_when": ""}

DOSSIER = """---
module: {module}
schema_version: "{schema_version}"
team: {module}
owner: {owner}
status: active
updated: {day}
extensions: []
contracts: []
---
# {module} · dossier

Scope: not written yet. Say in one paragraph what the {module} module does and where its borders are.

## Files
- [Domain index](domain/INDEX.md)
- [Roadmap](roadmap.json)
- [Answered questions](qa.md)
- [Progress](progress.md)

## Constraints
- none yet

## Sources
- none yet
"""
PROGRESS = "# {module} · progress\n\nAppend-only. One block per session, or one per loop stop, ids and deltas only.\n"
ANSWERED_QUESTIONS = (
    "# {module} · answered questions\n\nAppend-only. The module team appends one block through the CLI "
    "when it reads an `answered` or `corrected` outbox file.\n"
)
DOMAIN_INDEX = """# {module} · domain

Scope: not written yet.

## Invariants
- none yet

## Files

| File | Holds | Open it when | Updated |
|---|---|---|---|

## Rules
- Add, never rewrite history. A wrong claim is struck through and links the claim that replaces it.
- Every fact has a source. A code claim pins the `main` SHA it was read at.
- Every file in this folder is listed in the table above.
"""


@dataclass(frozen=True)
class ModuleSeed:
    """One `--module <name>=<PREFIX>`: the module's folder name and the prefix of its feature ids."""

    name: str
    prefix: str
    typed: str = ""

    @property
    def as_typed(self) -> str:
        """The option as its owner wrote it, for a refusal that quotes it."""
        return self.typed or f"{self.name}{MODULE_OPTION_SEPARATOR}{self.prefix}"


def parse_module_option(option: str) -> ModuleSeed:
    """`billing=BIL` → the seed; text without the separator gives an empty prefix, which the checks refuse."""
    name, _separator, prefix = option.partition(MODULE_OPTION_SEPARATOR)
    return ModuleSeed(name=name, prefix=prefix, typed=option)


def module_problems(seeds: Sequence[ModuleSeed]) -> list[str]:
    problems = []
    for seed in seeds:
        if not MODULE_NAME.fullmatch(seed.name) or not FEATURE_PREFIX.fullmatch(seed.prefix):
            problems.append(
                f"--module {seed.as_typed} must be <name>=<PREFIX>, "
                "the name in lower case (letters, digits, hyphens) and the prefix in upper case, like billing=BIL"
            )
    names = [seed.name for seed in seeds]
    problems += [f"--module names {name} twice" for name in dict.fromkeys(names) if names.count(name) > 1]
    return problems


def seed_schema_version(text: str) -> str | None:
    """The `MAJOR.MINOR` a STANDARD's front matter gives as `schema_version`, or None when it gives none.

    Only a closed front matter is read, and only a value that fully matches reaches a file a module is written to.
    """
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != FRONT_MATTER_FENCE:
        return None
    after_opening_fence = lines[1:]
    closing_fence_index = next(
        (position for position, line in enumerate(after_opening_fence) if line.rstrip() == FRONT_MATTER_FENCE), None
    )
    if closing_fence_index is None:
        return None
    for line in after_opening_fence[:closing_fence_index]:
        key, separator, value = line.partition(":")
        if separator and key == SCHEMA_VERSION_KEY:
            version = value.split(VERSION_COMMENT_MARK)[0].strip().strip("\"'")
            return version if SCHEMA_VERSION_PATTERN.fullmatch(version) else None
    return None


def module_files(seed: ModuleSeed, owner: str, today: date, schema_version: str) -> dict[str, str]:
    """Memory path → content for one module; schema_version is the STANDARD version the release's seed carries."""
    roadmap = {
        "schema_version": schema_version,
        "module": seed.name,
        "feature_prefix": seed.prefix,
        "summary": "",
        "iterations": [dict(FIRST_ITERATION)],
        "features": [],
    }
    dossier = DOSSIER.format(
        module=seed.name, schema_version=schema_version, owner=owner, day=today.isoformat()
    )
    module_folder = f"{MODULES_FOLDER}/{seed.name}"
    return {
        f"{module_folder}/dossier.md": dossier,
        f"{module_folder}/roadmap.json": json.dumps(roadmap, indent=ROADMAP_INDENT) + "\n",
        f"{module_folder}/progress.md": PROGRESS.format(module=seed.name),
        f"{module_folder}/qa.md": ANSWERED_QUESTIONS.format(module=seed.name),
        f"{module_folder}/domain/INDEX.md": DOMAIN_INDEX.format(module=seed.name),
    }
