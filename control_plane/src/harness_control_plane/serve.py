"""The API container's door: `uvicorn --factory harness_control_plane.serve:app` builds the app from what compose mounts and
sets. Owner writes go to `harness web` on the host through the relay's folder, because the memory is read-only here."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI

from harness_control_plane.app import create_app
from harness_control_plane.launch.ports import LaunchPorts
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.keys import OwnerKey, OwnerKeySettings
from harness_control_plane.owner.relay import RelayRunner
from harness_control_plane.settings import WebSettings

CALLS_VARIABLE = "HELM_CP_CALLS"
NAME_VARIABLE = "HELM_CP_NAME"
RELAY_VARIABLES = (CALLS_VARIABLE, NAME_VARIABLE)
NO_RELAY_VARIABLE = ("{name} is empty or not set, and the API needs it when the project has an owner key; start the Control "
                     "Plane with harness web, which sets it")


def relay_runner(owner_key: OwnerKey) -> RelayRunner:
    """The API's half of the relay, from the two variables the compose file requires; a start without one ends here."""
    given = {variable: os.environ.get(variable, "") for variable in RELAY_VARIABLES}
    for variable, value in given.items():
        if not value:
            # SystemExit prints the sentence alone, as uvicorn ends its own failed starts; any other error prints a traceback.
            raise SystemExit(NO_RELAY_VARIABLE.format(name=variable))
    return RelayRunner(owner_key, Path(given[CALLS_VARIABLE]), given[NAME_VARIABLE])


def app() -> FastAPI:
    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home())
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    runner = None if owner_key is None else relay_runner(owner_key)
    return create_app(settings, PublicOrigin(port=LaunchPorts().web_port), layout=layout, runner=runner)
