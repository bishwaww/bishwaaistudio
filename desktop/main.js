// Bishwa AI Studio — desktop shell.
// Starts the local studio backend (and Ollama) when needed, shows the studio UI, and hosts the built-in
// browser as sandboxed WebContentsView tabs. All IPC is accepted only from the studio window.
const { app, BrowserWindow, WebContentsView, ipcMain, session, shell, nativeTheme, Menu, dialog } = require('electron')
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')

const UI_URL = 'http://localhost:3000'
const API = 'http://127.0.0.1:8000/api'
const OLLAMA = 'http://127.0.0.1:11434/api/version'
const DEFAULT_ROOT = 'D:\\AI Office\\bishwa-ai-studio'

nativeTheme.themeSource = 'dark'
if (!app.requestSingleInstanceLock()) { app.quit() }

let win = null
let splash = null
let backend = null          // child process we started (only this one is ours to stop)
let quitting = false

// ------------------------------------------------------------------ config (where the studio lives)
function configPath() { return path.join(app.getPath('userData'), 'config.json') }
function studioRoot() {
  if (!app.isPackaged) return path.resolve(__dirname, '..')
  try { const c = JSON.parse(fs.readFileSync(configPath(), 'utf8')); if (c.root && fs.existsSync(c.root)) return c.root } catch { /* first run */ }
  return DEFAULT_ROOT
}
function saveRoot(root) {
  fs.mkdirSync(path.dirname(configPath()), { recursive: true })
  fs.writeFileSync(configPath(), JSON.stringify({ root }, null, 2))
}

async function up(url, ms = 2000) {
  try { const r = await fetch(url, { signal: AbortSignal.timeout(ms) }); return r.ok } catch { return false }
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

function ollamaExe() {
  const p = path.join(process.env.LOCALAPPDATA || '', 'Programs', 'Ollama', 'ollama.exe')
  return fs.existsSync(p) ? p : null
}

async function ensureServices() {
  if (!(await up(OLLAMA))) {
    const exe = ollamaExe()
    if (exe) spawn(exe, ['serve'], { detached: true, stdio: 'ignore', windowsHide: true }).unref()
  }
  if (await up(`${API}/health`)) return true   // already running (e.g. started by start.ps1)
  let root = studioRoot()
  let py = path.join(root, 'backend', '.venv', 'Scripts', 'python.exe')
  if (!fs.existsSync(py)) {
    const pick = await dialog.showOpenDialog({ title: 'Where is the bishwa-ai-studio folder?', properties: ['openDirectory'] })
    if (pick.canceled || !pick.filePaths[0]) return false
    root = pick.filePaths[0]; py = path.join(root, 'backend', '.venv', 'Scripts', 'python.exe')
    if (!fs.existsSync(py)) { dialog.showErrorBox('Bishwa AI Studio', 'That folder has no backend\\.venv. Run setup.ps1 in it first.'); return false }
    saveRoot(root)
  }
  const logDir = path.join(root, 'storage'); fs.mkdirSync(logDir, { recursive: true })
  const out = fs.openSync(path.join(logDir, 'app.log'), 'a')
  backend = spawn(py, [path.join(root, 'backend', 'run.py')], { cwd: path.join(root, 'backend'), windowsHide: true, stdio: ['ignore', out, out] })
  backend.on('exit', () => { backend = null })
  for (let i = 0; i < 60; i++) { if (await up(`${API}/health`)) return true; await sleep(500) }
  return false
}

function stopOurBackend() {
  if (backend && !backend.killed) { try { backend.kill() } catch { /* already gone */ } }
}

// ------------------------------------------------------------------ built-in browser
const tabs = new Map()          // id -> { view, favicon }
let activeTab = null
let viewBounds = null           // null = browser page not visible
let nextId = 1

function browserSession() {
  const ses = session.fromPartition('persist:bishwa-browser')
  if (!ses.__configured) {
    ses.__configured = true
    ses.setPermissionRequestHandler((_wc, perm, cb) => cb(['fullscreen', 'clipboard-sanitized-write', 'notifications'].includes(perm)))
    ses.on('will-download', (_e, item) => {
      item.setSavePath(path.join(app.getPath('downloads'), item.getFilename()))
    })
  }
  return ses
}

function tabState() {
  return [...tabs.entries()].map(([id, t]) => {
    const wc = t.view.webContents
    return { id, title: wc.getTitle(), url: wc.getURL(), loading: wc.isLoading(), favicon: t.favicon,
      canGoBack: wc.navigationHistory.canGoBack(), canGoForward: wc.navigationHistory.canGoForward(), active: id === activeTab }
  })
}
function pushTabs() { if (win && !win.isDestroyed()) win.webContents.send('bishwa:tabs', tabState()) }

function layout() {
  for (const [id, t] of tabs) {
    const show = id === activeTab && viewBounds
    t.view.setVisible(!!show)
    if (show) t.view.setBounds(viewBounds)
  }
}

function normalizeInput(input) {
  const s = String(input || '').trim()
  if (!s) return 'https://www.google.com'
  if (/^https?:\/\//i.test(s)) return s
  if (/^[\w-]+(\.[\w-]+)+(:\d+)?(\/.*)?$/.test(s) && !/\s/.test(s)) return `https://${s}`
  return `https://www.google.com/search?q=${encodeURIComponent(s)}`
}

function safeUrl(u) {
  try { const p = new URL(u); return ['http:', 'https:'].includes(p.protocol) } catch { return false }
}

function createTab(url) {
  const view = new WebContentsView({ webPreferences: { session: browserSession(), sandbox: true, contextIsolation: true, nodeIntegration: false } })
  const id = nextId++
  tabs.set(id, { view, favicon: null })
  win.contentView.addChildView(view)
  const wc = view.webContents
  wc.setWindowOpenHandler(({ url: u }) => { if (safeUrl(u)) createTab(u); return { action: 'deny' } })
  for (const ev of ['did-start-loading', 'did-stop-loading', 'page-title-updated', 'did-navigate', 'did-navigate-in-page']) wc.on(ev, pushTabs)
  wc.on('page-favicon-updated', (_e, icons) => { const t = tabs.get(id); if (t) { t.favicon = icons[0] || null; pushTabs() } })
  wc.on('will-navigate', (e, u) => { if (!safeUrl(u)) e.preventDefault() })
  activeTab = id
  wc.loadURL(safeUrl(url || '') ? url : 'https://www.google.com')
  layout(); pushTabs()
  return id
}

function closeTab(id) {
  const t = tabs.get(id); if (!t) return
  win.contentView.removeChildView(t.view); t.view.webContents.close(); tabs.delete(id)
  if (activeTab === id) activeTab = [...tabs.keys()].pop() ?? null
  layout(); pushTabs()
}

// IPC: only from the studio window, with checked arguments.
function handle(channel, fn) {
  ipcMain.handle(channel, (e, ...args) => {
    if (!win || e.sender !== win.webContents) throw new Error('forbidden')
    return fn(...args)
  })
}
const num = (v) => { const n = Number(v); if (!Number.isInteger(n)) throw new Error('bad id'); return n }
const tabWc = (id) => { const t = tabs.get(num(id)); if (!t) throw new Error('no such tab'); return t.view.webContents }

handle('browser:create', (url) => createTab(typeof url === 'string' ? normalizeInput(url) : undefined))
handle('browser:close', (id) => closeTab(num(id)))
handle('browser:activate', (id) => { if (tabs.has(num(id))) { activeTab = num(id); layout(); pushTabs() } })
handle('browser:navigate', (id, input) => tabWc(id).loadURL(normalizeInput(input)))
handle('browser:back', (id) => tabWc(id).navigationHistory.goBack())
handle('browser:forward', (id) => tabWc(id).navigationHistory.goForward())
handle('browser:reload', (id) => tabWc(id).reload())
handle('browser:stop', (id) => tabWc(id).stop())
handle('browser:zoom', (id, d) => { const wc = tabWc(id); wc.setZoomFactor(Math.min(3, Math.max(0.3, wc.getZoomFactor() + Number(d || 0)))) })
handle('browser:list', () => tabState())
handle('browser:bounds', (r) => {
  if (r && ['x', 'y', 'width', 'height'].every((k) => Number.isFinite(r[k]))) {
    viewBounds = { x: Math.round(r.x), y: Math.round(r.y), width: Math.max(0, Math.round(r.width)), height: Math.max(0, Math.round(r.height)) }
  } else viewBounds = null
  layout()
})
handle('app:restart', async () => {
  try { await fetch(`${API}/system/restart`, { method: 'POST', headers: { Origin: 'http://localhost:3000' } }) } catch { /* already down */ }
  stopOurBackend()
  for (let i = 0; i < 20 && (await up(`${API}/health`, 500)); i++) await sleep(300)
  app.relaunch(); quitting = true; app.exit(0)
})
handle('app:openPath', (p) => { if (typeof p === 'string' && fs.existsSync(p)) shell.openPath(p) })

// ------------------------------------------------------------------ windows
function createSplash() {
  splash = new BrowserWindow({ width: 420, height: 300, frame: false, resizable: false, backgroundColor: '#0A0A0A', show: true,
    icon: path.join(__dirname, 'build', 'icon.png'), webPreferences: { sandbox: true, contextIsolation: true } })
  splash.loadFile(path.join(__dirname, 'splash.html'))
}

function createWindow() {
  win = new BrowserWindow({
    width: 1500, height: 940, minWidth: 1000, minHeight: 640, show: false, backgroundColor: '#0A0A0A',
    title: 'Bishwa AI Studio', icon: path.join(__dirname, 'build', 'icon.png'), autoHideMenuBar: true,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), sandbox: true, contextIsolation: true, nodeIntegration: false },
  })
  Menu.setApplicationMenu(null)
  // Links the studio opens (e.g. in Claude chat) go to the built-in browser.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (safeUrl(url)) { createTab(url); win.webContents.send('bishwa:goto', '/browser') }
    return { action: 'deny' }
  })
  win.webContents.on('will-navigate', (e, u) => { if (!u.startsWith(UI_URL)) { e.preventDefault(); if (safeUrl(u)) { createTab(u); win.webContents.send('bishwa:goto', '/browser') } } })
  win.webContents.on('before-input-event', (_e, input) => {
    if (input.type === 'keyDown' && input.control && input.shift && input.key.toLowerCase() === 'i') win.webContents.toggleDevTools()
  })
  win.loadURL(UI_URL)
  win.once('ready-to-show', () => { win.show(); win.maximize(); if (splash && !splash.isDestroyed()) splash.close() })
  win.on('closed', () => { win = null })
}

app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus() } })

app.whenReady().then(async () => {
  createSplash()
  const ok = await ensureServices()
  if (!ok) {
    dialog.showErrorBox('Bishwa AI Studio', `The studio could not start. Check ${path.join(studioRoot(), 'storage', 'app.log')}`)
    app.quit(); return
  }
  createWindow()
})

app.on('window-all-closed', () => { app.quit() })
app.on('before-quit', () => { quitting = true; stopOurBackend() })
