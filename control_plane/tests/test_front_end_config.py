"""The front end's configuration as Vite loads it: it needs the variables `harness web` sets for the container and has no default for any."""

from __future__ import annotations

import os

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT

pytestmark = pytest.mark.front_end

# Vite's own loader imports the config and every plugin it names, binding no port.
CONFIG_LOAD_SCRIPT = (
    "import { loadConfigFromFile } from 'vite'; "
    "await loadConfigFromFile({ command: 'serve', mode: 'development' }, 'vite.config.ts');"
)
LAUNCH_VARIABLES = {"HELM_WEB_HOST": "127.0.0.1", "HELM_WEB_PORT": "18766", "HELM_CP_API_ORIGIN": "http://api:18767"}


@pytest.mark.parametrize(
    ("name", "given"),
    [("HELM_WEB_HOST", None), ("HELM_WEB_PORT", "70000"), ("HELM_CP_API_ORIGIN", None)],
    ids=["no host", "a port above 65535", "no API origin"],
)
def test_front_end_config__when_a_launch_variable_is_missing_or_invalid__then_it_does_not_load_and_names_it(name, given):
    variables = {key: value for key, value in LAUNCH_VARIABLES.items() if key != name}
    if given is not None:
        variables[name] = given

    loaded = ToolRunner({"PATH": os.environ["PATH"], "HOME": os.environ["HOME"]}).run(
        ["node", "--input-type=module", "-e", CONFIG_LOAD_SCRIPT],
        cwd=REPOSITORY_ROOT / "control_plane" / "web", extra_environ=variables,
    )

    assert loaded.exit_code != 0
    assert f"harness web sets {name}" in loaded.stderr
