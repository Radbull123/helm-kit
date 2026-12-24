"""`harness web unlock`: prints one typed unlock code from the owner key, for the Control Plane running on this project and
memory folder; it opens no browser and puts no code in a URL."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

from pydantic import ValidationError

from harness_control_plane.layout import HarnessLayout
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.keys import ENV_FILE_NAME, KEY_NAME, MIN_KEY_BYTES, OwnerKeySettings
from harness_control_plane.owner.unlock import CODE_LIFETIME_SECONDS, UnlockCodes
from harness_control_plane.settings import SettingsFileUnreadable, WebSettings
from harness_core.project import CLAUDE_SESSION_MARK

NO_KEY_EXIT = 1
SECONDS_PER_MINUTE = 60
# The key comes from <project>/.env when the api container starts, so a key added later needs a new start.
NO_KEY = "harness web unlock: no owner key: add {name} ({size}+ bytes) to {env_file}, then start harness web again"
IN_A_CLAUDE_SESSION = (
    "refused: harness web unlock: Only the project's owner runs this, in their own terminal or through the control plane. "
    f"{CLAUDE_SESSION_MARK} is set here, as in a Claude session and in the terminal of an IDE that runs the Claude extension; open a terminal outside both."
)


def main() -> int:
    """Runs inside the api container, which holds the key and knows the port the browser opens."""
    # A code logs a browser in as the owner, so no Claude session gets one: refused before the settings and the key are read.
    if os.environ.get(CLAUDE_SESSION_MARK):
        sys.exit(IN_A_CLAUDE_SESSION)
    try:
        settings = WebSettings.for_copy(HarnessLayout.of_this_copy(), Path.home())
    except (ValidationError, SettingsFileUnreadable) as error:
        sys.exit(f"harness web unlock: {error}")
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    if owner_key is None:
        print(NO_KEY.format(name=KEY_NAME, size=MIN_KEY_BYTES, env_file=settings.workspace_root / ENV_FILE_NAME), file=sys.stderr)
        return NO_KEY_EXIT
    code = UnlockCodes(owner_key).mint(time.time())
    print(f"Unlock code: {code}")
    print(f"Valid for {CODE_LIFETIME_SECONDS // SECONDS_PER_MINUTE} minutes, once. Type it at {PublicOrigin(port=settings.port).unlock_url()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
