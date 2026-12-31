"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const { JsonStorage } = require("../src/storage/JsonStorage");
const { startApi } = require("../src/server/app");

async function startTestServer() {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "space-fractions-test-"));
  const storage = new JsonStorage(dir);
  const server = await startApi(storage);
  return {
    dir,
    storage,
    baseUrl: `http://127.0.0.1:${server.port}`,
    token: server.token,
    close: async () => {
      await server.close();
      fs.rmSync(dir, { recursive: true, force: true });
    },
  };
}

async function apiFetch(baseUrl, token, path, options = {}) {
  const response = await fetch(`${baseUrl}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    },
  });
  let body = null;
  try {
    body = await response.json();
  } catch {
    // non-JSON body
  }
  return { status: response.status, body };
}

module.exports = { startTestServer, apiFetch };
