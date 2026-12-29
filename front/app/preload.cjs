// The only things the app's screens can ask the app itself for (screens/bridge.ts).
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("aigm", {
  server: () => ipcRenderer.invoke("server"),
  connect: (text) => ipcRenderer.invoke("connect", text),
  forget: () => ipcRenderer.invoke("forget"),
});
