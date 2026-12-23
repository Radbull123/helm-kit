"""Every router of the API, in the order the app includes them; main.py, the API document and the tests build them here."""

from fastapi import APIRouter

from harness_control_plane.api.chat_routes import chat_router
from harness_control_plane.api.dependencies import Providers, gate_dependencies
from harness_control_plane.api.digest_routes import digest_router
from harness_control_plane.api.memory_routes import memory_router
from harness_control_plane.api.owner_routes import owner_access_router
from harness_control_plane.api.routes import record_routers
from harness_control_plane.api.waiting_routes import waiting_router


def api_routers(providers: Providers) -> tuple[APIRouter, ...]:
    gates = gate_dependencies(providers)
    return (*record_routers(providers), waiting_router(providers), memory_router(providers), digest_router(providers),
            owner_access_router(providers, gates), chat_router(gates))
