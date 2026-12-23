"""The chat session's options, a pure value: which model, and that no tool, MCP server or settings file reaches it and no profile is
named; and its system prompt, read from the role text and ENTRY.md."""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from harness_control_plane.chat.session import chat_options, system_prompt

WORK = Path("/project/.harness/state/control-pane/chat")
SYSTEM_PROMPT = "the chat's role, then ENTRY.md"
ENTRY_ADDRESS = "agents.desk@example.test"  # invented
ENTRY_TEXT = f"# Entry\n\nAgent commits carry the author `Helm agents <{ENTRY_ADDRESS}>`.\n"


def test_system_prompt__when_entry_md_holds_what_the_scrubber_replaces__then_the_session_s_prompt_holds_its_label_and_not_the_text(tmp_path):
    entry_md = tmp_path / "ENTRY.md"
    entry_md.write_text(ENTRY_TEXT, encoding="utf-8")

    prompt = system_prompt(entry_md)

    assert (ENTRY_ADDRESS in prompt, "Helm agents <[email]>" in prompt) == (False, True)


def test_chat_options__when_built__then_the_session_gets_no_tool_no_mcp_server_no_settings_no_transcript_and_no_profile_of_its_own():
    options = chat_options(WORK, SYSTEM_PROMPT)

    assert options == ClaudeAgentOptions(
        model="claude-sonnet-5-5", effort="medium", tools=[], mcp_servers={}, strict_mcp_config=True, setting_sources=[],
        settings='{"crossSessionInbound": "refuse"}', extra_args={"no-session-persistence": None, "safe-mode": None},
        permission_mode="dontAsk", system_prompt=SYSTEM_PROMPT, env={}, cwd="/project/.harness/state/control-pane/chat")
