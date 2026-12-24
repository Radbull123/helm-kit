"""Claude Code itself loads the kit's rules file, on the real `claude` that claude-agent-sdk bundles.

Nothing is paid: the key is a dummy and the API address is a server in this process, which records each request and
answers from a script. What a session's model can see is in those requests, so they are what the test reads.
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from helm_kit.runner import ToolRunner
from kit.tests.helm_kit_runs import REPOSITORY_ROOT, RULES_FILE
from kit.tests.hook_runs import LEAD_AGENT
from kit.tests.test_main_session_agents import BUNDLED_CLAUDE, DUMMY_KEY

RULES_TEXT = (REPOSITORY_ROOT / "core" / "rules" / "helm-kit.md").read_text()
CHILD_PROMPT = "you are the sub-agent"
DISPATCH = "dispatch the sub-agent"
CHILD_ANSWER = "what the sub-agent answers"
SUMMARY = "what the summary of the compaction says"
# Enough to make Claude Code compact before its next request.
FULL_CONTEXT_TOKENS = 990_000
CHILD = {"description": "child", "prompt": CHILD_PROMPT, "subagent_type": "helm:architecture-adviser"}


def answer_events(
    said: str | None, tool: str = "Agent", tool_input: dict = CHILD, used_tokens: int = FULL_CONTEXT_TOKENS
) -> list[dict]:
    """One streamed answer: the text `said`, or, for None, a call of `tool`, by default the sub-agent's dispatch."""
    dispatches = said is None
    tool_use = {"type": "tool_use", "id": "toolu_1", "name": tool, "input": {}}
    block = tool_use if dispatches else {"type": "text", "text": ""}
    delta = (
        {"type": "input_json_delta", "partial_json": json.dumps(tool_input)}
        if dispatches
        else {"type": "text_delta", "text": said}
    )
    message = {"id": "msg_1", "type": "message", "role": "assistant", "model": "m", "content": [], "stop_reason": None,
               "stop_sequence": None, "usage": {"input_tokens": used_tokens if dispatches else 1, "output_tokens": 1}}
    stop = {"stop_reason": "tool_use" if dispatches else "end_turn", "stop_sequence": None}
    return [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": stop, "usage": {"output_tokens": 1}},
        {"type": "message_stop"},
    ]


def texts_of(request: dict) -> str:
    """Everything the request tells the model in words: the system prompt and every message's text."""
    blocks = [block for message in [{"content": request.get("system", "")}, *request["messages"]]
              for block in ([{"text": message["content"]}] if isinstance(message["content"], str) else message["content"])]
    return "\n".join(block.get("text", "") for block in blocks)


class ScriptedApi(ThreadingHTTPServer):
    def __init__(self, handler: type[BaseHTTPRequestHandler] | None = None) -> None:
        super().__init__(("127.0.0.1", 0), handler or ScriptedAnswer)
        self.requests: list = []


class ScriptedAnswer(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        said = texts_of(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.server.requests.append(said)
        if len(self.server.requests) == 1:
            answer = None
        else:
            answer = CHILD_ANSWER if CHILD_PROMPT in said else f"<summary>{SUMMARY}</summary>"
        self.stream(answer_events(answer))

    def stream(self, events: list[dict]) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for event in events:
            self.wfile.write(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode())

    def log_message(self, *arguments: object) -> None:
        """Silent: a request line per call would drown the test's own output."""


@pytest.fixture
def scripted_api():
    with ScriptedApi() as api:
        threading.Thread(target=api.serve_forever, daemon=True).start()
        yield api
        api.shutdown()


# Red when the rules file gains a `paths` line, when `architecture-adviser` lists a skill that repeats the text, or when
# a later `claude` stops loading the folder in one of the three places.
@pytest.mark.parametrize("options", [[], ["--agent", LEAD_AGENT]], ids=["a plain session", "the lead agent"])
def test_rules_file__when_a_session_starts_dispatches_and_compacts__then_each_model_reads_the_text_once(
    tmp_path, scripted_api, options
):
    rules_file = tmp_path / "project" / RULES_FILE
    rules_file.parent.mkdir(parents=True)
    rules_file.write_text(RULES_TEXT)
    environ = {
        "PATH": os.environ["PATH"], "HOME": str(tmp_path), "CLAUDE_CONFIG_DIR": str(tmp_path / "config"),
        "ANTHROPIC_API_KEY": DUMMY_KEY, "ANTHROPIC_BASE_URL": f"http://127.0.0.1:{scripted_api.server_port}",
        "CLAUDE_CODE_MAX_RETRIES": "0", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1",
        "CLAUDE_CODE_TMPDIR": str(tmp_path),
    }
    command = [BUNDLED_CLAUDE, "-p", DISPATCH, "--plugin-dir", REPOSITORY_ROOT, *options]
    finished = ToolRunner(environ).run(command, cwd=tmp_path / "project", stdin_text="")
    assert finished.ok, finished.detail
    requests = scripted_api.requests
    new_session = requests[0]
    sub_agent = next(said for said in requests if CHILD_PROMPT in said)
    after_compaction = next(said for said in requests if SUMMARY in said)
    assert [said.count(RULES_TEXT.strip()) for said in (new_session, sub_agent, after_compaction)] == [1, 1, 1]
