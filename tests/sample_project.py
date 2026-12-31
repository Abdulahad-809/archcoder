"""The smallest project that satisfies the verifier for the Space Fractions design.

It exists to test ArchCoder. It is not an example of what the model produces.
"""

from __future__ import annotations

import json

from tests.fake_deepseek import call


def files(design: dict) -> dict[str, str]:
    decisions = "# Design decisions\n\n" + "\n".join(f"- {f['id']}: settled." for f in design["findings"])
    sources = {c["kind"]: c["source"] for c in design["contracts"]}
    return {
        "docs/DESIGN_DECISIONS.md": decisions,
        "package.json": json.dumps({
            "name": "space-fractions", "version": "1.0.0", "main": "desktop/main.js", "devDependencies": {"electron": "^45.0.0"},
            "scripts": {"start": "electron .", "test": "node --test", "smoke": "node desktop/smoke.js",
                        "package": "node desktop/smoke.js --ignore=^/test"}}),
        "desktop/main.js": "const { app, BrowserWindow } = require('electron');\napp.whenReady().then(() => new BrowserWindow());\n",
        "desktop/smoke.js": "// runs layoutAudit() on every screen\nconsole.log('window opened');\n",
        "README.md": "# Space Fractions\n\n" + "Install with npm install, start with npm start, test with npm test. " * 8,
        "architecture.md": "# Architecture\n\nFour components.",
        "openapi.yaml": sources["openapi"],
        "internal.proto": sources["proto"],
        "k8s/spacefractions-deployment.yaml": sources["kubernetes"],
        "sql/game_ddl.sql": sources["sql"],
        "sql/question_ddl.sql": "CREATE TABLE questions (id TEXT PRIMARY KEY, prompt TEXT NOT NULL);",
        "traceability_matrix.csv": "Requirement ID,Short Text\nFR-1,Play game\n",
        "src/question/question.js": "class Question {\n  constructor(p, o) { this.p = p; this.o = o; }\n  getPrompt() { return this.p; }\n"
                                    "  getOptions() { return this.o; }\n}\nmodule.exports = { Question };\n",
        "src/game/game.js": "const { Question } = require('../question/question');\nclass Game {\n"
                            "  constructor() { this.state = 'Playing'; this.score = 0; this.q = new Question('1/2 = ?', ['2/4']); }\n"
                            "  play() { return this.q.getPrompt(); }\n  viewScore() { return this.score; }\n"
                            "  pause() { this.state = 'Paused'; }\n  resume() { this.state = 'Playing'; }\n"
                            "  gameOver() { this.state = 'GameOver'; }\n}\nconst routes = [['get', '/play']];\nmodule.exports = { Game, routes };\n",
        "src/user/user.js": "class User {\n  playGame(game) { return game.play(); }\n  viewScore(game) { return game.viewScore(); }\n}\nmodule.exports = { User };\n",
        "src/admin/admin.js": "class Admin {\n  updateQuestions(questions) { return questions.length; }\n}\nmodule.exports = { Admin };\n",
        "test/game.test.js": "const test = require('node:test');\nconst assert = require('node:assert');\n"
                             "const { Game } = require('../src/game/game');\n"
                             + "".join(f"test('{n}', () => assert.equal(new Game().viewScore(), 0));\n" for n in (
                                 "Play Game", "View Score", "Update Questions", "View Help", "FR-1", "NFR-1", "ASR-1", "ASR-2")),
    }


def script(design: dict, test: bool = True):
    """Plan, write everything, run the tests, finish."""
    todo = [
        {"text": "I will start with a plan.", "calls": [call("update_plan", steps=[
            {"title": "Settle the design findings", "status": "in_progress"},
            {"title": "Write the components", "status": "pending"}, {"title": "Test", "status": "pending"}])]},
        *({"calls": [call("write_file", path=p, content=c)]} for p, c in files(design).items()),
        {"calls": [call("update_plan", steps=[
            {"title": "Settle the design findings", "status": "completed"},
            {"title": "Write the components", "status": "completed"}, {"title": "Test", "status": "in_progress"}])]},
        *([{"calls": [call("run_command", command="npm test"), call("run_command", command="npm run smoke"),
                      call("run_command", command="npm run package")]}] if test else []),
        {"calls": [call("check_project")]},
        {"text": "The project is finished."},
    ]
    position = iter(range(10_000))
    return lambda body: todo[min(next(position), len(todo) - 1)]
