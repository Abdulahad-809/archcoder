"""Keep the conversation small enough, in two steps.

First old tool results are replaced by one line, because their content is on disk and
can be read again. Only if that is not enough does the model summarise the conversation.
Both steps break DeepSeek's prefix cache, so neither runs before the limit is reached.
"""

from __future__ import annotations

import json

LIMIT = 200_000       # tokens at which the history is reduced
KEEP_RECENT = 12      # messages that always stay complete
STUB = "[Old result removed to save space. Call the tool again if you need it.]"


def estimate(messages: list[dict]) -> int:
    """A cautious estimate: about 3 characters per token for code and English."""
    return sum(len(json.dumps(m, ensure_ascii=False)) for m in messages) // 3


def prune(messages: list[dict]) -> int:
    """Replace old tool results and old file contents in place. Returns the characters saved."""
    saved = 0
    for message in messages[2:-KEEP_RECENT]:
        if message["role"] == "tool" and len(message["content"]) > 400:
            saved += len(message["content"]) - len(STUB)
            message["content"] = STUB
        for call in message.get("tool_calls") or []:
            function = call["function"]
            if function["name"] in ("write_file", "edit_file") and len(function["arguments"]) > 1000:
                path = json.loads(function["arguments"]).get("path", "")
                short = json.dumps({"path": path, "note": "content removed to save space; the file is on disk"})
                saved += len(function["arguments"]) - len(short)
                function["arguments"] = short
    return saved
