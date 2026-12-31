"use strict";

const { StorageInterface } = require("./StorageInterface");

/**
 * Real PostgreSQL persistence, selected with SPACE_FRACTIONS_STORAGE=postgres
 * and SPACE_FRACTIONS_DATABASE_URL. The desktop default remains JsonStorage,
 * so the application never needs a database server to start.
 */
class PostgresStorage extends StorageInterface {
  constructor(connectionString) {
    super();
    if (!connectionString) {
      throw new Error("SPACE_FRACTIONS_DATABASE_URL is required for postgres storage");
    }
    this.connectionString = connectionString;
    this.client = null;
  }

  async #db() {
    if (!this.client) {
      const { Client } = require("pg");
      this.client = new Client({ connectionString: this.connectionString });
      await this.client.connect();
      await this.#ensureSchema();
    }
    return this.client;
  }

  async #ensureSchema() {
    await this.client.query(`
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
    `);
  }

  async getQuestions() {
    const db = await this.#db();
    const result = await db.query("SELECT * FROM questions ORDER BY difficulty, id");
    return result.rows.map((r) => ({
      id: r.id,
      prompt: r.prompt,
      options: r.options,
      correct: r.correct,
      explanation: r.explanation,
      visual: r.visual,
      difficulty: r.difficulty,
    }));
  }

  async saveQuestions(questions) {
    const db = await this.#db();
    await db.query("BEGIN");
    try {
      await db.query("DELETE FROM questions");
      for (const q of questions) {
        await db.query(
          `INSERT INTO questions (id, prompt, options, correct, explanation, visual, difficulty)
           VALUES ($1, $2, $3, $4, $5, $6, $7)`,
          [q.id, q.prompt, JSON.stringify(q.options), q.correct, q.explanation, q.visual || null, q.difficulty],
        );
      }
      await db.query("COMMIT");
    } catch (error) {
      await db.query("ROLLBACK");
      throw error;
    }
  }

  async saveGame(gameState) {
    const db = await this.#db();
    await db.query(
      `INSERT INTO games (id, game_state, saved_at)
       VALUES ($1, $2, now())
       ON CONFLICT (id) DO UPDATE SET game_state = EXCLUDED.game_state, saved_at = now()`,
      [gameState.id, JSON.stringify(gameState)],
    );
  }

  async listGames() {
    const db = await this.#db();
    const result = await db.query("SELECT id, game_state, saved_at FROM games ORDER BY saved_at DESC");
    return result.rows.map((r) => ({
      id: r.id,
      gameState: r.game_state,
      savedAt: new Date(r.saved_at).getTime(),
    }));
  }

  async getGame(id) {
    const db = await this.#db();
    const result = await db.query("SELECT game_state FROM games WHERE id = $1", [id]);
    return result.rows.length ? result.rows[0].game_state : null;
  }

  async getAdmin() {
    const db = await this.#db();
    const result = await db.query("SELECT password_hash FROM admins WHERE username = 'admin'");
    return { passwordHash: result.rows.length ? result.rows[0].password_hash : null };
  }

  async saveAdmin(admin) {
    const db = await this.#db();
    await db.query(
      `INSERT INTO admins (id, username, password_hash, updated_at)
       VALUES ('admin', 'admin', $1, now())
       ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash, updated_at = now()`,
      [admin.passwordHash],
    );
  }
}

module.exports = { PostgresStorage };
