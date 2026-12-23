"""What the git a harness command starts gets from the environment, seen from inside a real git."""

from __future__ import annotations

import pytest

from harness_core.harness import run_git
from kit.tests.helm_kit_runs import make_repo

# Written out, so a changed name in the code goes red here.
OWNER_VARIABLES = {"HELM_CONTROL_PLANE_ENCRYPTION_KEY", "HARNESS_OWNER_PROOF"}
CARRIED_VARIABLE = "SOME_OTHER_VARIABLE"


@pytest.mark.parametrize("given", [False, True], ids=["the process's own environment", "an environment given to the call"])
def test_run_git__when_the_environment_holds_the_owner_variables__then_git_gets_only_the_others(tmp_path, git_environ, monkeypatch, given):
    repo = make_repo(tmp_path / "memory", git_environ, {"STANDARD.md": "# STANDARD\n"})
    variables = {**git_environ, **dict.fromkeys([*OWNER_VARIABLES, CARRIED_VARIABLE], "invented")}
    if not given:
        for name, value in variables.items():
            monkeypatch.setenv(name, value)

    printed = run_git(repo, "-c", "alias.arrived=!env", "arrived", environment=variables if given else None)

    arrived = {line.partition("=")[0] for line in printed.splitlines()}
    assert arrived & {*OWNER_VARIABLES, CARRIED_VARIABLE} == {CARRIED_VARIABLE}
