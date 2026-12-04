"""How the host reaches a folder below the state folder, where the api container can write and so swap a folder for a link: through
descriptors, one real folder at a time, never through a path that was resolved before the walk."""

from __future__ import annotations

import os
import stat
from pathlib import Path

FOLDER_OPEN_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW  # a link, a file or a FIFO at a folder's name is refused
FILE_OPEN_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK  # a link is refused, and a FIFO never blocks the host


class NotARegularFile(Exception):
    """Something other than a regular file stands at the name: a folder, a FIFO, a device."""


class TooLarge(Exception):
    """The file holds more bytes than the reader takes."""


def read_regular_file_at(name: str, folder_fd: int, limit: int) -> bytes:
    """At most `limit` bytes of the regular file `name` in the folder `folder_fd` holds, never through a link. A link at the
    name is the open's OSError; anything else not a regular file is NotARegularFile, and a longer file TooLarge."""
    descriptor = os.open(name, FILE_OPEN_FLAGS, dir_fd=folder_fd)
    if not stat.S_ISREG(os.fstat(descriptor).st_mode):
        os.close(descriptor)
        raise NotARegularFile(name)
    with os.fdopen(descriptor, "rb") as opened:
        content = opened.read(limit + 1)  # a read cap, not the size fstat reported: the file may grow meanwhile
    if len(content) > limit:
        raise TooLarge(name)
    return content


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
    try:
        os.mkdir(name, dir_fd=parent_fd)
    except FileExistsError:  # another harness web of this project made it a moment ago
        pass
    return os.open(name, FOLDER_OPEN_FLAGS, dir_fd=parent_fd)


class NotAFolderOnTheWay(Exception):
    """A link or a file stands where a folder belongs; `folder` is where. The read-only walk neither follows nor replaces it."""

    def __init__(self, folder: Path) -> None:
        super().__init__(str(folder))
        self.folder = folder


def open_existing_folder_under(anchor: Path, folder: Path) -> int | None:
    """A descriptor on `folder`, reached from `anchor` like open_folder_under, but changing nothing: None when a folder on the
    way is missing, NotAFolderOnTheWay for a link or a file there. A permission error is the caller's to name."""
    folder_fd = _open_anchor(anchor)
    if folder_fd is None:
        return None
    reached = anchor
    for step in folder.relative_to(anchor).parts:
        reached = reached / step
        try:
            step_fd = os.open(step, FOLDER_OPEN_FLAGS, dir_fd=folder_fd)
        except FileNotFoundError:
            return None
        except PermissionError:
            raise
        except OSError as error:
            raise NotAFolderOnTheWay(reached) from error
        finally:
            os.close(folder_fd)
        folder_fd = step_fd
    return folder_fd


def _open_anchor(anchor: Path) -> int | None:
    try:
        return os.open(anchor, os.O_RDONLY | os.O_DIRECTORY)
    except (FileNotFoundError, NotADirectoryError):
        return None
