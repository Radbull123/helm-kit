#!/usr/bin/env python3
"""Resolve a Claude session (name, sessionId or sessionId prefix) to one live messaging socket.

Reads the registry folders of every configured profile, keeps only live entries (pid alive, process start time
equal to the entry's procStart, socket file present), groups them by sessionId, and prints one line:
  uds:<socket>  <sessionId>  <name>  <profile>  <kind>
Exit 0 on one match, 1 when no live entry matches, 2 when two sessionIds share the name or the prefix.
Reads only the *.json registry files; key files beside them are never opened. Run: python3 -I <path>.
"""
import argparse
import glob
import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from project_profiles import ProfilesUnavailable, profile_dirs  # noqa: E402

SESSIONS_FOLDER = "sessions"
EXIT_OK, EXIT_NO_MATCH, EXIT_AMBIGUOUS = 0, 1, 2
MIN_PREFIX_LENGTH = 4


@dataclass(frozen=True)
class Entry:
    pid: int
    session_id: str
    name: str
    kind: str
    proc_start: str
    socket: str
    updated_at: int
    profile: str
    stale_reason: str = ""

    @property
    def live(self) -> bool:
        return not self.stale_reason


def profile_label(registry: Path) -> str:
    owner = registry.parent.name
    if owner == ".claude":
        return "default"
    return owner.removeprefix(".claude-") or owner


def process_start_utc(pid: int) -> str:
    """Process start time in the registry's own format, which is UTC; ps prints local time."""
    result = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True,
                            env={**os.environ, "TZ": "UTC"})
    return " ".join(result.stdout.split())


def stale_reason(pid: int, recorded_start: str, socket: str) -> str:
    actual_start = process_start_utc(pid)
    if not actual_start:
        return f"pid {pid} is dead"
    if actual_start != " ".join(recorded_start.split()):
        return f"pid {pid} start time mismatch (registry '{recorded_start}', process '{actual_start}'): pid reused"
    if not socket or not os.path.exists(socket):
        return f"socket file missing ({socket or 'none recorded'})"
    return ""


def read_registry(registry: Path) -> list[Entry]:
    entries = []
    for path in sorted(glob.glob(str(registry / "*.json"))):
        try:
            raw = json.loads(Path(path).read_text())
            pid = int(raw["pid"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
        socket = raw.get("messagingSocketPath") or ""
        recorded_start = str(raw.get("procStart") or "")
        entries.append(Entry(
            pid=pid, session_id=str(raw.get("sessionId") or ""), name=str(raw.get("name") or ""),
            kind=str(raw.get("kind") or ""), proc_start=recorded_start, socket=socket,
            updated_at=int(raw.get("updatedAt") or 0), profile=profile_label(registry),
            stale_reason=stale_reason(pid, recorded_start, socket)))
    return entries


def read_registries(registries: list[Path]) -> list[Entry]:
    return [entry for registry in registries for entry in read_registry(registry)]


def group_by_session(entries: list[Entry]) -> dict[str, list[Entry]]:
    groups: dict[str, list[Entry]] = {}
    for entry in entries:
        groups.setdefault(entry.session_id, []).append(entry)
    for group in groups.values():
        group.sort(key=lambda e: e.updated_at, reverse=True)
    return groups


def describe(entry: Entry) -> str:
    return f"{entry.session_id}  {entry.name}  {entry.profile}  {entry.kind}  pid {entry.pid}  uds:{entry.socket}"


def match_sessions(live_groups: dict[str, list[Entry]], query: str) -> list[str]:
    """Session ids matching by exact id, else exact name, else id prefix."""
    if query in live_groups:
        return [query]
    by_name = [sid for sid, group in live_groups.items() if any(e.name == query for e in group)]
    if by_name:
        return by_name
    if len(query) >= MIN_PREFIX_LENGTH:
        return [sid for sid in live_groups if sid.startswith(query)]
    return []


def resolve(entries: list[Entry], query: str) -> tuple[int, str, str]:
    """Return (exit code, stdout, stderr)."""
    live_groups = group_by_session([e for e in entries if e.live])
    matches = match_sessions(live_groups, query)
    if not matches:
        stale = [e for e in entries if not e.live and query in (e.session_id, e.name)]
        notes = "".join(f"\n  stale: {describe(e)} -> {e.stale_reason}" for e in stale)
        return EXIT_NO_MATCH, "", f"no live session matches '{query}'.{notes}\n"
    if len(matches) > 1:
        listing = "".join(f"\n  {describe(live_groups[sid][0])}" for sid in matches)
        return EXIT_AMBIGUOUS, "", (f"DUPLICATE or ambiguous: '{query}' matches {len(matches)} different "
                                    f"sessionIds. Rename one or address by full sessionId:{listing}\n")
    group = live_groups[matches[0]]
    best = group[0]
    line = f"uds:{best.socket}  {best.session_id}  {best.name}  {best.profile}  {best.kind}\n"
    notes = "".join(f"note: also live for this session: {describe(e)}\n" for e in group[1:])
    return EXIT_OK, line, notes


def registry_paths(values: list[str] | None) -> list[Path]:
    if values:
        return [Path(value).expanduser() for value in values]
    return [profile / SESSIONS_FOLDER for profile in profile_dirs(Path.home())]


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("query", help="session name, sessionId or sessionId prefix")
    parser.add_argument("--registry", action="append", help="registry folder (repeatable; default: every configured profile)")
    args = parser.parse_args(argv)
    code, out, err = resolve(read_registries(registry_paths(args.registry)), args.query)
    sys.stdout.write(out)
    sys.stderr.write(err)
    return code


PROFILES_UNAVAILABLE_EXIT_CODE = 3


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ProfilesUnavailable as error:
        print(f"{Path(__file__).name}: this project's Claude profiles cannot be read: {error}", file=sys.stderr)
        sys.exit(PROFILES_UNAVAILABLE_EXIT_CODE)
