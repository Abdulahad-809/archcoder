"use strict";

const test = require("node:test");
const assert = require("node:assert");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { JsonStorage } = require("../src/storage/JsonStorage");
const { QuestionComponent } = require("../src/components/question/QuestionComponent");

function makeComponent() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "space-rounds-"));
  return { dir, component: new QuestionComponent(new JsonStorage(dir)) };
}

test("Rounds rise in difficulty: 1 easy, 2 medium, 3 hard", async (t) => {
  const { dir, component } = makeComponent();
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const round1 = await component.getRound(1);
  const round2 = await component.getRound(2);
  const round3 = await component.getRound(3);
  assert.ok(round1.every((q) => q.difficulty === 1));
  assert.ok(round2.every((q) => q.difficulty === 2));
  assert.ok(round3.every((q) => q.difficulty === 3));
});

test("The first three rounds are new selections with no repeated questions", async (t) => {
  const { dir, component } = makeComponent();
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const ids = (round) => round.map((q) => q.id);
  const seen = new Set([...ids(await component.getRound(1)), ...ids(await component.getRound(2)), ...ids(await component.getRound(3))]);
  assert.strictEqual(seen.size, 24);
});

test("A mixed round avoids the questions shown in the previous round", async (t) => {
  const { dir, component } = makeComponent();
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  await component.getRound(1);
  await component.getRound(2);
  const round3 = await component.getRound(3);
  const round4 = await component.getRound(4);
  const round3Ids = new Set(round3.map((q) => q.id));
  assert.strictEqual(round4.some((q) => round3Ids.has(q.id)), false);
});

test("An updated question appears in the next round (Update Questions result)", async (t) => {
  const { dir, component } = makeComponent();
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  const all = await component.listQuestions();
  const edited = all.map((q) => (q.id === all[8].id ? { ...q, prompt: "Updated medium question" } : q));
  await component.updateQuestions(edited);
  const round2 = await component.getRound(2);
  assert.ok(round2.some((q) => q.prompt === "Updated medium question"));
});
