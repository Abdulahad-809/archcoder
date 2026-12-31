"""A local stand-in for the DeepSeek API, for tests only.

It is stricter than a simple mock: it streams in small pieces and refuses the
conversation mistakes the real API refuses (missing tool results, broken JSON in
the history, lost reasoning_content). A "script" is a function that receives the
request body and returns the next step.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable


def call(name: str, **arguments) -> dict:
    return {"name": name, "arguments": json.dumps(arguments)}


def history_error(messages: list[dict]) -> str:
    waiting: list[str] = []
    for message in messages:
        if message["role"] == "tool":
            if message.get("tool_call_id") not in waiting:
                return "a tool message must follow the assistant message with its tool_calls"
            waiting.remove(message["tool_call_id"])
            continue
        if waiting:
            return "tool_calls must be followed by tool messages for every tool_call_id"
        for item in message.get("tool_calls") or []:
            try:
                json.loads(item["function"]["arguments"])
            except ValueError:
                return "tool call arguments must be valid JSON"
            waiting.append(item["id"])
        if message.get("tool_calls") and not message.get("reasoning_content"):
            return "The reasoning_content in the thinking mode must be passed back to the API."
    return "tool_calls must be followed by tool messages for every tool_call_id" if waiting else ""


class FakeDeepSeek:
    def __init__(self, script: Callable[[dict], dict], key: str = "sk-test"):
        fake = self
        self.requests: list[dict] = []
        self.counter = 0

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _json(self, status: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _authorised(self) -> bool:
                if self.headers.get("Authorization") == f"Bearer {key}":
                    return True
                self._json(401, {"error": {"message": "Authentication Fails"}})
                return False

            def do_GET(self):
                if self._authorised():
                    self._json(200, {"data": [{"id": "deepseek-v4-flash"}, {"id": "deepseek-v4-pro"}]})

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if not self._authorised():
                    return
                fake.requests.append(body)
                problem = history_error(body["messages"])
                if problem:
                    return self._json(400, {"error": {"message": problem}})
                step = script(body)
                if "status" in step:
                    return self._json(step["status"], {"error": {"message": step.get("message", "error")}})
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                try:
                    self._stream(step, body)
                except (BrokenPipeError, ConnectionResetError):
                    pass

            def _chunk(self, delta: dict, finish: str | None = None, usage: dict | None = None) -> None:
                chunk = {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}], "usage": usage}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.flush()

            def _stream(self, step: dict, body: dict) -> None:
                self.wfile.write(b": keep-alive\n\n")
                for piece in (step.get("reasoning", "Thinking it over."),):
                    self._chunk({"role": "assistant", "reasoning_content": piece})
                if step.get("wait"):
                    step["wait"].wait(20)
                if step.get("cut"):
                    return
                for i in range(0, len(step.get("text", "")), 40):
                    self._chunk({"content": step["text"][i:i + 40]})
                for index, item in enumerate(step.get("calls", [])):
                    fake.counter += 1
                    self._chunk({"tool_calls": [{"index": index, "id": f"call_{fake.counter}", "type": "function",
                                                 "function": {"name": item["name"], "arguments": ""}}]})
                    size = max(200, len(item["arguments"]) // 20)
                    for i in range(0, len(item["arguments"]), size):
                        self._chunk({"tool_calls": [{"index": index, "function": {"arguments": item["arguments"][i:i + size]}}]})
                finish = step.get("finish") or ("tool_calls" if step.get("calls") else "stop")
                size = step.get("prompt_tokens", len(json.dumps(body["messages"])) // 4)
                self._chunk({}, finish, {"prompt_tokens": size, "completion_tokens": 50, "prompt_cache_hit_tokens": size // 2,
                                         "completion_tokens_details": {"reasoning_tokens": 10}})
                self.wfile.write(b"data: [DONE]\n\n")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def steps(*items) -> Callable[[dict], dict]:
    """A script that plays fixed steps in order and repeats the last one."""
    position = iter(range(10_000))
    return lambda body: (lambda i: items[min(i, len(items) - 1)])(next(position))
