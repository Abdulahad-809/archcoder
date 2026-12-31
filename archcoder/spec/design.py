"""Combine the two input files into one structured design (the agent's JSON input)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import consistency, contracts, markdown, plantuml

REQUIREMENT = re.compile(r"\b(?:FR|NFR|ASR|UC|QA)-\d+\b")
FILENAME = re.compile(r"^[\w./-]+\.(?:md|ya?ml|proto|sql|csv|json|tf|toml|txt)$")


class DesignError(ValueError):
    """The input files cannot be used. The message is shown to the user as it is."""


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "project"


def _system_name(text: str) -> str:
    match = re.search(r"\bthe\s+((?:[A-Z][\w-]*\s+){1,5})(?:system|platform|application|app)\b", text, re.I)
    if match:
        words = [w for w in match.group(1).split() if w[:1].isupper()]
        if words:
            return " ".join(words)
    return "Generated Project"


def _views(sections: list[markdown.Section]) -> list[dict]:
    diagrams = []
    for section in sections:
        for block in section.code:
            if block.lang in ("plantuml", "puml", "uml") or "@startuml" in block.text:
                view = next((t for t in reversed(section.path + [section.title]) if "view" in t.lower()), section.title)
                caption = re.sub(r"^\s*\d+[.)]\s*", "", block.before) if block.before != section.title else ""
                diagram = plantuml.parse_diagram(block.text, caption, view)
                diagram["line"] = block.line
                diagrams.append(diagram)
    # A second diagram under the same caption has no caption line of its own.
    for before, after in zip(diagrams, diagrams[1:]):
        if not after["caption"] or after["caption"].startswith("```"):
            after["caption"] = before["caption"]
    return diagrams


def _requirements(sections: list[markdown.Section]) -> list[dict]:
    found: dict[str, dict] = {}
    for section in sections:
        for table in section.tables:
            for row in table:
                key = next((k for k in row if re.search(r"\bid\b", k, re.I)), None)
                match = REQUIREMENT.search(row.get(key, "")) if key else None
                if match:
                    item = found.setdefault(match.group(), {"id": match.group()})
                    for name, value in row.items():
                        if name != key and value:
                            item.setdefault(_slug(name).replace("-", "_"), value)
        blob = " ".join(section.text + section.bullets)
        for match in re.finditer(r"\b((?:FR|NFR|ASR|UC|QA)-\d+)\b(?:\s*\(([^)]+)\))?", blob):
            item = found.setdefault(match.group(1), {"id": match.group(1)})
            if match.group(2):
                item.setdefault("short_text", match.group(2))
    return sorted(found.values(), key=lambda r: r["id"])


def _components(sections: list[markdown.Section]) -> list[dict]:
    found: dict[str, dict] = {}
    for section in sections:
        for bullet in section.bullets:
            match = re.match(r"^(\w+(?:Component|Service|Module))\s*:\s*(.+)$", bullet)
            if match and match.group(1) not in found and "responsib" in match.group(2).lower():
                found[match.group(1)] = {"name": match.group(1), "responsibility": match.group(2)}
    for section in sections:
        inside = next((n for n in found if n in [section.title, *section.path]), None)
        if inside:
            found[inside]["detailed"] = True
            title = section.title.lower()
            if "recommended" in title and section.bullets:
                found[inside]["recommended_stack"] = section.bullets
            elif "technology options" in title and section.bullets:
                found[inside]["technology_options"] = section.bullets
            elif "caching" in title and section.bullets:
                found[inside]["caching"] = section.bullets
    return list(found.values())


def _outline(sections: list[markdown.Section]) -> list[dict]:
    outline = []
    for section in sections:
        item: dict = {"title": section.title, "level": section.level}
        if section.path:
            item["path"] = section.path
        if section.text:
            item["text"] = " ".join(section.text)
        if section.bullets:
            item["bullets"] = section.bullets
        if section.tables:
            item["tables"] = section.tables
        if section.code:
            item["code_blocks"] = [{"lang": c.lang, "line": c.line} for c in section.code]
        outline.append(item)
    return outline


# The project owner asked for this after the documents were written, so it wins where they differ.
TARGET = {"kind": "desktop application",
          "requirement": "The generated system must be a desktop application with its own window, not a website that "
                         "is opened in a browser. This comes from the project owner and overrides the documentation."}


def build(documentation: str, views: str) -> dict:
    """Return the structured design. Raises DesignError when a file has the wrong content."""
    doc_sections, view_sections = markdown.parse(documentation), markdown.parse(views)
    diagrams = _views(view_sections)
    if not diagrams:
        hint = " The two files may be swapped." if "@startuml" in documentation else ""
        raise DesignError(f"No PlantUML diagrams were found in the architecture view file.{hint}")
    if not any(s.level for s in doc_sections):
        raise DesignError("The architecture documentation file has no Markdown headings.")

    found, seen = [], set()
    listed_files: list[str] = []
    for section in doc_sections:
        for block in section.code:
            entries = [line.strip() for line in block.text.split("\n") if line.strip()]
            if entries and all(FILENAME.match(e) for e in entries):
                listed_files += [e for e in entries if e not in listed_files]
                continue
            key = "".join(block.text.split())
            contract = contracts.read_block(block.lang, block.text)
            if contract and key not in seen:
                seen.add(key)
                found.append({**contract, "section": section.title, "line": block.line, "source": block.text})

    prose = " ".join(" ".join(s.text) for s in doc_sections)
    name = _system_name(prose)
    design = {
        "system": {"name": name, "slug": _slug(name),
                   "summary": next((" ".join(s.text) for s in doc_sections
                                    if re.search(r"executive summary|overview|introduction", s.title, re.I) and s.text), "")},
        "target": TARGET,
        "requirements": _requirements(doc_sections),
        "components": _components(doc_sections),
        "contracts": found,
        "deliverables": listed_files,
        "diagrams": diagrams,
        "documentation": _outline(doc_sections),
    }
    design["findings"] = consistency.check(design)
    return design


def load(documentation: str | Path, views: str | Path) -> dict:
    texts = []
    for label, path in (("architecture documentation", documentation), ("architecture view", views)):
        path = Path(path)
        if not path.is_file():
            raise DesignError(f"The {label} file was not found: {path}")
        if path.stat().st_size > 5_000_000:
            raise DesignError(f"The {label} file is larger than 5 MB: {path.name}")
        try:
            texts.append(path.read_text(encoding="utf-8-sig"))
        except UnicodeDecodeError:
            raise DesignError(f"The {label} file is not UTF-8 text: {path.name}") from None
    return build(*texts)


def to_json(design: dict) -> str:
    return json.dumps(design, indent=2, ensure_ascii=False)


def diagrams_of(design: dict, *kinds: str) -> list[dict]:
    return [d for d in design["diagrams"] if d["kind"] in kinds]


def contracts_of(design: dict, kind: str) -> list[dict]:
    return [c for c in design["contracts"] if c["kind"] == kind]
