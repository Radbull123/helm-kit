"""Which folder the docker suite's leftover-stack guard searches: the folder pytest puts this run's projects in, or its parent."""

from __future__ import annotations

from pathlib import Path

from control_plane.tests.docker_runs import leftover_guard_root

PYTEST_RUN_FOLDER = Path("/var/tmp/pytest-of-owner/pytest-7")


def test_leftover_guard_root__when_pytest_chose_its_own_folder__then_the_root_is_the_folder_holding_every_run():
    assert leftover_guard_root(explicit_basetemp=None, run_folder=PYTEST_RUN_FOLDER) == Path("/var/tmp/pytest-of-owner")


def test_leftover_guard_root__when_the_owner_gave_basetemp__then_the_root_is_that_folder_and_not_its_parent():
    owner_chosen_folder = Path("/home/owner/shop/scratch")

    assert leftover_guard_root(explicit_basetemp=owner_chosen_folder, run_folder=owner_chosen_folder) == owner_chosen_folder
