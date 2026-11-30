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
    FRONT_END_MANIFEST_FILE,
    INSTALL_OPTIONS,
    NEXT_RELEASE,
    RELEASE_PYPROJECT,
    VITE_ENGINES,
    NodeAnswers,
    front_end_manifest,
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


RANGE_FIX = f"install Node.js {VITE_ENGINES}, for example: brew install node"
MISSING_NODE_FIX = "install Node.js in the range the release's control_plane/web/package.json states"
NO_RELEASE_FIX = "choose another release"


def tag_release_with_front_end(kit: Path, environ: dict[str, str], engines: object = None) -> None:
    tag_release(
        kit, environ, {**release_files(standard="# STANDARD 2\n"), **front_end_manifest(engines)}, NEXT_RELEASE
    )


@pytest.mark.parametrize(
    ("node", "npm_present", "engines", "expected"),
    [
        (None, True, None, ("node is not on PATH", MISSING_NODE_FIX)),
        (
            "20.18.9",
            True,
            None,
            ("node on PATH is 20.18.9", f"release {NEXT_RELEASE} needs node {VITE_ENGINES}", RANGE_FIX),
        ),
        ("21.0.0", True, None, ("node on PATH is 21.0.0", RANGE_FIX)),
        ("22.11.0", True, None, ("node on PATH is 22.11.0", RANGE_FIX)),
        ("22.12.0-rc.1", True, None, ("node on PATH is 22.12.0-rc.1", RANGE_FIX)),
        ("23.0.0-rc.1", True, None, ("node on PATH is 23.0.0-rc.1", RANGE_FIX)),
        ("22.12.0", False, None, ("npm is not on PATH", "it comes with Node.js", MISSING_NODE_FIX)),
        (
            "22.12.0",
            True,
            {"node": ">=20 <23"},
            (f"release {NEXT_RELEASE} states its node range as >=20 <23, which helm-kit cannot read", NO_RELEASE_FIX),
        ),
        (
            "22.12.0",
            True,
            "node 22",
            ('control_plane/web/package.json holds no text at "engines"."node"', NO_RELEASE_FIX),
        ),
    ],
    ids=[
        "node missing",
        "20.18.9",
        "21.0.0, the first release past the caret term's major",
        "22.11.0",
        "a pre-release of the lowest release in range",
        "a pre-release above the range's floor",
        "npm missing",
        "engines.node outside the grammar",
        "engines not an object",
    ],
)
def test_install__when_node_cannot_run_the_release_s_front_end__then_refused_before_writing(
    host_project, released_kit, install_environ, node, npm_present, engines, expected
):
    tag_release_with_front_end(released_kit, install_environ, engines)
    before = project_files(host_project)
    runner = NodeAnswers(install_environ, node, npm_present)

    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS], install_environ, released_kit, runner=runner
    )

    assert outcome.exit_code == 2, outcome.text
    assert all(fragment in outcome.text for fragment in expected), outcome.text
    assert project_files(host_project) == before


@pytest.mark.parametrize("node", ["20.19.0", "22.12.0"], ids=["the lowest 20", "the lowest 22"])
def test_install__when_node_is_inside_the_release_s_range__then_installed(
    host_project, released_kit, install_environ, node
):
    tag_release_with_front_end(released_kit, install_environ)

    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        runner=NodeAnswers(install_environ, node),
    )

    assert outcome.exit_code == 0, outcome.text
    assert (host_project / "harness" / FRONT_END_MANIFEST_FILE).is_file()


def test_install__when_the_release_has_no_front_end__then_it_needs_no_node_or_npm(
    host_project, released_kit, install_environ
):
    outcome = run_helm_kit(
        ["install", "--project", str(host_project), *INSTALL_OPTIONS],
        install_environ,
        released_kit,
        runner=NodeAnswers(install_environ, node_version=None, npm_present=False),
    )

    assert outcome.exit_code == 0, outcome.text
    assert (host_project / "harness" / ".venv" / "pyvenv.cfg").is_file()
