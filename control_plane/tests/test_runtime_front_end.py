"""The release's front end as a project gets it: npm ci with runtime packages only and no scripts, then a real start."""

from __future__ import annotations

import os

import pytest

from control_plane.tests.control_plane_runs import LOOPBACK, WEB_FOLDER, WEB_PACKAGES, control_plane_project, fetch
from control_plane.tests.record_memory import RECORD_MEMORY_FILES
from helm_kit.node_range import NPM_CI_COMMAND
from helm_kit.runner import ToolRunner

pytestmark = pytest.mark.front_end
# The kit's own install, held to what the dev `npm ci` filled in npm's cache: --offline for --prefer-offline.
OFFLINE_RUNTIME_INSTALL = [argument for argument in NPM_CI_COMMAND if argument != "--prefer-offline"] + ["--offline"]


def test_front_end__when_installed_with_only_its_runtime_packages__then_vite_serves_the_app_s_sources(
    tmp_path, git_environ, owner_environ, start_harness_web
):
    project = control_plane_project(tmp_path, git_environ, RECORD_MEMORY_FILES)
    (project / WEB_PACKAGES).unlink(missing_ok=True)
    installed = ToolRunner({"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}).run(
        OFFLINE_RUNTIME_INSTALL, cwd=project / WEB_FOLDER)
    assert installed.ok, installed.stderr
    port = start_harness_web(project, owner_environ).port()
    host = f"{LOOPBACK}:{port}"
    server_page, record = fetch(port, "/r/D-T-9001", host), fetch(port, "/decisions/D-T-9001", host)
    component, styles = fetch(port, "/src/App.vue", host), fetch(port, "/src/styles/theme.css", host)
    assert (server_page.status, b"<main>" in server_page.body) == (200, True), server_page.body
    assert (record.status, b'<div id="app"></div>' in record.body) == (200, True), record.body
    assert (component.status, component.headers["content-type"].startswith("text/javascript"),
            b"<template>" in component.body) == (200, True, False), component.body
    assert (styles.status, b"--color-bg" in styles.body, b"@theme" in styles.body) == (200, True, False), styles.body
