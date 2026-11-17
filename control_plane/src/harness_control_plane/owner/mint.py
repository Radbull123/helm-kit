"""`harness web unlock`: prints one typed unlock code from the owner key; it opens no browser and puts no code in a URL."""

from __future__ import annotations

import sys
import time
from pathlib import Path

from harness_control_plane.layout import HarnessLayout
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OWNER_HOST_NAME, OwnerKeySettings
from harness_control_plane.owner.unlock import CODE_LIFETIME_SECONDS, UnlockCodes
from harness_control_plane.settings import WebSettings

NO_KEY_EXIT = 1
SECONDS_PER_MINUTE = 60


def main() -> int:
    settings = WebSettings.for_copy(HarnessLayout.of_this_copy(), Path.home())
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    if owner_key is None:
        print(f"harness web unlock: no owner key: add {KEY_NAME} ({MIN_KEY_BYTES}+ bytes) to {settings.workspace_root / '.env'}", file=sys.stderr)
        return NO_KEY_EXIT
    code = UnlockCodes(owner_key).mint(time.time())
    print(f"Unlock code: {code}")
    print(f"Valid for {CODE_LIFETIME_SECONDS // SECONDS_PER_MINUTE} minutes, once. Type it at http://{OWNER_HOST_NAME}:{settings.port}/owner/unlock")
    return 0


if __name__ == "__main__":
    sys.exit(main())
