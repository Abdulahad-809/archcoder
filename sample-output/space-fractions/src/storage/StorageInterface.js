"use strict";

/**
 * Persistence boundary shared by JsonStorage (default) and PostgresStorage.
 * Each concrete backend overrides every method below; the base class only
 * documents the shape of the storage API.
 */
class StorageInterface {
  async getQuestions() {
    return [];
  }

  async saveQuestions() {}

  async saveGame() {}

  async listGames() {
    return [];
  }

  async getGame() {
    return null;
  }

  async getAdmin() {
    return { passwordHash: null };
  }

  async saveAdmin() {}
}

module.exports = { StorageInterface };
