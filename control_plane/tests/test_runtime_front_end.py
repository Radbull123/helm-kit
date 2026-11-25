"""The release's front end as a project gets it: npm ci with runtime packages only and no scripts, then a real start."""

from __future__ import annotations

import os

import pytest

from control_plane.tests.control_plane_runs import LOOPBACK, MEMORY_FOLDER, PROJECT_FILE, PROJECT_FOLDER, WEB_FOLDER, fetch
from control_plane.tests.record_memory import RECORD_MEMORY_FILES
from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import make_repo, working_tree_copy

pytestmark = pytest.mark.front_end
# The kit's install with --offline for --prefer-offline: only the npm cache Task 1's dev install filled may be used.
OFFLINE_RUNTIME_INSTALL = ("npm", "ci", "--omit=dev", "--ignore-scripts", "--offline", "--no-audit", "--no-fund")


def test_front_end__when_installed_with_only_its_runtime_packages__then_vite_serves_the_app_s_sources(
    tmp_path, git_environ, owner_environ, start_harness_web
):
    project = tmp_path.resolve() / PROJECT_FOLDER
    working_tree_copy(project / "harness", git_environ)
    installed = ToolRunner({"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}).run(
        list(OFFLINE_RUNTIME_INSTALL), cwd=project / WEB_FOLDER)
    assert installed.ok, installed.stderr
    (project / ".harness").mkdir()
    (project / ".harness" / "project.json").write_text(PROJECT_FILE)
    make_repo(project / MEMORY_FOLDER, git_environ, RECORD_MEMORY_FILES)
    port = start_harness_web(project, owner_environ).port()
    host = f"{LOOPBACK}:{port}"
    home, record = fetch(port, "/", host), fetch(port, "/decisions/D-T-9001", host)
    component, styles = fetch(port, "/src/App.vue", host), fetch(port, "/src/styles/theme.css", host)
    assert (home.status, b"<main>" in home.body) == (200, True)
    assert (record.status, b'<div id="app"></div>' in record.body) == (200, True)
    assert (component.status, component.headers["content-type"].startswith("text/javascript"), b"<template>" in component.body) == (200, True, False)
    assert (styles.status, b"--color-bg" in styles.body) == (200, True)
