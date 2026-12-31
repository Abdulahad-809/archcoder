"""Streaming client for the official DeepSeek API, written on the standard library only."""

from __future__ import annotations

import http.client
import json
import queue
import random
import ssl
import threading
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable

MODEL = "deepseek-v4-pro"
BASE_URL = "https://api.deepseek.com"
RETRY_STATUS = {408, 409, 429, 500, 502, 503, 504}
MAX_ATTEMPTS = 6

FRIENDLY = {
    401: "DeepSeek did not accept the API key. Check that it was copied completely.",
    402: "The DeepSeek account has no balance left. Add credit at platform.deepseek.com and start again.",
    429: "DeepSeek is limiting requests at the moment. Try again in a few minutes.",
}


class ApiError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, detail: str = "", retryable: bool = False):
        super().__init__(message)
        self.status, self.detail, self.retryable = status, detail, retryable


class Cancelled(Exception):
    """The user pressed Stop."""


@dataclass
class Usage:
    prompt: int = 0
    cached: int = 0
    completion: int = 0
    reasoning: int = 0

    def add(self, other: "Usage") -> None:
        self.prompt += other.prompt
        self.cached += other.cached
        self.completion += other.completion
        self.reasoning += other.reasoning


@dataclass
class Reply:
    content: str = ""
    reasoning: str = ""
    tool_calls: list[dict] = field(default_factory=list)
    finish_reason: str = ""
    usage: Usage = field(default_factory=Usage)

    def as_message(self) -> dict:
        """The assistant message to keep in the history.

        In thinking mode DeepSeek wants reasoning_content back on later requests of a
        tool-calling conversation, so it stays with the message it belongs to.
        """
        message: dict = {"role": "assistant", "content": self.content or ""}
        if self.reasoning:
            message["reasoning_content"] = self.reasoning
        if self.tool_calls:
            message["tool_calls"] = self.tool_calls
        return message


class DeepSeekClient:
    def __init__(self, api_key: str, base_url: str = BASE_URL, model: str = MODEL,
                 effort: str = "high", max_tokens: int = 65536, timeout: float = 180):
        # Thinking is billed as output. "low", "high" and "max" exist; "high" fits the spending limit.
        self.api_key, self.model, self.effort = api_key.strip(), model, effort
        self.base_url, self.max_tokens, self.timeout = base_url.rstrip("/"), max_tokens, timeout

    # -- connection -----------------------------------------------------------------
    def _connect(self) -> tuple[http.client.HTTPConnection, str]:
        url = urllib.parse.urlsplit(self.base_url)
        secure = url.scheme == "https"
        port = url.port or (443 if secure else 80)
        proxy = urllib.request.getproxies().get(url.scheme)
        if proxy and not urllib.request.proxy_bypass(url.hostname or ""):
            via = urllib.parse.urlsplit(proxy if "//" in proxy else f"http://{proxy}")
            host, host_port = via.hostname or "", via.port or 8080
        else:
            via, host, host_port = None, url.hostname or "", port
        if secure:
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                host, host_port, timeout=self.timeout, context=ssl.create_default_context())
            if via:
                conn.set_tunnel(url.hostname or "", port)
        else:
            conn = http.client.HTTPConnection(url.hostname or "", port, timeout=self.timeout)
        return conn, url.path

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json",
                "Accept": "text/event-stream", "User-Agent": "ArchCoder/1.0"}

    @staticmethod
    def _error(status: int, body: bytes) -> ApiError:
        text = body.decode("utf-8", "replace")
        try:
            detail = json.loads(text)["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = text[:400]
        message = FRIENDLY.get(status) or f"DeepSeek returned an error ({status}): {detail}"
        return ApiError(message, status, detail, status in RETRY_STATUS)

    def check_key(self) -> list[str]:
        """Return the model names this key can use. Costs nothing."""
        conn, prefix = self._connect()
        try:
            conn.request("GET", f"{prefix}/models", headers=self._headers())
            response = conn.getresponse()
            body = response.read()
            if response.status != 200:
                raise self._error(response.status, body)
            return [m["id"] for m in json.loads(body).get("data", [])]
        except (OSError, http.client.HTTPException) as error:
            raise ApiError(f"Could not reach DeepSeek: {error}") from error
        finally:
            conn.close()

    # -- chat -----------------------------------------------------------------------
    def chat(self, messages: list[dict], tools: list[dict] | None = None,
             on_event: Callable[[str, str], None] = lambda kind, text: None,
             cancel: threading.Event | None = None,
             allowance: Callable[[], int] | None = None,
             on_lost: Callable[[int], None] = lambda characters: None) -> Reply:
        """Send one request and stream the answer, retrying temporary failures.

        `allowance` is asked before every attempt how many output tokens may be used. `on_lost`
        hears how much of an answer arrived before it broke off, because it may still be billed.
        """
        cancel = cancel or threading.Event()
        body: dict = {"model": self.model, "messages": messages, "stream": True,
                      "stream_options": {"include_usage": True},
                      "thinking": {"type": "enabled"}, "reasoning_effort": self.effort}
        if tools:
            body["tools"] = tools
        for attempt in range(1, MAX_ATTEMPTS + 1):
            if cancel.is_set():
                raise Cancelled
            body["max_tokens"] = min(self.max_tokens, allowance() if allowance else self.max_tokens)
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            try:
                return self._stream(payload, on_event, cancel, on_lost)
            except ApiError as error:
                if not error.retryable or attempt == MAX_ATTEMPTS:
                    raise
                reason = str(error)
            except (OSError, http.client.HTTPException) as error:
                if cancel.is_set():
                    raise Cancelled from None
                if attempt == MAX_ATTEMPTS:
                    raise ApiError(f"Lost the connection to DeepSeek: {error or type(error).__name__}") from error
                reason = f"connection problem ({error or type(error).__name__})"
            delay = min(60.0, 2.0 ** attempt) * random.uniform(0.75, 1.25)
            on_event("retry", f"{reason} Trying again in {delay:.0f} s ({attempt}/{MAX_ATTEMPTS - 1}).")
            if cancel.wait(delay):
                raise Cancelled
        raise AssertionError("unreachable")

    def _read(self, payload: bytes, lines: queue.Queue, left: threading.Event) -> None:
        """Runs in its own thread: send the request and pass on each line, an error, or None at the end."""
        conn, prefix = self._connect()
        try:
            conn.request("POST", f"{prefix}/chat/completions", payload, self._headers())
            response = conn.getresponse()
            if response.status != 200:
                raise self._error(response.status, response.read())
            for raw in response:
                if left.is_set():
                    return
                lines.put(raw)
            lines.put(None)
        except Exception as error:  # handed to the thread that waits for the lines
            lines.put(error)
        finally:
            conn.close()

    def _stream(self, payload: bytes, on_event: Callable[[str, str], None], cancel: threading.Event,
                on_lost: Callable[[int], None]) -> Reply:
        # A blocked network read cannot notice Stop, and Windows offers no safe way to interrupt it.
        # So the read happens in a helper thread, and on Stop we leave that thread to end by itself.
        lines: queue.Queue = queue.Queue()
        left = threading.Event()
        threading.Thread(target=self._read, args=(payload, lines, left), daemon=True).start()
        reply, calls = Reply(), {}
        done = False
        try:
            while not done:
                if cancel.is_set():
                    raise Cancelled
                try:
                    raw = lines.get(timeout=0.2)
                except queue.Empty:
                    continue
                if raw is None:
                    break
                if isinstance(raw, Exception):
                    raise raw
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue  # blank separators and ": keep-alive" comments
                data = line[5:].strip()
                if data == "[DONE]":
                    done = True
                else:
                    self._merge(json.loads(data), reply, calls, on_event)
        except ValueError as error:
            raise ApiError(f"DeepSeek sent an unreadable answer: {error}", retryable=True) from error
        finally:
            left.set()
            received = len(reply.reasoning) + len(reply.content) + sum(len(c["function"]["arguments"]) for c in calls.values())
            if received and not reply.usage.prompt:
                on_lost(received)
        if not done and not reply.finish_reason:
            raise ApiError("The answer from DeepSeek was cut off.", retryable=True)
        if reply.finish_reason == "insufficient_system_resource":
            raise ApiError("DeepSeek ran out of capacity during the answer.", retryable=True)
        reply.tool_calls = [calls[i] for i in sorted(calls)]
        return reply

    @staticmethod
    def _merge(chunk: dict, reply: Reply, calls: dict[int, dict], on_event: Callable[[str, str], None]) -> None:
        if chunk.get("error"):
            raise ApiError(f"DeepSeek reported an error: {chunk['error'].get('message', chunk['error'])}", retryable=True)
        usage = chunk.get("usage")
        if usage:
            reply.usage = Usage(
                usage.get("prompt_tokens", 0),
                usage.get("prompt_cache_hit_tokens")
                or (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0,
                usage.get("completion_tokens", 0),
                (usage.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
        for choice in chunk.get("choices") or []:
            delta = choice.get("delta") or {}
            if delta.get("reasoning_content"):
                reply.reasoning += delta["reasoning_content"]
                on_event("thinking", delta["reasoning_content"])
            if delta.get("content"):
                reply.content += delta["content"]
                on_event("text", delta["content"])
            for part in delta.get("tool_calls") or []:
                call = calls.setdefault(part.get("index", len(calls)), {
                    "id": "", "type": "function", "function": {"name": "", "arguments": ""}})
                function = part.get("function") or {}
                call["id"] = part.get("id") or call["id"]
                call["function"]["name"] += function.get("name") or ""
                call["function"]["arguments"] += function.get("arguments") or ""
                on_event("tool_stream", function.get("arguments") or "")
            if choice.get("finish_reason"):
                reply.finish_reason = choice["finish_reason"]
