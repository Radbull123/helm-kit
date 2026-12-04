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
from harness_control_plane.owner.keys import OwnerKeySettings
from harness_control_plane.owner.relay import RelayRunner
from harness_control_plane.settings import WebSettings

CALLS_VARIABLE = "HELM_CP_CALLS"
NAME_VARIABLE = "HELM_CP_NAME"


def app() -> FastAPI:
    layout = HarnessLayout.of_this_copy()
    settings = WebSettings.for_copy(layout, Path.home())
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    # The compose file requires both variables, so only a start outside compose can miss one, and it fails here, loudly.
    runner = None if owner_key is None else RelayRunner(owner_key, Path(os.environ[CALLS_VARIABLE]), os.environ[NAME_VARIABLE])
    return create_app(settings, PublicOrigin(port=LaunchPorts().web_port), layout=layout, runner=runner)
