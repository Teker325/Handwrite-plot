const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('handwrite', {
  quit: () => ipcRenderer.invoke('app:quit'),
  openData: () => ipcRenderer.invoke('app:openData'),
  showInFolder: (filePath) => ipcRenderer.invoke('app:showInFolder', filePath),
  onDownloadDone: (callback) => {
    if (typeof callback !== 'function') return () => {};
    const listener = (_event, info) => callback(info);
    ipcRenderer.on('download:done', listener);
    return () => ipcRenderer.removeListener('download:done', listener);
  },
  isDesktop: true,
});
