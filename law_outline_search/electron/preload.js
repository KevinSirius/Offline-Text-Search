const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("electronAPI", {
  selectDirectory: () => ipcRenderer.invoke("select-directory"),
  selectFile: () => ipcRenderer.invoke("select-file"),
  saveFile: () => ipcRenderer.invoke("save-file"),
});

contextBridge.exposeInMainWorld("backendURL", "http://127.0.0.1:8765");
