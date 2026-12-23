"""What the hook that keeps `.env` files out of a session decides, asked as Claude Code asks it before a file tool."""

import pytest

from kit.tests.hook_runs import denial, run_hook, tool_call

ENV_HOOK = "block_env_access.py"


# Red when, in a scratch copy, `is_blocked_env_file` loses the check of `.env` or of `.env.<name>` (its own case), or its
# pass for templates.
@pytest.mark.parametrize(("tool_name", "file_name", "named"), [
    ("Read", ".env", "Reading .env is blocked"),
    ("Write", ".env.local", "Modifying .env.local is blocked"),
    ("Read", ".env.example", None),
    ("Write", "notes.md", None),
], ids=["read .env", "write .env.local", "read the template", "write an ordinary file"])
def test_env_file__when_a_file_tool_names_it__then_only_a_secrets_file_is_denied(hook_project, git_environ, tool_name, file_name, named):
    named_file = hook_project / file_name
    named_file.write_text("TOKEN=made-up\n")
    reason = denial(run_hook(hook_project, ENV_HOOK, tool_call(hook_project, tool_name, {"file_path": str(named_file)}), git_environ))
    assert (reason is not None) is (named is not None)
    assert named is None or named in reason
