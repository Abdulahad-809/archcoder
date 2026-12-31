"""Look for gaps and contradictions inside the design before any code is written.

A code agent that silently guesses around a design flaw produces code that drifts
from the architecture. Each finding is passed to the model, which has to settle it
and write the decision down. The rules are generic: nothing here is about one system.
"""

from __future__ import annotations

import re

TYPE_FAMILY = {"string": "text", "str": "text", "text": "text", "varchar": "text", "uuid": "text", "char": "text",
               "int": "number", "integer": "number", "int32": "number", "int64": "number", "serial": "number",
               "bigserial": "number", "bigint": "number", "long": "number"}


def _family(kind: str | None) -> str | None:
    return TYPE_FAMILY.get(re.split(r"[(<\s]", (kind or "").lower())[0])


def _words(text: str) -> set[str]:
    parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", text)
    return {re.sub(r"s$", "", p.lower()) for p in parts if len(p) > 2}


def check(design: dict) -> list[dict]:
    findings: list[dict] = []

    def add(rule: str, severity: str, message: str, where: str) -> None:
        findings.append({"id": f"D{len(findings) + 1}", "rule": rule, "severity": severity,
                         "message": message, "where": where})

    diagrams, contracts = design["diagrams"], design["contracts"]
    classes = {c["id"]: c for d in diagrams if d["kind"] == "class" for c in d["classes"]}
    methods = {m["name"]: name for name, c in classes.items() for m in c["methods"]}
    endpoints = [e for c in contracts if c["kind"] == "openapi" for e in c["endpoints"]]
    tables = {t["name"]: t for c in contracts if c["kind"] == "sql" for t in c["tables"]}
    described = {c["name"]: c for c in design["components"]}

    # 1. Files the traceability matrix relies on but the document never lists.
    listed = set(design["deliverables"])
    if listed:
        for req in design["requirements"]:
            for name in re.split(r"[,;\s]+", req.get("artifact_filename_s", "")):
                if name and name not in listed:
                    add("missing-artifact", "high",
                        f"{req['id']} is traced to {name}, but that file is not in the deliverables list and no content is given for it.",
                        "Traceability table / Deliverables")

    # 2. Requirements used in the text but absent from the traceability matrix.
    for req in design["requirements"]:
        if not any(k in req for k in ("component_s", "diagram_s")):
            add("untraced-requirement", "medium",
                f"{req['id']} ({req.get('short_text', 'no description')}) is used in the document but has no row in the traceability matrix.",
                "Traceability table")

    # 3. Components drawn but not described, or described without a detailed design.
    drawn = {e["id"] for d in diagrams if d["kind"] == "component" for e in d.get("elements", [])}
    if described:
        for name in sorted(drawn - set(described)):
            add("undocumented-component", "high", f"{name} is in the component diagram but the documentation never describes it.",
                "Component diagram / Architecture overview")
        for name, item in described.items():
            if not item.get("detailed"):
                add("undetailed-component", "medium", f"{name} is listed as a component but has no detailed design, interface or schema.",
                    "Detailed technical design")

    # 4. Use cases with no API operation.
    if endpoints:
        covered = [_words(f"{e['path']} {e.get('summary') or ''}") for e in endpoints]
        for diagram in (d for d in diagrams if d["kind"] == "usecase"):
            for item in (e for e in diagram.get("elements", []) if e["kind"] == "usecase"):
                verb_and_noun = _words(item["label"])
                if not any(verb_and_noun <= words for words in covered):
                    add("use-case-without-api", "high", f"The use case \"{item['label']}\" has no endpoint in the OpenAPI contract.",
                        "Use case diagram / OpenAPI")

    # 5. State changes and messages that no class can perform.
    for diagram in diagrams:
        if diagram["kind"] == "state":
            for change in diagram.get("transitions", []):
                name = re.match(r"(\w+)\s*\(", change.get("label", ""))
                if name and classes and name.group(1) not in methods:
                    add("missing-operation", "medium",
                        f"The transition {change['from']} -> {change['to']} calls {name.group(1)}(), which no class defines.",
                        f"{diagram['name']} / Class diagram")
            for state in diagram.get("states", []):
                if diagram["transitions"] and not any(state in (t["from"], t["to"]) for t in diagram["transitions"]):
                    add("isolated-state", "medium", f"The state {state} has no transitions.", diagram["name"])
        if diagram["kind"] == "sequence" and classes:
            for message in diagram.get("messages", []):
                name = re.match(r"(\w+)\s*\(", message["text"])
                target = classes.get(message["to"])
                if name and target and name.group(1) not in {m["name"] for m in target["methods"]}:
                    add("missing-operation", "medium",
                        f"{message['from']} calls {name.group(1)}() on {message['to']}, but the class diagram gives {message['to']} no such method.",
                        f"{diagram['name']} / Class diagram")
                elif not name and target and re.match(r"(check|validate|submit|verify)\b", message["text"], re.I):
                    add("missing-operation", "medium",
                        f"{message['from']} sends \"{message['text']}\" to {message['to']}, but the class diagram has no matching method or data for it.",
                        f"{diagram['name']} / Class diagram")

    # 6. Composition drawn with the diamond at the part instead of the whole.
    for diagram in (d for d in diagrams if d["kind"] == "class"):
        for rel in diagram.get("relations", []):
            if rel["arrow"].endswith("*") and not rel["arrow"].startswith("*"):
                add("composition-direction", "low",
                    f"\"{rel['from']} {rel['arrow']} {rel['to']}\" puts the composition diamond on {rel['to']}, so read literally {rel['to']} owns {rel['from']}.",
                    diagram["name"])

    # 7. The same identifier with different types.
    for name, cls in classes.items():
        kinds: dict[str, str] = {}
        for attribute in cls["attributes"]:
            if attribute["name"].lower() == "id" and _family(attribute["type"]):
                kinds[f"class diagram ({attribute['type']})"] = _family(attribute["type"])
        wanted = f"{name}id".lower()
        for end in endpoints:
            for response in end["responses"].values():
                for item in response["fields"]:
                    if item["name"].lower().replace("_", "") == wanted and _family(item["type"]):
                        kinds[f"OpenAPI ({item['type']})"] = _family(item["type"])
        for contract in (c for c in contracts if c["kind"] == "proto"):
            for message in contract["messages"]:
                for item in message["fields"]:
                    if item["name"].lower().replace("_", "") == wanted and _family(item["type"]):
                        kinds[f"protobuf ({item['type']})"] = _family(item["type"])
        table = tables.get(name.lower() + "s") or tables.get(name.lower())
        for column in (table or {}).get("columns", []):
            if column["name"].lower() == "id" and _family(column["type"]):
                kinds[f"SQL ({column['type']})"] = _family(column["type"])
        if len(set(kinds.values())) > 1:
            add("type-conflict", "high", f"The identifier of {name} has different types: {', '.join(kinds)}.",
                "Class diagram / contracts")

    # 8. Classes that hold data but have no table.
    if tables:
        for name, cls in classes.items():
            if cls["attributes"] and not ({name.lower(), name.lower() + "s"} & {t.lower() for t in tables}):
                add("missing-schema", "medium", f"{name} has attributes to store but there is no table for it.", "Class diagram / SQL")

    # 9. An error budget that does not follow from the availability target.
    text = " ".join(b for s in design["documentation"] for b in s.get("bullets", []))
    slo = re.search(r"SLO\w*\s*:?\s*(\d+(?:\.\d+)?)\s*%", text)
    budget = re.search(r"error budget\s*:?\s*(\d+(?:\.\d+)?)\s*%", text, re.I)
    if slo and budget and abs((100 - float(slo.group(1))) - float(budget.group(1))) > 1e-6:
        add("slo-mismatch", "low",
            f"An SLO of {slo.group(1)}% leaves an error budget of {100 - float(slo.group(1)):.4g}%, but the document says {budget.group(1)}%.",
            "SLOs and error budgets")

    # 10. Tables left empty.
    for section in design["documentation"]:
        for table in section.get("tables", []):
            if table and len(table[0]) > 1 and all(not any(list(row.values())[1:]) for row in table):
                add("empty-table", "low", f"The table under \"{section['title']}\" has row labels but no content.", section["title"])

    # 11. A platform that differs from the one the project owner asked for.
    web = re.search(r"\bweb[- ](?:based|application|app|site)\b", " ".join(s.get("text", "") for s in design["documentation"]), re.I)
    if web and design["target"]["kind"].startswith("desktop"):
        add("platform-conflict", "high",
            f"The documentation describes a \"{web.group()}\" system, but the project owner requires a desktop application.",
            "Documentation / Project owner")
    return findings
