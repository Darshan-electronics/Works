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
  }
});
