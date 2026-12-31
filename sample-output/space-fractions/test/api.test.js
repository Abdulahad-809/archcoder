"use strict";

const test = require("node:test");
const assert = require("node:assert");
const { startTestServer, apiFetch } = require("./helpers");

test("FR-1 GET /play starts a game and never reveals the answer before answering", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const { status, body } = await apiFetch(server.baseUrl, server.token, "/play");
  assert.strictEqual(status, 200);
  assert.ok(body.gameId);
  assert.strictEqual(body.question.questionNumber, 1);
  assert.ok(body.question.options.length >= 2);
  assert.strictEqual(body.question.correct, undefined);
  assert.strictEqual(body.question.explanation, undefined);
});

test("POST answer accepts a wrong input and only then returns the correct answer and explanation", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const started = await apiFetch(server.baseUrl, server.token, "/play");
  const gameId = started.body.gameId;
  const answer = started.body.question.options[0];
  const { status, body } = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/answer`, {
    method: "POST",
    body: JSON.stringify({ answer }),
  });
  assert.strictEqual(status, 200);
  assert.strictEqual(typeof body.correct, "boolean");
  assert.ok(body.correctAnswer);
  assert.ok(body.explanation);
  assert.strictEqual(body.gameOver, false);
  assert.ok(body.nextQuestion);
});

test("POST answer validates that a non-empty answer is present", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const started = await apiFetch(server.baseUrl, server.token, "/play");
  const gameId = started.body.gameId;
  const empty = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/answer`, {
    method: "POST",
    body: JSON.stringify({ answer: "  " }),
  });
  assert.strictEqual(empty.status, 400);
  const missing = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/answer`, {
    method: "POST",
    body: JSON.stringify({}),
  });
  assert.strictEqual(missing.status, 400);
});

test("Game pauses, resumes, and rejects an answer while paused", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const started = await apiFetch(server.baseUrl, server.token, "/play");
  const gameId = started.body.gameId;

  const paused = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/pause`, { method: "POST" });
  assert.deepStrictEqual(paused.body, { state: "Paused" });

  const forbidden = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/answer`, {
    method: "POST",
    body: JSON.stringify({ answer: "1/4" }),
  });
  assert.strictEqual(forbidden.status, 400);

  const resumed = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/resume`, { method: "POST" });
  assert.deepStrictEqual(resumed.body, { state: "Playing" });
});

test("View Score returns the current score and score-history after a completed round", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const started = await apiFetch(server.baseUrl, server.token, "/play");
  const gameId = started.body.gameId;

  let body = started.body;
  while (!body.gameOver) {
    const next = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/answer`, {
      method: "POST",
      body: JSON.stringify({ answer: body.question ? body.question.options[0] : body.nextQuestion.options[0] }),
    });
    body = next.body;
  }

  const score = await apiFetch(server.baseUrl, server.token, `/games/${gameId}/score`);
  assert.strictEqual(score.status, 200);
  assert.ok(score.body.score >= 0);
  assert.strictEqual(score.body.total, 8);

  const history = await apiFetch(server.baseUrl, server.token, "/score-history");
  assert.strictEqual(history.status, 200);
  assert.strictEqual(history.body.games.length, 1);
  assert.strictEqual(history.body.games[0].gameId, gameId);
});

test("View Help returns briefing content", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const { status, body } = await apiFetch(server.baseUrl, server.token, "/help");
  assert.strictEqual(status, 200);
  assert.ok(body.title);
  assert.ok(body.tips.length >= 1);
});

test("Update Questions: first use sets a password, then lists and updates questions", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());

  const locked = await apiFetch(server.baseUrl, server.token, "/questions");
  assert.strictEqual(locked.status, 401);

  const set = await apiFetch(server.baseUrl, server.token, "/admin/password", {
    method: "POST",
    body: JSON.stringify({ password: "secret-1" }),
  });
  assert.strictEqual(set.status, 200);

  const list = await apiFetch(server.baseUrl, server.token, "/questions", {
    headers: { "X-Admin-Password": "secret-1" },
  });
  assert.strictEqual(list.status, 200);
  assert.strictEqual(list.body.questions.length, 24);

  const changed = list.body.questions.map((q) => (q.id === list.body.questions[0].id ? { ...q, prompt: "Updated by test" } : q));
  const update = await apiFetch(server.baseUrl, server.token, "/questions", {
    method: "PUT",
    headers: { "X-Admin-Password": "secret-1" },
    body: JSON.stringify({ questions: changed }),
  });
  assert.strictEqual(update.status, 200);
  assert.strictEqual(update.body.updated, 24);
});

test("ASR-2 API rejects requests without the random per-start token", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const response = await fetch(`${server.baseUrl}/play`);
  assert.strictEqual(response.status, 401);
});

test("NFR-1 a play request answers in well under two seconds", async (t) => {
  const server = await startTestServer();
  t.after(() => server.close());
  const startedAt = Date.now();
  const { status } = await apiFetch(server.baseUrl, server.token, "/play");
  assert.strictEqual(status, 200);
  assert.ok(Date.now() - startedAt < 2000, "GET /play should be fast on the local service");
});
