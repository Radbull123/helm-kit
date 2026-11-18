"""The front end's checks as CI runs them: npm scripts in a copy of this tree, its packages linked in, so a scratch
edit never touches the checkout."""

from __future__ import annotations

import os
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
