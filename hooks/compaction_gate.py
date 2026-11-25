"""PreCompact hook, matcher `auto`: no automatic compaction runs before this session's handoff exists.

Exit 2 blocks the compaction and tells the agent to write the handoff. The compaction goes through, exit 0, when a
handoff written since the context passed the soft limit names this session, when the context reaches the ceiling, when
a second attempt finds no new usage point since the last block (the no-stall valve), when the context is below the soft
limit, and on any fault: this hook fails open, because a session must never be stuck behind it. A manual /compact never
reaches it (the matcher is `auto`); a sub-agent's compaction does, and the gate lets it through at once. Runs on
Python 3.9+.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOOKS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(HOOKS_DIR))

from compaction_state import (  # noqa: E402
    NEAR_LIMIT_BAND_TOKENS,
    NEAR_LIMIT_REASON,
    last_block,
    log_forced,
    record_allow,
    record_block,
)
from handoff_core import (  # noqa: E402
    UsagePoint,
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
from project_settings import AutoCompact, load_project_settings  # noqa: E402

BLOCK_EXIT_CODE = 2
NO_HANDOFF = ""
# Claude Code compacts an interactive conversation by itself after about an hour idle, which is no sign of an offset.
IDLE_COMPACTION_AGE = timedelta(minutes=50)
# Claude Code flushes transcript writes on a 100 ms timer; three intervals are enough for a finished round to appear.
SETTLE_SECONDS = 0.3

SUMMARY_INSTRUCTIONS = (
    "Compaction instructions from the hand-off rule. Keep these in the summary, each on its own line:\n"
    "Session id: {session_id}\n"
    "Handoff: {handoff}\n"
    "Loop or skill in progress and its stage: for example helm-ritual, /loop with its prompt, or "
    "helm:ai-development-workflow and its stage; and whether this session's loop is stopped, and by whom.\n"
    "For Helm: each lead that stopped its loop, what it waits on, and whether the owner stopped it.\n"
    "Open pull requests: the number, branch and state of each.\n"
    "Sub-agents still running, and what each was asked.\n"
    "Next step: the one thing to do first after this compaction.\n"
    "Never copy a secret, a token or the body of a record into the summary; name records by id."
)
WITHOUT_A_HANDOFF = (
    "This compaction runs without a handoff, so also keep the critical path and the open threads a handoff would "
    "have held."
)
NO_HANDOFF_BECAUSE = {
    Verdict.BELOW_LIMIT: "no handoff for this cycle: the context is below the {soft:,} soft limit",
    Verdict.CEILING: "no handoff for this cycle: the context reached the {ceiling:,} ceiling",
    Verdict.NO_NEW_USAGE: "no handoff for this cycle: a repeated attempt found no new usage point",
}
RECORD_NOT_WRITTEN = "no handoff for this cycle: the gate could not write its record, so it let the compaction through"
# The verdicts that let a compaction through against the rule: they are logged as forced and ask for what a handoff held.
FORCED_VERDICTS = (Verdict.CEILING, Verdict.NO_NEW_USAGE)


def handoff_reason(verdict: Verdict, handoff_path: str, limits: AutoCompact) -> str:
    """What the instructions say of the handoff: its path, or why the compaction has none."""
    if verdict is Verdict.HANDOFF:
        return f"{handoff_path} (read it in full after the compaction)"
    return NO_HANDOFF_BECAUSE[verdict].format(soft=limits.soft_limit_tokens, ceiling=limits.ceiling_tokens)


def summary_instructions(session_id: str, handoff_reason: str, without_a_handoff: bool) -> str:
    """What the summary must keep, printed on stdout; a path and a reason, never a line of the handoff itself."""
    text = SUMMARY_INSTRUCTIONS.format(session_id=session_id, handoff=handoff_reason)
    return f"{text}\n{WITHOUT_A_HANDOFF}" if without_a_handoff else text


def is_near_the_soft_limit(entries: list[dict], tokens: int, limits: AutoCompact, now: datetime) -> bool:
    """Inside the band under the soft limit and not an idle compaction; the caller holds the upper bound (below the limit)."""
    last_moved = last_entry_time(entries)
    idle = last_moved is None or now - last_moved >= IDLE_COMPACTION_AGE
    return tokens >= limits.soft_limit_tokens - NEAR_LIMIT_BAND_TOKENS and not idle


def is_repeat_with_no_new_usage(
    state_dir: Path, session_id: str, cycle: str, usage_point: UsagePoint | None, transcript: Path
) -> bool:
    """The no-stall valve: the last attempt was blocked at this very usage point, and after the flush interval there
    is still no newer one, so Claude Code is retrying without a response between (a recovery compaction)."""
    earlier = last_block(state_dir, session_id, cycle)
    if earlier is None or usage_point is None or earlier.usage_point != usage_point.timestamp:
        return False
    time.sleep(SETTLE_SECONDS)
    settled = last_usage_point(load_entries(transcript))
    return settled is not None and settled.timestamp == earlier.usage_point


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
    usage_point = last_usage_point(entries)
    tokens = usage_point.tokens if usage_point is not None else 0
    cycle = current_crossing(entries, limits.soft_limit_tokens)
    handoff = newest_session_handoff(entries, session_id)
    verdict = compaction_verdict(tokens, parse_utc(cycle), handoff, limits)
    # A round that lands during the re-read leaves the block standing; the next attempt decides.
    if verdict is Verdict.BLOCK and is_repeat_with_no_new_usage(state_dir, session_id, cycle, usage_point, transcript):
        verdict = Verdict.NO_NEW_USAGE
    if verdict is Verdict.BLOCK:
        try:
            record_block(state_dir, session_id, cycle, usage_point.timestamp, tokens, now)
        except (OSError, ValueError) as error:
            # Without its record the valve never sees a second attempt, so a block could repeat for ever: let it through.
            print(f"compaction_gate: {type(error).__name__}: {error}", file=sys.stderr)
            print(summary_instructions(session_id, RECORD_NOT_WRITTEN, without_a_handoff=True))
            return 0
        print(blocked_reason(tokens, limits), file=sys.stderr)
        return BLOCK_EXIT_CODE
    handoff_path = handoff.path if verdict is Verdict.HANDOFF else NO_HANDOFF
    # Printed before the writes: a record that cannot be written must not take the instructions with it.
    print(summary_instructions(session_id, handoff_reason(verdict, handoff_path, limits), verdict in FORCED_VERDICTS))
    record_allow(state_dir, session_id, cycle, verdict.value, handoff_path, tokens, now)
    if verdict in FORCED_VERDICTS:
        log_forced(state_dir, session_id, tokens, limits.ceiling_tokens, verdict.value, now)
    if verdict is Verdict.BELOW_LIMIT and is_near_the_soft_limit(entries, tokens, limits, now):
        log_forced(state_dir, session_id, tokens, limits.ceiling_tokens, NEAR_LIMIT_REASON, now)
    return 0


def main() -> int:
    try:
        return gate(read_payload(sys.stdin))
    except Exception as error:  # noqa: BLE001 - a compaction must never be stuck behind a fault in this hook
        print(f"compaction_gate: {type(error).__name__}: {error}", file=sys.stderr)
        return 0


if __name__ == "__main__":
    sys.exit(main())
