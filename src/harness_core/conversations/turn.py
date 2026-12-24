"""Whose turn a record is after the words of its thread. The state it starts from is read in repository.py; here no file is opened."""

from __future__ import annotations

from collections.abc import Mapping

from harness_core.conversations.models import COMMENT_KIND, OWNER_AUTHOR, SESSION_AUTHOR, STATUS_KIND, SessionKind, ShownEntry, Standing, Turn

AGENT_ASKS = (SESSION_AUTHOR, SessionKind.QUESTION)
AGENT_REPLIES = (SESSION_AUTHOR, SessionKind.REPLY)
OWNER_COMMENTS = (OWNER_AUTHOR, COMMENT_KIND)


def turn_after(standing: Standing, threads: Mapping[str, list[ShownEntry]]) -> Turn:
    """The last line that passes the turn decides; when none does, the state does. A line of the very second the wait began counts, so
    a comment is never lost to a tie. When something could not be read, nobody can tell which lines are older than the wait: then only
    an agent's question counts, which can add to what waits for the owner and never hide it."""
    turn, asked_owner, certain = standing.turn, standing.turn.whose == "owner", standing.turn.problem is None
    moved_at = [entry.at for entry in threads.get(turn.record, []) if entry.entry_kind == STATUS_KIND] if standing.since_last_move else []
    since = (moved_at[-1] if moved_at else standing.since) if certain else ""
    lines = [(record_id, entry) for record_id in standing.threads for entry in threads.get(record_id, []) if entry.at >= since]
    for record_id, entry in sorted(lines, key=lambda line: line[1].at):
        said = (entry.author.kind, entry.entry_kind)
        if said == AGENT_ASKS:
            whose, asked_owner = "owner", True
        elif said == OWNER_COMMENTS and certain:
            whose = "agent"
        elif said == AGENT_REPLIES and certain:
            whose = "owner" if standing.open_question and asked_owner else None
        else:
            continue
        turn = Turn(whose=whose, record=record_id, entry=entry.id, problem=standing.turn.problem) if whose else standing.turn
    return turn
