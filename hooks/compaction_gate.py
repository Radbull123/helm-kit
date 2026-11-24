"""PreCompact hook, matcher `auto`: no automatic compaction runs before this session's handoff exists.

Exit 2 blocks the compaction and tells the agent to write the handoff. The compaction goes through, exit 0, when a
handoff written since the context passed the soft limit names this session, when the context reaches the ceiling, when
a second attempt finds no new usage point since the last block (the no-stall valve), when the context is below the soft
limit, and on any fault: this hook fails open, because a session must never be stuck behind it. A manual /compact and
a sub-agent's compaction never reach it. Runs on Python 3.9+.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from compaction_state import log_forced, record_allow, record_block  # noqa: E402
from handoff_core import (  # noqa: E402
    Verdict,
    blocked_reason,
    compaction_verdict,
    current_crossing,
    last_entry_time,
    last_usage_point,
    load_entries,
    newest_session_handoff,
    parse_utc,
)
from helm_common import read_payload  # noqa: E402
from project_settings import WINDOW_OFFSET_TOKENS, AutoCompact, load_project_settings  # noqa: E402

BLOCK_EXIT_CODE = 2
NO_HANDOFF = ""
NEAR_LIMIT = "near_limit"
# A later Claude Code could compact this far below the soft limit; doctor lists such compactions, so it shows.
NEAR_LIMIT_BAND_TOKENS = WINDOW_OFFSET_TOKENS
# Claude Code compacts an interactive conversation by itself after about an hour idle, which is no sign of an offset.
IDLE_COMPACTION_AGE = timedelta(minutes=50)


def is_near_the_soft_limit(entries: list[dict], tokens: int, limits: AutoCompact, now: datetime) -> bool:
    """Inside the band under the soft limit and not an idle compaction; the caller holds the upper bound (below the limit)."""
    last_moved = last_entry_time(entries)
    idle = last_moved is None or now - last_moved >= IDLE_COMPACTION_AGE
    return tokens >= limits.soft_limit_tokens - NEAR_LIMIT_BAND_TOKENS and not idle


def gate(payload: dict) -> int:
    if payload.get("trigger") != "auto" or payload.get("agent_id"):
        return 0
    settings = load_project_settings()
    limits, state_dir = settings.auto_compact, settings.state_dir
    session_id = str(payload.get("session_id") or "")
    # an id that is no file name is refused where it names one, in compaction_state.record_path; `main` then allows
    transcript = Path(str(payload.get("transcript_path") or ""))
    entries = load_entries(transcript)
    now = datetime.now(timezone.utc)
    point = last_usage_point(entries)
    tokens = point.tokens if point is not None else 0
    cycle = current_crossing(entries, limits.soft_limit_tokens)
    handoff = newest_session_handoff(entries, session_id)
    verdict = compaction_verdict(tokens, parse_utc(cycle), handoff, limits)
    if verdict is Verdict.BLOCK:
        record_block(state_dir, session_id, cycle, point.timestamp, tokens, now)
        print(blocked_reason(tokens, limits), file=sys.stderr)
        return BLOCK_EXIT_CODE
    handoff_path = handoff.path if verdict is Verdict.HANDOFF else NO_HANDOFF
    record_allow(state_dir, session_id, cycle, verdict.value, handoff_path, tokens, now)
    if verdict is Verdict.CEILING:
        log_forced(state_dir, session_id, tokens, limits.ceiling_tokens, verdict.value, now)
    if verdict is Verdict.BELOW_LIMIT and is_near_the_soft_limit(entries, tokens, limits, now):
        log_forced(state_dir, session_id, tokens, limits.ceiling_tokens, NEAR_LIMIT, now)
    return 0


def main() -> int:
    try:
        return gate(read_payload(sys.stdin))
    except Exception as error:  # noqa: BLE001 - a compaction must never be stuck behind a fault in this hook
        print(f"compaction_gate: {type(error).__name__}: {error}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
