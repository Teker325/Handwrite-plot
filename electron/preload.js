const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('handwrite', {
  quit: () => ipcRenderer.invoke('app:quit'),
  openData: () => ipcRenderer.invoke('app:openData'),
  isDesktop: true,
});
