-- Question persistence, referenced by ASR-1 in the traceability matrix.

CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY,
  prompt TEXT NOT NULL,
  options JSONB NOT NULL,
  correct TEXT NOT NULL,
  explanation TEXT NOT NULL DEFAULT '',
  visual JSONB,
  difficulty INTEGER NOT NULL DEFAULT 1
);
