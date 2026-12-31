"use strict";

const { contextBridge, ipcRenderer } = require("electron");

let configPromise = null;
function getConfig() {
  if (!configPromise) configPromise = ipcRenderer.invoke("app-config");
  return configPromise;
}

contextBridge.exposeInMainWorld("spaceAPI", {
  getConfig,
  /**
   * Makes a JSON request to the local service. The random per-start token is
   * attached here so the page never has to handle it itself.
   */
  request: async (path, options = {}) => {
    const { token } = await getConfig();
    const headers = {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
      ...(options.headers || {}),
    };
    const response = await fetch(path, { ...options, headers });
    if (!response.ok) {
      let message = `Request failed (${response.status})`;
      try {
        const body = await response.json();
        if (body && body.error) message = body.error;
      } catch {
        // Keep the generic message when the body is not JSON.
      }
      throw new Error(message);
    }
    return response.json();
  },
});
