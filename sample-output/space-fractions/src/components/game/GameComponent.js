"use strict";

const crypto = require("crypto");
const { Game, State } = require("./Game");

class NotFoundError extends Error {
  constructor(message) {
    super(message);
    this.status = 404;
  }
}

class GameComponent {
  constructor(storage, questionComponent, userComponent) {
    this.storage = storage;
    this.questionComponent = questionComponent;
    this.userComponent = userComponent;
    this.games = new Map();
  }

  /** Use case: Play Game. Starts a new round in the Playing state. */
  async startGame() {
    const history = await this.storage.listGames();
    const round = history.length + 1;
    const questions = await this.questionComponent.getRound(round);
    const game = new Game(crypto.randomUUID(), questions, round);
    const user = this.userComponent.getUser();
    user.playGame(game);
    this.games.set(game.id, game);
    return game;
  }

  getGame(id) {
    const game = this.games.get(id);
    if (!game) throw new NotFoundError("Game not found");
    return game;
  }

  async submitAnswer(id, answer) {
    const game = this.getGame(id);
    if (typeof answer !== "string" || !answer.trim()) {
      throw Object.assign(new Error("answer is required"), { status: 400 });
    }
    let result;
    try {
      result = game.submitAnswer(answer);
    } catch (error) {
      if (!error.status) error.status = 400;
      throw error;
    }
    if (game.state === State.GAMEOVER) {
      await this.storage.saveGame(game.toJSON());
    }
    return result;
  }

  async pause(id) {
    try {
      return this.getGame(id).pause();
    } catch (error) {
      if (!error.status) error.status = 400;
      throw error;
    }
  }

  async resume(id) {
    try {
      return this.getGame(id).resume();
    } catch (error) {
      if (!error.status) error.status = 400;
      throw error;
    }
  }

  /** Leaves the round without recording it as a completed mission. */
  async quit(id) {
    const game = this.getGame(id);
    if (game.state === State.PAUSED) game.resume();
    this.games.delete(id);
  }

  /** Use case: View Score for the current game. */
  async score(id) {
    return this.getGame(id).viewScore();
  }

  /** Use case: View Score history. */
  async history() {
    const rows = await this.storage.listGames();
    return rows
      .map((row) => ({
        gameId: row.id,
        score: row.gameState.score,
        correctCount: row.gameState.correctCount,
        total: row.gameState.total,
        savedAt: row.savedAt || Date.now(),
      }))
      .sort((a, b) => b.savedAt - a.savedAt);
  }
}

module.exports = { GameComponent, NotFoundError };
