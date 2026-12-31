# Space Fractions

Space Fractions is a desktop learning game for sixth-grade fraction practice. It
has an animated launch scene, a mission-control menu, eight-question rounds with
shuffled answers and explanations, a pause overlay, an ending scene with
feedback, a score log, help and a password-protected administrator area for
editing questions.

## Requirements

- Node.js 18 or newer (built and tested on Node 22)
- npm
- Windows, macOS or Linux

## Install

```bash
npm install
```

If the Electron download is slow, point npm at a mirror first:

```bash
# Windows (PowerShell)
$env:ELECTRON_MIRROR="https://npmmirror.com/mirrors/electron/"
npm install
```

## Start

```bash
npm start
```

This opens the desktop window. No browser, database server or cloud account is
needed. The application starts a small local service on `127.0.0.1` on a
random port, protects it with a random per-start token, and stores data under
the operating system's per-user application data folder.

## Test

```bash
npm test
```

Runs the unit and HTTP API tests without Electron.

## Smoke check

```bash
npm run smoke
```

Starts the real application with a hidden window and temporary data, then walks
through the main activity like a person: a wrong answer, a pause, a full round,
a second round, the score log, help and the administrator editor. It measures
every screen with the layout audit and exits 0 on success or 1 on any layout,
text or page error.

## Package a Windows program

```bash
npm run package
```

Builds `dist/SpaceFractions-win32-x64/` with `@electron/packager`.

## Optional PostgreSQL persistence

The default storage is local JSON. To use PostgreSQL instead, start with:

```bash
SPACE_FRACTIONS_STORAGE=postgres SPACE_FRACTIONS_DATABASE_URL=postgres://user:pass@host/db npm start
```

The schema is in `sql/game_ddl.sql`.

## Controls

- Click an answer, or press **Tab** to move and **Enter** to choose.
- Press **P** during a question to pause.
- Press **Escape** to close an overlay or return to the menu.
