"""A stand-in harness.py for the CLI runner's tests: records how it was started next to itself, and answers the way
`harness owner … --json` does, with the owner's words echoed back."""

from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path

CALLS_FILE = Path(__file__).with_name("calls.jsonl")
DRY_RUN = "--dry-run"


def option_value(tokens: list[str], name: str) -> str:
    return next((token.split("=", 1)[1] for token in tokens if token.startswith(f"{name}=")), "")


def stdin_is_null() -> bool:
    opened_as = os.fstat(0)
    return stat.S_ISCHR(opened_as.st_mode) and opened_as.st_rdev == os.stat(os.devnull).st_rdev


def stdin_text() -> str:
    """What the runner sent on stdin, read whole; nothing when stdin is the null device."""
    return "" if stdin_is_null() else sys.stdin.buffer.read().decode("utf-8")


def main() -> int:
    with CALLS_FILE.open("a", encoding="utf-8") as calls:
        calls.write(json.dumps({"orig_argv": sys.orig_argv, "env": dict(os.environ), "isolated": sys.flags.isolated,
                                "stdin_is_null": stdin_is_null(), "stdin": stdin_text()}) + "\n")
    tokens = sys.argv[2:]
    words, rec_tag = option_value(tokens, "--words"), option_value(tokens, "--rec-tag")
    if DRY_RUN in tokens:
        print(json.dumps({"status": "preview", "rec_tag": rec_tag, "preview": {"answer": words or "ok", "files": ["decisions/D-T-0900.md"]}}))
    else:
        print(json.dumps({"status": "written", "commits": ["c0ffee1"], "echo": words, "rec_tag": rec_tag}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
