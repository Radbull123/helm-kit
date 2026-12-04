"""How the host reaches a folder below the state folder, which the api container can write and so can swap for a link: through
descriptors, one real folder at a time, never through a path that was resolved before the walk."""

from __future__ import annotations

import os
from pathlib import Path

FOLDER_OPEN_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW  # a link, a file or a FIFO at a folder's name is refused


def open_folder_under(anchor: Path, folder: Path) -> int:
    """A descriptor on `folder`, reached from `anchor`, which the container cannot replace, one real directory at a time."""
    steps = folder.relative_to(anchor).parts
    folder_fd = os.open(anchor, os.O_RDONLY | os.O_DIRECTORY)
    for step in steps:
        try:
            step_fd = _open_or_make_folder(step, folder_fd)
        finally:
            os.close(folder_fd)
        folder_fd = step_fd
    return folder_fd


def _open_or_make_folder(name: str, parent_fd: int) -> int:
    """A link, a file or a FIFO the container left at `name` is removed, never followed, and a directory made there."""
    try:
        return os.open(name, FOLDER_OPEN_FLAGS, dir_fd=parent_fd)
    except FileNotFoundError:
        pass
    except OSError:
        os.unlink(name, dir_fd=parent_fd)
    os.mkdir(name, dir_fd=parent_fd)
    return os.open(name, FOLDER_OPEN_FLAGS, dir_fd=parent_fd)
