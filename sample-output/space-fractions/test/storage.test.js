"use strict";

const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { JsonStorage } = require("../src/storage/JsonStorage");

test("ASR-1 JsonStorage persists questions across instances (data durability)", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "space-storage-"));
  const first = new JsonStorage(dir);
  await first.saveQuestions([{ id: "q1", prompt: "p", options: ["a", "b"], correct: "a" }]);

  const second = new JsonStorage(dir);
  const questions = await second.getQuestions();
  assert.strictEqual(questions.length, 1);
  assert.strictEqual(questions[0].prompt, "p");
  fs.rmSync(dir, { recursive: true, force: true });
});

test("ASR-1 JsonStorage persists completed games and can reload them", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "space-storage-"));
  const storage = new JsonStorage(dir);
  await storage.saveGame({ id: "g1", score: 300, correctCount: 3, total: 8, state: "GameOver" });

  const rows = await storage.listGames();
  assert.strictEqual(rows.length, 1);
  assert.strictEqual(rows[0].gameState.score, 300);

  const game = await storage.getGame("g1");
  assert.strictEqual(game.state, "GameOver");
  fs.rmSync(dir, { recursive: true, force: true });
});

test("JsonStorage updates an existing game instead of duplicating it", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "space-storage-"));
  const storage = new JsonStorage(dir);
  await storage.saveGame({ id: "g1", score: 100, state: "GameOver" });
  await storage.saveGame({ id: "g1", score: 200, state: "GameOver" });
  const rows = await storage.listGames();
  assert.strictEqual(rows.length, 1);
  assert.strictEqual(rows[0].gameState.score, 200);
  fs.rmSync(dir, { recursive: true, force: true });
});

test("JsonStorage returns an empty list before anything is saved", async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "space-storage-"));
  const storage = new JsonStorage(dir);
  assert.deepStrictEqual(await storage.getQuestions(), []);
  assert.deepStrictEqual(await storage.listGames(), []);
  fs.rmSync(dir, { recursive: true, force: true });
});
