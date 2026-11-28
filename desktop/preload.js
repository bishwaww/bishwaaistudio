// Exposes a small, fixed API to the studio UI. Runs sandboxed: only 'electron' may be required.
const { contextBridge, ipcRenderer } = require('electron')

contextBridge.exposeInMainWorld('bishwa', {
  isDesktop: true,
  restart: () => ipcRenderer.invoke('app:restart'),
  openPath: (p) => ipcRenderer.invoke('app:openPath', String(p)),
  onGoto: (cb) => { const f = (_e, route) => cb(String(route)); ipcRenderer.on('bishwa:goto', f); return () => ipcRenderer.removeListener('bishwa:goto', f) },
  browser: {
    create: (url) => ipcRenderer.invoke('browser:create', url),
    close: (id) => ipcRenderer.invoke('browser:close', id),
    activate: (id) => ipcRenderer.invoke('browser:activate', id),
    navigate: (id, input) => ipcRenderer.invoke('browser:navigate', id, String(input)),
    back: (id) => ipcRenderer.invoke('browser:back', id),
    forward: (id) => ipcRenderer.invoke('browser:forward', id),
    reload: (id) => ipcRenderer.invoke('browser:reload', id),
    stop: (id) => ipcRenderer.invoke('browser:stop', id),
    zoom: (id, d) => ipcRenderer.invoke('browser:zoom', id, d),
    setBounds: (r) => ipcRenderer.invoke('browser:bounds', r),
    list: () => ipcRenderer.invoke('browser:list'),
    downloads: () => Promise.resolve([]),
    onUpdate: (cb) => { const f = (_e, tabs) => cb(tabs); ipcRenderer.on('bishwa:tabs', f); return () => ipcRenderer.removeListener('bishwa:tabs', f) },
  },
})
