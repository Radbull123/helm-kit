"""The front end's lock is what every install reproduces, so a Vite below the advisory floor must stop the release."""

from __future__ import annotations

import json
from pathlib import Path

LOCK = Path(__file__).resolve().parents[1] / "web" / "package-lock.json"
VITE_ENTRY = "node_modules/vite"
ADVISORY_FLOOR = (8, 3, 7)  # GHSA-p4f5-76q4-ffq7 (critical, 2026-11-10) is patched in 8.3.7


def release_of(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("-", 1)[0].split("."))


def test_front_end_lock__when_read__then_its_vite_is_at_or_above_the_advisory_floor():
    locked = json.loads(LOCK.read_text())["packages"][VITE_ENTRY]["version"]
    assert release_of(locked) >= ADVISORY_FLOOR, locked
