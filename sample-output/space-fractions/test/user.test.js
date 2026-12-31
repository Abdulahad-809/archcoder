"use strict";

const test = require("node:test");
const assert = require("node:assert");
const { User } = require("../src/components/user/User");
const { Game } = require("../src/components/game/Game");
const { Question } = require("../src/components/question/Question");

function game() {
  return new Game(
    "g1",
    [new Question({ id: "q1", prompt: "p", options: ["a", "b"], correct: "a" })],
    1,
  );
}

test("User playGame starts the game (Play Game)", () => {
  const user = new User();
  const g = game();
  user.playGame(g);
  assert.strictEqual(g.state, "Playing");
});

test("User viewScore returns the game score (View Score)", () => {
  const user = new User();
  const g = game();
  user.playGame(g);
  g.submitAnswer("a");
  assert.strictEqual(user.viewScore(g), 100);
});

test("User submitAnswer forwards an answer to the game", () => {
  const user = new User();
  const g = game();
  user.playGame(g);
  const result = user.submitAnswer(g, "b");
  assert.strictEqual(result.correct, false);
});
