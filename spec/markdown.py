"""Split a Markdown file into headings, tables, lists and fenced code blocks.

Only the Markdown that architecture documents really use is supported. Fenced
blocks are handled first, so a "#" inside YAML or SQL is never read as a heading.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})\s*([\w+-]*)\s*$")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+(.*)$")
TABLE_RULE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")


@dataclass
class CodeBlock:
    lang: str
    text: str
    line: int
    before: str = ""  # nearest non-empty line above, usually a caption


@dataclass
class Section:
    title: str
    level: int
    line: int
    path: list[str] = field(default_factory=list)
    text: list[str] = field(default_factory=list)
    bullets: list[str] = field(default_factory=list)
    tables: list[list[dict[str, str]]] = field(default_factory=list)
    code: list[CodeBlock] = field(default_factory=list)


def _cells(row: str) -> list[str]:
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row)]


def parse(markdown: str) -> list[Section]:
    """Return the sections in document order. Text before any heading is kept too."""
    lines = markdown.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    current = Section(title="(preamble)", level=0, line=1)
    sections = [current]
    trail: list[tuple[int, str]] = []
    last_text = ""
    i = 0
    while i < len(lines):
        line = lines[i]
        fence = FENCE.match(line)
        if fence:
            marker, lang = fence.group(1), fence.group(2).lower()
            start, body = i + 1, []
            i += 1
            while i < len(lines) and not re.match(
                rf"^\s*{re.escape(marker[0])}{{{len(marker)},}}\s*$", lines[i]
            ):
                body.append(lines[i])
                i += 1
            current.code.append(CodeBlock(lang, "\n".join(body), start, last_text))
            i += 1
            continue
        heading = HEADING.match(line)
        if heading:
            level, title = len(heading.group(1)), heading.group(2)
            trail = [t for t in trail if t[0] < level]
            current = Section(title, level, i + 1, [t[1] for t in trail])
            trail.append((level, title))
            sections.append(current)
            last_text = title
            i += 1
            continue
        if "|" in line and i + 1 < len(lines) and TABLE_RULE.match(lines[i + 1]) and "|" in lines[i + 1]:
            header = _cells(line)
            rows = []
            i += 2
            while i < len(lines) and "|" in lines[i] and lines[i].strip():
                cells = _cells(lines[i])
                cells += [""] * (len(header) - len(cells))
                rows.append(dict(zip(header, cells)))
                i += 1
            current.tables.append(rows)
            continue
        if line.strip():
            last_text = line.strip()
            bullet = BULLET.match(line)
            if bullet:
                current.bullets.append(bullet.group(1).strip())
            else:
                current.text.append(line.strip())
        i += 1
    if not (current.text or current.code or current.tables or current.bullets) and current.level == 0:
        sections.remove(current)
    return [s for s in sections if s.level or s.text or s.code or s.tables or s.bullets]
