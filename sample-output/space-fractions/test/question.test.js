"use strict";

const test = require("node:test");
const assert = require("node:assert");
const { Question } = require("../src/components/question/Question");
const { QUESTION_BANK } = require("../src/components/question/questionBank");

test("getPrompt returns the question prompt", () => {
  const q = new Question({ id: "q1", prompt: "1/2 + 1/2", options: ["1", "1/2"], correct: "1" });
  assert.strictEqual(q.getPrompt(), "1/2 + 1/2");
});

test("getOptions returns a copy of the options", () => {
  const q = new Question({ id: "q1", prompt: "p", options: ["a", "b"], correct: "a" });
  const options = q.getOptions();
  options.push("c");
  assert.deepStrictEqual(q.getOptions(), ["a", "b"]);
});

test("checkAnswer compares the submitted option with the correct one", () => {
  const q = new Question({ id: "q1", prompt: "p", options: ["1/2", "1/3"], correct: "1/2" });
  assert.strictEqual(q.checkAnswer("1/2"), true);
  assert.strictEqual(q.checkAnswer(" 1/2 "), true);
  assert.strictEqual(q.checkAnswer("1/3"), false);
});

test("update changes fields and re-validates the question", () => {
  const q = new Question({ id: "q1", prompt: "old", options: ["a", "b"], correct: "a" });
  q.update({ prompt: "new", correct: "b" });
  assert.strictEqual(q.getPrompt(), "new");
  assert.strictEqual(q.checkAnswer("b"), true);
  assert.throws(() => q.update({ correct: "not-an-option" }), /correct answer must be one of the options/);
});

test("ASR-1 question bank has 24 valid questions in three difficulties", () => {
  assert.strictEqual(QUESTION_BANK.length, 24);
  const byDifficulty = { 1: 0, 2: 0, 3: 0 };
  QUESTION_BANK.forEach((data) => {
    const q = new Question(data);
    byDifficulty[q.difficulty] += 1;
    assert.ok(q.options.includes(q.correct));
    assert.strictEqual(new Set(q.options).size, q.options.length);
  });
  assert.deepStrictEqual(byDifficulty, { 1: 8, 2: 8, 3: 8 });
});

test("Question validation rejects duplicate or missing options", () => {
  assert.throws(() => new Question({ id: "x", prompt: "p", options: ["a", "a"], correct: "a" }), /duplicate options/);
  assert.throws(() => new Question({ id: "x", prompt: "p", options: ["a"], correct: "a" }), /at least two options/);
  assert.throws(() => new Question({ id: "x", prompt: "", options: ["a", "b"], correct: "a" }), /needs a prompt/);
});
