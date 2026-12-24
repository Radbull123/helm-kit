# Starts one hook on harness/.venv; shell, because it has to speak when harness/.venv cannot start. A settings entry
# reads this file in and calls `start_hook <hook file> [<what to say> [<guard's name> [skip]]]`, which always exits.
# <what to say>, %s for the reason, is said at every call when the hook did not run. Without it the hook is a check:
# skipped then, with one warning per session. A guard ends with 98 once its hook answered, or 99 once it said why it blocks;
# its entry blocks on any other code, so a broken copy of this file blocks. `skip`: a missing guard file gets that warning.

set +eu  # not the caller's: an exported SHELLOPTS reaches this shell

fail() {
  printf "{\"systemMessage\":\"$say\"}\n" "$1"
  [ -n "$guard" ] || exit 0
  printf "$say\n" "$1" >&2
  exit 99
}

skip() {
  session=$(jq -r '.session_id // empty' 2>/dev/null | tr -cd 'A-Za-z0-9_-')
  told=$CLAUDE_PROJECT_DIR/.claude/state/missing-hooks/${file##*/}.$session
  mkdir -p "${told%/*}" 2>/dev/null
  { [ -n "$session" ] && ! mkdir "$told" 2>/dev/null && [ -d "$told" ]; } || printf '{"systemMessage":"WARNING: %s"}\n' "$1"
  exit "$let_through"
}

start_hook() {
  file=$CLAUDE_PROJECT_DIR/$1 say=$2 guard=$3 when_missing=$4 python=$CLAUDE_PROJECT_DIR/harness/.venv/bin/python
  let_through=0; [ -z "$guard" ] || let_through=98
  # A check that cannot be read is skipped too: Python would exit 2 on it, and a 2 blocks a compaction.
  if [ ! -f "$file" ] || { [ -z "$say" ] && [ ! -r "$file" ]; }; then
    [ -z "$say" ] || [ "$when_missing" = skip ] || fail "${guard:-hook} file missing: $file"
    skip "hook file missing, check skipped: $file. Restore it, or remove its entry from .claude/settings.local.json or .claude/settings.json."
  fi
  if [ ! -f "$python" ] || [ ! -x "$python" ]; then
    [ -z "$say" ] || fail "the harness environment cannot start${guard:+, so the ${guard#the } cannot run}: $python; run helm-kit upgrade in a terminal, which rebuilds it"
    skip "the harness environment cannot start, check skipped: $file. Run helm-kit upgrade in a terminal, which rebuilds $python."
  fi
  [ -n "$say" ] || exec "$python" "$file"
  "$python" "$file" && exit "$let_through"
  fail "${guard:-hook} failed with exit $?: $file${guard:+; if its python cannot start, run helm-kit upgrade in a terminal, which rebuilds harness/.venv}"
}
