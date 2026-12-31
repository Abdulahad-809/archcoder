"use strict";

class User {
  constructor(id = "local-player", username = "Astronaut") {
    this.id = id;
    this.username = username;
  }

  /** Use case: Play Game. Starts a game on behalf of the player. */
  playGame(game) {
    if (!game || typeof game.play !== "function") {
      throw new Error("A game is required");
    }
    game.play();
  }

  /** Use case: View Score. */
  viewScore(game) {
    if (!game || typeof game.viewScore !== "function") {
      throw new Error("A game is required");
    }
    return game.viewScore();
  }

  /** Sequence diagram: User -> Game "submit answer". */
  submitAnswer(game, answer) {
    if (!game || typeof game.submitAnswer !== "function") {
      throw new Error("A game is required");
    }
    return game.submitAnswer(answer);
  }
}

module.exports = { User };
