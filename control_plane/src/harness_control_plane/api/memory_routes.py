"""/api/memory and /api/settings: which read of memory the API serves, and how PR numbers link."""

from typing import Annotated

from fastapi import APIRouter, Depends

from harness_control_plane.api.dependencies import Providers
from harness_control_plane.api.replies import MemoryReply, SettingsReply
from harness_control_plane.api.routes import reads_router
from harness_control_plane.services.records import RecordService, settings_reply
from harness_control_plane.settings import WebSettings


def memory_router(providers: Providers) -> APIRouter:
    router = reads_router()
    RecordsDep = Annotated[RecordService, Depends(providers.records)]
    SettingsDep = Annotated[WebSettings, Depends(providers.settings)]

    @router.get("/memory")
    async def memory(records: RecordsDep) -> MemoryReply:
        return await records.memory()

    @router.get("/settings")
    async def settings(web_settings: SettingsDep) -> SettingsReply:
        return settings_reply(web_settings)

    return router
