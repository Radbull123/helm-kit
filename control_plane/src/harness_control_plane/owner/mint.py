"""`harness web unlock`: prints one typed unlock code from the owner key, for the Control Plane running on this project and
memory folder; it opens no browser and puts no code in a URL."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from harness_control_plane.launch.command_line import UNLOCK_PROGRAM, UnlockOptions, invalid_settings, read_options
from harness_control_plane.launch.run_guard import RunGuard
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.owner.keys import KEY_NAME, MIN_KEY_BYTES, OwnerKeySettings
from harness_control_plane.owner.unlock import CODE_LIFETIME_SECONDS, UnlockCodes
from harness_control_plane.settings import SettingsFileUnreadable, WebSettings, shown_from_home

NO_KEY_EXIT = 1
NOT_RUNNING_EXIT = 2
SETTINGS_REFUSED_EXIT = 2
SECONDS_PER_MINUTE = 60
UNLOCK_PATH = "/owner/unlock"
MESSAGE_PREFIX = f"{UNLOCK_PROGRAM}: "
NOT_RUNNING = ("the Control Plane of this project is not running for {memory}; start it with: harness web "
               "(with the same --memory, if you used one), then run unlock again")
UNLOCK_STARTING = "the Control Plane of this project is starting; run harness web unlock again in a few seconds"


def main(argv: Sequence[str]) -> int:
    options = read_options(UnlockOptions, argv, UNLOCK_PROGRAM)
    try:
        settings = WebSettings.for_copy(HarnessLayout.of_this_copy(), Path.home(), **options.chosen())
    except ValidationError as error:
        for refusal in invalid_settings(error, options, os.environ, UNLOCK_PROGRAM):
            print(MESSAGE_PREFIX + refusal, file=sys.stderr)
        return SETTINGS_REFUSED_EXIT
    except SettingsFileUnreadable as error:
        print(f"{MESSAGE_PREFIX}{error}", file=sys.stderr)
        return SETTINGS_REFUSED_EXIT
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    if owner_key is None:
        print(f"{MESSAGE_PREFIX}no owner key: add {KEY_NAME} ({MIN_KEY_BYTES}+ bytes) to {settings.workspace_root / '.env'}", file=sys.stderr)
        return NO_KEY_EXIT
    lookup = RunGuard.for_settings(settings).look()
    if lookup.record is None:
        refusal = UNLOCK_STARTING if lookup.state == "starting" else NOT_RUNNING.format(memory=shown_from_home(settings.memory_root.resolve()))
        print(MESSAGE_PREFIX + refusal, file=sys.stderr)
        return NOT_RUNNING_EXIT
    code = UnlockCodes(owner_key).mint(time.time())
    print(f"Unlock code: {code}")
    print(f"Valid for {CODE_LIFETIME_SECONDS // SECONDS_PER_MINUTE} minutes, once. Type it at {lookup.record.origin().owner_url(UNLOCK_PATH)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
