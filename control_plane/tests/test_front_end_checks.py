"""The front end's checks as CI runs them: npm scripts in a copy of this tree, its packages linked in, so a scratch
edit never touches the checkout."""

from __future__ import annotations

import os
import re
import sys
from collections.abc import Mapping
from pathlib import Path

import pytest

from helm_kit.runner import CommandResult, ToolRunner
from kit.tests.helm_kit_runs import FRONT_END_PACKAGES, working_tree_copy

pytestmark = pytest.mark.front_end

WEB = Path("control_plane") / "web"
RAW_HTML_COMPONENT = '<script setup lang="ts">const markup = "<b>bold</b>";</script>\n<template><div v-html="markup"></div></template>\n'
RAW_HTML_RULE = "vue/no-v-html"


def tree_copy(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    copy = working_tree_copy(tmp_path / "tree", git_environ)
    (copy / WEB / "node_modules").symlink_to(FRONT_END_PACKAGES, target_is_directory=True)
    return copy


def npm_run(web: Path, script: str, environ: Mapping[str, str]) -> CommandResult:
    return ToolRunner(dict(environ)).run(["npm", "run", script], cwd=web)


def npm_environ(git_environ: dict[str, str]) -> dict[str, str]:
    return {"PATH": os.environ["PATH"], "HOME": git_environ["HOME"]}


@pytest.mark.parametrize("with_raw_html", [False, True], ids=["the tree as it is", "a template with v-html"])
def test_templates__when_linted__then_raw_html_is_refused(tmp_path, git_environ, with_raw_html):
    web = tree_copy(tmp_path, git_environ) / WEB
    if with_raw_html:
        (web / "src" / "components" / "RawHtml.vue").write_text(RAW_HTML_COMPONENT)

    linted = npm_run(web, "lint", npm_environ(git_environ))

    output = linted.stdout + linted.stderr
    assert linted.ok is not with_raw_html, output
    assert (RAW_HTML_RULE in output) is with_raw_html, output


HOME_VIEW_CLASS = "class HomeView("
FIELD_THE_HOME_SCREEN_READS = "newest_decisions"
CONTROL_PLANE_SOURCES = Path("control_plane") / "src"


def without_home_view_field(sources: Path, field: str) -> None:
    """Drops one field from HomeView wherever the back end defines it, as a change to the model would."""
    defining = next(path for path in sources.rglob("*.py") if HOME_VIEW_CLASS in path.read_text())
    text = defining.read_text()
    field_line = re.compile(rf"^    {field}: [^\n]*\n", re.MULTILINE).search(text, text.index(HOME_VIEW_CLASS))
    assert field_line is not None, f"HomeView has no {field}"
    defining.write_text(text[: field_line.start()] + text[field_line.end():])


@pytest.mark.parametrize("field_dropped", [False, True], ids=["the tree as it is", "HomeView without a field the screen reads"])
def test_front_end_types__when_regenerated_from_the_back_end__then_they_type_check_only_if_they_match(
    tmp_path, git_environ, field_dropped
):
    copy = tree_copy(tmp_path, git_environ)
    if field_dropped:
        without_home_view_field(copy / CONTROL_PLANE_SOURCES, FIELD_THE_HOME_SCREEN_READS)
    environ = {**npm_environ(git_environ), "PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}",
               "PYTHONPATH": str(copy / CONTROL_PLANE_SOURCES)}

    generated = npm_run(copy / WEB, "types", environ)
    checked = npm_run(copy / WEB, "typecheck", environ)

    output = checked.stdout + checked.stderr
    assert generated.ok, generated.stdout + generated.stderr
    assert checked.ok is not field_dropped, output
    assert (FIELD_THE_HOME_SCREEN_READS in output) is field_dropped, output
