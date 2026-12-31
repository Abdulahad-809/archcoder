import json
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from archcoder.tools import command
from archcoder.tools.registry import Toolbox, shorten
from archcoder.tools.workspace import ToolError, Workspace


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.space = Workspace(Path(self.temp.name) / "project")

    def test_paths_outside_the_project_are_refused(self):
        for bad in ("../x", "a/../../x", "/etc/passwd", "C:\\x", "c:/x", "~/x", "", "a/CON", "nul.txt", "a:b", "a\\..\\..\\x", "x."):
            with self.assertRaises(ToolError, msg=bad):
                self.space.write(bad, "x")
        self.assertEqual(self.space.files(), [])

    @unittest.skipIf(sys.platform == "win32", "links need rights on Windows")
    def test_link_that_leaves_the_project_is_refused(self):
        os.symlink(self.temp.name, self.space.root / "out")
        with self.assertRaisesRegex(ToolError, "outside"):
            self.space.write("out/x", "x")

    def test_a_file_must_be_read_before_it_is_changed(self):
        (self.space.root / "a.txt").write_text("one")
        with self.assertRaisesRegex(ToolError, "not read"):
            self.space.write("a.txt", "two")
        self.space.read("a.txt")
        self.space.edit("a.txt", "one", "two")
        self.assertEqual((self.space.root / "a.txt").read_text(), "two")

    def test_a_file_changed_by_someone_else_must_be_read_again(self):
        self.space.write("a.txt", "one")
        os.utime(self.space.root / "a.txt", (1, 1))
        with self.assertRaisesRegex(ToolError, "changed on disk"):
            self.space.edit("a.txt", "one", "two")

    def test_edit_needs_one_exact_match(self):
        self.space.write("a.txt", "x x")
        with self.assertRaisesRegex(ToolError, "2 times"):
            self.space.edit("a.txt", "x", "y")
        self.assertEqual(self.space.edit("a.txt", "x", "y", True), 2)
        with self.assertRaisesRegex(ToolError, "not found"):
            self.space.edit("a.txt", "z", "y")


class CommandTest(unittest.TestCase):
    def test_only_listed_programs_and_no_shell(self):
        for bad in ("rm -rf /", "npm test && rm x", "node a.js | cat", "npm test; ls", "echo $(whoami)", "", "powershell -c x",
                    "npm install -g x", "npm publish", "node 'a"):
            with self.assertRaises(ToolError, msg=bad):
                command.parse(bad)

    def test_secrets_are_not_passed_on(self):
        os.environ["DEEPSEEK_API_KEY"] = "sk-secret"
        self.addCleanup(os.environ.pop, "DEEPSEEK_API_KEY")
        self.assertNotIn("DEEPSEEK_API_KEY", command._environment())

    @unittest.skipUnless("python" in command.available(), "needs python")
    def test_time_limit_ends_the_program(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "wait.py").write_text("import time\nprint('started', flush=True)\ntime.sleep(60)")
            start = time.monotonic()
            code, output = command.run("python wait.py", Path(folder), 2, threading.Event())
        self.assertIsNone(code)
        self.assertIn("started", output)
        self.assertLess(time.monotonic() - start, 15)


class ToolboxTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.asked = []
        self.box = Toolbox(Workspace(temp.name), allow_command=lambda c: self.asked.append(c), check=lambda: "ok",
                           on_plan=lambda s: None, on_file=lambda p, n: None, cancel=threading.Event())

    def test_mistakes_come_back_as_text(self):
        for name, arguments, expected in (
            ("nope", "{}", "no tool"), ("read_file", "{", "not valid JSON"), ("read_file", "[]", "JSON object"),
            ("read_file", "{}", "missing"), ("read_file", '{"path": 3}', "type string"),
            ("read_file", '{"path": "a", "x": 1}', "no argument"), ("read_file", '{"path": "a"}', "does not exist"),
            ("search_files", '{"pattern": "("}', "regular expression"), ("update_plan", '{"steps": []}', "at least one")):
            ok, text = self.box.call(name, arguments)
            self.assertFalse(ok)
            self.assertIn(expected, text)

    def test_the_user_can_refuse_a_command(self):
        if "python" not in command.available():
            self.skipTest("needs python")
        ok, text = self.box.call("run_command", json.dumps({"command": "python --version"}))
        self.assertFalse(ok)
        self.assertEqual(self.asked, ["python --version"])
        self.assertTrue(self.box.denied)

    def test_a_forbidden_command_is_never_offered_to_the_user(self):
        self.box.call("run_command", json.dumps({"command": "del /q *"}))
        self.assertEqual(self.asked, [])

    def test_read_in_parts(self):
        self.box.call("write_file", json.dumps({"path": "a", "content": "1\n2\n3"}))
        self.assertEqual(self.box.call("read_file", '{"path": "a", "start": 2, "lines": 1}')[1], "2\t2\n[1 more lines; continue with start=3]")

    def test_long_results_keep_both_ends(self):
        text = shorten("a" * 500 + "b" * 500, 100)
        self.assertTrue(text.startswith("a" * 50) and text.endswith("b" * 50))


if __name__ == "__main__":
    unittest.main()
