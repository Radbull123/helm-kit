"""Whether two typed paths name one folder, and making one folder's files equal to another's.

The second is how an upgrade brings a memory's STANDARD files level with the release: copy what is new or changed,
delete what left.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path

EXECUTABLE_BITS = 0o111


class MirrorError(Exception):
    """The mirror would have to write or delete outside its destination."""


def same_folder(one: Path, other: Path) -> bool:
    """True when both paths name one existing folder, whatever letter case or link each was typed with."""
    try:
        return os.path.samefile(one, other)
    except OSError:
        return False


def lies_in(folder: Path, container: Path) -> bool:
    """True when `folder` is `container` or lies inside it, judged by the folders themselves, not their spelling."""
    return any(same_folder(level, container) for level in (folder, *folder.parents))


def files_under(root: Path) -> list[str]:
    """Files and links below root as POSIX paths relative to it."""
    relative_paths = []
    for folder, folder_names, file_names in os.walk(root):
        kept_folders = []
        for name in folder_names:
            if (Path(folder) / name).is_symlink():
                file_names.append(name)
            else:
                kept_folders.append(name)
        folder_names[:] = kept_folders
        for name in file_names:
            relative_paths.append((Path(folder) / name).relative_to(root).as_posix())
    return sorted(relative_paths)


def files_in_roots(base: Path, roots: Sequence[str]) -> list[str]:
    """Existing files below each root, relative to base; a root is a folder or one file."""
    relative_paths = []
    for root in roots:
        root_path = base / root
        if root_path.is_dir() and not root_path.is_symlink():
            relative_paths.extend(f"{root}/{relative_path}" for relative_path in files_under(root_path))
        elif os.path.lexists(root_path):
            relative_paths.append(root)
    return relative_paths


def same_entry(source: Path, destination: Path) -> bool:
    """Same kind, same content and the same executable bit, which is what git tracks."""
    if source.is_symlink() or destination.is_symlink():
        both_links = source.is_symlink() and destination.is_symlink()
        return both_links and os.readlink(source) == os.readlink(destination)
    if not destination.is_file():
        return False
    same_mode = (source.stat().st_mode & EXECUTABLE_BITS) == (destination.stat().st_mode & EXECUTABLE_BITS)
    return same_mode and source.read_bytes() == destination.read_bytes()


def copy_entry(source: Path, destination: Path) -> None:
    if destination.is_dir() and not destination.is_symlink():
        shutil.rmtree(destination)
    elif os.path.lexists(destination):
        destination.unlink()
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination, follow_symlinks=False)


def remove_empty_folders(root: Path) -> None:
    for folder, _folder_names, _file_names in os.walk(root, topdown=False):
        if not os.listdir(folder):
            os.rmdir(folder)


def roots_behind_a_link(base: Path, roots: Sequence[str]) -> list[str]:
    """Roots whose real place is outside base, because the root or a folder above it is a link out of base."""
    real_base = base.resolve()
    return [root for root in roots if not (base / root).resolve().is_relative_to(real_base)]


def mirror_files(planned: Mapping[str, Path], destination_root: Path, owned_roots: Sequence[str]) -> None:
    """Below the owned roots the destination ends up holding exactly the planned files.

    Nothing is deleted or written through a link that leads out of the destination.
    """
    outside_roots = roots_behind_a_link(destination_root, owned_roots)
    if outside_roots:
        raise MirrorError(
            f"{', '.join(outside_roots)} in {destination_root} is a link out of that folder, or lies behind one"
        )
    for relative_path in files_in_roots(destination_root, owned_roots):
        if relative_path not in planned:
            (destination_root / relative_path).unlink()
    for relative_path, source in planned.items():
        destination = destination_root / relative_path
        if not same_entry(source, destination):
            copy_entry(source, destination)
    remove_empty_folders_in_roots(destination_root, owned_roots)


def remove_empty_folders_in_roots(base: Path, roots: Sequence[str]) -> None:
    outside_roots = roots_behind_a_link(base, roots)
    for root in roots:
        root_path = base / root
        if root not in outside_roots and root_path.is_dir() and not root_path.is_symlink():
            remove_empty_folders(root_path)
