"use strict";

const SMOKE = new URLSearchParams(location.search).get("smoke") === "1";
const $ = (selector) => document.querySelector(selector);

const state = {
  screen: "intro",
  gameId: null,
  phase: "question", // question | feedback | paused
  feedback: null,
  adminPassword: null,
  questions: [],
};

async function api(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  if (SMOKE) headers["X-Smoke"] = "1";
  if (state.adminPassword && (path.startsWith("/questions") || path.startsWith("/admin"))) {
    headers["X-Admin-Password"] = state.adminPassword;
  }
  return window.spaceAPI.request(path, { ...options, headers });
}

function showScreen(name) {
  state.screen = name;
  document.querySelectorAll(".screen").forEach((el) => {
    el.classList.toggle("active", el.dataset.screen === name);
  });
}

function setFeedback(result, correct) {
  const box = $("#feedback");
  box.classList.remove("hidden");
  box.classList.toggle("wrong", !correct);
  $("#feedback-title").textContent = correct ? "Correct!" : "Not quite";
  $("#feedback-text").textContent = result.explanation;
  $("#next-button").textContent = result.gameOver ? "See results" : "Next question";
}

function markOptions(correctAnswer) {
  document.querySelectorAll(".option").forEach((button) => {
    const value = button.dataset.value;
    button.disabled = true;
    if (value === correctAnswer) button.classList.add("correct");
    if (value === state.feedback.chosen) button.classList.add("chosen");
  });
}

function renderQuestion(question) {
  state.phase = "question";
  $("#feedback").classList.add("hidden");
  $("#round-label").textContent = `Round ${question.round}`;
  $("#progress-label").textContent = `Question ${question.questionNumber} of ${question.total}`;
  $("#score-value").textContent = $("#score-value").dataset.score || "0";
  $("#question-title").textContent = `Question ${question.questionNumber}`;
  $("#prompt-text").textContent = question.prompt;
  $("#visual-box").innerHTML = drawVisual(question.visual);
  if (SMOKE) $("#play-screen").dataset.correct = question.correct;

  const options = $("#options");
  options.innerHTML = "";
  question.options.forEach((text) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "option";
    button.dataset.value = text;
    button.textContent = text;
    button.addEventListener("click", () => chooseAnswer(text));
    options.appendChild(button);
  });
  renderDots(question.questionNumber, question.total);
}

function renderDots(current, total) {
  const dots = $("#progress-dots");
  dots.innerHTML = "";
  for (let i = 1; i <= total; i += 1) {
    const dot = document.createElement("span");
    dot.className = "dot" + (i < current ? " done" : i === current ? " current" : "");
    dots.appendChild(dot);
  }
}

async function chooseAnswer(answer) {
  if (state.phase !== "question") return;
  try {
    const result = await api(`/games/${state.gameId}/answer`, {
      method: "POST",
      body: JSON.stringify({ answer }),
    });
    state.feedback = { ...result, chosen: answer };
    state.phase = "feedback";
    $("#score-value").textContent = String(result.score);
    $("#score-value").dataset.score = String(result.score);
    markOptions(result.correctAnswer);
    setFeedback(result, result.correct);
  } catch (error) {
    showError(error.message);
  }
}

async function nextAfterFeedback() {
  if (!state.feedback) return;
  const result = state.feedback;
  if (result.gameOver) {
    showEnding({ correctCount: result.correctCount, total: result.total, score: result.score });
    return;
  }
  renderQuestion(result.nextQuestion);
  state.feedback = null;
}

async function startGame() {
  try {
    const data = await api("/play");
    state.gameId = data.gameId;
    state.feedback = null;
    showScreen("play");
    renderQuestion(data.question);
  } catch (error) {
    showError(error.message);
  }
}

async function pauseGame() {
  if (!state.gameId) return;
  try {
    await api(`/games/${state.gameId}/pause`, { method: "POST" });
    state.phase = "paused";
    $("#pause-overlay").classList.remove("hidden");
  } catch (error) {
    showError(error.message);
  }
}

async function resumeGame() {
  try {
    await api(`/games/${state.gameId}/resume`, { method: "POST" });
    state.phase = state.feedback ? "feedback" : "question";
    $("#pause-overlay").classList.add("hidden");
  } catch (error) {
    showError(error.message);
  }
}

async function quitGame() {
  try {
    if (state.gameId) await api(`/games/${state.gameId}/quit`, { method: "POST" });
  } catch {
    // The round is already gone; returning to the menu is enough.
  }
  state.gameId = null;
  state.feedback = null;
  $("#pause-overlay").classList.add("hidden");
  showScreen("menu");
}

function showEnding(endGame) {
  showScreen("ending");
  const correct = endGame.correctCount;
  const total = endGame.total;
  const score = endGame.score;
  $("#ending-score").textContent = `${score} / ${total * 100}`;
  $("#stars-award").textContent = awardStars(correct, total);
  $("#ending-message").textContent = endingMessage(correct, total);
  $("#score-value").textContent = "0";
  $("#score-value").dataset.score = "0";
  state.gameId = null;
  state.feedback = null;
}

function awardStars(correct, total) {
  if (correct === total) return "⭐⭐⭐";
  if (correct >= Math.ceil(total * 0.6)) return "⭐⭐";
  if (correct >= 1) return "⭐";
  return "Keep going!";
}

function endingMessage(correct, total) {
  if (correct === total) return "A perfect flight. The control room is very proud.";
  if (correct >= Math.ceil(total * 0.6)) return "Strong flying! Review the missed questions and go again.";
  if (correct >= 1) return "You made it home. A little more practice will make it smooth.";
  return "Every pilot starts somewhere. Try the first mission again.";
}

async function viewScore() {
  try {
    const data = await api("/score-history");
    const list = $("#score-list");
    list.innerHTML = "";
    if (!data.games.length) {
      const item = document.createElement("li");
      item.className = "empty-note";
      item.textContent = "No completed missions yet. Go play one!";
      list.appendChild(item);
    }
    data.games.forEach((game) => {
      const item = document.createElement("li");
      item.className = "score-row";
      item.innerHTML = "";
      const date = document.createElement("span");
      date.className = "date";
      date.textContent = new Date(game.savedAt).toLocaleString();
      const points = document.createElement("span");
      points.className = "points";
      points.textContent = `${game.score} points`;
      const ratio = document.createElement("span");
      ratio.textContent = `${game.correctCount}/${game.total} correct`;
      item.append(date, points, ratio);
      list.appendChild(item);
    });
    showScreen("score");
  } catch (error) {
    showError(error.message);
  }
}

async function viewHelp() {
  try {
    const help = await api("/help");
    $("#help-title").textContent = help.title;
    const content = $("#help-content");
    content.innerHTML = "";
    const intro = document.createElement("p");
    intro.textContent = help.intro;
    content.appendChild(intro);
    const controls = document.createElement("ul");
    help.controls.forEach((text) => {
      const li = document.createElement("li");
      li.textContent = text;
      controls.appendChild(li);
    });
    content.appendChild(controls);
    const tips = document.createElement("ul");
    help.tips.forEach((text) => {
      const li = document.createElement("li");
      li.textContent = text;
      tips.appendChild(li);
    });
    content.appendChild(tips);
    showScreen("help");
  } catch (error) {
    showError(error.message);
  }
}

async function openAdmin() {
  showScreen("admin");
  $("#admin-password-view").classList.remove("hidden");
  $("#admin-editor").classList.add("hidden");
  $("#admin-password").value = "";
}

async function submitAdminPassword(event) {
  event.preventDefault();
  const password = $("#admin-password").value;
  try {
    const result = await api("/admin/password", {
      method: "POST",
      body: JSON.stringify({ password }),
    });
    state.adminPassword = password;
    $("#admin-password-view").classList.add("hidden");
    await loadEditor();
  } catch (error) {
    showError(error.message);
  }
}

async function loadEditor() {
  try {
    const data = await api("/questions");
    state.questions = data.questions;
    const list = $("#editor-list");
    list.innerHTML = "";
    state.questions.forEach((question, index) => {
      const row = document.createElement("div");
      row.className = "editor-row";
      row.dataset.index = String(index);
      const prompt = document.createElement("input");
      prompt.dataset.testid = index === 0 ? "admin-prompt" : "";
      prompt.value = question.prompt;
      prompt.setAttribute("aria-label", `Prompt for question ${index + 1}`);
      const options = document.createElement("input");
      options.value = question.options.join(" | ");
      options.setAttribute("aria-label", `Options for question ${index + 1}`);
      const correct = document.createElement("input");
      correct.value = question.correct;
      correct.setAttribute("aria-label", `Correct answer for question ${index + 1}`);
      row.append(prompt, options, correct);
      list.appendChild(row);
    });
    $("#admin-editor").classList.remove("hidden");
  } catch (error) {
    showError(error.message);
  }
}

async function saveQuestions() {
  try {
    $("#admin-saved").classList.add("hidden");
    const questions = state.questions.map((question, index) => {
      const inputs = document.querySelectorAll(`.editor-row[data-index="${index}"] input`);
      return {
        ...question,
        prompt: inputs[0].value,
        options: inputs[1].value.split("|").map((s) => s.trim()).filter(Boolean),
        correct: inputs[2].value.trim(),
      };
    });
    await api("/questions", {
      method: "PUT",
      body: JSON.stringify({ questions }),
    });
    $("#admin-saved").classList.remove("hidden");
  } catch (error) {
    showError(error.message);
  }
}

function showError(message) {
  // A small, honest error surface without replacing the whole scene.
  const el = $("#error-note") || document.createElement("div");
  el.id = "error-note";
  el.textContent = message;
  if (!el.parentElement) document.body.appendChild(el);
  clearTimeout(showError.timer);
  showError.timer = setTimeout(() => el.remove(), 4000);
}

function drawVisual(visual) {
  if (!visual) return "";
  if (visual.kind === "bar") return barSvg(visual.parts, visual.shaded);
  if (visual.kind === "numberline") return numberlineSvg();
  if (visual.kind === "op") return opSvg(visual);
  return pieSvg(visual.parts, visual.shaded);
}

function pieSvg(parts, shaded) {
  const radius = 25;
  const circumference = 2 * Math.PI * radius;
  const arc = circumference / parts;
  let slices = "";
  for (let i = 0; i < parts; i += 1) {
    if (i >= shaded) break;
    slices += `<circle cx="60" cy="60" r="${radius}" fill="none" stroke="#ffcf5c" stroke-width="50"
      stroke-dasharray="${Math.max(arc - 0.5, 0.1)} ${circumference - arc + 0.5}"
      stroke-dashoffset="${-(i * arc)}" transform="rotate(-90 60 60)" />`;
  }
  return `<svg viewBox="0 0 120 120" width="260" height="260" role="img" aria-label="${shaded} of ${parts} parts shaded">
    <circle cx="60" cy="60" r="50" fill="#101a3c" stroke="#5a6b9a" stroke-width="3" />${slices}</svg>`;
}

function barSvg(parts, shaded) {
  const cells = [];
  const width = 260 / parts;
  for (let i = 0; i < parts; i += 1) {
    cells.push(`<rect x="${4 + i * width}" y="14" width="${width - 6}" height="72"
      fill="${i < shaded ? "#ffcf5c" : "#101a3c"}" stroke="#5a6b9a" stroke-width="3" rx="6" />`);
  }
  return `<svg viewBox="0 0 264 100" width="264" height="100" role="img" aria-label="${shaded} of ${parts} parts shaded">
    <rect x="2" y="12" width="260" height="76" fill="#101a3c" stroke="#5a6b9a" stroke-width="3" rx="6" />${cells.join("")}</svg>`;
}

function numberlineSvg() {
  const ticks = [
    { x: 20, label: "0" },
    { x: 150, label: "1/2" },
    { x: 280, label: "1" },
  ];
  const marks = ticks
    .map((t) => `<line x1="${t.x}" y1="64" x2="${t.x}" y2="76" stroke="#eef2ff" stroke-width="3"/>
      <text x="${t.x}" y="102" text-anchor="middle" font-size="22" fill="#aeb9dd">${t.label}</text>`)
    .join("");
  return `<svg viewBox="0 0 300 120" width="300" height="120" role="img" aria-label="Number line from 0 to 1">
    <line x1="20" y1="70" x2="280" y2="70" stroke="#5a6b9a" stroke-width="4" />${marks}</svg>`;
}

function opSvg(visual) {
  const operator = { "+": "+", "−": "−", "×": "×", "÷": "÷" }[visual.op] || visual.op;
  return `<svg viewBox="0 0 300 120" width="300" height="120" role="img" aria-label="${visual.left.num}/${visual.left.den} ${operator} ${visual.right.num}/${visual.right.den}">
    ${fractionBar(visual.left, 0)}
    <text x="150" y="66" text-anchor="middle" font-size="46" fill="#ffcf5c">${operator}</text>
    ${fractionBar(visual.right, 170)}
  </svg>`;
}

function fractionBar(fraction, x) {
  const width = 110;
  const cell = width / fraction.den;
  const cells = [];
  for (let i = 0; i < fraction.den; i += 1) {
    cells.push(`<rect x="${x + i * cell + 3}" y="16" width="${cell - 6}" height="58"
      fill="${i < fraction.num ? "#ffcf5c" : "#101a3c"}" stroke="#5a6b9a" stroke-width="2" rx="4" />`);
  }
  const label = `<text x="${x + width / 2}" y="106" text-anchor="middle" font-size="22" fill="#eef2ff">${fraction.num}/${fraction.den}</text>`;
  return cells.join("") + label;
}

function drawStars() {
  const svg = document.querySelector(".stars");
  const points = [];
  for (let i = 0; i < 90; i += 1) {
    const x = Math.random() * 1280;
    const y = Math.random() * 800;
    const r = 0.6 + Math.random() * 1.7;
    points.push(`<circle cx="${x}" cy="${y}" r="${r}" fill="#dbe4ff" opacity="${0.4 + Math.random() * 0.6}" />`);
  }
  svg.innerHTML = points.join("");
}

function wireButtons() {
  $("#start-mission").addEventListener("click", () => showScreen("menu"));
  $('[data-testid="play"]').addEventListener("click", startGame);
  $('[data-testid="score"]').addEventListener("click", viewScore);
  $('[data-testid="help"]').addEventListener("click", viewHelp);
  $('[data-testid="admin"]').addEventListener("click", openAdmin);
  $("#pause-button").addEventListener("click", pauseGame);
  $("#next-button").addEventListener("click", nextAfterFeedback);
  $('[data-testid="resume"]').addEventListener("click", resumeGame);
  $('[data-testid="quit"]').addEventListener("click", quitGame);
  $('[data-testid="play-again"]').addEventListener("click", startGame);
  document.querySelectorAll('[data-testid="back-menu"]').forEach((button) => {
    button.addEventListener("click", () => showScreen("menu"));
  });
  $('[data-testid="menu"]').addEventListener("click", () => showScreen("menu"));
  $("#admin-password-form").addEventListener("submit", submitAdminPassword);
  $('[data-testid="admin-save"]').addEventListener("click", saveQuestions);
}

function wireKeyboard() {
  document.addEventListener("keydown", (event) => {
    if (event.key.toLowerCase() === "p" && state.screen === "play" && state.phase === "question") {
      event.preventDefault();
      pauseGame();
    }
    if (event.key === "Escape") {
      if (!$("#pause-overlay").classList.contains("hidden")) resumeGame();
      else if (state.screen === "admin" || state.screen === "help" || state.screen === "score") showScreen("menu");
    }
  });
}

drawStars();
wireButtons();
wireKeyboard();
