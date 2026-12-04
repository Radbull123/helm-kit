"""Which folder the docker suite's leftover-stack guard searches: the folder pytest puts this run's projects in, or its parent."""

from __future__ import annotations

from pathlib import Path

import pytest

from control_plane.tests.docker_runs import leftover_guard_root

PYTEST_RUN_FOLDER = Path("/var/tmp/pytest-of-owner/pytest-7")


@pytest.mark.parametrize(
    ("explicit_basetemp", "run_folder", "root"),
    [(None, PYTEST_RUN_FOLDER, Path("/var/tmp/pytest-of-owner")),
     # What pytest made of `--basetemp scratch` run from /home/owner/shop: the owner's own folder, whose parent is the owner's.
     ("scratch", Path("/home/owner/shop/scratch"), Path("/home/owner/shop/scratch"))],
    ids=["pytest chose its own folder", "the owner gave a relative basetemp"],
)
def test_leftover_guard_root__when_asked_for_a_run__then_it_is_the_folder_holding_every_run_pytest_chose_or_the_owner_s_own(
    explicit_basetemp, run_folder, root
):
    assert leftover_guard_root(explicit_basetemp=explicit_basetemp, run_folder=run_folder) == root
