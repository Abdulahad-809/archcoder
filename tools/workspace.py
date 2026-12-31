"""The only place that touches the disk for the agent. Every path must stay in the project folder."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

IGNORED = {"node_modules", ".git", "__pycache__", ".venv", "venv", "dist", "coverage", ".pytest_cache"}
RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)
MAX_WRITE = 400_000


class ToolError(Exception):
    """A problem the model can fix. The text goes back to it as the tool result."""


class Workspace:
    def __init__(self, root: str | Path):
        Path(root).mkdir(parents=True, exist_ok=True)
        self.root = Path(root).resolve()
        self.provided: set[str] = set()   # files from ArchCoder that the model may read but not change
        self.seen: dict[str, float] = {}  # file -> modification time when the model last saw it

    def resolve(self, name: str) -> Path:
        name = (name or "").strip().replace("\\", "/")
        if not name:
            raise ToolError("The path is empty.")
        if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or name.startswith("~"):
            raise ToolError("Use a path relative to the project folder, for example src/index.js.")
        parts = [p for p in name.split("/") if p not in ("", ".")]
        if ".." in parts:
            raise ToolError("The path may not contain '..'. Only the project folder can be used.")
        for part in parts:
            if RESERVED.match(part) or re.search(r'[<>:"|?*\x00-\x1f]', part) or part.endswith((" ", ".")):
                raise ToolError(f"'{part}' is not a valid file name on Windows.")
        path = self.root.joinpath(*parts)
        # resolve() follows links, so a link that points outside the folder is caught here.
        if path.resolve() != self.root and self.root not in path.resolve().parents:
            raise ToolError("That path leads outside the project folder.")
        return path

    def provide(self, name: str, content: str) -> None:
        """Add a file of our own to the project."""
        self.write(name, content)
        self.provided.add(name)

    def relative(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def files(self) -> list[str]:
        found = []
        for folder, folders, names in os.walk(self.root):
            folders[:] = sorted(f for f in folders if f not in IGNORED)
            found += [self.relative(Path(folder, n)) for n in names]
        return sorted(found)

    def save_copy(self, folder: Path) -> None:
        """Keep the project as it is now (without installed packages)."""
        for name in self.files():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.root / name, target)

    def restore_copy(self, folder: Path) -> None:
        """Put the project back to a saved copy, and remove files that were added since."""
        saved = Workspace(folder)
        kept = set(saved.files())
        for name in self.files():
            if name not in kept:
                (self.root / name).unlink()
        saved.save_copy(self.root)

    def read(self, name: str) -> str:
        path = self.resolve(name)
        if not path.is_file():
            close = [f for f in self.files() if f.rsplit("/", 1)[-1] == path.name][:3]
            raise ToolError(f"{name} does not exist." + (f" Did you mean {', '.join(close)}?" if close else ""))
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            raise ToolError(f"{name} is not a text file.") from None
        self.seen[self.relative(path)] = path.stat().st_mtime
        return text

    def _require_fresh(self, path: Path) -> None:
        name = self.relative(path)
        if name not in self.seen:
            raise ToolError(f"{name} already exists and you have not read it. Read it first, then change it.")
        if path.stat().st_mtime != self.seen[name]:
            raise ToolError(f"{name} changed on disk since you last read it. Read it again first.")

    def write(self, name: str, content: str) -> bool:
        """Write a whole file. Returns True if it is new."""
        path = self.resolve(name)
        if self.relative(path) in self.provided:
            raise ToolError(f"{name} is provided by ArchCoder and cannot be changed. Fix what it reports instead.")
        if len(content) > MAX_WRITE:
            raise ToolError("The file is too large. Split it into smaller modules.")
        if path.is_dir():
            raise ToolError(f"{name} is a folder.")
        new = not path.exists()
        if not new:
            self._require_fresh(path)
        for parent in path.parents:
            if parent == self.root:
                break
            if parent.is_file():
                raise ToolError(f"{self.relative(parent)} is a file, so nothing can be created inside it.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content.replace("\r\n", "\n"))
        self.seen[self.relative(path)] = path.stat().st_mtime
        return new

    def edit(self, name: str, old: str, new: str, replace_all: bool = False) -> int:
        path = self.resolve(name)
        if not path.is_file():
            raise ToolError(f"{name} does not exist. Use write_file to create it.")
        self._require_fresh(path)
        if not old:
            raise ToolError("old_text is empty. Copy the exact text to replace.")
        if old == new:
            raise ToolError("old_text and new_text are the same.")
        text = path.read_text(encoding="utf-8")
        count = text.count(old)
        if count == 0:
            raise ToolError(f"old_text was not found in {name}. Read the file and copy the text exactly, including spaces.")
        if count > 1 and not replace_all:
            raise ToolError(f"old_text occurs {count} times in {name}. Add surrounding lines to make it unique, or set replace_all.")
        self.write(name, text.replace(old, new))
        return count
