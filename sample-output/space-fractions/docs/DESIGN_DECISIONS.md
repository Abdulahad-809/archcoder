# Space Fractions — Design Decisions

This document records how the extracted architecture was turned into a runnable
desktop application. Each finding from the design review (D1–D24) is addressed,
plus the gaps found by comparing the prose with the diagrams.

## Desktop platform (D24)

The architecture document describes a "web-based" microservices system deployed
on Kubernetes, but the project owner requires **a desktop application with its
own window**. That requirement overrides the documentation.

Decision: build an Electron desktop application. The Electron main process starts
a small HTTP service on `127.0.0.1` on a port chosen by the operating system,
waits until it answers, then opens the application window on that URL and stops
the service when the window closes. This keeps the documented HTTP contract and
the separate components while giving the user a normal desktop window.

## Infrastructure that is not needed yet

The design names PostgreSQL, Redis, RabbitMQ, Elasticsearch, OAuth2, Prometheus,
Jenkins, Docker and Terraform. A desktop app on an ordinary computer must run
with one install command and one start command, without a database server, a
message broker or a cloud account.

Decision:
- **PostgreSQL** is the only named service that a feature actually uses (data
  durability). It is placed behind a small `Storage` interface with two
  implementations: `JsonStorage` (default, files in `app.getPath("userData")`)
  and `PostgresStorage` (real PostgreSQL, chosen with
  `SPACE_FRACTIONS_STORAGE=postgres` and `SPACE_FRACTIONS_DATABASE_URL`).
- **Redis (cache)**: not used. It becomes useful only when many players share a
  remote game service and game state is hot enough to need a cache.
- **RabbitMQ (messaging)**: not used. Useful when components are split into
  separate processes that need asynchronous delivery.
- **Elasticsearch (search)**: not used. Useful when the question bank is large
  enough to need full-text search.
- **Prometheus / observability**: not used beyond the HTTP logs. Useful when the
  service runs unattended on a server.
- **Jenkins, Docker, Terraform, Kubernetes**: delivery and cloud infrastructure.
  They are documented in the deliverables (`k8s/spacefractions-deployment.yaml`)
  as the future cloud deployment path, but they are not part of the desktop run.
- **OAuth2**: not used. The only protected area is the local administrator area.
  It uses a slow salted password hash (`scrypt`) and, on first use, the user
  sets the password. OAuth2 becomes useful when accounts live in a central
  identity provider.

## Finding-by-finding decisions

- **D1 — `sql/question_ddl.sql` missing.** The traceability table points to a
  question DDL that the deliverables never list. Decision: persist questions and
  provide `sql/question_ddl.sql` with the `questions` table; `sql/game_ddl.sql`
  also includes it so a single file can create the whole schema.
- **D2 — ASR-2 not traced.** Decision: add an ASR-2 row to
  `traceability_matrix.csv`, traced to the admin authentication and the random
  per-start API token.
- **D3 — AdminComponent undocumented.** Decision: document `AdminComponent` as
  the component that owns the administrator use case "Update Questions": password
  protection, question validation and saving.
- **D4 — QuestionComponent not detailed.** Decision: it owns the question bank,
  question validation, difficulty selection and persistence through the storage
  interface.
- **D5 — UserComponent not detailed.** Decision: it owns the local player profile
  and the `playGame` / `viewScore` operations. The desktop app is single-player,
  so there is no remote login; the profile is stored locally.
- **D6 — "View Score" has no endpoint.** Decision: add `GET /games/{id}/score`
  and `GET /score-history`.
- **D7 — "Update Questions" has no endpoint.** Decision: add `GET /questions` and
  `PUT /questions` behind the administrator password.
- **D8 — "View Help" has no endpoint.** Decision: add `GET /help`.
- **D9, D10, D11 — `pause()`, `resume()`, `gameOver()` missing from the class
  diagram.** Decision: add these methods to `Game` and implement the state
  machine `Playing → Paused → Playing → GameOver` with the transitions from the
  state diagram. Forbidden transitions throw.
- **D12 — "submit answer" missing.** Decision: add `Game.submitAnswer(answer)`;
  `User.submitAnswer(game, answer)` delegates to it.
- **D13 — "check answer" missing.** Decision: add `Question.checkAnswer(answer)`.
- **D14 — Admin calls `update()` on Question.** Decision: add
  `Question.update(fields)` and have `Admin.updateQuestions(questions)` use it.
- **D15, D16, D17 — Composition arrows read backwards.** Decision: model the
  intended ownership in code: a `Game` owns `Question`s, a `User` starts a
  `Game`, an `Admin` updates `Question`s. The PlantUML arrow direction is
  treated as a diagram notation slip.
- **D18 — Game id has conflicting types.** Decision: one canonical type: a string
  (`UUID`) in the running system. The OpenAPI/protobuf/SQL examples are kept for
  traceability, and the OpenAPI contract documents the running string id; the
  SQL table uses `TEXT` as the id so the contracts no longer conflict in the
  implemented schema. (A `SERIAL` id would also work, but the desktop app needs
  ids that are stable across saves, so `TEXT` is the single source of truth.)
- **D19, D20, D21 — No tables for Question, User, Admin.** Decision: add
  `questions`, `users` and `admins` tables to `sql/game_ddl.sql`.
- **D22 — SLO/error-budget mismatch.** Decision: 99.99% uptime leaves a 0.01%
  error budget. The document's "1%" was an arithmetic slip; record 0.01% in the
  traceability/design narrative.
- **D23 — Empty test matrix.** Decision: fill the matrix in
  `traceability_matrix.csv` with the actual test files that cover each cell.
- **D24 — platform conflict.** See "Desktop platform" above.

## Prose-only features (implemented)

The executive summary mentions features that the UML diagrams do not show. They
are requirements and are implemented:

- **Introductory movie**: an animated rocket launch screen.
- **Main menu**: mission-control menu with Play, View Score, Help and Admin.
- **Ending scene with feedback**: after a round, a score scene with stars and a
  message that depends on performance.

## Names and contracts kept

Class, method, state, component, endpoint and table names from the design are
kept: `Game`, `Question`, `User`, `Admin`; `play`, `viewScore`, `pause`,
`resume`, `gameOver`, `submitAnswer`, `getPrompt`, `getOptions`, `checkAnswer`,
`update`; states `Playing`, `Paused`, `GameOver`; components `GameComponent`,
`QuestionComponent`, `UserComponent`, `AdminComponent`; endpoint `GET /play` and
the `games` table. Contracts are extended only where a use case needs it.

## Content and variety

A round shows 8 questions. The bank contains 24 real sixth-grade fraction
questions (8 easy, 8 medium, 8 hard). Rounds rise in difficulty: round 1 is
easy, round 2 medium, round 3 hard, later rounds mix the bank. Each question's
options are shuffled every time it is served, and the correct answer and
explanation are only returned by the service after the player has answered.
