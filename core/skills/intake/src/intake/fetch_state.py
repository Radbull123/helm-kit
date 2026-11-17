"""Per-source last-fetch cursor, the --since window, and a seen index that drops repeats across since-runs.

The state dir outlives the run folders, so it holds timestamps, counts and key hashes only, never item text.
"""

import hashlib
import json
import os
import re
import tempfile
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from intake.config import SOURCES
from intake.items import NOISE_TYPE
from intake.workspace import WORKSPACE_ROOT

DEFAULT_STATE_DIR = WORKSPACE_ROOT / "tmp" / "intake" / "state"
SINCE_LAST = "last"
SEEN_RETENTION = timedelta(days=7)
LAST_FETCH_TABLE_NAME = "LAST-FETCH.md"
LAST_FETCH_PREFIX = "last-fetch-"
SEEN_PREFIX = "seen-"
TRANSCRIPT_OFFSET_SUFFIX = re.compile(r"#\d{2}:\d{2}:\d{2}$")
WHITESPACE_RUN = re.compile(r"\s+")
KEY_FIELD_SEPARATOR = "\n"


class SinceError(ValueError):
    pass


def utc_iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_utc(timestamp_text: str) -> datetime:
    """Item rows may carry a zone-less `when`; the output contract says it is UTC."""
    moment = datetime.fromisoformat(timestamp_text)
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


@dataclass(frozen=True)
class FetchWindow:
    start: datetime
    end: datetime

    def days(self) -> list[date]:
        first_day, last_day = self.start.astimezone(UTC).date(), self.end.astimezone(UTC).date()
        return [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]


@dataclass(frozen=True)
class LastFetch:
    source: str
    last_fetch_at: str
    window_from: str
    run_dir: str
    items: int
    exit_code: int
    updated_at: str


def last_fetch_path(state_dir: Path, source: str) -> Path:
    return state_dir / f"{LAST_FETCH_PREFIX}{source}.json"


def seen_index_path(state_dir: Path, source: str) -> Path:
    return state_dir / f"{SEEN_PREFIX}{source}.json"


def atomic_write_text(path: Path, text: str) -> None:
    """`--source all` runs three children at once; a reader never sees a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False
    ) as temporary_file:
        temporary_file.write(text)
        temporary_path = Path(temporary_file.name)
    try:
        os.replace(temporary_path, path)
    except OSError:
        temporary_path.unlink(missing_ok=True)
        raise


def read_last_fetch(state_dir: Path, source: str) -> LastFetch | None:
    state_path = last_fetch_path(state_dir, source)
    if not state_path.exists():
        return None
    return LastFetch(**json.loads(state_path.read_text(encoding="utf-8")))


def write_last_fetch(state_dir: Path, last_fetch: LastFetch) -> Path:
    state_path = last_fetch_path(state_dir, last_fetch.source)
    atomic_write_text(state_path, json.dumps(asdict(last_fetch), indent=2) + "\n")
    return state_path


def render_last_fetch_table(state_dir: Path) -> str:
    lines = [
        "# Last intake fetch per source",
        "",
        "Written by `intake run --since`; the JSON files beside it are the source of truth.",
        "",
        "| Source | Last fetch at (UTC) | Window from (UTC) | Items | Exit | Updated at (UTC) | Run folder |",
        "|---|---|---|---|---|---|---|",
    ]
    for source in sorted(SOURCES):
        last_fetch = read_last_fetch(state_dir, source)
        if last_fetch is None:
            continue
        lines.append(
            f"| {last_fetch.source} | {last_fetch.last_fetch_at} | {last_fetch.window_from} | {last_fetch.items} "
            f"| {last_fetch.exit_code} | {last_fetch.updated_at} | `{last_fetch.run_dir}` |"
        )
    return "\n".join(lines) + "\n"


def write_last_fetch_table(state_dir: Path) -> Path:
    table_path = state_dir / LAST_FETCH_TABLE_NAME
    atomic_write_text(table_path, render_last_fetch_table(state_dir))
    return table_path


def parse_since(since_text: str) -> datetime:
    try:
        moment = datetime.fromisoformat(since_text)
    except ValueError as error:
        raise SinceError(f"--since must be an ISO timestamp or {SINCE_LAST!r}, got {since_text!r}") from error
    if moment.tzinfo is None:
        raise SinceError(f"--since {since_text!r} has no time zone; add Z or an offset such as +02:00")
    return moment.astimezone(UTC)


def resolve_since(
    since_text: str, source: str, state_dir: Path, run_start: datetime, max_window: timedelta | None = None
) -> FetchWindow:
    if since_text == SINCE_LAST:
        last_fetch = read_last_fetch(state_dir, source)
        if last_fetch is None:
            raise SinceError(
                f"--since last: no cursor for {source} in {state_dir}; run once with --since <ISO UTC> first"
            )
        return window_until(parse_utc(last_fetch.last_fetch_at), run_start, max_window)
    return window_until(parse_since(since_text), run_start, max_window)


def window_until(window_start: datetime, run_start: datetime, max_window: timedelta | None = None) -> FetchWindow:
    """`max_window` is the project's INTAKE_MAX_SINCE_DAYS; None means no limit."""
    if window_start >= run_start:
        raise SinceError(f"--since {utc_iso(window_start)} is not before the run start {utc_iso(run_start)}")
    if max_window is not None and run_start - window_start > max_window:
        raise SinceError(
            f"--since {utc_iso(window_start)} opens a window over the configured limit of {max_window.days} days "
            "(INTAKE_MAX_SINCE_DAYS); use --from/--to for a longer backfill, in pieces within that limit"
        )
    return FetchWindow(start=window_start, end=run_start)


def normalise_text(text: str) -> str:
    return WHITESPACE_RUN.sub(" ", text).strip().lower()


def dedup_key(row: dict[str, Any]) -> str:
    """A hash of the reference and the quote; an fyi row with no quote is keyed by its summary."""
    source_ref = str(row["source_ref"])
    if SOURCES[row["source"]].cites_offsets:
        source_ref = TRANSCRIPT_OFFSET_SUFFIX.sub("", source_ref)
    quote = str(row.get("quote") or "")
    if not quote.strip() and row.get("type") == NOISE_TYPE:
        quote = str(row.get("summary") or "")
    key_text = KEY_FIELD_SEPARATOR.join((row["source"], source_ref, normalise_text(quote)))
    return hashlib.sha256(key_text.encode("utf-8")).hexdigest()


@dataclass
class SeenIndex:
    source: str
    seen_at_by_key: dict[str, str] = field(default_factory=dict)

    @classmethod
    def load(cls, state_dir: Path, source: str, now: datetime) -> "SeenIndex":
        index_path = seen_index_path(state_dir, source)
        stored = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
        oldest_kept = now - SEEN_RETENTION
        kept = {
            key: seen_at
            for key, seen_at in stored.get("seen_at_by_key", {}).items()
            if parse_utc(seen_at) >= oldest_kept
        }
        return cls(source=source, seen_at_by_key=kept)

    def __contains__(self, key: object) -> bool:
        return key in self.seen_at_by_key

    def add(self, key: str, seen_at: datetime) -> None:
        self.seen_at_by_key.setdefault(key, utc_iso(seen_at))

    def save(self, state_dir: Path) -> Path:
        index_path = seen_index_path(state_dir, self.source)
        stored = {"source": self.source, "retention_days": SEEN_RETENTION.days, "seen_at_by_key": self.seen_at_by_key}
        atomic_write_text(index_path, json.dumps(stored, indent=1, sort_keys=True) + "\n")
        return index_path


@dataclass
class AdmittedRows:
    kept: list[dict[str, Any]] = field(default_factory=list)
    before_window: int = 0
    already_seen: int = 0


def admit_rows(
    rows: Iterable[dict[str, Any]],
    window_start: datetime,
    filters_by_when: bool,
    seen_index: SeenIndex,
    seen_at: datetime,
) -> AdmittedRows:
    """Drop rows before the window (time-filtered sources only), then rows seen in an earlier run or this one."""
    admitted = AdmittedRows()
    for row in rows:
        if filters_by_when and parse_utc(str(row["when"])) < window_start:
            admitted.before_window += 1
            continue
        key = dedup_key(row)
        if key in seen_index:
            admitted.already_seen += 1
            continue
        seen_index.add(key, seen_at)
        admitted.kept.append(row)
    return admitted


def record_successful_fetch(
    state_dir: Path, window: FetchWindow, run_dir: Path, items: int, seen_index: SeenIndex, updated_at: datetime
) -> None:
    """Seen keys first, cursor second: a crash between them re-fetches next time and dedup absorbs it."""
    seen_index.save(state_dir)
    last_fetch = LastFetch(
        source=seen_index.source,
        last_fetch_at=utc_iso(window.end),
        window_from=utc_iso(window.start),
        run_dir=str(run_dir),
        items=items,
        exit_code=0,
        updated_at=utc_iso(updated_at),
    )
    write_last_fetch(state_dir, last_fetch)
    write_last_fetch_table(state_dir)
