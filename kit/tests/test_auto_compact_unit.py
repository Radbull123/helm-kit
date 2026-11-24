"""The auto-compact unit as the owner runs it: what install, upgrade, rollback and uninstall write into the settings
file and the install record, what they refuse, and what the project file's switch does.

A release that ships the unit adds its gate group to the template; the unit's two settings values come with it, only
while the project file's switch is on. Every number is written out by hand from the design (compaction point + 33,000).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kit.tests.helm_kit_runs import project_files, run_helm_kit


def edit_project_file(project: Path, **changes: object) -> None:
    project_file = project / ".harness" / "project.json"
    document = json.loads(project_file.read_text())
    document.update(changes)
    project_file.write_text(json.dumps(document, indent=2) + "\n")


# Red when, in a scratch copy, `AutoCompactSettings` is not a field of `ProjectSettingsFile`: both cases then upgrade.
@pytest.mark.parametrize(("block", "fragment"), [
    ({"soft_limit_tokens": 620_000}, "620000 / 620000 / 660000"),
    ({"enable": True}, "holds enable"),
], ids=["a point at the soft limit", "an unknown key"])
def test_upgrade__when_the_auto_compact_block_is_malformed__then_refused_naming_the_field_before_writing(
    installed_host_project, released_kit, install_environ, block, fragment
):
    edit_project_file(installed_host_project, auto_compact=block)
    before = project_files(installed_host_project)
    outcome = run_helm_kit(["upgrade", "--project", str(installed_host_project)], install_environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    assert "auto_compact" in outcome.text and fragment in outcome.text
    assert project_files(installed_host_project) == before
