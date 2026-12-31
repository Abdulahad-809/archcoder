"use strict";

const { app, BrowserWindow, Menu, ipcMain } = require("electron");
const path = require("path");
const { chooseStorage } = require("./src/storage");
const { startApi } = require("./src/server/app");

app.disableHardwareAcceleration();

let appConfig = null;

ipcMain.handle("app-config", () => appConfig);

async function bootstrap({ showWindow = true } = {}) {
  const storage = chooseStorage(app.getPath("userData"));
  const { port, token, close } = await startApi(storage);
  appConfig = { token, baseUrl: `http://127.0.0.1:${port}` };

  const win = new BrowserWindow({
    width: 1280,
    height: 800,
    minWidth: 960,
    minHeight: 640,
    show: false,
    backgroundColor: "#070b1d",
    title: "Space Fractions",
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
    },
  });

  Menu.setApplicationMenu(null);

  // Register before loading so the window can never stay hidden forever.
  win.once("ready-to-show", () => {
    if (showWindow) win.show();
  });

  const smoke = process.env.SPACE_FRACTIONS_SMOKE === "1";
  const url = smoke ? `${appConfig.baseUrl}/?smoke=1` : appConfig.baseUrl;
  win.loadURL(url).catch((error) => console.error("Failed to load the window:", error));

  win.on("closed", () => close());
  return { win, close, port };
}

if (process.env.SPACE_FRACTIONS_SMOKE_USERDATA) {
  app.setPath("userData", process.env.SPACE_FRACTIONS_SMOKE_USERDATA);
}

app.whenReady().then(async () => {
  if (process.env.SPACE_FRACTIONS_SMOKE === "1") {
    try {
      const { win } = await bootstrap({ showWindow: false });
      const { runSmoke } = require("./smoke/drive");
      await runSmoke(win);
    } catch (error) {
      console.error("SMOKE BOOTSTRAP FAILED:", error);
      app.exit(1);
    }
  } else {
    await bootstrap();
  }
});

app.on("window-all-closed", () => {
  if (process.env.SPACE_FRACTIONS_SMOKE !== "1") app.quit();
});

module.exports = { bootstrap };
