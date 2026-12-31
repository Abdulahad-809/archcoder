"""Check the generated project against the design. This decides whether the agent may stop.

The model does not get to declare success. These checks are ordinary code, so the
same project always gets the same verdict, and every "covered" entry in the
traceability table points at a real file and line.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field

import yaml

from ..spec import contracts_of, diagrams_of
from ..tools.command import WINDOWS
from ..tools.workspace import Workspace

CODE = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".py", ".java", ".go", ".cs", ".html", ".vue", ".sql")
SCRIPT = (".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx")
MANIFESTS = ("package.json", "requirements.txt", "pyproject.toml", "pom.xml", "go.mod")
DECISIONS = "docs/DESIGN_DECISIONS.md"
TRACE = "docs/TRACEABILITY.md"
STUB = re.compile(r"\b(TODO|FIXME)\b|not implemented|implement (?:this|me|later)|rest of (?:the )?code|your code here", re.I)
NODE_BUILTIN = set("assert async_hooks buffer child_process cluster console constants crypto dgram diagnostics_channel dns "
                   "domain events fs http http2 https inspector module net os path perf_hooks process punycode querystring "
                   "readline repl stream string_decoder sys test timers tls tty url util v8 vm wasi worker_threads zlib".split())


@dataclass
class Trace:
    kind: str
    name: str
    evidence: str = ""  # "file:line", or empty when nothing was found
    hint: str = ""


@dataclass
class Report:
    problems: list[str] = field(default_factory=list)
    traces: list[Trace] = field(default_factory=list)

    @property
    def missing(self) -> list[Trace]:
        return [t for t in self.traces if not t.evidence]

    @property
    def ok(self) -> bool:
        return not self.problems and not self.missing

    def summary(self) -> str:
        found = len(self.traces) - len(self.missing)
        return f"{found} of {len(self.traces)} design elements found in the project, {len(self.problems)} other problems"

    def as_text(self, limit: int = 60) -> str:
        lines = [self.summary() + "."]
        lines += [f"- {p}" for p in self.problems]
        lines += [f"- Not found: {t.kind} {t.name}." + (f" {t.hint}" if t.hint else "") for t in self.missing]
        if len(lines) > limit:
            lines = lines[:limit] + [f"- ... and {len(lines) - limit} more."]
        return "\n".join(lines)


def is_test(name: str) -> bool:
    return bool(re.search(r"(^|/)(tests?|__tests__|e2e|spec)/|[._-](test|spec)\.\w+$|(^|/)test_[^/]+\.py$", name))


def spellings(name: str) -> str:
    """A pattern that accepts GameOver, gameOver, game_over, GAME_OVER, game-over and "Game Over"."""
    words = re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", name) or [re.escape(name)]
    return r"(?<![A-Za-z])" + r"[\s_-]?".join(words) + r"(?![a-z])"


class Verifier:
    def __init__(self, design: dict, workspace: Workspace):
        self.design, self.workspace = design, workspace

    def _load(self) -> dict[str, str]:
        texts = {}
        for name in self.workspace.files():
            path = self.workspace.root / name
            if path.stat().st_size > 1_000_000:
                continue
            try:
                texts[name] = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
        return texts

    def run(self) -> Report:
        texts = self._load()
        report = Report()
        self._required(texts, report)
        self._syntax(texts, report)
        self._imports(texts, report)
        self._desktop(texts, report)
        self._decisions(texts, report)
        self._trace(texts, report)
        return report

    # -- project health -------------------------------------------------------------
    def _required(self, texts: dict[str, str], report: Report) -> None:
        if len(texts.get("README.md", "")) < 400:
            report.problems.append("README.md is missing or too short to explain how to install, run and test the project.")
        if not any(n.rsplit("/", 1)[-1] in MANIFESTS for n in texts):
            report.problems.append("There is no dependency manifest such as package.json or requirements.txt.")
        if not any(is_test(n) and n.endswith(CODE) for n in texts):
            report.problems.append("There are no test files.")
        for name, text in texts.items():
            if name.endswith(CODE):
                for number, line in enumerate(text.split("\n"), 1):
                    if STUB.search(line):
                        report.problems.append(f"Unfinished code at {name}:{number}: {line.strip()[:100]}")
                        break
                if not text.strip():
                    report.problems.append(f"{name} is empty.")

    def _syntax(self, texts: dict[str, str], report: Report) -> None:
        node = shutil.which("node")
        for name, text in texts.items():
            try:
                if name.endswith(".json"):
                    json.loads(text)
                elif name.endswith((".yaml", ".yml")):
                    list(yaml.safe_load_all(text))
                elif name.endswith(".py"):
                    ast.parse(text)
                elif node and name.endswith((".js", ".mjs", ".cjs")):
                    extra = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {}
                    # --check only parses the file; it does not run it.
                    result = subprocess.run([node, "--check", str(self.workspace.root / name)],
                                            capture_output=True, timeout=30, **extra)
                    if result.returncode:
                        error = result.stderr.decode("utf-8", "replace")
                        reason = next((l for l in error.split("\n") if "Error" in l), "syntax error")
                        report.problems.append(f"{name} does not parse: {reason.strip()}")
            except (ValueError, SyntaxError, yaml.YAMLError) as error:
                report.problems.append(f"{name} does not parse: {' '.join(str(error).split())[:200]}")
            except (OSError, subprocess.SubprocessError):
                continue

    @staticmethod
    def _wanted(text: str) -> list[str]:
        """The modules a script loads, in order, without repeats."""
        found = re.findall(r"(?:require\(\s*|\bfrom\s+|\bimport\s+|\bimport\(\s*)['\"]([^'\"\n]+)['\"]", text)
        return list(dict.fromkeys(found))

    @staticmethod
    def _resolve(name: str, target: str, texts: dict[str, str]) -> str:
        """The project file that a relative import points to, or an empty string."""
        base = name.split("/")[:-1]
        for part in target.split("/"):
            if part == "..":
                base = base[:-1]
            elif part not in (".", ""):
                base = base + [part]
        path = "/".join(base)
        options = [path, *(path + e for e in (*SCRIPT, ".json")), *(f"{path}/index{e}" for e in SCRIPT)]
        return next((o for o in options if o in texts), "")

    def _imports(self, texts: dict[str, str], report: Report) -> None:
        packages = {}
        for name, text in texts.items():
            if name.rsplit("/", 1)[-1] == "package.json":
                try:
                    data = json.loads(text)
                except ValueError:
                    continue
                folder = name[: -len("package.json")]
                packages[folder] = {d for k in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies")
                                    for d in (data.get(k) or {})} | {data.get("name")}
        for name, text in texts.items():
            if not name.endswith(SCRIPT):
                continue
            for target in self._wanted(text):
                if target.startswith("."):
                    if not self._resolve(name, target, texts):
                        report.problems.append(f"{name} imports {target}, which does not exist.")
                elif packages and not target.startswith(("/", "http:", "https:", "node:", "#", "@/")):
                    package = "/".join(target.split("/")[: 2 if target.startswith("@") else 1])
                    declared = set().union(*(d for f, d in packages.items() if name.startswith(f)))
                    if package not in NODE_BUILTIN and package not in declared:
                        report.problems.append(f"{name} uses the package {package}, which no package.json above it declares.")

    def _desktop(self, texts: dict[str, str], report: Report) -> None:
        """The project must open its own window. Electron and the usual Python toolkits are recognised."""
        if any(re.search(r"^\s*(?:import|from)\s+(?:tkinter|PySide6|PyQt[56]|pygame|kivy|wx)\b", t, re.M)
               for n, t in texts.items() if n.endswith(".py") and not is_test(n)):
            return
        for name, text in texts.items():
            if name.rsplit("/", 1)[-1] != "package.json":
                continue
            try:
                data = json.loads(text)
            except ValueError:
                continue
            if "electron" not in {**(data.get("dependencies") or {}), **(data.get("devDependencies") or {})}:
                continue
            folder, main = name[: -len("package.json")], str(data.get("main", "index.js")).removeprefix("./")
            if folder + main not in texts:
                report.problems.append(f"{name} names {main} as the desktop entry point, but that file does not exist.")
            elif not any("BrowserWindow" in t for n, t in texts.items() if n.endswith(SCRIPT) and not is_test(n)):
                report.problems.append("Electron is installed but no code opens a BrowserWindow.")
            for script in ("start", "smoke", "package"):
                if script not in (data.get("scripts") or {}):
                    report.problems.append(f"{name} has no \"{script}\" script.")
            self._packaging(folder, folder + main, data, texts, report)
            if not any("layoutAudit" in t for n, t in texts.items() if n.endswith(SCRIPT) and not n.endswith("layout-audit.js")):
                report.problems.append("The smoke check does not use smoke/layout-audit.js. Run layoutAudit() in the page on every "
                                       "screen, print what it returns, and fail if the list is not empty.")
            for n, t in texts.items():
                loads, waits = re.search(r"\.load(?:URL|File)\(", t), t.find("ready-to-show")
                if n.endswith(SCRIPT) and not is_test(n) and loads and waits > loads.start():
                    report.problems.append(f"{n} waits for \"ready-to-show\" only after loading the page, so the window can stay "
                                           "hidden for ever. Register the handler before the load call.")
            if any(re.search(r"nodeIntegration\s*:\s*true|contextIsolation\s*:\s*false", t)
                   for n, t in texts.items() if n.endswith(SCRIPT)):
                report.problems.append("The window gives page content access to Node.js. Keep contextIsolation on and nodeIntegration off.")
            return
        report.problems.append("The project is not a desktop application: no Electron or other desktop window was found.")

    def _packaging(self, folder: str, main: str, data: dict, texts: dict[str, str], report: Report) -> None:
        """The packaged program must contain every file and package that the application loads."""
        needed, queue = {main}, [main]
        while queue:
            name = queue.pop()
            for target in self._wanted(texts.get(name, "")) if name.endswith(SCRIPT) else []:
                if target.startswith("."):
                    path = self._resolve(name, target, texts)
                    if path and path not in needed:
                        needed.add(path)
                        queue.append(path)
                    continue
                package = "/".join(target.split("/")[: 2 if target.startswith("@") else 1])
                if package != "electron" and package in (data.get("devDependencies") or {}):
                    report.problems.append(f"{name} needs {package} while the application runs, but it is only in devDependencies, "
                                           "which are not packaged. Move it to dependencies.")
        for pattern in re.findall(r"--ignore[= ]+['\"]?([^\s'\"]+)", str((data.get("scripts") or {}).get("package", ""))):
            try:
                lost = [n for n in sorted(needed) if re.search(pattern, "/" + n.removeprefix(folder))]
            except re.error:
                lost = []
            if lost:
                report.problems.append(f"The package script leaves out {lost[0]} (--ignore={pattern}), but the application loads it.")
            elif not pattern.startswith(("^/", "/")):
                report.problems.append(f"--ignore={pattern} in the package script matches any path that contains this text, also inside "
                                       f"packages. Anchor it, for example --ignore=^/{pattern.strip('/^$')}.")

    def _decisions(self, texts: dict[str, str], report: Report) -> None:
        text = texts.get(DECISIONS, "")
        unsettled = [f["id"] for f in self.design["findings"] if not re.search(rf"\b{f['id']}\b", text)]
        if unsettled:
            report.problems.append(f"{DECISIONS} does not settle these design findings: {', '.join(unsettled)}.")

    # -- design coverage ------------------------------------------------------------
    @staticmethod
    def _find(texts: dict[str, str], pattern: str, flags: int = 0) -> str:
        compiled = re.compile(pattern, flags)
        for name, text in texts.items():
            match = compiled.search(text)
            if match:
                return f"{name}:{text.count(chr(10), 0, match.start()) + 1}"
        return ""

    def _trace(self, texts: dict[str, str], report: Report) -> None:
        code = {n: t for n, t in texts.items() if n.endswith(CODE) and not is_test(n)}
        tests = {n: t for n, t in texts.items() if is_test(n) and n.endswith(CODE)}
        design, add = self.design, report.traces.append

        for diagram in diagrams_of(design, "class"):
            for cls in diagram["classes"]:
                name = cls["id"]
                where = self._find(code, rf"\bclass\s+{re.escape(name)}\b")
                add(Trace("class", name, where, f"Define `class {name}` in the component that owns it."))
                home = {where.rsplit(":", 1)[0]: code[where.rsplit(":", 1)[0]]} if where else {}
                for method in cls["methods"]:
                    add(Trace("method", f"{name}.{method['name']}()",
                              self._find(home, rf"\b{re.escape(method['name'])}\s*(?:=\s*(?:async\s*)?)?\("),
                              f"Add it to the class {name}."))
        for diagram in diagrams_of(design, "state"):
            for state in diagram["states"]:
                add(Trace("state", state, self._find(code, spellings(state), re.I), "Use the state name from the diagram."))
            for change in diagram["transitions"]:
                match = re.match(r"(\w+)\s*\(", change.get("label", ""))
                if match:
                    add(Trace("transition", f"{change['from']} -> {change['to']} ({match.group(1)})",
                              self._find(code, rf"\b{re.escape(match.group(1))}\s*(?:=\s*(?:async\s*)?)?\("),
                              f"Implement {match.group(1)}()."))
        for diagram in diagrams_of(design, "component"):
            for element in diagram.get("elements", []):
                word = re.sub(r"(Component|Service|Module)$", "", element["id"]) or element["id"]
                where = next((n for n in code if re.search(spellings(word) + r"[^/]*/", n, re.I)), "")
                add(Trace("component", element["id"], where, f"Give it its own folder with '{word.lower()}' in the name."))
        for contract in contracts_of(design, "openapi"):
            for end in contract["endpoints"]:
                path = re.sub(r"\\\{(\w+)\\\}", r"(?::\\w+|\\{\\w+\\}|\\$\\{[^}]+\\})", re.escape(end["path"]))
                add(Trace("endpoint", f"{end['method']} {end['path']}",
                          self._find(code, rf"\.{end['method'].lower()}\(\s*['\"`][^'\"`]*{path}['\"`]|['\"`][^'\"`]*{path}['\"`]"),
                          "Keep the method and path of the given contract."))
        for contract in contracts_of(design, "sql"):
            for table in contract["tables"]:
                add(Trace("table", table["name"],
                          self._find(texts, rf"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[\"`]?{re.escape(table['name'])}\b", re.I),
                          "Add its CREATE TABLE statement."))
        wanted = list(design["deliverables"])
        for requirement in design["requirements"]:
            for name in re.split(r"[,;\s]+", requirement.get("artifact_filename_s", "")):
                if name and name not in wanted:
                    wanted.append(name)
        for name in wanted:
            where = next((n for n in texts if n == name or n.endswith("/" + name)), "")
            add(Trace("file", name, where, "The documentation lists this file."))
        for diagram in diagrams_of(design, "usecase"):
            for element in diagram.get("elements", []):
                if element["kind"] == "usecase":
                    add(Trace("use case", element["label"], self._find(tests, re.escape(element["label"]), re.I),
                              f"Add a test whose name contains \"{element['label']}\"."))
        for requirement in design["requirements"]:
            add(Trace("requirement", requirement["id"], self._find(tests, rf"\b{re.escape(requirement['id'])}\b"),
                      f"Add a test whose name contains \"{requirement['id']}\"."))


def trace_markdown(design: dict, report: Report) -> str:
    lines = [f"# Traceability: {design['system']['name']}", "",
             "ArchCoder wrote this table by searching the finished project. It was not written by the language model.",
             "A location shows where a design element appears. It does not prove that the behaviour is correct; the tests cover that.",
             "", f"Result: {report.summary()}.", "", "| Design element | Name | Found at |", "| --- | --- | --- |"]
    lines += [f"| {t.kind} | {t.name.replace('|', chr(92) + '|')} | {t.evidence or '**not found**'} |" for t in report.traces]
    if report.problems:
        lines += ["", "## Open problems", ""] + [f"- {p}" for p in report.problems]
    return "\n".join(lines) + "\n"
