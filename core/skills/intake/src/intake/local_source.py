"""A `local` source: a folder of files on this machine, picked by modification time.

The plan is made before the run folder exists, so a missing folder or a missing tool refuses the run with nothing written.
"""

import mimetypes
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from intake.config import SourceProfile
from intake.fetch_state import FetchWindow
from intake.media import MediaError, check_tools_for, is_caption_file, is_media
from intake.workspace import WORKSPACE_ROOT

DAY_END_MARGIN = timedelta(microseconds=1)
DEFAULT_MIME_TYPE = "application/octet-stream"
HIDDEN_PREFIX = "."


class LocalSourceRefused(RuntimeError):
    """The run cannot start; the message names what to fix."""


@dataclass(frozen=True)
class LocalFile:
    path: Path
    relative: str
    modified_at: datetime
    size_bytes: int

    @property
    def mime_type(self) -> str:
        return mimetypes.guess_type(self.path.name)[0] or DEFAULT_MIME_TYPE

    @property
    def day(self) -> date:
        return self.modified_at.date()


@dataclass(frozen=True)
class LocalPlan:
    files: tuple[LocalFile, ...]
    days: tuple[date, ...]


def source_folder(profile: SourceProfile, name: str) -> Path:
    """A relative `path` counts from the project root, the folder that holds harness/."""
    folder = WORKSPACE_ROOT / profile.local_path  # an absolute path replaces the root
    if not folder.is_dir():
        raise LocalSourceRefused(
            f"source {name}: {folder} is not a folder on this machine; fix the path attribute of the source in the "
            "skill's profile.md"
        )
    return folder


def covers(profile: SourceProfile, relative: Path) -> bool:
    return not profile.include or any(relative.match(pattern) for pattern in profile.include)


def scan(profile: SourceProfile, folder: Path, start: datetime, end: datetime) -> list[LocalFile]:
    """Regular files modified in [start, end], in path order. Links and hidden files are never taken."""
    found = []
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if any(part.startswith(HIDDEN_PREFIX) for part in relative.parts) or path.is_symlink() or not path.is_file():
            continue
        if not covers(profile, relative):
            continue
        status = path.stat()
        modified_at = datetime.fromtimestamp(status.st_mtime, UTC)
        if start <= modified_at <= end:
            found.append(LocalFile(path, relative.as_posix(), modified_at, status.st_size))
    return found


def without_caption_twins(files: list[LocalFile]) -> list[LocalFile]:
    """A .vtt/.srt beside a recording (`talk.vtt`, `talk.en.vtt`) is that recording's captions, not a document."""
    recordings = [file.path for file in files if is_media(file.path.name)]

    def captions_a_recording(path: Path) -> bool:
        return is_caption_file(path) and any(
            path.parent == recording.parent and (path.stem == recording.stem or path.stem.startswith(recording.stem + "."))
            for recording in recordings
        )

    return [file for file in files if not captions_a_recording(file.path)]


def plan_local_run(
    profile: SourceProfile, name: str, days: list[date], window: FetchWindow | None
) -> LocalPlan:
    """The files a run covers, after checking the tools they need. `window` is a --since run; else `days` are named."""
    folder = source_folder(profile, name)
    if window is not None:
        start, end = window.start, window.end
    else:
        start = datetime.combine(days[0], datetime.min.time(), UTC)
        end = datetime.combine(days[-1] + timedelta(days=1), datetime.min.time(), UTC) - DAY_END_MARGIN
    files = without_caption_twins(scan(profile, folder, start, end))
    try:
        check_tools_for([file.path for file in files])
    except MediaError as error:
        raise LocalSourceRefused(f"source {name}: {error}") from error
    return LocalPlan(files=tuple(files), days=tuple(sorted({file.day for file in files})))
