#!/usr/bin/env python3
"""PreToolUse gate: refuse to read or modify .env files.

Reads the hook payload on stdin, inspects the target file, and denies the call
when the basename is `.env` or an `.env.<env>` variant — for Read (secrets must
not enter context) and for Write/Edit (no clobbering or rewriting secrets files).
Template files (.env.example / .env.sample / .env.template / .env.dist) are
allowed through — they hold placeholders, not secrets.
"""
import json
import os
import sys

# Suffixes that mark a committed placeholder template, not a real secrets file.
TEMPLATE_SUFFIXES = (".example", ".sample", ".template", ".dist", ".tpl")


def is_blocked_env_file(file_path: str) -> bool:
    basename = os.path.basename(file_path).lower()
    if basename == ".env":
        return True
    if basename.startswith(".env."):
        return not basename.endswith(TEMPLATE_SUFFIXES)
    return False


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        # Malformed payload — don't block, just let the tool proceed.
        return

    target_path = payload.get("tool_input", {}).get("file_path", "")
    if not target_path or not is_blocked_env_file(target_path):
        return

    verb = {"Read": "Reading"}.get(payload.get("tool_name", ""), "Modifying")
    decision = {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"{verb} {os.path.basename(target_path)} is blocked: .env files hold "
                "secrets and must not be read into context or rewritten by the agent. "
                "Use the matching .env.example, or ask the user to make the change."
            ),
        }
    }
    print(json.dumps(decision))


if __name__ == "__main__":
    main()
