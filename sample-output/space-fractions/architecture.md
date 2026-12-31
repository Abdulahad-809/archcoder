# Space Fractions — Architecture

Space Fractions is an interactive learning game that improves fraction-solving
skills for sixth-grade students. It consists of an introductory movie, a main
menu, a series of fraction questions and an ending scene with feedback.

The project owner requires a desktop application with its own window. The
logical architecture keeps the documented components; the physical topology is a
single desktop process rather than a cloud cluster.

## Components

- **GameComponent** — game logic and user interaction. Owns the game state
  (`Playing`, `Paused`, `GameOver`) and the score. Starts rounds, accepts
  answers, pauses, resumes and finishes games.
- **QuestionComponent** — question management and data persistence. Owns the
  question bank, question validation, difficulty selection and shuffling.
- **UserComponent** — the local player profile. Starts a game on behalf of the
  player and reads the score.
- **AdminComponent** — the administrator area. Protects question editing with a
  password that is set on first use, and validates and saves updated questions.

Each component lives in its own folder under `src/components/` and is used only
through its public class.

## Runtime topology

```
Electron main process
  └── HTTP service on 127.0.0.1:<random port>   (Express)
        ├── serves the UI (ui/)
        └── REST API (GameComponent, QuestionComponent,
            UserComponent, AdminComponent)
              └── Storage interface
                    ├── JsonStorage     (default, userData/data/*.json)
                    └── PostgresStorage (SPACE_FRACTIONS_STORAGE=postgres)
```

The Electron main process starts the service, waits for it to answer, opens the
window on it and stops the service when the window closes. Every API request
carries a random per-start bearer token so other programs and websites cannot
use the local service.

## State model

`[*] --> Playing`, `Playing --> Paused` (`pause()`),
`Paused --> Playing` (`resume()`), `Playing --> GameOver` (`gameOver()`).
Answering the last question of a round calls `gameOver()`.

## Persistence

Data durability (ASR-1) is provided by the storage interface:

- Local files under `app.getPath("userData")/data` (default).
- PostgreSQL via `SPACE_FRACTIONS_STORAGE=postgres`.

Tables: `games`, `questions`, `users`, `admins`. See `sql/game_ddl.sql`.

## Security

- The API listens only on loopback and requires a random per-start token.
- The administrator password is hashed with salted `scrypt`.
- Answers are never returned by the service before the player has answered.
- Input is validated in the service.

## Contracts

- External API: `openapi.yaml`
- Internal RPC view: `internal.proto`
- Schema: `sql/game_ddl.sql`
- Cloud deployment view: `k8s/spacefractions-deployment.yaml`
- Traceability: `traceability_matrix.csv`
