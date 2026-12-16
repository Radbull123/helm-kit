"""The chat session's options, a pure value: which model, and that no tool, MCP server, settings file or other config folder reaches it."""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

from harness_control_plane.chat.session import chat_options

CHAT_CLAUDE = Path("/project/.harness/chat-claude")
SYSTEM_PROMPT = "the chat's role, then ENTRY.md"


def test_chat_options__when_built__then_the_session_gets_no_tool_no_mcp_server_no_settings_and_only_its_own_config_folder():
    options = chat_options(CHAT_CLAUDE, SYSTEM_PROMPT)

    assert options == ClaudeAgentOptions(
        model="claude-sonnet-5-5", effort="medium", tools=[], mcp_servers={}, strict_mcp_config=True, setting_sources=[],
        permission_mode="dontAsk", system_prompt=SYSTEM_PROMPT, env={"CLAUDE_CONFIG_DIR": "/project/.harness/chat-claude"},
        cwd="/project/.harness/chat-claude/work")
