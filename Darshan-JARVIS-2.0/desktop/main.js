const { app, BrowserWindow, shell, session, Notification, ipcMain, desktopCapturer } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const http = require("http");

const APP_URL = "http://127.0.0.1:8787";
const APP_ORIGIN = new URL(APP_URL).origin;
// JARVIS is a local trusted desktop app; allow its returned WAV reply to autoplay
// after the user starts a voice session. Navigation remains locked to APP_ORIGIN.
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
const gotSingleInstanceLock = app.requestSingleInstanceLock();

let mainWindow = null;
const screenSourceCache = new Map();
const MAX_SCREEN_IMAGE_BYTES = 5 * 1024 * 1024;

function isTrustedSender(sender) {
  const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
    candidate.webContents === sender
  );
  let senderOrigin = "";
  try { senderOrigin = new URL(sender.getURL()).origin; } catch (_) {}
  return trustedWindow && senderOrigin === APP_ORIGIN;
}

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
        sandbox: true,
        preload: path.join(__dirname, "preload.js")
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

    // Force the current Mission Control bundle on each app launch.
    // The versioned query plus no-store response headers avoids a stale local UI.
    mainWindow.webContents.session.clearCache()
      .catch(error => console.warn("Could not clear dashboard cache:", error.message))
      .finally(() => {
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.loadURL(APP_URL + "/?ui=mission-control-v2-2026-12-16");
        }
      });
  }

  app.whenReady().then(async () => {
    ipcMain.handle("jarvis:get-screen-sources", async event => {
      if (!isTrustedSender(event.sender)) {
        throw new Error("Screen capture is only available to the local JARVIS window.");
      }
      screenSourceCache.clear();
      const sources = await desktopCapturer.getSources({
        types: ["screen", "window"],
        thumbnailSize: { width: 1440, height: 900 },
        fetchWindowIcons: false
      });
      const available = [];
      for (const source of sources) {
        if (!source.thumbnail || source.thumbnail.isEmpty()) continue;
        screenSourceCache.set(source.id, source);
        available.push({
          id: source.id,
          name: String(source.name || "Screen or window").slice(0, 160),
          thumbnail: source.thumbnail.toDataURL()
        });
      }
      return available;
    });

    ipcMain.handle("jarvis:capture-screen-source", async (event, sourceId) => {
      if (!isTrustedSender(event.sender)) {
        throw new Error("Screen capture is only available to the local JARVIS window.");
      }
      if (typeof sourceId !== "string" || !sourceId) {
        throw new Error("A screen source must be selected first.");
      }
      const source = screenSourceCache.get(sourceId);
      if (!source || !source.thumbnail || source.thumbnail.isEmpty()) {
        throw new Error("That screen preview expired. Open the screen picker and select again.");
      }

      let image = source.thumbnail;
      let encoded = image.toJPEG(82);
      if (encoded.length > MAX_SCREEN_IMAGE_BYTES) {
        image = image.resize({ width: 1280, height: 800, quality: "good" });
        encoded = image.toJPEG(68);
      }
      screenSourceCache.clear();
      if (!encoded.length || encoded.length > MAX_SCREEN_IMAGE_BYTES) {
        throw new Error("The selected screen image is larger than 5 MiB. Choose a smaller window or reduce display resolution.");
      }
      return {
        mime_type: "image/jpeg",
        data_base64: encoded.toString("base64"),
        size_bytes: encoded.length,
        source_name: String(source.name || "Screen or window").slice(0, 160)
      };
    });

    ipcMain.on("jarvis:open-google-search", (event, rawQuery) => {
      const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
        candidate.webContents === event.sender
      );
      let senderOrigin = "";
      try { senderOrigin = new URL(event.sender.getURL()).origin; } catch (_) {}
      if (!trustedWindow || senderOrigin !== APP_ORIGIN) return;

      const query = typeof rawQuery === "string" ? rawQuery.trim().slice(0, 500) : "";
      if (!query) return;
      const target = "https://www.google.com/search?q=" + encodeURIComponent(query);
      shell.openExternal(target).catch(error => {
        console.warn("Could not open Google Search:", error.message);
      });
    });

    ipcMain.on("jarvis:permission-notification", (event, payload) => {
      const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
        candidate.webContents === event.sender
      );
      let senderOrigin = "";
      try { senderOrigin = new URL(event.sender.getURL()).origin; } catch (_) {}
      if (!trustedWindow || senderOrigin !== APP_ORIGIN) return;

      const title = String(payload?.title || "JARVIS permission required").slice(0, 100);
      const body = String(payload?.body || "Open JARVIS to review a pending action.").slice(0, 240);
      try {
        if (Notification.isSupported()) {
          const notification = new Notification({ title, body, silent: false });
          notification.on("click", focusMainWindow);
          notification.show();
        } else {
          const child = spawn("notify-send", [title, body], { detached: true, stdio: "ignore" });
          child.on("error", error => console.warn("Permission notification unavailable:", error.message));
          child.unref();
        }
      } catch (error) {
        console.warn("Permission notification failed:", error.message);
      }
    });

    // Permit microphone access only to the local JARVIS window and origin.
    session.defaultSession.setPermissionCheckHandler((webContents, permission, requestingOrigin, details) => {
      if (permission !== "media" || !webContents) return false;
      if (details?.mediaType && details.mediaType !== "audio") return false;
      const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
        candidate.webContents === webContents
      );
      let currentOrigin = "";
      try { currentOrigin = new URL(webContents.getURL()).origin; } catch (_) {}
      return trustedWindow &&
        currentOrigin === APP_ORIGIN &&
        requestingOrigin === APP_ORIGIN;
    });

    session.defaultSession.setPermissionRequestHandler((webContents, permission, callback, details) => {
      let requestingOrigin = "";
      try { requestingOrigin = new URL(webContents.getURL()).origin; } catch (_) {}
      const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
        candidate.webContents === webContents
      );
      const audioOnly = !details?.mediaTypes || details.mediaTypes.every(type => type === "audio");
      callback(
        trustedWindow &&
        requestingOrigin === APP_ORIGIN &&
        permission === "media" &&
        audioOnly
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
