#!/usr/bin/env python3
"""List live sessions on every configured profile; flag shared names and stale registry entries. Read-only.

Exit 0 when clean, 2 when two different sessionIds share a name, 1 when only stale entries exist.
Loads lead_address.py from beside this file by path, because `python3 -I` drops the script folder
from sys.path. Run: python3 -I <path>.
"""
import argparse
import importlib.util
import sys
from pathlib import Path

EXIT_CLEAN, EXIT_STALE, EXIT_DUPLICATE = 0, 1, 2


def load_lead_address():
    path = Path(__file__).resolve().with_name("lead_address.py")
    spec = importlib.util.spec_from_file_location("lead_address", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["lead_address"] = module
    spec.loader.exec_module(module)
    return module


def report(entries, lead) -> tuple[int, str]:
    live_groups = lead.group_by_session([e for e in entries if e.live])
    stale = [e for e in entries if not e.live]
    lines = [f"live sessions: {len(live_groups)}"]
    for group in live_groups.values():
        best = group[0]
        sockets = f"  ({len(group)} sockets)" if len(group) > 1 else ""
        lines.append(f"  {best.session_id}  {best.name}  {best.profile}  {best.kind}  pid {best.pid}{sockets}")
    by_name: dict[str, list[str]] = {}
    for session_id, group in live_groups.items():
        by_name.setdefault(group[0].name, []).append(session_id)
    duplicates = {name: ids for name, ids in by_name.items() if len(ids) > 1}
    for name, ids in duplicates.items():
        lines.append(f"DUPLICATE name '{name}' used by {len(ids)} sessionIds:")
        lines.extend(f"  {lead.describe(live_groups[sid][0])}" for sid in ids)
    for entry in stale:
        lines.append(f"STALE {entry.profile} {entry.session_id}  {entry.name}: {entry.stale_reason}")
    code = EXIT_DUPLICATE if duplicates else EXIT_STALE if stale else EXIT_CLEAN
    lines.append("clean" if code == EXIT_CLEAN else f"{len(duplicates)} duplicate name(s), {len(stale)} stale entr(ies)")
    return code, "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--registry", action="append", help="registry folder (repeatable; default: every configured profile)")
    args = parser.parse_args(argv)
    lead = load_lead_address()
    code, text = report(lead.read_registries(lead.registry_paths(args.registry)), lead)
    sys.stdout.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
