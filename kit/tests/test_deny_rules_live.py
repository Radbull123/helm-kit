"""Claude Code itself refuses a command the shipped deny rules cover, on the real `claude` that claude-agent-sdk
bundles.

Nothing is paid: the key is a dummy and the model is a script that asks for one Bash call. Each command only echoes
the words, so nothing here can run the unlock.
"""

from __future__ import annotations

import json
import os
import threading

import pytest

from helm_kit.claude_settings import ClaudeSettings, RuleList
from helm_kit.runner import ToolRunner
from kit.tests.hook_runs import release_wiring_template
from kit.tests.test_main_session_agents import BUNDLED_CLAUDE, DUMMY_KEY
from kit.tests.test_rules_loading import ScriptedAnswer, ScriptedApi, answer_events


def tool_results(request: dict) -> list[dict]:
    contents = [message["content"] for message in request["messages"] if isinstance(message["content"], list)]
    return [block for content in contents for block in content if block.get("type") == "tool_result"]


class OneBashCall(ScriptedAnswer):
    """Asks for `server.command` once, then ends the turn."""

    def do_POST(self) -> None:
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(request)
        call = {"command": self.server.command, "description": "probe"}
        self.stream(answer_events("done" if tool_results(request) else None, "Bash", call, used_tokens=1))


# Red when a shipped rule no longer covers its text, when the kit writes it where Claude Code does not read it, or when
# a later `claude` lets `bypassPermissions` pass a deny rule.
@pytest.mark.skipif(os.geteuid() == 0, reason="claude refuses bypassPermissions to root, so no session starts")
@pytest.mark.parametrize(
    ("command", "refused"),
    [
        ("echo harness web unlock", True),
        ("echo python -m harness_control_plane.owner.mint", True),
        ("echo harness web", False),
    ],
    ids=["the unlock command", "the program that prints the code", "the Control Plane's start"],
)
def test_deny_rules__when_claude_asks_to_run_a_command_in_bypass_mode__then_only_one_that_holds_the_unlock_is_refused(
    tmp_path, command, refused
):
    settings = ClaudeSettings.load(tmp_path / "project" / ".claude" / "settings.local.json")
    settings.add_rules(RuleList.DENY, release_wiring_template().deny_rules)
    settings.save()
    with ScriptedApi(OneBashCall) as api:
        api.command = command
        threading.Thread(target=api.serve_forever, daemon=True).start()
        environ = {
            "PATH": os.environ["PATH"], "HOME": str(tmp_path), "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
            "ANTHROPIC_API_KEY": DUMMY_KEY, "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{api.server_port}",
            "CLAUDE_CODE_MAX_RETRIES": "0", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_TMPDIR": str(tmp_path),
        }
        claude = [BUNDLED_CLAUDE, "-p", "go", "--permission-mode", "bypassPermissions"]
        finished = ToolRunner(environ).run(claude, cwd=tmp_path / "project", stdin_text="")
        api.shutdown()
    assert finished.ok, finished.detail
    result = next(result for request in api.requests for result in tool_results(request))
    said = json.dumps(result["content"])
    assert ("has been denied" in said) is refused, said
    assert bool(result.get("is_error")) is refused, said
