const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("jarvisDesktop", {
  notifyPermission(payload) {
    if (!payload || typeof payload !== "object") return;
    const title = typeof payload.title === "string" ? payload.title.slice(0, 100) : "JARVIS permission required";
    const body = typeof payload.body === "string" ? payload.body.slice(0, 240) : "Open JARVIS to review a pending action.";
    ipcRenderer.send("jarvis:permission-notification", { title, body });
  },
  openGoogleSearch(query) {
    if (typeof query !== "string" || !query.trim()) return;
    ipcRenderer.send("jarvis:open-google-search", query.trim().slice(0, 500));
  },
  getScreenSources() {
    return ipcRenderer.invoke("jarvis:get-screen-sources");
  },
  captureScreen(sourceId) {
    if (typeof sourceId !== "string" || !sourceId) {
      return Promise.reject(new Error("Invalid screen source selection."));
    }
    return ipcRenderer.invoke("jarvis:capture-screen-source", sourceId);
  },
  getScreenAwarenessStatus() {
    return ipcRenderer.invoke("jarvis:screen-awareness-status");
  },
  setScreenAwareness(enabled) {
    if (typeof enabled !== "boolean") return Promise.reject(new Error("Screen-awareness state must be boolean."));
    return ipcRenderer.invoke("jarvis:set-screen-awareness", enabled);
  },
  getScreenContext() {
    return ipcRenderer.invoke("jarvis:get-screen-context");
  },
  resizeFloatingWidget(expanded) {
    if (typeof expanded !== "boolean") return Promise.reject(new Error("Widget expanded state must be boolean."));
    return ipcRenderer.invoke("jarvis:resize-widget", expanded);
  },
  onFocusRequested(callback) {
    if (typeof callback !== "function") return () => {};
    const handler = () => callback();
    ipcRenderer.on("jarvis:focus-widget-input", handler);
    return () => ipcRenderer.removeListener("jarvis:focus-widget-input", handler);
  },
  hideFloatingWidget() {
    ipcRenderer.send("jarvis:hide-widget");
  },
  showFloatingWidget() {
    ipcRenderer.send("jarvis:show-widget");
  },
  openMainWindow() {
    ipcRenderer.send("jarvis:open-main");
  },
  onScreenStatusChanged(callback) {
    if (typeof callback !== "function") return () => {};
    const handler = (_event, status) => callback(status);
    ipcRenderer.on("jarvis:screen-status-changed", handler);
    return () => ipcRenderer.removeListener("jarvis:screen-status-changed", handler);
  }
});
