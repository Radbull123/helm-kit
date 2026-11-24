"""Stop hook for the hand-off rule: blocks a stop once, with a reason, when the session's context is at the soft limit
(600K tokens by default) without a recent handoff, or at 800K without a handoff written after the crossing. When the
PreCompact gate has blocked an automatic compaction for want of a handoff that still has not come, it also passes the
gate's reason on here, because the reason of a blocked automatic compaction may never reach the model.
`stop_hook_active` makes it allow, so it never loops. Every error (no transcript, not a regular file, bad payload)
allows with a one-line systemMessage: this is not a security hook. Runs on Python 3.9+.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from compaction_state import pending_block  # noqa: E402
from handoff_core import (  # noqa: E402
    Action,
    blocked_reason,
    context_tokens,
    current_crossing,
    decide,
    handoff_counts,
    load_entries,
    newest_session_handoff,
    parse_utc,
)
from helm_common import SESSION_ID_PATTERN, read_payload  # noqa: E402
from project_settings import ProjectSettings, load_project_settings  # noqa: E402


def relay_reason(payload: dict, entries: list[dict], settings: ProjectSettings, now: datetime) -> str | None:
    """The gate's blocked reason, while its block on this crossing is fresh and no handoff of this session counts yet."""
    limits = settings.auto_compact
    session_id = str(payload.get("session_id") or "")
    cycle = current_crossing(entries, limits.soft_limit_tokens)
    if cycle is None or not SESSION_ID_PATTERN.fullmatch(session_id):
        return None
    if pending_block(settings.state_dir, session_id, cycle, now) is None:
        return None
    if handoff_counts(newest_session_handoff(entries, session_id), parse_utc(cycle)):
        return None
    return blocked_reason(context_tokens(entries), limits)


def main() -> int:
    try:
        payload = read_payload(sys.stdin)
        entries = load_entries(Path(str(payload.get("transcript_path") or "")))
        settings = load_project_settings()
        now = datetime.now(timezone.utc)
        active = bool(payload.get("stop_hook_active"))
        decision = decide(entries, now, active, settings.auto_compact.soft_limit_tokens)
        reason = decision.reason if decision.action is not Action.ALLOW else None
        if reason is None and not active:
            reason = relay_reason(payload, entries, settings, now)
    except Exception as error:  # noqa: BLE001 - a stop must never be blocked by a fault in this hook
        print(json.dumps({"systemMessage": f"handoff hook: {type(error).__name__}: {error}"}))
        return 0
    if reason is not None:
        print(json.dumps({"decision": "block", "reason": reason}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
