"""The tools the model can call. A tool is data (name, schema) plus one function."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from typing import Any, Callable

from . import command as commands
from .workspace import ToolError, Workspace

MAX_RESULT = 24_000
MAX_SUCCESS = 1_500  # a command that worked needs few words, and every word is sent again with each request
# Commands that prove something about the project: its tests pass, its window opens, a program can be built from it.
CHECKS = {"tests": r"(npm (run )?(test|t)\b|node .*--test|npx (jest|vitest|mocha)|pytest|python3? -m (pytest|unittest))",
          "window": r"(npm run smoke\b|python3? .*smoke)",
          "program": r"npm run package\b"}
DOWNLOADS = re.compile(r"npm (install|i|ci|run package)\b|pip install\b")  # may take minutes on a slow connection
TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict}


def shorten(text: str, limit: int = MAX_RESULT) -> str:
    """Keep the start and the end: errors usually sit at the end of an output."""
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n\n[... {len(text) - 2 * half} characters left out ...]\n\n{text[-half:]}"


@dataclass
class Tool:
    name: str
    description: str
    properties: dict[str, dict]
    required: list[str]
    run: Callable[..., str]

    def schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": {"type": "object", "properties": self.properties, "required": self.required}}}


class Toolbox:
    def __init__(self, workspace: Workspace, *, allow_command: Callable[[str], bool],
                 check: Callable[[], str], on_plan: Callable[[list[dict]], None],
                 on_file: Callable[[str, bool], None], cancel: threading.Event):
        self.workspace, self.allow_command, self.cancel = workspace, allow_command, cancel
        self.on_plan, self.on_file = on_plan, on_file
        self.changes = 0            # number of file changes so far
        self.passed_at: dict[str, int] = {}  # "tests" or "window" -> value of `changes` at the last success
        self.last_run: dict[str, str] = {}   # the same keys -> what happened, for the report
        self.denied = False         # the user refused a command, so tests cannot be demanded
        path = {"type": "string", "description": "Path inside the project, with forward slashes."}
        self.tools = {t.name: t for t in [
            Tool("update_plan", "Set the whole task list. Send every step each time, with exactly one in progress until all are completed.",
                 {"steps": {"type": "array", "items": {"type": "object", "properties": {
                     "title": {"type": "string"},
                     "status": {"type": "string", "enum": ["pending", "in_progress", "completed"]}},
                     "required": ["title", "status"]}}}, ["steps"], self._plan),
            Tool("list_files", "List every file in the project with its size.", {}, [], self._list),
            Tool("read_file", "Read a text file with line numbers.",
                 {"path": path, "start": {"type": "integer", "description": "First line, from 1."},
                  "lines": {"type": "integer", "description": "How many lines to read. Default 600."}}, ["path"], self._read),
            Tool("write_file", "Create a file, or replace all of it. Folders are created as needed. "
                 "To change part of an existing file use edit_file.",
                 {"path": path, "content": {"type": "string"}}, ["path", "content"], self._write),
            Tool("edit_file", "Replace an exact piece of text in a file. old_text must match exactly and occur once, unless replace_all is true.",
                 {"path": path, "old_text": {"type": "string"}, "new_text": {"type": "string"},
                  "replace_all": {"type": "boolean"}}, ["path", "old_text", "new_text"], self._edit),
            Tool("search_files", "Search all project files with a regular expression. Returns file:line: text.",
                 {"pattern": {"type": "string"}, "path": {"type": "string", "description": "Only files whose path contains this text."}},
                 ["pattern"], self._search),
            Tool("run_command", "Run one program in the project folder, such as `npm install`, `npm test` or `node --test`. "
                 "No shell operators. Programs that do not end, such as servers, are stopped at the time limit.",
                 {"command": {"type": "string"}, "timeout": {"type": "integer", "description": "Seconds, 5 to 600. Default 120."}},
                 ["command"], self._command),
            Tool("check_project", "Compare the project with the design: required files, syntax, imports, design decisions and "
                 "coverage of every class, method, state, component, endpoint, table, use case and requirement.",
                 {}, [], lambda: check()),
        ]}

    def schemas(self) -> list[dict]:
        return [t.schema() for t in self.tools.values()]

    def call(self, name: str, arguments: str) -> tuple[bool, str]:
        """Run a tool. Every problem comes back as text, so the model can correct itself."""
        tool = self.tools.get(name)
        if not tool:
            return False, f"There is no tool named {name}. Tools: {', '.join(self.tools)}."
        try:
            args = json.loads(arguments or "{}")
        except ValueError as error:
            return False, f"The arguments are not valid JSON ({error}). If the file was long, write it in smaller modules."
        try:
            self._validate(tool, args)
            return True, shorten(tool.run(**args))
        except ToolError as error:
            return False, str(error)
        except OSError as error:
            return False, f"The operating system reported an error: {error}"

    @staticmethod
    def _validate(tool: Tool, args: Any) -> None:
        if not isinstance(args, dict):
            raise ToolError("The arguments must be a JSON object.")
        for name in tool.required:
            if name not in args:
                raise ToolError(f"The argument {name} is missing.")
        for name, value in args.items():
            if name not in tool.properties:
                raise ToolError(f"{tool.name} has no argument named {name}.")
            wanted = tool.properties[name]["type"]
            if not isinstance(value, TYPES[wanted]) or (wanted == "integer" and isinstance(value, bool)):
                raise ToolError(f"The argument {name} must be of type {wanted}.")

    # -- the tools ------------------------------------------------------------------
    def _plan(self, steps: list[dict]) -> str:
        clean = [{"title": str(s.get("title", ""))[:200], "status": s.get("status", "pending")}
                 for s in steps if isinstance(s, dict) and s.get("title")]
        if not clean:
            raise ToolError("The plan needs at least one step with a title.")
        self.on_plan(clean)
        return f"Plan saved: {sum(s['status'] == 'completed' for s in clean)} of {len(clean)} steps completed."

    def _list(self) -> str:
        names = self.workspace.files()
        return "\n".join(f"{n} ({(self.workspace.root / n).stat().st_size} bytes)" for n in names) or "The project is empty."

    def _read(self, path: str, start: int = 1, lines: int = 600) -> str:
        rows = self.workspace.read(path).split("\n")
        start = max(1, start)
        part = rows[start - 1: start - 1 + max(1, lines)]
        text = "\n".join(f"{start + i}\t{row}" for i, row in enumerate(part))
        left = len(rows) - (start - 1 + len(part))
        return text + (f"\n[{left} more lines; continue with start={start + len(part)}]" if left > 0 else "")

    def _write(self, path: str, content: str) -> str:
        new = self.workspace.write(path, content)
        self.changes += 1
        self.on_file(path, new)
        return f"{'Created' if new else 'Replaced'} {path} ({content.count(chr(10)) + 1} lines)."

    def _edit(self, path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:
        count = self.workspace.edit(path, old_text, new_text, replace_all)
        self.changes += 1
        self.on_file(path, False)
        return f"Changed {path} ({count} replacement{'s' if count != 1 else ''})."

    def _search(self, pattern: str, path: str = "") -> str:
        try:
            compiled = re.compile(pattern)
        except re.error as error:
            raise ToolError(f"The pattern is not a valid regular expression: {error}") from None
        hits: list[str] = []
        for name in self.workspace.files():
            if path and path not in name:
                continue
            try:
                text = (self.workspace.root / name).read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            for number, line in enumerate(text.split("\n"), 1):
                if compiled.search(line):
                    hits.append(f"{name}:{number}: {line.strip()[:200]}")
                    if len(hits) == 200:
                        return "\n".join(hits) + "\n[stopped after 200 matches]"
        return "\n".join(hits) or "No matches."

    def _command(self, command: str, timeout: int = 120) -> str:
        commands.parse(command)  # refuse a bad command before asking the user about it
        if not self.allow_command(command):
            self.denied = True
            raise ToolError("The user did not allow this command. Carry on without it and mention it in the README if it matters.")
        timeout = 900 if DOWNLOADS.match(command) else min(600, max(5, timeout))
        code, output = commands.run(command, self.workspace.root, timeout, self.cancel)
        for kind, pattern in CHECKS.items():
            if re.match(pattern, command):
                self.last_run[kind] = f"`{command}` " + (
                    "passed" if code == 0 else "did not finish" if code is None else f"failed with exit code {code}")
                self.passed_at.pop(kind, None)
                if code == 0:
                    self.passed_at[kind] = self.changes
        head = f"Exit code {code}." if code is not None else f"Stopped after {timeout} seconds without finishing."
        return f"{head}\n{shorten(output.strip(), MAX_SUCCESS if code == 0 else MAX_RESULT - 200) or '(no output)'}"
