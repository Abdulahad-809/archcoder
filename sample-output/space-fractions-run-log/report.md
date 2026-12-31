# Run report: Space Fractions

**Complete: the design check, the project's tests, the window check and the build passed.**

- Model: deepseek-v4-pro
- Time: 31.7 minutes, 140 model calls
- Tokens: 14,105,904 in (14,062,592 from cache), 130,621 out (73,013 of them thinking)
- Estimated cost: $0.60 of the $0.90 limit, at DeepSeek's list prices
- Files written: 42
- Design check: 38 of 38 design elements found in the project, 0 other problems
- Project's tests: `npm test` passed
- Window check: `npm run smoke` passed
- Program build: `npm run package` passed (dist/SpaceFractions-win32-x64/SpaceFractions.exe)

## Findings in the input design

| ID | Severity | Finding | Where |
| --- | --- | --- | --- |
| D1 | high | ASR-1 is traced to sql/question_ddl.sql, but that file is not in the deliverables list and no content is given for it. | Traceability table / Deliverables |
| D2 | medium | ASR-2 (security) is used in the document but has no row in the traceability matrix. | Traceability table |
| D3 | high | AdminComponent is in the component diagram but the documentation never describes it. | Component diagram / Architecture overview |
| D4 | medium | QuestionComponent is listed as a component but has no detailed design, interface or schema. | Detailed technical design |
| D5 | medium | UserComponent is listed as a component but has no detailed design, interface or schema. | Detailed technical design |
| D6 | high | The use case "View Score" has no endpoint in the OpenAPI contract. | Use case diagram / OpenAPI |
| D7 | high | The use case "Update Questions" has no endpoint in the OpenAPI contract. | Use case diagram / OpenAPI |
| D8 | high | The use case "View Help" has no endpoint in the OpenAPI contract. | Use case diagram / OpenAPI |
| D9 | medium | The transition Playing -> Paused calls pause(), which no class defines. | StateDiagram / Class diagram |
| D10 | medium | The transition Paused -> Playing calls resume(), which no class defines. | StateDiagram / Class diagram |
| D11 | medium | The transition Playing -> GameOver calls gameOver(), which no class defines. | StateDiagram / Class diagram |
| D12 | medium | User sends "submit answer" to Game, but the class diagram has no matching method or data for it. | SequenceDiagram1 / Class diagram |
| D13 | medium | Game sends "check answer" to Question, but the class diagram has no matching method or data for it. | SequenceDiagram1 / Class diagram |
| D14 | medium | Admin calls update() on Question, but the class diagram gives Question no such method. | SequenceDiagram2 / Class diagram |
| D15 | low | "Game --* Question" puts the composition diamond on Question, so read literally Question owns Game. | ClassDiagram |
| D16 | low | "User --* Game" puts the composition diamond on Game, so read literally Game owns User. | ClassDiagram |
| D17 | low | "Admin --* Question" puts the composition diamond on Question, so read literally Question owns Admin. | ClassDiagram |
| D18 | high | The identifier of Game has different types: class diagram (string), OpenAPI (integer), protobuf (int32), SQL (SERIAL). | Class diagram / contracts |
| D19 | medium | Question has attributes to store but there is no table for it. | Class diagram / SQL |
| D20 | medium | User has attributes to store but there is no table for it. | Class diagram / SQL |
| D21 | medium | Admin has attributes to store but there is no table for it. | Class diagram / SQL |
| D22 | low | An SLO of 99.99% leaves an error budget of 0.01%, but the document says 1%. | SLOs and error budgets |
| D23 | low | The table under "Matrix mapping Unit / Integration / Contract / E2E / Chaos tests to components" has row labels but no content. | Matrix mapping Unit / Integration / Contract / E2E / Chaos tests to components |
| D24 | high | The documentation describes a "web-based" system, but the project owner requires a desktop application. | Documentation / Project owner |

## Last message from the model

## Review findings and fixes

### 1. First-time player / several rounds

**Fixed — the question card had a large empty panel for 18 of 24 questions.** Only six questions had a picture; all arithmetic, comparison, equivalent and simplification questions left the 330px visual area blank. Now every question shows subject matter:
- `+ − × ÷` questions show two shaded fraction bars with the operator between them.
- comparison questions show a 0–1 number line.
- equivalent and simplify questions show the given fraction as a bar.

**Fixed — later rounds could repeat the previous round immediately.** Rounds 4+ now exclude the questions shown in the previous round whenever enough remain. Rounds 1–3 remain easy → medium → hard and are disjoint.

**Checked and left as-is (no defect found):**
- Recalculated all 24 answers and explanations; they are correct.
- Options are distinct, shuffled on every serve, and the correct answer/explanation is never returned before the player answers.
- Scoring, stars, feedback text, pause/resume, progress dots and keyboard controls all behave.

### 2. Administrator on a fresh installation

**Fixed — the password hint was wrong on later visits.** It said "Set an administrator password the first time you enter" even after one existed. It now explains both cases.

**Fixed — the "Saved." confirmation could remain visible after a later invalid save.** It is now cleared before each save attempt.

**Fixed — the smoke check never verified that an edited question actually shows up in the next round.** It now edits a medium question, saves it, starts the next round and confirms the new prompt appears among the questions. It also still covers wrong-password recovery indirectly through the service tests.

**Checked:** first use sets the password; a wrong password is rejected and the form stays usable; invalid question data is rejected by the service and can be corrected and saved again.

### 3. Engineer / architecture review

**Fixed — `QuestionComponent.getRound` variety rule had no test.** Added `test/rounds.test.js` covering difficulty progression, disjoint first three rounds, no immediate repeats in mixed rounds, and the updated-question-appears-next-round behaviour.

**Fixed — missing behaviour tests.** Added tests for:
- `Game.play()` forbidden while `Playing` or `Paused`.
- `AdminComponent.updateQuestions` rejecting a correct answer that is not an option.
- `POST /games/:id/answer` rejecting an empty/missing answer with 400.

**Checked:** components live in their own folders and are used through their public classes; the state machine forbids invalid transitions; the HTTP API is covered by endpoint tests; storage has a local and a PostgreSQL implementation behind one interface.

## Verification after the fixes

- `npm test` — **44 passing tests**.
- `npm run smoke` — **17 steps passed** with the layout audit, including the new admin-result-in-next-round check.
- `check_project` — **38/38 design elements, 0 problems**.
- `npm run package` — built `dist/SpaceFractions-win32-x64` successfully.
