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
NEXT_CLASS = "\nclass "
CONTROL_PLANE_SOURCES = Path("control_plane") / "src"


def tree_copy(tmp_path: Path, git_environ: dict[str, str]) -> Path:
    copy = working_tree_copy(tmp_path / "tree", git_environ)
    (copy / WEB / "node_modules").symlink_to(FRONT_END_PACKAGES, target_is_directory=True)
    return copy


def npm_run(web: Path, script: str, environ: Mapping[str, str]) -> CommandResult:
    return ToolRunner(dict(environ)).run(["npm", "run", script], cwd=web)


def npm_environ(copy: Path, git_environ: dict[str, str]) -> dict[str, str]:
    """The suite's own interpreter and the copy's sources come first, so `npm run types` reads the copy's back end."""
    return {"PATH": f"{Path(sys.executable).parent}{os.pathsep}{os.environ['PATH']}", "HOME": git_environ["HOME"],
            "PYTHONPATH": str(copy / CONTROL_PLANE_SOURCES)}


@pytest.mark.parametrize("with_raw_html", [False, True], ids=["the tree as it is", "a template with v-html"])
def test_templates__when_linted__then_raw_html_is_refused(tmp_path, git_environ, with_raw_html):
    copy = tree_copy(tmp_path, git_environ)
    if with_raw_html:
        (copy / WEB / "src" / "components" / "RawHtml.vue").write_text(RAW_HTML_COMPONENT)

    linted = npm_run(copy / WEB, "lint", npm_environ(copy, git_environ))

    output = linted.stdout + linted.stderr
    assert linted.ok is not with_raw_html, output
    assert (RAW_HTML_RULE in output) is with_raw_html, output


MODEL_FIELDS_SCREENS_USE = [
    pytest.param(None, id="the tree as it is"),
    pytest.param(("RecordReply", "mentions"), id="RecordReply without a field the record screen reads"),
    pytest.param(("QuestionQuery", "priority"), id="QuestionQuery without a parameter the questions screen sends"),
    pytest.param(("WaitingEntry", "reason"), id="WaitingEntry without the reason the waiting screen reads"),
]


def without_model_field(sources: Path, model: str, field: str) -> None:
    """Drops one field from a model where the back end defines it, as a change to the model would."""
    class_line = f"class {model}("
    defining = next(path for path in sources.rglob("*.py") if class_line in path.read_text())
    text = defining.read_text()
    class_start = text.index(class_line)
    class_end = text.find(NEXT_CLASS, class_start)
    field_line = re.compile(rf"^    {field}: [^\n]*\n", re.MULTILINE).search(
        text, class_start, class_end if class_end != -1 else len(text)
    )
    assert field_line is not None, f"{model} has no {field}"
    defining.write_text(text[: field_line.start()] + text[field_line.end():])


@pytest.mark.parametrize("dropped", MODEL_FIELDS_SCREENS_USE)
def test_front_end_types__when_regenerated_from_the_back_end__then_they_type_check_only_if_they_match(
    tmp_path, git_environ, dropped
):
    copy = tree_copy(tmp_path, git_environ)
    if dropped is not None:
        without_model_field(copy / CONTROL_PLANE_SOURCES, *dropped)
    environ = npm_environ(copy, git_environ)

    generated = npm_run(copy / WEB, "types", environ)
    checked = npm_run(copy / WEB, "typecheck", environ)

    output = checked.stdout + checked.stderr
    field = None if dropped is None else dropped[1]
    assert generated.ok, generated.stdout + generated.stderr
    assert checked.ok is (field is None), output
    assert field is None or field in output, output
