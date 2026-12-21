const { app, BrowserWindow, shell, session, Notification, ipcMain, desktopCapturer, Tray, Menu, nativeImage, safeStorage, screen, globalShortcut } = require("electron");
const { spawn } = require("child_process");
const path = require("path");
const fs = require("fs");
const http = require("http");

const APP_URL = "http://127.0.0.1:8787";
const APP_ORIGIN = new URL(APP_URL).origin;
// JARVIS is a local trusted desktop app; allow its returned WAV reply to autoplay
// after the user starts a voice session. Navigation remains locked to APP_ORIGIN.
app.commandLine.appendSwitch("autoplay-policy", "no-user-gesture-required");
const gotSingleInstanceLock = app.requestSingleInstanceLock();

let mainWindow = null;
let floatingWidget = null;
let tray = null;
let screenAwarenessEnabled = true;
let widgetHidden = false;
let widgetExpanded = false;
let widgetFocusRequested = false;
let registeredWidgetShortcut = "";
const WIDGET_WIDTH = 450;
const WIDGET_COMPACT_HEIGHT = 145;
const WIDGET_EXPANDED_HEIGHT = 590;
let screenCaptureTimer = null;
let screenCaptureBusy = false;
let screenCaptureBlocked = false;
let latestScreenFrame = null;
let screenRestoreToken = "";
let encryptedScreenRestoreToken = "";
let screenSettingsPath = "";
let screenStatus = {
  enabled: true, available: false, capturing: false,
  message: "Preparing screen awareness…", sourceName: "",
  capturedAt: null, persistentRestore: false, automaticRefresh: true
};
const screenSourceCache = new Map();
const MAX_SCREEN_IMAGE_BYTES = 5 * 1024 * 1024;
const MAX_CONTEXT_IMAGE_BYTES = 3 * 1024 * 1024;
const SCREEN_CAPTURE_INTERVAL_MS = 5000;

function isTrustedSender(sender) {
  const trustedWindow = BrowserWindow.getAllWindows().some(candidate =>
    candidate.webContents === sender
  );
  let senderOrigin = "";
  try { senderOrigin = new URL(sender.getURL()).origin; } catch (_) {}
  return trustedWindow && senderOrigin === APP_ORIGIN;
}

function focusMainWindow() {
  // Recreate the main window if the tray-resident app is still running.
  if (!mainWindow || mainWindow.isDestroyed()) {
    createWindow();
    return;
  }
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


  function safeStorageBackend() {
    try {
      return typeof safeStorage.getSelectedStorageBackend === "function"
        ? safeStorage.getSelectedStorageBackend()
        : "unknown";
    } catch (_) {
      return "unknown";
    }
  }

  function isWaylandSession() {
    return process.platform === "linux" &&
      (process.env.XDG_SESSION_TYPE === "wayland" || Boolean(process.env.WAYLAND_DISPLAY));
  }

  function hasSecureScreenStorage() {
    try {
      return safeStorage.isEncryptionAvailable() &&
        safeStorageBackend() !== "basic_text" &&
        safeStorageBackend() !== "unknown";
    } catch (_) {
      return false;
    }
  }

  function hasPersistedScreenGrant() {
    return Boolean(screenRestoreToken && encryptedScreenRestoreToken && hasSecureScreenStorage());
  }

  function saveScreenSettings() {
    if (!screenSettingsPath) return;
    const payload = {
      encryptedRestoreToken: encryptedScreenRestoreToken
    };
    if (screenRestoreToken && hasSecureScreenStorage()) {
      try {
        encryptedScreenRestoreToken = safeStorage.encryptString(screenRestoreToken).toString("base64");
        payload.encryptedRestoreToken = encryptedScreenRestoreToken;
      } catch (error) {
        console.warn("Could not encrypt the screen restore token:", error.message);
      }
    }
    try {
      fs.mkdirSync(path.dirname(screenSettingsPath), { recursive: true, mode: 0o700 });
      fs.writeFileSync(screenSettingsPath, JSON.stringify(payload, null, 2), { mode: 0o600 });
      try { fs.chmodSync(screenSettingsPath, 0o600); } catch (_) {}
    } catch (error) {
      console.warn("Could not save JARVIS screen settings:", error.message);
    }
  }

  function loadScreenSettings() {
    screenSettingsPath = path.join(app.getPath("userData"), "screen-awareness.json");
    try {
      const saved = JSON.parse(fs.readFileSync(screenSettingsPath, "utf8"));
      // Screen awareness deliberately resets to ON on each JARVIS launch.
      // The Screen View switch is a session choice; the user can disable it
      // any time, and the next desktop sign-in defaults back to ON.
      // The compact assistant is shown on every app launch; Hide is session-only.
      const encrypted = typeof saved.encryptedRestoreToken === "string"
        ? saved.encryptedRestoreToken : "";
      encryptedScreenRestoreToken = encrypted;
      if (encrypted && hasSecureScreenStorage()) {
        try {
          screenRestoreToken = safeStorage.decryptString(Buffer.from(encrypted, "base64"));
        } catch (error) {
          console.warn("Saved screen permission could not be restored:", error.message);
          screenRestoreToken = "";
        }
      }
    } catch (error) {
      if (error.code !== "ENOENT") console.warn("Could not read JARVIS screen settings:", error.message);
    }
    screenStatus.enabled = screenAwarenessEnabled;
    screenStatus.persistentRestore = hasPersistedScreenGrant();
    screenStatus.message = screenAwarenessEnabled
      ? "Screen awareness is enabled. Waiting for the desktop screen permission."
      : "Screen awareness is off.";
  }

  function publishScreenStatus(message) {
    if (message) screenStatus.message = message;
    screenStatus.enabled = screenAwarenessEnabled;
    screenStatus.persistentRestore = Boolean(screenRestoreToken);
    for (const target of [floatingWidget, mainWindow]) {
      if (target && !target.isDestroyed()) {
        target.webContents.send("jarvis:screen-status-changed", screenStatus);
      }
    }
  }

  async function getScreenSources(options) {
    if (!isWaylandSession()) return desktopCapturer.getSources(options);
    const requestOptions = { ...options, persistMode: "persistent" };
    if (screenRestoreToken) requestOptions.restoreToken = screenRestoreToken;
    try {
      return await desktopCapturer.getSources(requestOptions);
    } catch (error) {
      if (!screenRestoreToken) throw error;
      console.warn("Saved JARVIS screen grant expired; reopening the OS chooser:", error.message);
      screenRestoreToken = "";
      encryptedScreenRestoreToken = "";
      saveScreenSettings();
      delete requestOptions.restoreToken;
      publishScreenStatus("Your saved screen permission is no longer valid. Choose the screen once more.");
      return desktopCapturer.getSources(requestOptions);
    }
  }

  function rememberScreenRestoreToken(source) {
    if (!isWaylandSession() || !source || typeof source.restoreToken !== "string" || !source.restoreToken) {
      return;
    }
    if (source.restoreToken !== screenRestoreToken) {
      screenRestoreToken = source.restoreToken;
      saveScreenSettings();
    }
  }

  async function captureScreenSnapshot() {
    if (!screenAwarenessEnabled || screenCaptureBusy || screenCaptureBlocked) return;
    screenCaptureBusy = true;
    screenStatus.capturing = true;
    publishScreenStatus("Looking at your primary screen…");
    try {
      const options = {
        types: ["screen"],
        thumbnailSize: { width: 1440, height: 900 },
        fetchWindowIcons: false
      };
      const sources = await getScreenSources(options);
      if (!screenAwarenessEnabled) return;
      if (!sources.length) throw new Error("The desktop did not provide a screen source.");
      const primaryId = String(screen.getPrimaryDisplay().id);
      const source = sources.find(item => String(item.display_id || "") === primaryId) || sources[0];
      if (!source.thumbnail || source.thumbnail.isEmpty()) {
        throw new Error("The desktop screen capture returned an empty image.");
      }

      rememberScreenRestoreToken(source);

      let image = source.thumbnail.resize({ width: 1280, height: 800, quality: "good" });
      let jpeg = image.toJPEG(68);
      if (jpeg.length > MAX_CONTEXT_IMAGE_BYTES) {
        image = image.resize({ width: 1024, height: 640, quality: "good" });
        jpeg = image.toJPEG(58);
      }
      if (!jpeg.length || jpeg.length > MAX_CONTEXT_IMAGE_BYTES) {
        throw new Error("The screen image is too large to attach safely.");
      }

      latestScreenFrame = {
        mime_type: "image/jpeg",
        data_base64: jpeg.toString("base64"),
        size_bytes: jpeg.length,
        source_name: String(source.name || "Primary screen").slice(0, 120),
        captured_at: Date.now()
      };
      let message = "Screen view is on. The latest frame stays local until you send JARVIS a request.";
      let automaticRefresh = true;
      if (isWaylandSession() && !screenRestoreToken) {
        automaticRefresh = false;
        screenCaptureBlocked = true;
        if (screenCaptureTimer) clearInterval(screenCaptureTimer);
        screenCaptureTimer = null;
        message = "The desktop portal did not issue a persistent screen grant. JARVIS captured one frame and paused automatic refresh to prevent repeated OS permission dialogs. Update xdg-desktop-portal to ScreenCast v4+ for automatic restore.";
      } else if (isWaylandSession() && screenRestoreToken && !hasSecureScreenStorage()) {
        message = "Screen view is active for this login, but the desktop keyring is unavailable. The OS may ask again after a reboot.";
      }
      screenStatus = {
        ...screenStatus,
        enabled: true,
        available: true,
        capturing: false,
        automaticRefresh,
        sourceName: latestScreenFrame.source_name,
        capturedAt: latestScreenFrame.captured_at,
        message
      };
      publishScreenStatus();
    } catch (error) {
      screenCaptureBlocked = true;
      latestScreenFrame = null;
      screenStatus = {
        ...screenStatus,
        enabled: screenAwarenessEnabled,
        available: false,
        capturing: false,
        automaticRefresh: false,
        message: process.platform === "linux" &&
          (process.env.XDG_SESSION_TYPE === "wayland" || Boolean(process.env.WAYLAND_DISPLAY))
          ? "Screen permission is unavailable. Use the desktop screen chooser, then switch Screen View off and on to retry. " + error.message
          : "Screen capture is unavailable. Check desktop capture permission. " + error.message
      };
      publishScreenStatus();
      console.warn("JARVIS screen awareness:", error.message);
    } finally {
      screenCaptureBusy = false;
      screenStatus.capturing = false;
    }
  }

  function startScreenAwareness() {
    if (screenCaptureTimer) clearInterval(screenCaptureTimer);
    if (!screenAwarenessEnabled) {
      latestScreenFrame = null;
      screenStatus = { ...screenStatus, enabled: false, available: false, capturing: false, automaticRefresh: false,
        message: "Screen awareness is off. JARVIS is not capturing your display." };
      publishScreenStatus();
      return;
    }
    screenCaptureBlocked = false;
    screenStatus.enabled = true;
    screenStatus.automaticRefresh = true;
    screenStatus.message = screenRestoreToken
      ? "Restoring your saved desktop screen permission…"
      : "Screen view is on. The operating system may ask you to choose your screen once.";
    publishScreenStatus();
    void captureScreenSnapshot();
    screenCaptureTimer = setInterval(() => {
      if (!screenCaptureBlocked) void captureScreenSnapshot();
    }, SCREEN_CAPTURE_INTERVAL_MS);
  }

  function setScreenAwareness(enabled) {
    screenAwarenessEnabled = Boolean(enabled);
    screenCaptureBlocked = false;
    if (!screenAwarenessEnabled) {
      if (screenCaptureTimer) clearInterval(screenCaptureTimer);
      screenCaptureTimer = null;
      latestScreenFrame = null;
    }
    saveScreenSettings();
    startScreenAwareness();
    return screenStatus;
  }

  function widgetPosition(width, height) {
    const area = screen.getPrimaryDisplay().workArea;
    return {
      x: Math.max(area.x + 8, area.x + area.width - width - 22),
      y: Math.max(area.y + 8, area.y + area.height - height - 22)
    };
  }

  function widgetBounds() {
    return {
      width: WIDGET_WIDTH,
      height: widgetExpanded ? WIDGET_EXPANDED_HEIGHT : WIDGET_COMPACT_HEIGHT
    };
  }

  function placeFloatingWidget() {
    if (!floatingWidget || floatingWidget.isDestroyed()) return;
    const bounds = widgetBounds();
    const pos = widgetPosition(bounds.width, bounds.height);
    floatingWidget.setSize(bounds.width, bounds.height);
    floatingWidget.setPosition(pos.x, pos.y);
  }

  function focusFloatingWidgetInput() {
    if (!floatingWidget || floatingWidget.isDestroyed()) {
      widgetFocusRequested = true;
      showFloatingWidget(false);
      return;
    }
    widgetFocusRequested = true;
    floatingWidget.show();
    floatingWidget.focus();
    if (!floatingWidget.webContents.isLoading()) {
      floatingWidget.webContents.send("jarvis:focus-widget-input");
      widgetFocusRequested = false;
    }
  }

  function showFloatingWidget(focus = false) {
    widgetHidden = false;
    if (!floatingWidget || floatingWidget.isDestroyed()) {
      createFloatingWidget();
    } else {
      placeFloatingWidget();
      floatingWidget.showInactive();
    }
    if (focus) focusFloatingWidgetInput();
    refreshTrayMenu();
    publishScreenStatus();
  }

  function hideFloatingWidget() {
    widgetHidden = true;
    if (floatingWidget && !floatingWidget.isDestroyed()) floatingWidget.hide();
    refreshTrayMenu();
  }

  function resizeFloatingWidget(expanded) {
    widgetExpanded = Boolean(expanded);
    if (!floatingWidget || floatingWidget.isDestroyed()) {
      if (!widgetHidden) createFloatingWidget();
    } else {
      placeFloatingWidget();
      floatingWidget.showInactive();
    }
    refreshTrayMenu();
    return { expanded: widgetExpanded, ...widgetBounds(), hidden: widgetHidden };
  }

  function createFloatingWidget() {
    if (floatingWidget && !floatingWidget.isDestroyed()) return floatingWidget;
    const bounds = widgetBounds();
    const pos = widgetPosition(bounds.width, bounds.height);
    floatingWidget = new BrowserWindow({
      width: bounds.width,
      height: bounds.height,
      x: pos.x,
      y: pos.y,
      minWidth: WIDGET_WIDTH,
      maxWidth: WIDGET_WIDTH,
      minHeight: WIDGET_COMPACT_HEIGHT,
      maxHeight: WIDGET_EXPANDED_HEIGHT,
      title: "DARSHAN JARVIS",
      frame: false,
      transparent: true,
      backgroundColor: "#00000000",
      resizable: false,
      movable: true,
      minimizable: false,
      maximizable: false,
      fullscreenable: false,
      skipTaskbar: true,
      hasShadow: false,
      alwaysOnTop: true,
      show: false,
      webPreferences: {
        contextIsolation: true,
        nodeIntegration: false,
        sandbox: true,
        preload: path.join(__dirname, "preload.js")
      }
    });
    try {
      floatingWidget.setAlwaysOnTop(true, "floating");
      floatingWidget.setVisibleOnAllWorkspaces(true, { visibleOnFullScreen: true });
    } catch (error) {
      console.warn("Floating widget placement is managed by the desktop compositor:", error.message);
    }
    floatingWidget.on("closed", () => { floatingWidget = null; });
    floatingWidget.webContents.on("did-finish-load", () => {
      if (widgetFocusRequested && floatingWidget && !floatingWidget.isDestroyed()) {
        floatingWidget.show();
        floatingWidget.focus();
        floatingWidget.webContents.send("jarvis:focus-widget-input");
        widgetFocusRequested = false;
      }
    });
    floatingWidget.loadURL(APP_URL + "/widget");
    floatingWidget.once("ready-to-show", () => {
      if (!widgetHidden && floatingWidget && !floatingWidget.isDestroyed()) {
        floatingWidget.showInactive();
      }
      publishScreenStatus();
    });
    return floatingWidget;
  }

  function registerWidgetShortcut() {
    const activate = () => {
      if (widgetHidden) showFloatingWidget(true);
      else focusFloatingWidgetInput();
    };
    if (globalShortcut.register("Alt+Space", activate)) {
      registeredWidgetShortcut = "Alt+Space";
    } else if (globalShortcut.register("Control+Alt+Space", activate)) {
      registeredWidgetShortcut = "Control+Alt+Space";
      console.warn("Alt+Space is reserved by the desktop environment; JARVIS uses Control+Alt+Space.");
    } else {
      console.warn("JARVIS could not register a global assistant shortcut. Use the tray icon to reopen it.");
    }
  }

  function createTray() {
    if (tray) return;
    const iconBytes = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAAAxklEQVR4nGNgGGDAiE/y/66C/1SzyG0CVruwCsIsvrV3C7XsZ1Bz9sHqEAwH/N9V8J+aFmNzCLIjmOhpOQMDJFSRoxbuAHpYjs0RLJQYZD/lPpx9MEeRLDOYGBjo63sYgIUCE2GltAWjDiAqESInNlLVEEqcAx4CA+4AoqIAVzBSrRwYSDDqgAF3wGg5MOAOGC0HRh3AxMAAaavD2u30ArDmOUWNUnITHjKARwE9QwG5c4KSBujhCPSe0eDrG2JzCDUArt4xABF5XZSknA4uAAAAAElFTkSuQmCC", "base64");
    tray = new Tray(nativeImage.createFromBuffer(iconBytes));
    tray.setToolTip("DARSHAN JARVIS");
    refreshTrayMenu();
    tray.on("click", () => {
      if (widgetHidden) showFloatingWidget();
      else focusMainWindow();
    });
  }

  function refreshTrayMenu() {
    if (!tray || tray.isDestroyed()) return;
    tray.setContextMenu(Menu.buildFromTemplate([
      { label: "Open JARVIS", click: focusMainWindow },
      { label: widgetHidden ? "Show floating control" : "Hide floating control",
        click: () => widgetHidden ? showFloatingWidget() : hideFloatingWidget() },
      { type: "separator" },
      { label: screenAwarenessEnabled ? "Turn screen view off" : "Turn screen view on",
        click: () => setScreenAwareness(!screenAwarenessEnabled) },
      { type: "separator" },
      { label: "Quit JARVIS", click: () => app.quit() }
    ]));
  }

  function createWindow(showOnReady = true) {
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
      if (showOnReady) {
        mainWindow.show();
        showGreetingNotification();
      }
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
          mainWindow.loadURL(APP_URL + "/?ui=jarvis-screen-awareness-2026-12-17");
        }
      });
  }

  app.whenReady().then(async () => {
    ipcMain.handle("jarvis:get-screen-sources", async event => {
      if (!isTrustedSender(event.sender)) {
        throw new Error("Screen capture is only available to the local JARVIS window.");
      }
      screenSourceCache.clear();
      const sources = await getScreenSources({
        types: ["screen", "window"],
        thumbnailSize: { width: 1440, height: 900 },
        fetchWindowIcons: false
      });
      const available = [];
      for (const source of sources) {
        if (!source.thumbnail || source.thumbnail.isEmpty()) continue;
        rememberScreenRestoreToken(source);
        screenSourceCache.set(source.id, source);
        available.push({
          id: source.id,
          name: String(source.name || "Screen or window").slice(0, 160),
          thumbnail: source.thumbnail.toDataURL()
        });
      }
      return available;
    });

    ipcMain.handle("jarvis:screen-awareness-status", event => {
      if (!isTrustedSender(event.sender)) throw new Error("Untrusted screen-status request.");
      refreshTrayMenu();
      return {
        ...screenStatus,
        enabled: screenAwarenessEnabled,
        widgetHidden,
        desktopSession: process.env.XDG_SESSION_TYPE || "unknown",
        persistentRestoreSupported: isWaylandSession() &&
          typeof desktopCapturer.getRestoreToken === "function",
        safeRestoreStorage: hasSecureScreenStorage()
      };
    });

    ipcMain.handle("jarvis:set-screen-awareness", async (event, enabled) => {
      if (!isTrustedSender(event.sender)) throw new Error("Untrusted screen-control request.");
      if (typeof enabled !== "boolean") throw new Error("Screen-awareness state must be true or false.");
      const result = setScreenAwareness(enabled);
      refreshTrayMenu();
      return result;
    });

    ipcMain.handle("jarvis:get-screen-context", event => {
      if (!isTrustedSender(event.sender)) throw new Error("Untrusted screen-context request.");
      if (!screenAwarenessEnabled || !latestScreenFrame) return null;
      const maxAge = SCREEN_CAPTURE_INTERVAL_MS * 3;
      if (Date.now() - latestScreenFrame.captured_at > maxAge) return null;
      return { ...latestScreenFrame };
    });

    ipcMain.handle("jarvis:resize-widget", (event, expanded) => {
      if (!isTrustedSender(event.sender)) throw new Error("Untrusted floating-widget resize request.");
      if (typeof expanded !== "boolean") throw new Error("Widget expanded state must be true or false.");
      return resizeFloatingWidget(expanded);
    });

    ipcMain.on("jarvis:hide-widget", event => {
      if (isTrustedSender(event.sender)) hideFloatingWidget();
    });

    ipcMain.on("jarvis:show-widget", event => {
      if (isTrustedSender(event.sender)) showFloatingWidget();
    });

    ipcMain.on("jarvis:open-main", event => {
      if (isTrustedSender(event.sender)) focusMainWindow();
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
      loadScreenSettings();
      createTray();
      await waitForServer();
      createWindow(false);
      if (!widgetHidden) createFloatingWidget();
      startScreenAwareness();
      registerWidgetShortcut();
      refreshTrayMenu();
    } catch (error) {
      const { dialog } = require("electron");
      dialog.showErrorBox("DARSHAN JARVIS", error.message);
      app.quit();
    }
  });

  app.on("will-quit", () => {
    globalShortcut.unregisterAll();
  });

  app.on("before-quit", () => {
    if (screenCaptureTimer) clearInterval(screenCaptureTimer);
    screenCaptureTimer = null;
  });

  // Keep the resident helper and floating control alive when the main window closes.
  // Quit explicitly from the tray menu.
  app.on("window-all-closed", () => {
    if (process.platform === "darwin") app.quit();
  });
}
