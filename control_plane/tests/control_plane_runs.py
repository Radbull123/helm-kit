"""Helpers the Control Plane's tests share: the real app over a real memory, called in-process at a port nothing binds."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI

from harness_control_plane.app import create_app
from harness_control_plane.layout import HarnessLayout, ProjectLocations
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.settings import WebSettings

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
PUBLIC_PORT = 18800  # nothing binds it: the app is called in-process
OTHER_PORT = 18801
TEST_OWNER_KEY = "test-owner-key-" + "k" * 32
MEMORY_FOLDER = "helm-memory"
MODULE = "billing"
ROADMAP = {"module": MODULE, "features": [{"id": "BIL-001", "title": "Send the invoice", "status": "pending"}]}
MEMORY_FILES = {"STANDARD.md": "# STANDARD\n", f"modules/{MODULE}/roadmap.json": json.dumps(ROADMAP) + "\n"}


def control_plane_app(locations: ProjectLocations, port: int = PUBLIC_PORT) -> FastAPI:
    """The real app over a real memory, reading it again on every request, at a public port nothing binds."""
    settings = WebSettings(project=locations, refresh_seconds=0)
    return create_app(settings, PublicOrigin(port=port), layout=HarnessLayout(root=REPOSITORY_ROOT))
