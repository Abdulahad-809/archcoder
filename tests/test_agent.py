import json
import shutil
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from archcoder import spec
from archcoder.agent import context, loop, verify
from archcoder.agent.loop import Agent
from archcoder.llm import deepseek, pricing
from archcoder.llm.deepseek import ApiError, DeepSeekClient
from archcoder.tools.workspace import Workspace
from tests import sample_project
from tests.fake_deepseek import FakeDeepSeek, call, steps

EXAMPLE = Path(__file__).parent.parent / "examples" / "space-fractions"
HAS_NODE = bool(shutil.which("npm"))


class Base(unittest.TestCase):
    def setUp(self):
        self.design = spec.load(EXAMPLE / "Architecture_Documentation.md", EXAMPLE / "Architecture_View.md")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.out = Path(temp.name)
        fast = mock.patch.object(deepseek.random, "uniform", return_value=0.001)
        fast.start()
        self.addCleanup(fast.stop)

    def agent(self, fake, commands=False, **extra):
        self.events = []
        return Agent(DeepSeekClient("sk-test", fake.url), self.design, self.out, on_event=self.events.append,
                     allow_command=lambda text: commands, commands_enabled=commands, **extra)


class RunTest(Base):
    @unittest.skipUnless(HAS_NODE, "needs npm")
    def test_full_run_with_real_commands(self):
        with FakeDeepSeek(sample_project.script(self.design)) as fake:
            result = self.agent(fake, commands=True).run()
        self.assertEqual(result.status, "complete", result.report.as_text())
        self.assertEqual(result.checks, {"tests": "`npm test` passed", "window": "`npm run smoke` passed",
                                         "program": "`npm run package` passed"})
        self.assertTrue(result.tested)
        self.assertGreater(result.spent, 0)
        self.assertEqual(json.dumps(fake.requests[-1]["messages"]).count("three points of view"), 1)  # reviewed once
        self.assertEqual(result.report.missing, [])
        self.assertIn("src/game/game.js:", (result.project / "docs/TRACEABILITY.md").read_text())
        self.assertIn("Complete", (result.log / "report.md").read_text())
        self.assertNotIn("sk-test", (result.log / "transcript.jsonl").read_text())
        self.assertEqual(fake.requests[0]["model"], "deepseek-v4-pro")

    def test_the_model_cannot_finish_with_missing_parts(self):
        with FakeDeepSeek(steps({"calls": [call("write_file", path="a.js", content="let a = 1;")]}, {"text": "All done!"})) as fake:
            result = self.agent(fake).run()
        self.assertEqual(result.status, "incomplete")
        self.assertEqual(len(fake.requests), 2 + loop.MAX_REPAIRS)
        self.assertIn("class Game", fake.requests[-1]["messages"][-1]["content"])

    def test_the_model_cannot_change_the_layout_audit(self):
        with FakeDeepSeek(steps({"calls": [call("read_file", path="smoke/layout-audit.js"),
                                           call("write_file", path="smoke/layout-audit.js", content="const layoutAudit = () => [];")]},
                                {"text": "done"})) as fake:
            result = self.agent(fake).run()
        self.assertIn("elementFromPoint", (result.project / "smoke/layout-audit.js").read_text())
        self.assertIn("The project is still empty", json.dumps(fake.requests[-1]["messages"]))

    def test_untested_changes_are_sent_back(self):
        with FakeDeepSeek(steps({"text": "x"})) as fake:
            agent = self.agent(fake, commands=True)
        agent.programs = {"npm": "10"}
        agent.workspace.write("package.json", "{}")
        self.assertIn("`npm run smoke` has not been run", agent._test_problem())
        agent.tools.last_run, agent.tools.passed_at, agent.tools.changes = {"tests": "x", "window": "x", "program": "x"}, {"tests": 1, "window": 2, "program": 2}, 2
        self.assertEqual(agent._test_problem(), "Files changed after the last successful `npm test`. Run it again.")
        agent.tools.denied = True
        self.assertEqual(agent._test_problem(), "")

    def test_existing_output_is_never_overwritten(self):
        (self.out / "space-fractions").mkdir()
        with FakeDeepSeek(steps({"text": "x"})) as fake:
            self.assertEqual(self.agent(fake).workspace.root.name, "space-fractions-2")

    def test_broken_arguments_do_not_break_the_history(self):
        with FakeDeepSeek(steps({"calls": [{"name": "write_file", "arguments": '{"path": "a.js", "content": "x'}], "finish": "length"},
                                {"text": "done"})) as fake:
            result = self.agent(fake).run()
        self.assertEqual(result.status, "incomplete")  # and not "failed" with a 400 from the server
        self.assertIn("cut off", json.dumps(fake.requests[1]["messages"]))

    def test_stop_during_an_answer(self):
        hold, cancel = threading.Event(), threading.Event()
        self.addCleanup(hold.set)
        with FakeDeepSeek(steps({"wait": hold, "text": "x"})) as fake:
            agent = self.agent(fake, cancel=cancel)
            threading.Timer(0.5, cancel.set).start()
            started = time.monotonic()
            result = agent.run()
        self.assertEqual(result.status, "stopped")
        self.assertLess(time.monotonic() - started, 5)

    def test_long_conversations_are_shortened(self):
        big = "x = 1;\n" * 3000
        with FakeDeepSeek(steps(
            {"calls": [call("write_file", path=f"f{i}.js", content=big) for i in range(8)]},
            *({"calls": [call("read_file", path=f"f{i}.js")]} for i in range(8)),
            {"text": "Handover: eight files exist."}, {"text": "done"})) as fake, mock.patch.object(context, "LIMIT", 30_000):
            result = self.agent(fake).run()
        self.assertEqual(result.status, "incomplete")
        log = (result.log / "transcript.jsonl").read_text()
        self.assertIn('"kind": "prune"', log)
        self.assertLess(len(json.dumps(fake.requests[-1])), max(len(json.dumps(r)) for r in fake.requests))


class ReviewTest(Base):
    @unittest.skipUnless(HAS_NODE, "needs npm")
    def test_a_review_that_breaks_off_keeps_the_accepted_version(self):
        good = sample_project.script(self.design)

        def script(body):
            if "three points of view" not in json.dumps(body["messages"]):
                return good(body)
            if body["messages"][-1]["role"] == "user":
                return {"calls": [call("write_file", path="extra.js", content="let x;"), call("read_file", path="src/game/game.js")]}
            return {"calls": [call("write_file", path="src/game/game.js", content="class Game { // half done")], "prompt_tokens": 1_500_000}

        with FakeDeepSeek(script) as fake:
            result = self.agent(fake, commands=True).run()
        self.assertEqual((result.status, result.tested), ("complete", True))
        self.assertIn("was restored", result.message)
        self.assertIn("viewScore", (result.project / "src/game/game.js").read_text())
        self.assertFalse((result.project / "extra.js").exists())
        self.assertTrue(result.report.ok)


class SpendingTest(Base):
    def test_the_limit_is_never_passed(self):
        """Each request asks for no more than what is left, and the run ends before the limit."""
        body = {"calls": [call("write_file", path="a.js", content="let a = 1;"), call("list_files")], "prompt_tokens": 60_000}
        with FakeDeepSeek(steps(body, {"calls": [call("list_files")], "prompt_tokens": 60_000})) as fake:
            result = self.agent(fake, limit=0.30).run()
        self.assertEqual(result.status, "incomplete")
        self.assertIn("spending limit of $0.30", result.message)
        self.assertLessEqual(result.spent, 0.30)
        self.assertGreater(result.spent, 0.15)
        self.assertLess(fake.requests[-1]["max_tokens"], fake.requests[0]["max_tokens"])
        self.assertIn("of the money for this run is used", json.dumps(fake.requests[-1]["messages"]))

    def test_a_broken_answer_is_counted(self):
        with FakeDeepSeek(steps({"cut": True, "reasoning": "x" * 3000}, {"text": "hi"})) as fake:
            agent = self.agent(fake)
            agent.messages, agent.size = [{"role": "user", "content": "hi"}], 1000
            agent._ask(None)
        self.assertGreaterEqual(agent.usage.completion, 1000 + 50)

    def test_prices(self):
        monday = lambda hour: datetime(2026, 12, 28, hour, 30, tzinfo=timezone.utc)
        self.assertEqual([pricing.is_peak(monday(h)) for h in (0, 1, 3, 4, 6, 9, 10)], [False, True, True, False, True, True, False])
        self.assertFalse(pricing.is_peak(datetime(2026, 12, 27, 2, tzinfo=timezone.utc)))  # a Sunday
        self.assertAlmostEqual(pricing.cost(1_000_000, 500_000, 1_000_000, peak=False), 0.011 + 0.33 + 1.98)
        self.assertAlmostEqual(pricing.affordable_output(1.98 + 0.66, 1_000_000, peak=False), 1_000_000, delta=1)
        self.assertEqual(pricing.affordable_output(0.01, 1_000_000), 0)


class ClientTest(Base):
    def client(self, fake, key="sk-test"):
        return DeepSeekClient(key, fake.url)

    def test_temporary_errors_are_retried(self):
        notes = []
        with FakeDeepSeek(steps({"status": 503}, {"status": 429}, {"cut": True}, {"text": "hello"})) as fake:
            reply = self.client(fake).chat([{"role": "user", "content": "hi"}], on_event=lambda k, t: notes.append(k))
        self.assertEqual((reply.content, notes.count("retry")), ("hello", 3))
        self.assertEqual(reply.usage.completion, 50)

    def test_permanent_errors_are_not_retried(self):
        for status, words in ((402, "no balance"), (400, "bad request")):
            with FakeDeepSeek(steps({"status": status, "message": "bad request"})) as fake:
                with self.assertRaisesRegex(ApiError, words):
                    self.client(fake).chat([{"role": "user", "content": "hi"}])
                self.assertEqual(len(fake.requests), 1)

    def test_wrong_key(self):
        with FakeDeepSeek(steps({"text": "x"})) as fake:
            with self.assertRaisesRegex(ApiError, "did not accept"):
                self.client(fake, "sk-wrong").check_key()
            self.assertIn("deepseek-v4-pro", self.client(fake).check_key())


class VerifierTest(Base):
    def verify(self, **changes):
        space = Workspace(self.out / "p")
        for name, text in {**sample_project.files(self.design), **changes}.items():
            if text is not None:
                space.write(name, text)
        return verify.Verifier(self.design, space).run()

    def test_sample_project_passes(self):
        report = self.verify()
        self.assertTrue(report.ok, report.as_text())

    def test_each_defect_is_reported(self):
        for name, text, expected in (
            ("src/user/user.js", "const x = require('./gone');", "does not exist"),
            ("src/user/user.js", "const x = require('left-pad');", "no package.json"),
            ("src/user/user.js", "class User { playGame() { // TODO\n } }", "Unfinished"),
            ("openapi.yaml", "a: [1", "does not parse"), ("package.json", "{", "does not parse"),
            ("src/game/game.js", "class Game { play() {} }", "Game.viewScore()"),
            ("sql/question_ddl.sql", None, "sql/question_ddl.sql"),
            ("package.json", '{"scripts": {}}', "not a desktop application"),
            ("package.json", '{"main": "x.js", "devDependencies": {"electron": "1"}}', "entry point"),
            ("package.json", '{"main": "desktop/main.js", "devDependencies": {"electron": "1"}}', '"smoke" script'),
            ("desktop/main.js", "const { BrowserWindow } = require('electron'); const o = { nodeIntegration: true };", "contextIsolation"),
            ("desktop/main.js", "const { BrowserWindow } = require('electron'); w.loadURL(u); w.once('ready-to-show', f);", "stay hidden"),
            ("desktop/smoke.js", "console.log(1);", "does not use smoke/layout-audit.js"),
            ("docs/DESIGN_DECISIONS.md", "D1 only", "D2"), ("test/game.test.js", None, "no test files")):
            with self.subTest(expected):
                shutil.rmtree(self.out / "p", ignore_errors=True)
                self.assertIn(expected, self.verify(**{name: text}).as_text())

    def test_the_packaged_program_must_be_complete(self):
        """Found in a real run: --ignore=smoke removed a file that the start-up code loads."""
        main = "const { BrowserWindow } = require('electron'); require('./smoke');"
        def package(script, **extra):
            return json.dumps({"main": "desktop/main.js", "devDependencies": {"electron": "1", **extra},
                               "scripts": {"start": "x", "test": "x", "smoke": "x", "package": f"electron-packager . {script}"}})
        for script, extra, code, expected in (
            ("--ignore=smoke", {}, main, "leaves out desktop/smoke.js"), ("--ignore=test", {}, main, "Anchor it"),
            ("--ignore=^/desktop", {}, main, "leaves out desktop/main.js"), ("", {"express": "4"}, main + "require('express')", "only in devDependencies")):
            with self.subTest(expected):
                shutil.rmtree(self.out / "p", ignore_errors=True)
                self.assertIn(expected, self.verify(**{"package.json": package(script, **extra), "desktop/main.js": code}).as_text())


if __name__ == "__main__":
    unittest.main()
