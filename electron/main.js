const { app, BrowserWindow, dialog, ipcMain, Menu, shell } = require('electron');
const { spawn } = require('child_process');
const fs = require('fs');
const net = require('net');
const path = require('path');
const os = require('os');
const LOG = path.join(os.tmpdir(), 'handwrite-electron.log');
function log(...args) { try { fs.appendFileSync(LOG, new Date().toISOString() + ' ' + args.map(String).join(' ') + '\n'); } catch (_) {} }
process.on('uncaughtException', (e) => log('UNCAUGHT', e && e.stack || e));
process.on('unhandledRejection', (e) => log('REJECT', e && e.stack || e));
log('start', process.execPath, 'runAsNode=', process.env.ELECTRON_RUN_AS_NODE);

const APP_NAME = 'Handwrite-plot';
let server = null;
let win = null;
let serverData = null;
let quitting = false;

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.once('error', reject);
    s.listen(0, '127.0.0.1', () => {
      const p = s.address().port;
      s.close(() => resolve(p));
    });
  });
}

function findPython(root) {
  const candidates = [
    process.env.HANDWRITE_PYTHON,
    path.join(root, '.venv', 'Scripts', 'python.exe'),
    path.join(path.dirname(root), '.venv', 'Scripts', 'python.exe'),
    path.join(os.homedir(), '.dsh', 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'python.exe'),
  ].filter(Boolean);
  for (const c of candidates) {
    if (fs.existsSync(c)) return c;
  }
  return 'python';
}

function serverCommand() {
  const packaged = path.join(process.resourcesPath, 'Handwrite-server', 'Handwrite-server.exe');
  if (app.isPackaged && fs.existsSync(packaged)) {
    return { cmd: packaged, cwd: path.dirname(packaged), data: path.join(path.dirname(packaged), 'data') };
  }
  const root = path.join(__dirname, '..');
  const source = path.join(root, 'dist-server', 'Handwrite-server', 'Handwrite-server.exe');
  if (process.env.HANDWRITE_USE_DIST === '1' && fs.existsSync(source)) {
    return { cmd: source, cwd: path.dirname(source), data: path.join(path.dirname(source), 'data') };
  }
  const py = findPython(root);
  return {
    cmd: py,
    args: [path.join(root, 'server.py')],
    cwd: root,
    data: path.join(root, 'data'),
  };
}

async function waitHealth(port, timeoutMs = 30000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const r = await fetch(`http://127.0.0.1:${port}/api/health`);
      if (r.ok) return true;
    } catch (_) { /* server starting */ }
    await new Promise(r => setTimeout(r, 250));
  }
  return false;
}

async function startServer() {
  const info = serverCommand();
  serverData = process.env.HANDWRITE_DATA || info.data;
  fs.mkdirSync(serverData, { recursive: true });
  for (let attempt = 1; attempt <= 3; attempt++) {
    const port = await freePort();
    let earlyExit = null;
    const args = [...(info.args || []), '--port', String(port), '--strict-port'];
    const child = spawn(info.cmd, args, {
      cwd: info.cwd,
      env: { ...process.env, PYTHONIOENCODING: 'utf-8', HANDWRITE_DATA: serverData },
      windowsHide: true,
      stdio: 'ignore',
    });
    child.once('exit', (code) => {
      earlyExit = code;
      if (server === child && !quitting && code !== 0) {
        dialog.showErrorBox(APP_NAME, `Сервер завершился с кодом ${code}.`);
      }
    });
    const deadline = Date.now() + 30000;
    while (Date.now() < deadline && earlyExit === null) {
      try {
        const r = await fetch(`http://127.0.0.1:${port}/api/health`);
        if (r.ok) {
          const body = await r.json().catch(() => null);
          if (body && body.app === 'PERO') {
            server = child;
            return port;
          }
        }
      } catch (_) { /* server starting */ }
      await new Promise(r => setTimeout(r, 200));
    }
    try { child.kill(); } catch (_) {}
    if (earlyExit !== 3) break;
  }
  throw new Error('Сервер Handwrite-plot не запустился.');
}

function stopServer() {
  if (!server) return;
  try {
    if (process.platform === 'win32') {
      spawn('taskkill', ['/pid', String(server.pid), '/t', '/f'], { windowsHide: true, stdio: 'ignore' });
    } else {
      server.kill();
    }
  } catch (_) { /* ignore */ }
  server = null;
}

async function createWindow() {
  const port = await startServer();
  win = new BrowserWindow({
    width: 1500,
    height: 950,
    minWidth: 1000,
    minHeight: 650,
    show: false,
    backgroundColor: '#0b0f15',
    title: APP_NAME,
    icon: path.join(__dirname, '..', 'assets', 'app.ico'),
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  const menu = Menu.buildFromTemplate([
    {
      label: 'Файл',
      submenu: [
        { label: 'Папка данных', click: () => { if (serverData) shell.openPath(serverData); } },
        { type: 'separator' },
        { label: 'Выход', role: 'quit' },
      ],
    },
    {
      label: 'Правка',
      submenu: [
        { label: 'Отменить', role: 'undo' },
        { label: 'Повторить', role: 'redo' },
        { type: 'separator' },
        { label: 'Вырезать', role: 'cut' },
        { label: 'Копировать', role: 'copy' },
        { label: 'Вставить', role: 'paste' },
        { label: 'Выделить всё', role: 'selectAll' },
      ],
    },
    {
      label: 'Вид',
      submenu: [
        { label: 'Обновить', role: 'reload' },
        { label: 'Во весь экран', role: 'togglefullscreen' },
      ],
    },
  ]);
  win.setMenu(menu);
  win.once('ready-to-show', () => win.show());
  win.on('closed', () => { win = null; });
  await win.loadURL(`http://127.0.0.1:${port}/?desktop=1`);
}

log('app object', typeof app, app && typeof app.requestSingleInstanceLock);
const gotLock = app.requestSingleInstanceLock();
log('lock', gotLock);
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    if (win) {
      if (win.isMinimized()) win.restore();
      win.focus();
    }
  });

  app.whenReady().then(async () => {
    log('ready');
    ipcMain.handle('app:quit', () => { quitting = true; app.quit(); });
    ipcMain.handle('app:openData', async () => {
      if (!serverData) return false;
      fs.mkdirSync(serverData, { recursive: true });
      const result = await shell.openPath(serverData);
      return !result;
    });
    try {
      await createWindow();
      log('window created');
    } catch (err) {
      dialog.showErrorBox(APP_NAME, String(err && err.stack ? err.stack : err));
      app.quit();
    }
  });

  app.on('window-all-closed', () => {
    quitting = true;
    stopServer();
    app.quit();
  });
  app.on('before-quit', () => {
    quitting = true;
    stopServer();
  });
}
