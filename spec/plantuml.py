"""Read PlantUML diagrams into plain dictionaries.

This is a line-based reader for the statements used in 4+1 view documents:
use case, class, object, state, activity, sequence, collaboration, package,
component, deployment and container diagrams. A line it does not understand is
kept in "unparsed", so nothing is lost without a trace.
"""

from __future__ import annotations

import re

ARROW = r"(?P<arrow>[<*o#+|x]*[-.~=]+(?:\[[^\]]*\])?(?:left|right|up|down|[lrud])?[-.~=]*[>*o#+|x]*)"
OPERAND = r"(?:\[\*\]|\([^)]*\)|\[[^\]]*\]|\"[^\"]*\"|:[^:]+:|[\w.$]+)"
RELATION = re.compile(
    rf"^(?P<left>{OPERAND})\s*(?:\"(?P<lcard>[^\"]*)\"\s*)?{ARROW}\s*(?:\"(?P<rcard>[^\"]*)\"\s*)?"
    rf"(?P<right>{OPERAND})\s*(?::\s*(?P<label>.*))?$"
)
ELEMENT = re.compile(
    r"^(?P<kind>actor|usecase|participant|object|state|node|artifact|component|database|"
    r"container|cloud|interface|boundary|control|entity|queue|folder|frame|rectangle|package|"
    r"(?:abstract\s+)?class|enum)\s+(?P<rest>.+?)\s*(?P<open>\{)?\s*$"
)
MEMBER = re.compile(r"^(?P<vis>[-+#~])?\s*(?P<body>.+)$")
VISIBILITY = {"-": "private", "+": "public", "#": "protected", "~": "package"}
CONTAINERS = {"rectangle", "package", "node", "folder", "frame", "cloud"}


def _clean(name: str) -> str:
    name = name.strip()
    if name[:1] + name[-1:] in ("()", "[]", '""', "::") and name != "[*]":
        name = name[1:-1]
    return name.strip()


def _split_alias(rest: str) -> tuple[str, str]:
    """Return (identifier, label) for forms such as  X as "Label"  and  "Label" as (X)."""
    parts = re.split(r"\s+as\s+", rest.strip(), maxsplit=1)
    if len(parts) == 1:
        name = _clean(re.sub(r"\s*<<.*?>>|\s+#\w+$", "", parts[0]))
        return name, name
    first, second = parts
    if first.strip().startswith('"') or second.strip().startswith(("(", "[")):
        return _clean(second), _clean(first)
    if second.strip().startswith('"'):
        return _clean(first), _clean(second)
    return _clean(second), _clean(first)


def _member(text: str) -> dict | None:
    match = MEMBER.match(text.strip())
    if not match or not match.group("body").strip():
        return None
    body = match.group("body").strip()
    visibility = VISIBILITY.get(match.group("vis") or "", "unspecified")
    method = re.match(r"^(\w+)\s*\((.*)\)\s*(?::\s*(.+))?$", body)
    if method:
        params = []
        for raw in filter(None, (p.strip() for p in re.split(r",(?![^<]*>)", method.group(2)))):
            name, _, kind = raw.partition(":")
            params.append({"name": name.strip(), "type": kind.strip() or None})
        return {"member": "method", "name": method.group(1), "params": params,
                "returns": (method.group(3) or "").strip() or None, "visibility": visibility}
    name, _, kind = body.partition(":")
    return {"member": "attribute", "name": name.strip(), "type": kind.strip() or None,
            "visibility": visibility}


def _guess_kind(name: str, caption: str, body: str) -> str:
    text = f"{caption} {name}".lower()
    for word, kind in (("use case", "usecase"), ("usecase", "usecase"), ("class", "class"),
                       ("object", "object"), ("state", "state"), ("activity", "activity"),
                       ("sequence", "sequence"), ("collaboration", "collaboration"),
                       ("communication", "collaboration"), ("package", "package"),
                       ("component", "component"), ("deployment", "deployment"),
                       ("container", "container")):
        if word in text:
            return kind
    if re.search(r"^\s*class\s", body, re.M):
        return "class"
    if "->>" in body or re.search(r"^\s*participant\s", body, re.M):
        return "sequence"
    if "[*]" in body:
        return "state"
    if re.search(r"^\s*:.*;\s*$", body, re.M):
        return "activity"
    return "unknown"


def parse_diagram(source: str, caption: str = "", view: str = "") -> dict:
    start = re.search(r"@startuml[ \t]*(\S+)?", source)
    name = (start.group(1) if start and start.group(1) else "") or caption or "Diagram"
    kind = _guess_kind(name, caption, source)
    out: dict = {"name": name, "kind": kind, "view": view, "caption": caption}
    elements: list[dict] = []
    relations: list[dict] = []
    messages: list[dict] = []
    steps: list[dict] = []
    notes: list[str] = []
    unparsed: list[str] = []
    stack: list[dict | None] = []

    def owner() -> dict | None:
        return next((e for e in reversed(stack) if e), None)

    for raw in source.split("\n"):
        line = raw.strip()
        if not line or line.startswith(("@startuml", "@enduml", "'", "skinparam", "left to right",
                                        "top to bottom", "hide ", "show ", "!")):
            continue
        if line == "}":
            if stack:
                stack.pop()
            continue
        current = owner()
        if current and current["kind"] in ("class", "abstract class", "enum") and stack and stack[-1]:
            member = _member(line)
            if member:
                what = member.pop("member")
                current["methods" if what == "method" else "attributes"].append(member)
                continue
        if line.startswith("title "):
            out["title"] = line[6:].strip()
            continue
        note = re.match(r"^note\s+\w+(?:\s+of\s+(\w+))?\s*:\s*(.+)$", line)
        if note:
            notes.append(note.group(2).strip())
            continue
        if kind == "activity":
            action = re.match(r"^:(.*);$", line)
            cond = re.match(r"^(?:else)?if\s*\((.*?)\)\s*then(?:\s*\((.*?)\))?$", line)
            other = re.match(r"^else(?:\s*\((.*?)\))?$", line)
            if action:
                steps.append({"step": "action", "text": action.group(1).strip()})
            elif cond:
                steps.append({"step": "if", "condition": cond.group(1), "branch": cond.group(2)})
            elif other:
                steps.append({"step": "else", "branch": other.group(1)})
            elif line in ("start", "stop", "end", "endif"):
                steps.append({"step": line})
            else:
                unparsed.append(line)
            continue
        element = ELEMENT.match(line)
        if element:
            what = re.sub(r"\s+", " ", element.group("kind"))
            ident, label = _split_alias(element.group("rest"))
            item: dict = {"kind": what, "id": ident, "label": label}
            if "class" in what or what == "enum":
                item.update(attributes=[], methods=[])
            if current:
                item["parent"] = current["id"]
            elements.append(item)
            if element.group("open"):
                stack.append(item)
            continue
        relation = RELATION.match(line)
        if relation:
            left, right = _clean(relation.group("left")), _clean(relation.group("right"))
            label = (relation.group("label") or "").strip()
            arrow = relation.group("arrow")
            if kind in ("sequence", "collaboration"):
                messages.append({"from": left, "to": right, "text": label})
            else:
                item = {"from": left, "to": right, "arrow": arrow}
                if label:
                    item["label"] = label
                relations.append(item)
            continue
        if line.endswith("{"):
            stack.append(None)
        unparsed.append(line)

    if kind == "class":
        out["classes"] = [
            {k: e[k] for k in ("id", "attributes", "methods")} for e in elements if "class" in e["kind"]
        ]
    elif elements:
        out["elements"] = elements
    if kind == "state":
        out["states"] = [e["id"] for e in elements if e["kind"] == "state"]
        out["transitions"] = relations
    elif relations:
        out["relations"] = relations
    for key, value in (("messages", messages), ("steps", steps), ("notes", notes), ("unparsed", unparsed)):
        if value:
            out[key] = value
    return out
