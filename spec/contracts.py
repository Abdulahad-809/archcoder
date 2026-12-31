"""Read the contracts embedded in the documentation: OpenAPI, protobuf, SQL, Kubernetes, CSV."""

from __future__ import annotations

import csv
import io
import re

import yaml

HTTP_METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _schema_fields(schema: dict | None) -> list[dict]:
    if not isinstance(schema, dict):
        return []
    if schema.get("type") == "array":
        return _schema_fields(schema.get("items"))
    return [
        {"name": name, "type": (spec or {}).get("type") if isinstance(spec, dict) else None}
        for name, spec in (schema.get("properties") or {}).items()
    ]


def read_openapi(doc: dict) -> dict:
    endpoints = []
    for path, operations in (doc.get("paths") or {}).items():
        for method, op in (operations or {}).items():
            if method.lower() not in HTTP_METHODS or not isinstance(op, dict):
                continue
            responses = {}
            for status, response in (op.get("responses") or {}).items():
                content = (response or {}).get("content") or {}
                body = next(iter(content.values()), {}) or {}
                responses[str(status)] = {
                    "description": (response or {}).get("description"),
                    "fields": _schema_fields(body.get("schema")),
                }
            endpoints.append({"method": method.upper(), "path": path,
                              "summary": op.get("summary"), "responses": responses})
    info = doc.get("info") or {}
    return {"kind": "openapi", "title": info.get("title"), "endpoints": endpoints}


def read_proto(text: str) -> dict:
    services = []
    for service in re.finditer(r"service\s+(\w+)\s*\{(.*?)\n\}", text, re.S):
        rpcs = [{"name": n, "request": a, "response": b} for n, a, b in re.findall(
            r"rpc\s+(\w+)\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)\s*returns\s*\(\s*(?:stream\s+)?([\w.]+)\s*\)",
            service.group(2))]
        services.append({"name": service.group(1), "rpcs": rpcs})
    messages = []
    for message in re.finditer(r"message\s+(\w+)\s*\{(.*?)\}", text, re.S):
        fields = [{"name": n, "type": t} for t, n in re.findall(
            r"(?:repeated\s+|optional\s+)?([\w.]+)\s+(\w+)\s*=\s*\d+", message.group(2))]
        messages.append({"name": message.group(1), "fields": fields})
    return {"kind": "proto", "services": services, "messages": messages}


def read_sql(text: str) -> dict:
    tables = []
    for table in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"`]?([\w.]+)[\"`]?\s*\((.*?)\)\s*;", text, re.S | re.I
    ):
        columns = []
        for part in re.split(r",(?![^(]*\))", table.group(2)):
            column = re.match(r"\s*[\"`]?(\w+)[\"`]?\s+([A-Za-z]+(?:\s*\([^)]*\))?)(.*)", part, re.S)
            if column and column.group(1).upper() not in ("PRIMARY", "FOREIGN", "UNIQUE", "CONSTRAINT", "CHECK"):
                columns.append({"name": column.group(1), "type": column.group(2).upper(),
                                "constraints": " ".join(column.group(3).split())})
        tables.append({"name": table.group(1), "columns": columns})
    return {"kind": "sql", "tables": tables}


def read_kubernetes(doc: dict) -> dict:
    out = {"kind": "kubernetes", "resource": doc.get("kind"),
           "name": (doc.get("metadata") or {}).get("name")}
    spec = doc.get("spec") or {}
    if "replicas" in spec:
        out["replicas"] = spec["replicas"]
    pod = ((spec.get("template") or {}).get("spec") or {})
    out["containers"] = [
        {"name": c.get("name"), "image": c.get("image"),
         "ports": [p.get("containerPort") for p in c.get("ports") or []]}
        for c in pod.get("containers") or []
    ]
    return out


def read_block(lang: str, text: str) -> dict | None:
    """Return a structured contract, or None if the block is not one we know."""
    lang = lang.lower()
    if lang in ("yml", "yaml", "json", ""):
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as error:
            return {"kind": "invalid", "lang": lang, "error": str(error)} if lang else None
        if isinstance(doc, dict) and "openapi" in doc:
            return read_openapi(doc)
        if isinstance(doc, dict) and "apiVersion" in doc and "kind" in doc:
            return read_kubernetes(doc)
        return None
    if lang in ("proto", "protobuf") or text.lstrip().startswith("syntax ="):
        return read_proto(text)
    if lang == "sql" or re.search(r"\bCREATE\s+TABLE\b", text, re.I):
        return read_sql(text)
    if lang == "csv":
        return {"kind": "csv", "rows": list(csv.DictReader(io.StringIO(text.strip())))}
    return None
