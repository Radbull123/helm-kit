"""What the kit asks of the machine before it writes, through the commands as the owner runs them.

Each test runs the real uv, so what uv says about its own version range is crossed, not assumed.
"""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import (
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    RELEASE_PYPROJECT,
    install,
    project_files,
    release_files,
    run_helm_kit,
    tag_release,
)

REFUSAL = (
    "refused:\n"
    "- uv refuses release v2026.01.01.2: Required uv version `>=99` does not match the running version"
)
UV_ADVICE = "Update `uv` by running"
OUTSIDE_RANGE_TOML = 'required-version = ">=99"\n'

RefusedCommand = tuple[list[str], dict[str, str]]


def the_release_s_own_range(tmp_path: Path, project: Path, kit: Path, environ: dict[str, str]) -> RefusedCommand:
    """The newest release names a range this uv is outside; it is installed onto a project that has nothing."""
    pyproject = RELEASE_PYPROJECT.replace("[tool.uv]\n", f"[tool.uv]\n{OUTSIDE_RANGE_TOML}")
    # uv locks a release that is outside its own range only when it reads no configuration.
    tag_release(
        kit,
        {**environ, "UV_NO_CONFIG": "1"},
        {**release_files(standard="# STANDARD 2\n"), "pyproject.toml": pyproject},
        NEXT_RELEASE,
    )
    return ["install", "--project", str(project), *INSTALL_OPTIONS], environ


def an_owner_s_uv_toml(tmp_path: Path, project: Path, kit: Path, environ: dict[str, str]) -> RefusedCommand:
    """A project installed at the first release, an ordinary later one, and a `uv.toml` that excludes this uv."""
    installed = install(project, environ, kit, *INSTALL_OPTIONS)
    assert installed.exit_code == 0, installed.text
    tag_release(kit, environ, release_files(standard="# STANDARD 2\n"), NEXT_RELEASE)
    uv_config = tmp_path / "xdg" / "uv"
    uv_config.mkdir(parents=True)
    (uv_config / "uv.toml").write_text(OUTSIDE_RANGE_TOML)
    return ["upgrade", "--project", str(project)], {**environ, "XDG_CONFIG_HOME": str(tmp_path / "xdg")}


@pytest.mark.parametrize(
    "case",
    [the_release_s_own_range, an_owner_s_uv_toml],
    ids=["the release's own range", "a uv.toml of the owner's"],
)
def test_command__when_uv_refuses_the_release__then_refused_before_writing(
    tmp_path, host_project, released_kit, install_environ, case: Callable[..., RefusedCommand]
):
    argv, environ = case(tmp_path, host_project, released_kit, install_environ)
    before = project_files(host_project)
    outcome = run_helm_kit(argv, environ, released_kit)
    assert outcome.exit_code == 2, outcome.text
    assert outcome.text.startswith(REFUSAL)
    assert "install a uv in that range" in outcome.text
    assert UV_ADVICE not in outcome.text
    assert project_files(host_project) == before


def test_install__when_uv_fails_its_version_question_for_another_reason__then_the_sync_decides(
    host_project, released_kit, install_environ
):
    # With UV_FROZEN=1 `uv version` fails for want of a lock, while `uv sync --locked` ignores the variable.
    environ = {**install_environ, "UV_FROZEN": "1"}
    # The premise: uv fails the version question here, and not for its range. A uv that answered it would make the
    # test prove nothing.
    with tempfile.TemporaryDirectory() as folder:
        (Path(folder) / "pyproject.toml").write_text(RELEASE_PYPROJECT)
        asked = ToolRunner(environ).run(("uv", "version", "--short"), cwd=Path(folder), extra_environ={"NO_COLOR": "1"})
    assert not asked.ok
    assert "Required uv version" not in asked.stderr
    outcome = install(host_project, environ, released_kit, *INSTALL_OPTIONS)
    assert outcome.exit_code == 0, outcome.text
    assert (host_project / "harness" / ".venv" / "pyvenv.cfg").is_file()
