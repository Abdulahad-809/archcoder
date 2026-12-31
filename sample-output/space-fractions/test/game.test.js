"use strict";

const test = require("node:test");
const assert = require("node:assert");
const { Game, State } = require("../src/components/game/Game");
const { Question } = require("../src/components/question/Question");

function sampleQuestions() {
  return [
    new Question({ id: "q1", prompt: "1/2 + 1/2", options: ["1", "1/2", "2", "1/4"], correct: "1", explanation: "one whole" }),
    new Question({ id: "q2", prompt: "1/4 + 1/4", options: ["1/2", "1/8", "2/8", "3/4"], correct: "1/2", explanation: "two quarters" }),
  ];
}

test("FR-1 Play Game starts a new game in the Playing state", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  assert.strictEqual(game.state, null);
  game.play();
  assert.strictEqual(game.state, State.PLAYING);
});

test("Game transitions Playing -> Paused -> Playing -> GameOver", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.pause();
  assert.strictEqual(game.state, State.PAUSED);
  game.resume();
  assert.strictEqual(game.state, State.PLAYING);
  game.gameOver();
  assert.strictEqual(game.state, State.GAMEOVER);
});

test("Game forbids pause from Paused and GameOver", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.pause();
  assert.throws(() => game.pause(), /Cannot pause from Paused/);
  game.resume();
  game.gameOver();
  assert.throws(() => game.pause(), /Cannot pause from GameOver/);
});

test("Game forbids resume from Playing and GameOver", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  assert.throws(() => game.resume(), /Cannot resume from Playing/);
  game.gameOver();
  assert.throws(() => game.resume(), /Cannot resume from GameOver/);
});

test("Game forbids gameOver from Paused", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.pause();
  assert.throws(() => game.gameOver(), /Cannot end the game from Paused/);
});

test("Game forbids play while Playing or Paused", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  assert.throws(() => game.play(), /Cannot play while the game is Playing/);
  game.pause();
  assert.throws(() => game.play(), /Cannot play while the game is Paused/);
});

test("Game forbids answering while Paused", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.pause();
  assert.throws(() => game.submitAnswer("1"), /Cannot answer while the game is Paused/);
});

test("submitAnswer scores 100 for a correct answer and 0 for a wrong one", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  const first = game.submitAnswer("1");
  assert.strictEqual(first.correct, true);
  assert.strictEqual(first.points, 100);
  assert.strictEqual(game.score, 100);
  assert.strictEqual(game.correctCount, 1);
  const second = game.submitAnswer("3/4"); // wrong for q2
  assert.strictEqual(second.correct, false);
  assert.strictEqual(game.score, 100);
  assert.strictEqual(game.correctCount, 1);
});

test("Answering the last question transitions to GameOver", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.submitAnswer("1");
  const result = game.submitAnswer("1/2");
  assert.strictEqual(result.gameOver, true);
  assert.strictEqual(game.state, State.GAMEOVER);
});

test("View Score returns the accumulated score", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.submitAnswer("1");
  assert.strictEqual(game.viewScore(), 100);
});

test("Game can be replayed after GameOver", () => {
  const game = new Game("g1", sampleQuestions(), 1);
  game.play();
  game.submitAnswer("1");
  game.submitAnswer("1/2");
  assert.strictEqual(game.state, State.GAMEOVER);
  game.play();
  assert.strictEqual(game.state, State.PLAYING);
  assert.strictEqual(game.score, 0);
  assert.strictEqual(game.currentIndex, 0);
});
