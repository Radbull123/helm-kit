"""The STANDARD version the CLI names: the one the memory's own STANDARD.md gives, in the `harness status` header and
in the `harness --help` description.

Both are read from the CLI run in a project laid out as install leaves one, over a real git memory.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from pathlib import Path

import pytest

from kit.tests.helm_kit_runs import SEED_STANDARD, SEED_STANDARD_VERSION
from kit.tests.roadmap_runs import MODULE, harness_project, memory_files, run_harness

STANDARD_FILE = "STANDARD.md"
# Any version number at all; the unknown wording itself holds "STANDARD v", as the start of "STANDARD version".
NAMED_VERSION = re.compile(r"STANDARD v[0-9]")


def shown_by(project: Path, environ: Mapping[str, str], arguments: list[str]) -> str:
    """What the command printed, as one line: argparse wraps the description at the terminal's width."""
    finished = run_harness(project, environ, arguments)
    assert finished.exit_code == 0, finished
    return " ".join(finished.stdout.split())


def test_cli__when_the_memorys_standard_gives_a_version__then_it_names_that_version(tmp_path, git_environ):
    project = harness_project(tmp_path, git_environ, memory_files({STANDARD_FILE: SEED_STANDARD}))

    status = shown_by(project, git_environ, ["status", MODULE])
    description = shown_by(project, git_environ, ["--help"])

    assert f"/modules/{MODULE}/. STANDARD v{SEED_STANDARD_VERSION}. ## Where we are" in status
    assert f"STANDARD v{SEED_STANDARD_VERSION}" in description


@pytest.mark.parametrize(
    "standard_files",
    [
        pytest.param({}, id="no-standard-file"),
        pytest.param({STANDARD_FILE: '---\nschema_version: "3.10.2"\n---\n'}, id="not-major-minor"),
    ],
)
def test_cli__when_the_memorys_standard_gives_no_version__then_it_says_the_version_is_unknown(
    tmp_path, git_environ, standard_files
):
    project = harness_project(tmp_path, git_environ, memory_files(standard_files))

    for arguments in (["status", MODULE], ["--help"]):
        shown = shown_by(project, git_environ, arguments)

        assert "STANDARD version unknown" in shown and STANDARD_FILE in shown, shown
        assert NAMED_VERSION.search(shown) is None, shown
