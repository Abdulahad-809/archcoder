"use strict";

const fs = require("fs");
const path = require("path");
const { app } = require("electron");

const AUDIT_SOURCE = fs.readFileSync(path.join(__dirname, "layout-audit.js"), "utf8");

async function runSmoke(win) {
  const steps = [];
  const problems = [];
  const pageErrors = [];
  let finished = false;

  const timeout = setTimeout(() => finish(1, "timeout"), 58000);

  win.webContents.on("console-message", (...args) => {
    // Electron versions differ; accept both the legacy and the details shape.
    const second = args[1];
    const level = typeof second === "object" ? second.level : second;
    const message = typeof second === "object" ? second.message : args[2];
    const line = typeof second === "object" ? second.lineNumber : args[3];
    const source = typeof second === "object" ? second.sourceId : args[4];
    if (level === 3 || level === "error") {
      pageErrors.push(`console error: ${message} (${source || "unknown"}:${line || "?"})`);
    }
  });
  win.webContents.on("did-fail-load", (event, code, description) => {
    pageErrors.push(`load failed (${code}): ${description}`);
  });
  win.webContents.on("render-process-gone", (event, details) => {
    pageErrors.push(`renderer gone: ${details.reason}`);
  });

  const js = (code) => win.webContents.executeJavaScript(code, true);
  const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  const waitFor = async (condition, label, timeoutMs = 15000) => {
    const started = Date.now();
    while (Date.now() - started < timeoutMs) {
      if (await js(condition)) return;
      await sleep(120);
    }
    throw new Error(`Timed out waiting for ${label}`);
  };

  const audit = async (label) => {
    await sleep(420); // let animations settle
    const found = await js("window.__layoutAudit ? window.__layoutAudit() : []");
    steps.push(label);
    if (found.length) {
      found.forEach((problem) => problems.push(`${label}: ${problem}`));
      console.error(`STEP ${label}: ${found.length} layout problem(s)`);
    } else {
      console.error(`STEP ${label}: OK`);
    }
  };

  const checkText = async (label, needle) => {
    const bodyText = String(await js("document.body.innerText"));
    if (!bodyText.toLowerCase().includes(needle.toLowerCase())) {
      const snippet = bodyText.replace(/\s+/g, " ").slice(0, 160);
      problems.push(`${label}: missing text "${needle}" (page has: ${snippet})`);
      console.error(`STEP ${label}: missing text "${needle}" (page has: ${snippet})`);
    }
  };

  const click = async (selector) => {
    const ok = await js(
      `(() => { const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return false; el.click(); return true; })()`,
    );
    if (!ok) throw new Error(`Could not click ${selector}`);
  };

  const clickOption = async (index) => {
    const ok = await js(
      `(() => { const els = document.querySelectorAll('.option'); if (!els[${index}]) return false; els[${index}].click(); return true; })()`,
    );
    if (!ok) throw new Error(`Could not click option ${index}`);
  };

  function finish(code, reason) {
    if (finished) return;
    finished = true;
    clearTimeout(timeout);
    if (reason) console.error(`RESULT ${reason}`);
    if (pageErrors.length) {
      pageErrors.forEach((error) => console.error(`PROBLEM ${error}`));
      problems.push(...pageErrors);
    }
    if (problems.length) {
      problems.forEach((problem) => console.error(`PROBLEM ${problem}`));
    }
    console.error(`SMOKE ${problems.length ? "FAILED" : "PASSED"} after ${steps.length} steps`);
    app.exit(problems.length ? 1 : 0);
  }

  try {
    await waitFor("!!document.querySelector('#start-mission')", "intro screen");
    await js(`${AUDIT_SOURCE}; window.__layoutAudit = layoutAudit; true`);

    await audit("intro");
    await checkText("intro", "Space Fractions");

    await click("#start-mission");
    await waitFor("document.querySelector('[data-screen=menu]').classList.contains('active')", "menu screen");
    await audit("menu");
    await checkText("menu", "Choose your course");

    await click('[data-testid="play"]');
    await waitFor("document.querySelector('[data-screen=play]').classList.contains('active')", "question screen");
    await audit("question 1");

    // First answer is deliberately wrong.
    const correct = await js("document.getElementById('play-screen').getAttribute('data-correct')");
    const options = await js("[...document.querySelectorAll('.option')].map((b) => b.textContent.trim())");
    const wrongIndex = options.findIndex((text) => text !== correct);
    await clickOption(wrongIndex);
    await waitFor("!document.getElementById('feedback').classList.contains('hidden')", "feedback");
    await audit("feedback wrong");
    await checkText("feedback wrong", "Not quite");

    await click("#next-button");
    await waitFor("document.getElementById('feedback').classList.contains('hidden')", "question 2");
    await audit("question 2");

    await click("#pause-button");
    await waitFor("!document.getElementById('pause-overlay').classList.contains('hidden')", "pause overlay");
    await audit("pause");
    await checkText("pause", "Mission paused");

    await click('[data-testid="resume"]');
    await waitFor("document.getElementById('pause-overlay').classList.contains('hidden')", "resumed");
    await audit("resumed question");

    // Answer questions 2..8 to finish the first round.
    for (let q = 2; q <= 8; q += 1) {
      await clickOption(0);
      await waitFor("!document.getElementById('feedback').classList.contains('hidden')", `feedback ${q}`);
      if (q < 8) {
        await click("#next-button");
        await waitFor("document.getElementById('feedback').classList.contains('hidden')", `question ${q + 1}`);
      } else {
        await click("#next-button");
        await waitFor("document.querySelector('[data-screen=ending]').classList.contains('active')", "ending screen");
      }
    }

    await audit("ending");
    await checkText("ending", "Mission complete");

    await click('[data-testid="play-again"]');
    await waitFor("document.querySelector('[data-screen=play]').classList.contains('active')", "second round");
    await audit("second round question");

    // Second round: answer one, then abandon through the pause overlay.
    await clickOption(0);
    await waitFor("!document.getElementById('feedback').classList.contains('hidden')", "second round feedback");
    await click("#next-button");
    await waitFor("document.getElementById('feedback').classList.contains('hidden')", "second round question 2");
    await click("#pause-button");
    await waitFor("!document.getElementById('pause-overlay').classList.contains('hidden')", "second round pause");
    await click('[data-testid="quit"]');
    await waitFor("document.querySelector('[data-screen=menu]').classList.contains('active')", "menu after quit");
    await audit("menu after quit");

    await click('[data-testid="score"]');
    await waitFor("document.querySelector('[data-screen=score]').classList.contains('active')", "score screen");
    await audit("score");
    await checkText("score", "Mission scores");
    await click('[data-testid="back-menu"]');
    await waitFor("document.querySelector('[data-screen=menu]').classList.contains('active')", "menu from score");

    await click('[data-testid="help"]');
    await waitFor("document.querySelector('[data-screen=help]').classList.contains('active')", "help screen");
    await audit("help");
    await checkText("help", "fraction");
    await click('[data-testid="back-menu"]');
    await waitFor("document.querySelector('[data-screen=menu]').classList.contains('active')", "menu from help");

    await click('[data-testid="admin"]');
    await waitFor("document.querySelector('[data-screen=admin]').classList.contains('active')", "admin screen");
    await audit("admin password form");

    await js("document.getElementById('admin-password').value = 'mission123'; true");
    await click('[data-testid="admin-submit"]');
    await waitFor("document.getElementById('admin-editor').classList.contains('hidden') === false", "admin editor");
    await audit("admin editor");
    await checkText("admin editor", "Save questions");

    // Update Questions: edit a medium question, save it, then prove it appears
    // in the next round the player starts.
    await js("document.querySelectorAll('.editor-row')[8].querySelector('input').value = 'Updated smoke question'; true");
    await click('[data-testid="admin-save"]');
    await waitFor("!document.getElementById('admin-saved').classList.contains('hidden')", "admin saved note");
    await audit("admin saved");
    await checkText("admin saved", "Saved.");

    await click('[data-testid="back-menu"]');
    await waitFor("document.querySelector('[data-screen=menu]').classList.contains('active')", "menu from admin");
    await click('[data-testid="play"]');
    await waitFor("document.querySelector('[data-screen=play]').classList.contains('active')", "admin result round");

    const seenPrompts = [];
    for (let q = 1; q <= 8; q += 1) {
      seenPrompts.push(String(await js("document.getElementById('prompt-text').textContent")));
      await clickOption(0);
      await waitFor("!document.getElementById('feedback').classList.contains('hidden')", `admin round feedback ${q}`);
      if (q < 8) {
        await click("#next-button");
        await waitFor("document.getElementById('feedback').classList.contains('hidden')", `admin round question ${q + 1}`);
      } else {
        await click("#next-button");
        await waitFor("document.querySelector('[data-screen=ending]').classList.contains('active')", "admin round ending");
      }
    }

    if (!seenPrompts.includes("Updated smoke question")) {
      problems.push("admin result: updated question did not appear in the next round");
      console.error("STEP admin result: updated question did not appear in the next round");
    } else {
      console.error("STEP admin result: OK");
    }

    await audit("ending after admin");
    await click('[data-testid="menu"]');
    await waitFor("document.querySelector('[data-screen=menu]').classList.contains('active')", "final menu");
    await audit("final menu");

    finish(0);
  } catch (error) {
    finish(1, error.message);
  }
}

module.exports = { runSmoke };
