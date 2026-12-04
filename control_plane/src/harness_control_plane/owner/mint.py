"""`harness web unlock`: prints one typed unlock code from the owner key, for the Control Plane running on this project and
memory folder; it opens no browser and puts no code in a URL."""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Sequence

from harness_control_plane.launch.command_line import UNLOCK_PROGRAM, UnlockOptions, read_options, say_errors, settings_from_options
from harness_control_plane.launch.compose import stack_name, workspace_problem
from harness_control_plane.launch.docker import published_web_port, stack_containers
from harness_control_plane.layout import HarnessLayout
from harness_control_plane.origin import PublicOrigin
from harness_control_plane.owner.keys import ENV_FILE_NAME, KEY_NAME, MIN_KEY_BYTES, OwnerKeySettings, shell_key_problem
from harness_control_plane.owner.unlock import CODE_LIFETIME_SECONDS, UnlockCodes
from harness_control_plane.settings import shown_from_home

NO_KEY_EXIT = 1
NOT_RUNNING_EXIT = 2
REFUSED_EXIT = 2
SECONDS_PER_MINUTE = 60
NOT_RUNNING = ("the Control Plane of this project is not running for {memory}; start it with: harness web "
               "(with the same --memory, if you used one), then run unlock again")


def main(argv: Sequence[str]) -> int:
    options = read_options(UnlockOptions, argv, UNLOCK_PROGRAM)
    layout = HarnessLayout.of_this_copy()
    settings = settings_from_options(options, layout, os.environ, sys.stderr, UNLOCK_PROGRAM)
    if settings is None:
        return REFUSED_EXIT
    if (workspace_refusal := workspace_problem(settings, layout.project_root.resolve())) is not None:
        say_errors([workspace_refusal], sys.stderr, UNLOCK_PROGRAM)
        return REFUSED_EXIT
    env_file = settings.workspace_root / ENV_FILE_NAME
    if (key_problem := shell_key_problem(os.environ, env_file)) is not None:
        say_errors([key_problem], sys.stderr, UNLOCK_PROGRAM)
        return REFUSED_EXIT
    owner_key = OwnerKeySettings.from_workspace(settings.workspace_root).owner_key()
    if owner_key is None:
        say_errors([f"no owner key: add {KEY_NAME} ({MIN_KEY_BYTES}+ bytes) to {env_file}"], sys.stderr, UNLOCK_PROGRAM)
        return NO_KEY_EXIT
    memory = settings.memory_root.resolve()
    # The key and the stack both come from the project, as for harness web. Docker is the record of what runs: the port its
    # web container publishes is the address the code is for.
    port = published_web_port(stack_containers(stack_name(layout.project_root.resolve(), memory), os.environ))
    if port is None:
        say_errors([NOT_RUNNING.format(memory=shown_from_home(memory))], sys.stderr, UNLOCK_PROGRAM)
        return NOT_RUNNING_EXIT
    code = UnlockCodes(owner_key).mint(time.time())
    print(f"Unlock code: {code}")
    print(f"Valid for {CODE_LIFETIME_SECONDS // SECONDS_PER_MINUTE} minutes, once. Type it at {PublicOrigin(port=port).unlock_url()}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
