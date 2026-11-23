"""Stop hook for the hand-off rule: blocks a stop once, with a reason, when the session's context is at the project's soft limit
(600K tokens by default) without a recent handoff, or at 800K without a handoff written after the crossing. `stop_hook_active` makes it allow, so it
never loops. Every error (no transcript, not a regular file, bad payload) allows with a one-line systemMessage:
this is not a security hook. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from handoff_core import Action, decide, load_entries  # noqa: E402
from helm_common import read_payload  # noqa: E402
from project_settings import load_project_settings  # noqa: E402


def main() -> int:
    try:
        payload = read_payload(sys.stdin)
        entries = load_entries(Path(str(payload.get("transcript_path") or "")))
        soft_limit_tokens = load_project_settings().auto_compact.soft_limit_tokens
        decision = decide(entries, datetime.now(timezone.utc), bool(payload.get("stop_hook_active")), soft_limit_tokens)
    except Exception as error:  # noqa: BLE001 - a stop must never be blocked by a fault in this hook
        print(json.dumps({"systemMessage": f"handoff hook: {type(error).__name__}: {error}"}))
        return 0
    if decision.action is not Action.ALLOW:
        print(json.dumps({"decision": "block", "reason": decision.reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
