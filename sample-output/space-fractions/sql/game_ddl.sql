-- Space Fractions schema. The desktop build defaults to local JSON files,
-- but this schema is used when SPACE_FRACTIONS_STORAGE=postgres.

CREATE TABLE IF NOT EXISTS games (
  id TEXT PRIMARY KEY,
  game_state JSONB NOT NULL,
  saved_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY,
  prompt TEXT NOT NULL,
  options JSONB NOT NULL,
  correct TEXT NOT NULL,
  explanation TEXT NOT NULL DEFAULT '',
  visual JSONB,
  difficulty INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS admins (
  id TEXT PRIMARY KEY,
  username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
