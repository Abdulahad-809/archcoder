# Traceability: Space Fractions

ArchCoder wrote this table by searching the finished project. It was not written by the language model.
A location shows where a design element appears. It does not prove that the behaviour is correct; the tests cover that.

Result: 38 of 38 design elements found in the project, 0 other problems.

| Design element | Name | Found at |
| --- | --- | --- |
| class | Game | src/components/game/Game.js:11 |
| method | Game.play() | src/components/game/Game.js:33 |
| method | Game.viewScore() | src/components/game/Game.js:112 |
| class | Question | src/components/question/Question.js:3 |
| method | Question.getPrompt() | src/components/question/Question.js:23 |
| method | Question.getOptions() | src/components/question/Question.js:27 |
| class | User | src/components/user/User.js:3 |
| method | User.playGame() | src/components/user/User.js:10 |
| method | User.viewScore() | src/components/user/User.js:18 |
| class | Admin | src/components/admin/Admin.js:5 |
| method | Admin.updateQuestions() | src/components/admin/Admin.js:15 |
| state | Playing | src/components/game/Game.js:6 |
| state | Paused | smoke/drive.js:130 |
| state | GameOver | src/components/game/Game.js:8 |
| transition | Playing -> Paused (pause) | src/components/game/Game.js:43 |
| transition | Paused -> Playing (resume) | src/components/game/Game.js:52 |
| transition | Playing -> GameOver (gameOver) | src/components/game/Game.js:61 |
| component | GameComponent | src/components/game/Game.js |
| component | QuestionComponent | src/components/question/Question.js |
| component | UserComponent | src/components/user/User.js |
| component | AdminComponent | src/components/admin/Admin.js |
| endpoint | GET /play | src/server/app.js:36 |
| table | games | sql/game_ddl.sql:4 |
| file | architecture.md | architecture.md |
| file | openapi.yaml | openapi.yaml |
| file | internal.proto | internal.proto |
| file | k8s/spacefractions-deployment.yaml | k8s/spacefractions-deployment.yaml |
| file | sql/game_ddl.sql | sql/game_ddl.sql |
| file | traceability_matrix.csv | traceability_matrix.csv |
| file | sql/question_ddl.sql | sql/question_ddl.sql |
| use case | Play Game | test/game.test.js:15 |
| use case | View Score | test/api.test.js:73 |
| use case | Update Questions | test/admin.test.js:17 |
| use case | View Help | test/api.test.js:99 |
| requirement | ASR-1 | test/question.test.js:35 |
| requirement | ASR-2 | test/admin.test.js:26 |
| requirement | FR-1 | test/api.test.js:7 |
| requirement | NFR-1 | test/api.test.js:144 |
