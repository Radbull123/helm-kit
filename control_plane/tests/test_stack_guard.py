"""Which folder the docker suite's leftover-stack guard searches: pytest's own temporary root, and never a folder the owner chose."""

from __future__ import annotations

from pathlib import Path

from control_plane.tests.docker_runs import leftover_guard_root

PYTEST_RUN_FOLDER = Path("/var/tmp/pytest-of-owner/pytest-7")


def test_leftover_guard_root__when_pytest_chose_its_own_folder__then_the_root_is_the_folder_holding_every_run():
    assert leftover_guard_root(explicit_basetemp=None, run_folder=PYTEST_RUN_FOLDER) == Path("/var/tmp/pytest-of-owner")


def test_leftover_guard_root__when_the_owner_gave_basetemp__then_no_folder_is_searched():
    owner_clone_child = Path("/home/owner/shop/scratch")

    assert leftover_guard_root(explicit_basetemp=owner_clone_child, run_folder=owner_clone_child) is None
