"""The kit and the hooks each read the project file's `auto_compact` block by their own code (pydantic, and the
standard library, which a hook imports on `harness/.venv`), and the design says both apply the same checks. One table of
blocks goes to both, so a rule changed in one reader and not the other fails here."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from helm_kit.project_settings_file import ProjectFileError, ProjectSettingsFile
from kit.tests.hook_runs import HOOKS_SOURCE

ACCEPTED = "accepted"
REFUSED = "refused"
PROJECT_FILE = {"schema_version": 1, "owner": "human:anna", "profiles": ["~/.claude"]}
# The three numbers the defaults stand for, written out by hand from the design.
DEFAULT_NUMBERS = {"soft_limit_tokens": 600_000, "compaction_point_tokens": 620_000, "ceiling_tokens": 660_000}
LOWEST_POINT_WITH_A_WINDOW = 67_000  # Claude Code takes no window below 100,000, and compacts 33,000 below it


def hooks_reader_module():
    """The hooks' own reader, loaded from its file: it is the module a hook imports on `harness/.venv`."""
    spec = importlib.util.spec_from_file_location("hooks_project_settings", HOOKS_SOURCE / "project_settings.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # a dataclass looks its own module up here
    spec.loader.exec_module(module)
    return module


def numbers(**changes: object) -> dict:
    return {**DEFAULT_NUMBERS, **changes}


def without(key: str) -> dict:
    return {name: value for name, value in DEFAULT_NUMBERS.items() if name != key}


BLOCKS = {
    "no block at all": (None, ACCEPTED),
    "an empty block": ({}, ACCEPTED),
    "every default written out": (numbers(enabled=True), ACCEPTED),
    "switched off": ({"enabled": False}, ACCEPTED),
    "no soft limit": (without("soft_limit_tokens"), ACCEPTED),
    "no compaction point": (without("compaction_point_tokens"), ACCEPTED),
    "no ceiling": (without("ceiling_tokens"), ACCEPTED),
    "the lowest point that leaves a window": (
        numbers(soft_limit_tokens=1, compaction_point_tokens=LOWEST_POINT_WITH_A_WINDOW, ceiling_tokens=70_000),
        ACCEPTED,
    ),
    "one under the lowest point": (
        numbers(soft_limit_tokens=1, compaction_point_tokens=LOWEST_POINT_WITH_A_WINDOW - 1, ceiling_tokens=70_000),
        REFUSED,
    ),
    "a null block": ("null", REFUSED),
    "a block that is a list": ([], REFUSED),
    "a block that is text": ("on", REFUSED),
    "an unknown key": ({"enable": False}, REFUSED),
    "a switch that is text": ({"enabled": "yes"}, REFUSED),
    "a switch that is a number": ({"enabled": 1}, REFUSED),
    "a switch that is null": ({"enabled": None}, REFUSED),
    "a number that is a boolean": (numbers(soft_limit_tokens=True), REFUSED),
    "a number with a fraction": (numbers(compaction_point_tokens=620_000.5), REFUSED),
    "a whole number written as a float": (numbers(ceiling_tokens=660_000.0), REFUSED),
    "a number that is text": (numbers(soft_limit_tokens="600000"), REFUSED),
    "a number that is null": (numbers(ceiling_tokens=None), REFUSED),
    "a soft limit of zero": (numbers(soft_limit_tokens=0), REFUSED),
    "a negative soft limit": (numbers(soft_limit_tokens=-5), REFUSED),
    "a soft limit equal to the point": (numbers(soft_limit_tokens=620_000), REFUSED),
    "a soft limit above the point": (numbers(soft_limit_tokens=630_000), REFUSED),
    "a point equal to the ceiling": (numbers(compaction_point_tokens=660_000), REFUSED),
    "a point above the ceiling": (numbers(compaction_point_tokens=700_000), REFUSED),
}


def kit_reading(project: Path) -> tuple[str, tuple]:
    try:
        block = ProjectSettingsFile.read(project).auto_compact
    except ProjectFileError:
        return REFUSED, ()
    return ACCEPTED, (block.enabled, block.soft_limit_tokens, block.compaction_point_tokens, block.ceiling_tokens)


def hooks_reading(project: Path, tmp_path: Path) -> tuple[str, tuple]:
    reader = hooks_reader_module()
    try:
        block = reader.settings_from_file(project / ".harness" / "project.json", tmp_path / "home").auto_compact
    except reader.ProjectSettingsError:
        return REFUSED, ()
    return ACCEPTED, (block.enabled, block.soft_limit_tokens, block.compaction_point_tokens, block.ceiling_tokens)


@pytest.mark.parametrize(("block", "verdict"), BLOCKS.values(), ids=BLOCKS.keys())
def test_project_file__when_the_auto_compact_block_is_read_by_the_kit_and_by_the_hooks__then_both_give_one_verdict(
    tmp_path, block, verdict
):
    document = dict(PROJECT_FILE)
    if block is not None:
        document["auto_compact"] = None if block == "null" else block
    project_file = tmp_path / "project" / ".harness" / "project.json"
    project_file.parent.mkdir(parents=True)
    project_file.write_text(json.dumps(document))

    kit = kit_reading(tmp_path / "project")
    hooks = hooks_reading(tmp_path / "project", tmp_path)

    assert kit[0] == verdict, f"the kit's reader: {kit}"
    assert hooks[0] == verdict, f"the hooks' reader: {hooks}"
    assert kit == hooks
