"""The chat's session on the project owner's own Claude login: options that hold it to no tool, no MCP server, no settings and a
config folder of its own, and the one turn it runs through the Agent SDK."""

from __future__ import annotations

from pathlib import Path

from claude_agent_sdk import ClaudeAgentOptions

CHAT_MODEL = "claude-sonnet-5-5"
CHAT_EFFORT = "medium"
WORK_FOLDER = "work"
CONFIG_DIR_VARIABLE = "CLAUDE_CONFIG_DIR"
ROLE_TEXT = Path(__file__).with_name("prompt.md")


def chat_options(chat_claude_dir: Path, system_prompt: str) -> ClaudeAgentOptions:
    """Endpoint-managed policy still loads whatever these say; a turn whose `init` lists a tool is failed when it is read."""
    return ClaudeAgentOptions(model=CHAT_MODEL, effort=CHAT_EFFORT, tools=[], mcp_servers={}, strict_mcp_config=True,
                              setting_sources=[], permission_mode="dontAsk", system_prompt=system_prompt,
                              env={CONFIG_DIR_VARIABLE: str(chat_claude_dir)}, cwd=str(chat_claude_dir / WORK_FOLDER))


def system_prompt(entry_md: Path) -> str:
    """The chat's role, then what Helm knows: harness/ENTRY.md, as every agent session of the project reads it."""
    return f"{ROLE_TEXT.read_text(encoding='utf-8')}\n\n{entry_md.read_text(encoding='utf-8')}"
