"""The agent loop: ask the model, run the tools it calls, return the results, repeat.

The loop ends only when the model stops calling tools AND the verifier accepts the
project, or when a limit is reached. In the second case the open points are reported.
"""

from __future__ import annotations

import json
import shutil
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .. import spec
from ..llm import pricing
from ..llm.deepseek import ApiError, Cancelled, DeepSeekClient, Reply, Usage
from ..tools import command
from ..tools.registry import Toolbox
from ..tools.workspace import Workspace
from . import context, prompts
from .verify import TRACE, Report, Verifier, trace_markdown

RESOURCES = Path(__file__).parents[1] / "resources"
LAYOUT_AUDIT = "smoke/layout-audit.js"  # lets a model that cannot see find layout problems
MAX_TURNS = 200
MAX_REPAIRS = 4       # how often the verifier may send the model back
MAX_SAME_ERROR = 3
SPENDING_LIMIT = 0.90 # US dollars for one run
REVIEW_BELOW = 0.7    # start the review only while less than this share of the limit is spent
MIN_OUTPUT = 3_000    # an answer shorter than this is not worth paying for


class LimitReached(Exception):
    """The next request could cost more than what is left."""


@dataclass
class Event:
    kind: str          # status, thinking, text, tool, result, plan, file, usage, retry, findings, done, error
    text: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class Result:
    status: str        # "complete", "incomplete", "stopped" or "failed"
    message: str
    project: Path
    log: Path
    report: Report | None = None
    usage: Usage = field(default_factory=Usage)
    seconds: float = 0
    turns: int = 0
    checks: dict[str, str] = field(default_factory=dict)  # last result of the tests and the window check
    tested: bool = False   # both passed after the last change
    spent: float = 0       # estimate in US dollars

    @property
    def program(self) -> Path | None:
        """The Windows program that was built from the project, if there is one."""
        return next(iter(sorted(self.project.glob("dist/*/*.exe"))), None)


class RunLog:
    """Everything that happened, one JSON object per line. The API key never passes through here."""

    def __init__(self, folder: Path):
        folder.mkdir(parents=True)
        self.folder = folder
        self.path = folder / "transcript.jsonl"

    def write(self, kind: str, **data) -> None:
        entry = {"time": datetime.now().isoformat(timespec="seconds"), "kind": kind, **data}
        with open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")


def new_folders(output: str | Path, slug: str) -> tuple[Path, Path]:
    """Pick names that do not exist yet, so nothing in the output folder is ever overwritten."""
    output, number = Path(output), 1
    while True:
        name = slug if number == 1 else f"{slug}-{number}"
        project, log = output / name, output / f"{name}-run-log"
        if not project.exists() and not log.exists():
            return project, log
        number += 1


class Agent:
    def __init__(self, client: DeepSeekClient, design: dict, output: str | Path, *,
                 on_event: Callable[[Event], None] = lambda event: None,
                 allow_command: Callable[[str], bool] = lambda text: False,
                 commands_enabled: bool = True, cancel: threading.Event | None = None,
                 limit: float = SPENDING_LIMIT):
        self.client, self.design, self.emit = client, design, on_event
        self.cancel = cancel or threading.Event()
        self.commands_enabled = commands_enabled
        project, log = new_folders(output, design["system"]["slug"])
        self.workspace = Workspace(project)
        self.log = RunLog(log)
        self.verifier = Verifier(design, self.workspace)
        self.tools = Toolbox(self.workspace, cancel=self.cancel,
                             allow_command=lambda text: commands_enabled and allow_command(text),
                             check=lambda: self.verifier.run().as_text(),
                             on_plan=lambda steps: self.emit(Event("plan", data={"steps": steps})),
                             on_file=lambda path, new: self.emit(Event("file", path, {"new": new})))
        self.usage = Usage()
        self.limit, self.spent, self.warned = limit, 0.0, 0.0
        self.size = 0              # tokens in the conversation; an over-estimate where the API has not counted yet
        self.messages: list[dict] = []
        self.programs: dict[str, str] = {}
        self.turns = 0
        self.accepted: Path | None = None       # a copy of the first version that passed every check
        self.accepted_at = 0
        self.accepted_runs: dict[str, str] = {}

    # -- running --------------------------------------------------------------------
    def run(self) -> Result:
        started = time.monotonic()
        try:
            status, message = self._run()
        except Cancelled:
            status, message = "stopped", "Stopped. The files written so far are kept."
        except LimitReached:
            status, message = "incomplete", (f"Stopped before the spending limit of ${self.limit:.2f} could be passed. "
                                             "The files written so far are kept.")
        except ApiError as error:
            status, message = "failed", str(error)
            self.log.write("error", message=message, status=error.status, detail=error.detail)
        if status != "complete" and self.accepted:
            # The review broke off half way. Go back to the version that had passed every check.
            self.workspace.restore_copy(self.accepted)
            if self.tools.passed_at.get("program") != self.accepted_at:
                shutil.rmtree(self.workspace.root / "dist", ignore_errors=True)  # built from a later version
            self.tools.last_run = self.accepted_runs
            self.tools.passed_at = dict.fromkeys(self.accepted_runs, self.tools.changes)
            self.log.write("restore", reason=message)
            status, message = "complete", (f"{message} This happened during the final review, so the version that had "
                                           "already passed every check was restored.")
        report = self.verifier.run()
        if self.workspace.files():
            (self.workspace.root / "docs").mkdir(exist_ok=True)
            (self.workspace.root / TRACE).write_text(trace_markdown(self.design, report), encoding="utf-8")
        result = Result(status, message, self.workspace.root, self.log.folder, report, self.usage,
                        time.monotonic() - started, self.turns, self.tools.last_run,
                        all(self.tools.passed_at.get(kind) == self.tools.changes for kind in self._wanted_checks()), self.spent)
        self._write_report(result)
        self.emit(Event("done" if status in ("complete", "incomplete") else "error", message, {"result": result}))
        return result

    def _run(self) -> tuple[str, str]:
        (self.log.folder / "design.json").write_text(spec.to_json(self.design), encoding="utf-8")
        self.emit(Event("findings", data={"findings": self.design["findings"]}))
        self.workspace.provide(LAYOUT_AUDIT, (RESOURCES / "layout-audit.js").read_text(encoding="utf-8"))
        self.programs = command.available() if self.commands_enabled else {}
        self.messages = [
            {"role": "system", "content": prompts.SYSTEM},
            {"role": "user", "content": prompts.first_message(
                self.design, self.programs, self.commands_enabled, self.limit)},
        ]
        self.log.write("start", model=self.client.model, programs=self.programs, messages=self.messages)
        repairs = idle = 0
        reviewed = False
        errors: dict[str, int] = {}
        self.size = context.estimate(self.messages) + context.estimate(self.tools.schemas())

        while self.turns < MAX_TURNS:
            if self.cancel.is_set():
                raise Cancelled
            if self.size > context.LIMIT:
                self._shrink()
            self.turns += 1
            self.emit(Event("status", f"Step {self.turns}: waiting for DeepSeek"))
            before = len(self.messages)
            reply = self._ask(self.tools.schemas())
            self._remember(reply)

            if reply.tool_calls:
                idle = 0
                for call in reply.tool_calls:
                    self._call(call, errors)
                if reply.finish_reason == "length":
                    self._say("Your answer was cut off at the length limit. Continue, with smaller files and fewer calls per answer.")
                self._warn_about_cost()
            elif reply.finish_reason == "length":
                self._say("Your answer was cut off at the length limit. Continue with the next tool call.")
            elif not set(self.workspace.files()) - self.workspace.provided:
                idle += 1
                if idle == 3:
                    return "incomplete", "The model stopped several times without writing any files."
                self._say("The project is still empty. Start by calling update_plan, then write the files with write_file.")
            else:
                report, tests = self.verifier.run(), self._test_problem()
                self.log.write("check", summary=report.summary(), problems=report.problems,
                               missing=[f"{t.kind} {t.name}" for t in report.missing], tests=tests)
                self.emit(Event("status", f"Checked against the design: {report.summary()}"))
                if report.ok and not tests:
                    if reviewed or self.spent > REVIEW_BELOW * self.limit:
                        return "complete", reply.content.strip()
                    # Passing checks does not make a good product, so the model now looks at it as a user.
                    reviewed = True
                    self.accepted, self.accepted_runs = self.log.folder / "accepted-version", dict(self.tools.last_run)
                    self.accepted_at = self.tools.changes
                    self.workspace.save_copy(self.accepted)
                    self.emit(Event("status", "Checks passed. Reviewing the product as its users would"))
                    self._say(prompts.REVIEW)
                elif repairs == MAX_REPAIRS:
                    return "incomplete", reply.content.strip()
                else:
                    repairs += 1
                    self._say(prompts.not_finished(report.as_text(), tests))
            # The API counted everything up to the reply; only what came after it is estimated.
            used = reply.usage.prompt + reply.usage.completion
            self.size = (used or context.estimate(self.messages[:before + 1])) + context.estimate(self.messages[before + 1:])
        return "incomplete", f"Stopped at the limit of {MAX_TURNS} steps."

    def _ask(self, tools: list[dict] | None) -> Reply:
        peak = pricing.is_peak()

        def allowance() -> int:
            tokens = pricing.affordable_output(self.limit - self.spent, self.size, peak or pricing.is_peak())
            if tokens < MIN_OUTPUT:
                raise LimitReached
            return tokens

        def lost(characters: int) -> None:
            self._count(Usage(prompt=self.size, completion=characters // 3), peak)

        reply = self.client.chat(self.messages, tools, lambda kind, text: self.emit(Event(kind, text)), self.cancel,
                                 allowance, lost)
        self._count(reply.usage, peak)
        return reply

    def _count(self, usage: Usage, peak: bool) -> None:
        self.usage.add(usage)
        # A request that runs into a more expensive hour is counted at the higher price.
        self.spent += pricing.cost(usage.prompt, usage.cached, usage.completion, peak or pricing.is_peak())
        self.emit(Event("usage", data={"usage": self.usage, "turns": self.turns, "spent": self.spent, "limit": self.limit}))

    def _warn_about_cost(self) -> None:
        for share, advice in ((0.85, "Only finish what the check requires, then end."),
                              (0.6, "Finish the remaining essential files, run the tests, and avoid rewriting files that work.")):
            if self.spent >= share * self.limit > self.warned * self.limit:
                self.warned = share
                self._say(f"Note: {self.spent / self.limit:.0%} of the money for this run is used. {advice}")
                return

    def _remember(self, reply: Reply) -> None:
        self.log.write("assistant", content=reply.content, reasoning=reply.reasoning, tool_calls=reply.tool_calls,
                       finish_reason=reply.finish_reason, usage=vars(reply.usage))
        self.messages.append(reply.as_message())

    def _say(self, text: str) -> None:
        self.log.write("user", content=text)
        self.messages.append({"role": "user", "content": text})

    def _call(self, call: dict, errors: dict[str, int]) -> None:
        name, arguments = call["function"]["name"], call["function"]["arguments"]
        if self.cancel.is_set():
            raise Cancelled
        self.emit(Event("tool", name, {"arguments": arguments}))
        ok, text = self.tools.call(name, arguments)
        try:
            json.loads(arguments or "{}")
        except ValueError:
            call["function"]["arguments"] = "{}"  # the API rejects a history with broken JSON
        if not ok:
            key = f"{name}\0{arguments}"
            errors[key] = errors.get(key, 0) + 1
            if errors[key] >= MAX_SAME_ERROR:
                text += f"\nThis exact call has now failed {errors[key]} times. Do something different."
        self.log.write("tool", name=name, ok=ok, result=text)
        self.emit(Event("result", text, {"name": name, "ok": ok}))
        self.messages.append({"role": "tool", "tool_call_id": call["id"], "content": text})

    def _wanted_checks(self) -> dict[str, str]:
        """The checks this kind of project needs, each with the command that performs it."""
        files = self.workspace.files()
        if not any(f.endswith("package.json") for f in files):
            return {"tests": "python -m unittest", "window": "python smoke.py"}
        return {"tests": "npm test", "window": "npm run smoke", "program": "npm run package"}

    def _test_problem(self) -> str:
        """Every wanted check must have passed after the last change, if this computer can run it."""
        problems = []
        for kind, how in self._wanted_checks().items():
            if not self.commands_enabled or self.tools.denied or how.split()[0] not in self.programs:
                return ""
            if self.tools.passed_at.get(kind) == self.tools.changes:
                continue
            if kind not in self.tools.last_run:
                problems.append(f"`{how}` has not been run.")
            elif kind not in self.tools.passed_at:
                problems.append(f"The last run did not succeed: {self.tools.last_run[kind]}.")
            else:
                problems.append(f"Files changed after the last successful `{how}`. Run it again.")
        return "\n- ".join(problems)

    def _shrink(self) -> None:
        saved = context.prune(self.messages)
        self.log.write("prune", characters=saved)
        if context.estimate(self.messages) <= context.LIMIT * 0.7:
            self.emit(Event("status", "Removed old tool results from the conversation"))
            return
        self.emit(Event("status", "Summarising the conversation so far"))
        self.messages.append({"role": "user", "content": prompts.SUMMARISE})
        self.size = context.estimate(self.messages)
        reply = self._ask(None)
        self.log.write("summary", content=reply.content)
        self.workspace.seen.clear()  # the model no longer has the file contents in front of it
        self.messages = [*self.messages[:2], {"role": "user", "content": prompts.handover(
            reply.content, "\n".join(self.workspace.files()))}]

    # -- report ---------------------------------------------------------------------
    def _write_report(self, result: Result) -> None:
        report, usage = result.report, result.usage
        complete = ("Complete: the design check, the project's tests, the window check and the build passed" if result.tested
                    else "Complete, but not tested: the design check passed, the project was not run")
        titles = {"complete": complete, "incomplete": "Incomplete: some checks are still open",
                  "stopped": "Stopped by the user", "failed": "Failed"}
        lines = [f"# Run report: {self.design['system']['name']}", "", f"**{titles[result.status]}.**", "",
                 f"- Model: {self.client.model}", f"- Time: {result.seconds / 60:.1f} minutes, {result.turns} model calls",
                 f"- Tokens: {usage.prompt:,} in ({usage.cached:,} from cache), {usage.completion:,} out ({usage.reasoning:,} of them thinking)",
                 f"- Estimated cost: ${result.spent:.2f} of the ${self.limit:.2f} limit, at DeepSeek's list prices",
                 f"- Files written: {len(self.workspace.files())}", f"- Design check: {report.summary()}",
                 f"- Project's tests: {result.checks.get('tests', 'not run')}",
                 f"- Window check: {result.checks.get('window', 'not run')}",
                 f"- Program build: {result.checks.get('program', 'not run')}"
                 + (f" ({result.program.relative_to(result.project).as_posix()})" if result.program else ""), ""]
        if not report.ok:
            lines += ["## Still open", "", *report.as_text().split("\n")[1:], ""]
        lines += ["## Findings in the input design", "", "| ID | Severity | Finding | Where |", "| --- | --- | --- | --- |"]
        lines += [f"| {f['id']} | {f['severity']} | {f['message']} | {f['where']} |" for f in self.design["findings"]]
        lines += ["", "## Last message from the model" if result.status in ("complete", "incomplete") else "## Message", "",
                  result.message or "(none)", ""]
        (self.log.folder / "report.md").write_text("\n".join(lines), encoding="utf-8")
        self.log.write("end", status=result.status, tokens=vars(usage), seconds=round(result.seconds))
