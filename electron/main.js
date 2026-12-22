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
const IS_WIN = process.platform === 'win32';
const SERVER_BIN = IS_WIN ? 'Handwrite-server.exe' : 'Handwrite-server';
let server = null;
let win = null;
let serverData = null;
let quitting = false;
let lastDownloadPath = null;
const downloadedPaths = new Set();
let downloadHookAttached = false;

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
  const candidates = IS_WIN
    ? [
        process.env.HANDWRITE_PYTHON,
        path.join(root, '.venv', 'Scripts', 'python.exe'),
        path.join(path.dirname(root), '.venv', 'Scripts', 'python.exe'),
        path.join(os.homedir(), '.dsh', 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'python.exe'),
      ]
    : [
        process.env.HANDWRITE_PYTHON,
        path.join(root, '.venv', 'bin', 'python3'),
        path.join(root, '.venv', 'bin', 'python'),
        path.join(path.dirname(root), '.venv', 'bin', 'python3'),
        path.join(path.dirname(root), '.venv', 'bin', 'python'),
      ];
  for (const c of candidates.filter(Boolean)) {
    if (fs.existsSync(c)) return c;
  }
  return IS_WIN ? 'python' : 'python3';
}

function ensureExecutable(binPath) {
  if (IS_WIN) return;
  try {
    const st = fs.statSync(binPath);
    if ((st.mode & 0o111) === 0) fs.chmodSync(binPath, st.mode | 0o755);
  } catch (_) { /* read-only mount already has +x */ }
}

function isWritableDir(dir) {
  try {
    fs.mkdirSync(dir, { recursive: true });
    const probe = path.join(dir, `.write_probe_${process.pid}`);
    fs.writeFileSync(probe, '');
    fs.unlinkSync(probe);
    return true;
  } catch (_) {
    return false;
  }
}

function seedBundledFonts(bundledDataDir, targetDataDir) {
  try {
    const editionSrc = path.join(bundledDataDir, 'edition.json');
    const editionDst = path.join(targetDataDir, 'edition.json');
    if (fs.existsSync(editionSrc) && !fs.existsSync(editionDst)) {
      fs.copyFileSync(editionSrc, editionDst);
    }
    const srcFonts = path.join(bundledDataDir, 'fonts');
    if (!fs.existsSync(srcFonts)) return;
    const dstFonts = path.join(targetDataDir, 'fonts');
    fs.mkdirSync(dstFonts, { recursive: true });
    for (const name of fs.readdirSync(srcFonts)) {
      const srcFile = path.join(srcFonts, name);
      const dstFile = path.join(dstFonts, name);
      if (!fs.existsSync(dstFile) && fs.statSync(srcFile).isFile()) {
        fs.copyFileSync(srcFile, dstFile);
      }
    }
  } catch (_) { /* ignore */ }
}

function resolveDataDir(preferredDir) {
  if (process.env.HANDWRITE_DATA) {
    fs.mkdirSync(process.env.HANDWRITE_DATA, { recursive: true });
    return process.env.HANDWRITE_DATA;
  }
  // AppImage mounts its resources in a temporary read-only /tmp/.mount_* directory,
  // and .deb installs into /opt/Handwrite-plot (root-owned). Fall back to userData
  // (~/.config/Handwrite-plot/data on Linux) whenever preferredDir is read-only
  // or inside an ephemeral AppImage mount.
  if (!process.env.APPIMAGE && isWritableDir(preferredDir)) {
    return preferredDir;
  }
  const fallback = path.join(app.getPath('userData'), 'data');
  fs.mkdirSync(fallback, { recursive: true });
  seedBundledFonts(preferredDir, fallback);
  return fallback;
}

function serverCommand() {
  const packaged = path.join(process.resourcesPath, 'Handwrite-server', SERVER_BIN);
  if (app.isPackaged && fs.existsSync(packaged)) {
    ensureExecutable(packaged);
    return { cmd: packaged, cwd: path.dirname(packaged), data: path.join(path.dirname(packaged), 'data') };
  }
  const root = path.join(__dirname, '..');
  const source = path.join(root, 'dist-server', 'Handwrite-server', SERVER_BIN);
  if (process.env.HANDWRITE_USE_DIST === '1' && fs.existsSync(source)) {
    ensureExecutable(source);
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
  serverData = resolveDataDir(info.data);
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
    icon: path.join(__dirname, '..', 'assets', IS_WIN ? 'app.ico' : 'app.png'),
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
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https:\/\/github\.com\//i.test(String(url || ''))) {
      shell.openExternal(url);
    }
    return { action: 'deny' };
  });
  if (!downloadHookAttached) {
    downloadHookAttached = true;
    win.webContents.session.on('will-download', (_event, item) => {
      const filename = item.getFilename() || 'file';
      item.once('done', (_e, state) => {
        if (!win || win.isDestroyed()) return;
        if (state === 'completed') {
          const savePath = item.getSavePath();
          if (savePath) {
            lastDownloadPath = savePath;
            downloadedPaths.add(savePath);
          }
          win.webContents.send('download:done', {
            filename: savePath ? path.basename(savePath) : filename,
            path: savePath || '',
            state: 'completed',
          });
        } else if (state === 'interrupted') {
          win.webContents.send('download:done', {
            filename,
            path: '',
            state: 'interrupted',
          });
        }
      });
    });
  }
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
    ipcMain.handle('app:showInFolder', async (_event, filePath) => {
      const target = (typeof filePath === 'string' && filePath) ? filePath : lastDownloadPath;
      if (!target || !downloadedPaths.has(target) || !fs.existsSync(target)) return false;
      shell.showItemInFolder(target);
      return true;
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
