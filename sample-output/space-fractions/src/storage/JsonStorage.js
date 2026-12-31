"use strict";

const fs = require("fs/promises");
const path = require("path");
const { StorageInterface } = require("./StorageInterface");

/** Local, dependency-free persistence in app.getPath("userData")/data. */
class JsonStorage extends StorageInterface {
  constructor(dir) {
    super();
    this.dir = dir;
  }

  async init() {
    await fs.mkdir(this.dir, { recursive: true });
  }

  async getQuestions() {
    const data = await this.#read("questions", { questions: [] });
    return Array.isArray(data.questions) ? data.questions : [];
  }

  async saveQuestions(questions) {
    await this.#write("questions", { questions });
  }

  async saveGame(gameState) {
    const data = await this.#read("games", { games: [] });
    const games = data.games.filter((g) => g.id !== gameState.id);
    games.push({ id: gameState.id, gameState, savedAt: Date.now() });
    await this.#write("games", { games });
  }

  async listGames() {
    const data = await this.#read("games", { games: [] });
    return data.games;
  }

  async getGame(id) {
    const data = await this.#read("games", { games: [] });
    const row = data.games.find((g) => g.id === id);
    return row ? row.gameState : null;
  }

  async getAdmin() {
    return this.#read("admin", { passwordHash: null });
  }

  async saveAdmin(admin) {
    await this.#write("admin", admin);
  }

  #file(name) {
    return path.join(this.dir, `${name}.json`);
  }

  async #read(name, fallback) {
    try {
      return JSON.parse(await fs.readFile(this.#file(name), "utf8"));
    } catch (error) {
      if (error.code === "ENOENT") return fallback;
      throw error;
    }
  }

  async #write(name, value) {
    await this.init();
    await fs.writeFile(this.#file(name), JSON.stringify(value, null, 2), "utf8");
  }
}

module.exports = { JsonStorage };
