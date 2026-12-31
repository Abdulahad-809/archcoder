"use strict";

const crypto = require("crypto");
const http = require("http");
const path = require("path");
const express = require("express");

const { GameComponent } = require("../components/game/GameComponent");
const { QuestionComponent, shuffle } = require("../components/question/QuestionComponent");
const { UserComponent } = require("../components/user/UserComponent");
const { AdminComponent } = require("../components/admin/AdminComponent");

const UI_DIR = path.join(__dirname, "..", "..", "ui");

function createApi(storage, { token }) {
  const questionComponent = new QuestionComponent(storage);
  const userComponent = new UserComponent(storage);
  const gameComponent = new GameComponent(storage, questionComponent, userComponent);
  const adminComponent = new AdminComponent(storage, questionComponent);

  const app = express();
  app.disable("x-powered-by");
  app.use(express.json({ limit: "1mb" }));
  app.use(express.static(UI_DIR));

  app.get("/health", (req, res) => res.json({ ok: true }));

  const api = express.Router();
  api.use((req, res, next) => {
    if (req.get("authorization") !== `Bearer ${token}`) {
      return res.status(401).json({ error: "Unauthorized" });
    }
    next();
  });

  api.get("/play", wrap(async (req, res) => {
    const game = await gameComponent.startGame();
    res.json({ gameId: game.id, question: questionDto(game, req) });
  }));

  api.post("/games/:gameId/answer", wrap(async (req, res) => {
    const result = await gameComponent.submitAnswer(req.params.gameId, req.body && req.body.answer);
    const game = gameComponent.getGame(req.params.gameId);
    const payload = {
      correct: result.correct,
      correctAnswer: result.correctAnswer,
      explanation: result.explanation,
      points: result.points,
      score: game.score,
      correctCount: game.correctCount,
      total: game.total,
      questionNumber: result.questionNumber,
      gameOver: result.gameOver,
      nextQuestion: result.gameOver ? null : questionDto(game, req),
    };
    res.json(payload);
  }));

  api.post("/games/:gameId/pause", wrap(async (req, res) => {
    const state = await gameComponent.pause(req.params.gameId);
    res.json({ state });
  }));

  api.post("/games/:gameId/resume", wrap(async (req, res) => {
    const state = await gameComponent.resume(req.params.gameId);
    res.json({ state });
  }));

  api.post("/games/:gameId/quit", wrap(async (req, res) => {
    await gameComponent.quit(req.params.gameId);
    res.json({ ok: true });
  }));

  api.get("/games/:gameId/score", wrap(async (req, res) => {
    const game = gameComponent.getGame(req.params.gameId);
    res.json({
      gameId: game.id,
      score: await gameComponent.score(req.params.gameId),
      correctCount: game.correctCount,
      total: game.total,
    });
  }));

  api.get("/score-history", wrap(async (req, res) => {
    res.json({ games: await gameComponent.history() });
  }));

  api.get("/help", (req, res) => {
    res.json(helpContent());
  });

  api.post("/admin/password", wrap(async (req, res) => {
    const result = await adminComponent.unlock(req.body && req.body.password);
    res.json({ ok: true, created: result.created });
  }));

  api.get("/questions", wrap(async (req, res) => {
    await adminComponent.verifyPassword(adminPassword(req));
    const questions = await questionComponent.listQuestions();
    res.json({ questions: questions.map((q) => q.toJSON()) });
  }));

  api.put("/questions", wrap(async (req, res) => {
    const questions = req.body && req.body.questions;
    const count = await adminComponent.updateQuestions(adminPassword(req), questions);
    res.json({ ok: true, updated: count });
  }));

  app.use("/", api);

  // JSON 404 for unknown API paths, then the generic error handler.
  app.use((req, res) => res.status(404).json({ error: "Not found" }));
  // eslint-disable-next-line no-unused-vars
  app.use((error, req, res, next) => {
    const status = error.status || 500;
    if (status >= 500) console.error(error);
    res.status(status).json({ error: error.message || "Server error" });
  });

  return app;
}

function wrap(handler) {
  return (req, res, next) => Promise.resolve(handler(req, res, next)).catch(next);
}

function adminPassword(req) {
  const value = req.get("x-admin-password");
  if (!value) throw Object.assign(new Error("Administrator password required"), { status: 401 });
  return value;
}

function questionDto(game, req) {
  const question = game.currentQuestion();
  const smoke = req.get("x-smoke") === "1";
  const dto = {
    id: question.id,
    prompt: question.getPrompt(),
    visual: question.visual,
    options: shuffle(question.getOptions()),
    questionNumber: game.currentIndex + 1,
    total: game.total,
    round: game.round,
  };
  // Only the smoke run (hidden test window) may see answers before answering.
  if (smoke) {
    dto.correct = question.correct;
    dto.explanation = question.explanation;
  }
  return dto;
}

function helpContent() {
  return {
    title: "Mission briefing",
    intro: "Solve fraction challenges to guide your rocket safely home.",
    controls: [
      "Click an answer or press Tab and Enter to choose it.",
      "Press P to pause the mission, and Esc to close menus.",
      "Use the buttons on each screen to move around.",
    ],
    tips: [
      "A fraction is parts of a whole: the bottom number is the total parts.",
      "To add or subtract fractions, make the bottom numbers the same first.",
      "To multiply, multiply the tops and bottoms. To divide, keep, change, flip.",
    ],
  };
}

async function startApi(storage) {
  const token = crypto.randomBytes(32).toString("hex");
  const app = createApi(storage, { token });
  const server = http.createServer(app);
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const port = server.address().port;
  return {
    port,
    token,
    close: () =>
      new Promise((resolve) => {
        server.closeAllConnections?.();
        server.close(resolve);
      }),
  };
}

module.exports = { createApi, startApi };
