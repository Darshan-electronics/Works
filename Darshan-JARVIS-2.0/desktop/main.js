const { app, BrowserWindow, shell, session, Notification } = require("electron");
const { spawn } = require("child_process");
const http = require("http");

const APP_URL = "http://127.0.0.1:8787";
const APP_ORIGIN = new URL(APP_URL).origin;
const gotSingleInstanceLock = app.requestSingleInstanceLock();

let mainWindow = null;

function focusMainWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

if (!gotSingleInstanceLock) {
  app.quit();
} else {
  app.on("second-instance", focusMainWindow);

  function waitForServer(retries = 60) {
    return new Promise((resolve, reject) => {
      let attempts = 0;
      const check = () => {
        const req = http.get(APP_URL + "/health", res => {
          const chunks = [];
          res.on("data", chunk => chunks.push(chunk));
          res.on("end", () => {
            if (res.statusCode !== 200) return retry();
            try {
              const payload = JSON.parse(Buffer.concat(chunks).toString("utf8"));
              if (payload && payload.ok === true) return resolve(payload);
            } catch (_) {}
            retry();
          });
        });
        req.on("error", retry);
        req.setTimeout(1000, () => { req.destroy(); retry(); });
      };
      const retry = () => {
        attempts += 1;
        if (attempts >= retries) {
          return reject(new Error("JARVIS server did not start on 127.0.0.1:8787"));
        }
        setTimeout(check, 500);
      };
      check();
    });
  }

  function showGreetingNotification() {
    const title = "DARSHAN JARVIS";
    const body = "Sir, any help?";

    try {
      if (Notification.isSupported()) {
        const notification = new Notification({ title, body, silent: false });
        notification.on("click", focusMainWindow);
        notification.show();
        return;
      }
    } catch (error) {
      console.warn("Native desktop notification failed:", error.message);
    }

    // Fallback for GNOME sessions where Electron's notification backend
    // is unavailable. Arguments are fixed strings, not user-supplied input.
    try {
      const child = spawn("notify-send", [title, body], {
        detached: true,
        stdio: "ignore"
      });
      child.on("error", error => {
        console.warn("notify-send fallback unavailable:", error.message);
      });
      child.unref();
    } catch (error) {
      console.warn("Could not display startup greeting:", error.message);
    }
  }

  function createWindow() {
    mainWindow = new BrowserWindow({
      width: 1500,
      height: 900,
      minWidth: 1000,
      minHeight: 650,
      title: "DARSHAN JARVIS 2.0",
      backgroundColor: "#020202",
      autoHideMenuBar: true,
      show: false,
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true
      }
    });

    mainWindow.once("ready-to-show", () => {
      mainWindow.show();
      showGreetingNotification();
    });

    mainWindow.on("closed", () => {
      mainWindow = null;
    });

    mainWindow.webContents.setWindowOpenHandler(({ url }) => {
      shell.openExternal(url);
      return { action: "deny" };
    });

    mainWindow.webContents.on("will-navigate", (event, navigationUrl) => {
      let targetOrigin = "";
      try { targetOrigin = new URL(navigationUrl).origin; } catch (_) {}
      if (targetOrigin !== APP_ORIGIN) {
        event.preventDefault();
        if (targetOrigin.startsWith("http")) shell.openExternal(navigationUrl);
      }
    });

    mainWindow.loadURL(APP_URL);
  }

  app.whenReady().then(async () => {
    // Permit microphone access only to the local JARVIS window and origin.
    session.defaultSession.setPermissionRequestHandler((webContents, permission, callback) => {
      let requestingOrigin = "";
      try { requestingOrigin = new URL(webContents.getURL()).origin; } catch (_) {}
      const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
        candidate.webContents === webContents
      );
      callback(
        trustedWindow &&
        requestingOrigin === APP_ORIGIN &&
        (permission === "media" || permission === "microphone")
      );
    });

    try {
      await waitForServer();
      createWindow();
    } catch (error) {
      const { dialog } = require("electron");
      dialog.showErrorBox("DARSHAN JARVIS", error.message);
      app.quit();
    }
  });

  app.on("window-all-closed", () => {
    if (process.platform !== "darwin") app.quit();
  });
}
