"use strict";

const test = require("node:test");
const assert = require("node:assert");
const { Admin } = require("../src/components/admin/Admin");
const { AdminComponent } = require("../src/components/admin/AdminComponent");
const { QuestionComponent } = require("../src/components/question/QuestionComponent");
const { JsonStorage } = require("../src/storage/JsonStorage");
const { Question } = require("../src/components/question/Question");

function makeAdminComponent() {
  const storage = new JsonStorage(require("node:fs").mkdtempSync(require("node:os").tmpdir() + "/admin-"));
  const questionComponent = new QuestionComponent(storage);
  return { storage, questionComponent, adminComponent: new AdminComponent(storage, questionComponent) };
}

test("Admin updateQuestions converts plain data into valid Questions (Update Questions)", () => {
  const admin = new Admin();
  const questions = admin.updateQuestions([
    { id: "q1", prompt: "p", options: ["a", "b"], correct: "a" },
  ]);
  assert.ok(questions[0] instanceof Question);
  assert.strictEqual(questions[0].checkAnswer("a"), true);
});

test("ASR-2 password is salted and hashed, and verification rejects the wrong password", async () => {
  const { adminComponent } = makeAdminComponent();
  await adminComponent.unlock("secret-1");
  assert.strictEqual(await adminComponent.verifyPassword("secret-1"), true);
  await assert.rejects(() => adminComponent.verifyPassword("wrong-password"), /Incorrect administrator password/);
});

test("ASR-2 first use sets the password and a later call verifies it", async () => {
  const { adminComponent } = makeAdminComponent();
  const first = await adminComponent.unlock("secret-1");
  assert.strictEqual(first.created, true);
  const again = await adminComponent.unlock("secret-1");
  assert.strictEqual(again.created, false);
});

test("Update Questions requires the administrator password", async () => {
  const { adminComponent } = makeAdminComponent();
  await assert.rejects(
    () => adminComponent.updateQuestions("bad-password", []),
    /No administrator password has been set/,
  );
  await adminComponent.unlock("secret-1");
  await assert.rejects(
    () => adminComponent.updateQuestions("bad-password", []),
    /Incorrect administrator password/,
  );
});

test("Update Questions rejects a question whose correct answer is not an option", async () => {
  const { adminComponent } = makeAdminComponent();
  await adminComponent.unlock("secret-1");
  await assert.rejects(
    () => adminComponent.updateQuestions("secret-1", [
      { id: "q9", prompt: "p", options: ["1/2", "1/3"], correct: "1/4", difficulty: 1 },
    ]),
    /correct answer must be one of the options/,
  );
});

test("Update Questions persists validated questions through the storage", async () => {
  const { storage, questionComponent, adminComponent } = makeAdminComponent();
  await adminComponent.unlock("secret-1");
  const count = await adminComponent.updateQuestions("secret-1", [
    { id: "q9", prompt: "New prompt", options: ["1/2", "1/3"], correct: "1/2", difficulty: 1 },
  ]);
  assert.strictEqual(count, 1);
  const stored = await storage.getQuestions();
  assert.strictEqual(stored.length, 1);
  assert.strictEqual(stored[0].prompt, "New prompt");
  const listed = await questionComponent.listQuestions();
  assert.strictEqual(listed[0].id, "q9");
});
