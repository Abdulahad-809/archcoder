"use strict";

// Starts the real Electron application with a hidden window and temporary
// user data, then drives it like a person. Exits with the child's code.
const { spawn } = require("child_process");
const fs = require("fs");
const os = require("os");
const path = require("path");

const electron = require("electron"); // path to the Electron binary in Node
const projectRoot = path.join(__dirname, "..");
const tempData = fs.mkdtempSync(path.join(os.tmpdir(), "space-fractions-smoke-"));

const env = { ...process.env, SPACE_FRACTIONS_SMOKE: "1", SPACE_FRACTIONS_SMOKE_USERDATA: tempData };
delete env.NODE_OPTIONS; // Electron does not support this flag and may stop before main.js

const child = spawn(electron, ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage", projectRoot], {
  cwd: projectRoot,
  env,
  stdio: "inherit",
});

const timeout = setTimeout(() => {
  console.error("SMOKE TIMEOUT after 60 seconds");
  child.kill();
  process.exit(1);
}, 60000);

child.on("exit", (code) => {
  clearTimeout(timeout);
  try {
    fs.rmSync(tempData, { recursive: true, force: true });
  } catch {
    // Temp cleanup is best effort.
  }
  process.exit(code == null ? 1 : code);
});
