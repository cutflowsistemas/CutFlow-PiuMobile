// Janela do programa (Electron): liga o servidor escondido, mostra a página e,
// ao fechar a janela, desliga o servidor e os núcleos do encaixe junto.
const { app, BrowserWindow, Menu, dialog, ipcMain, nativeTheme } = require('electron');
const { spawn, execFile } = require('child_process');
const http = require('http');
const path = require('path');

const PORT = 8080;
const URL = `http://127.0.0.1:${PORT}/`;
// instalado: servidor\server.exe (compilado com Nuitka) ao lado do .exe; em desenvolvimento: o repositório
const ROOT = app.isPackaged ? path.join(path.dirname(process.execPath), 'servidor') : path.join(__dirname, '..');
const CMD = app.isPackaged ? [path.join(ROOT, 'server.exe')] : ['py', '-3', 'server.py'];
const LOCAL = path.join(process.env.LOCALAPPDATA || app.getPath('userData'), 'EncaixeChapa');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let server = null;
let win = null;

function alive() {
  return new Promise((resolve) => {
    const req = http.get(URL, { timeout: 1500 }, (res) => { res.resume(); resolve(true); });
    req.on('error', () => resolve(false));
    req.on('timeout', () => { req.destroy(); resolve(false); });
  });
}

async function startServer() {
  if (await alive()) return true; // já ligado (outra cópia ou desenvolvimento): só usa
  const env = { ...process.env };
  // dados fora da pasta do programa: atualizar ou desinstalar nunca apaga projetos
  if (!env.NEST_DATA) env.NEST_DATA = path.join(LOCAL, 'data');
  if (!env.NEST_MODULES) env.NEST_MODULES = path.join(LOCAL, 'modulos');
  if (!env.NEST_LICENSE) env.NEST_LICENSE = path.join(LOCAL, 'licenca.cflic');
  server = spawn(CMD[0], CMD.slice(1), { cwd: ROOT, env, windowsHide: true, stdio: 'ignore' });
  server.on('exit', () => { server = null; });
  server.on('error', () => { server = null; }); // server.exe ausente ou bloqueado (antivírus): cai no aviso abaixo
  for (let i = 0; i < 100; i++) {
    if (await alive()) return true;
    if (!server) break;
    await sleep(200);
  }
  return false;
}

function stopServer() {
  // /T leva junto os processos do encaixe (núcleos do Python e o motor)
  if (server) execFile('taskkill', ['/PID', String(server.pid), '/T', '/F'], { windowsHide: true }, () => {});
}

function createWindow() {
  win = new BrowserWindow({
    width: 1440, height: 900, minWidth: 900, minHeight: 600, show: false,
    title: 'Piu Core', backgroundColor: '#0b0f14',
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, preload: path.join(__dirname, 'preload.js') },
  });
  // a página avisa ao sair com algo por gravar; aqui ela grava sozinha (keepalive), então a janela fecha
  win.webContents.on('will-prevent-unload', (e) => e.preventDefault());
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }));
  win.webContents.on('will-navigate', (e, url) => { if (!url.startsWith(URL)) e.preventDefault(); });
  win.once('ready-to-show', () => { win.maximize(); win.show(); });
  win.loadURL(URL);
}

// destino do backup: só a nossa janela, na nossa página (frame principal), abre o seletor de pasta
ipcMain.handle('escolher-pasta', async (e) => {
  if (!win || e.sender !== win.webContents || !e.senderFrame || e.senderFrame !== win.webContents.mainFrame
      || !e.senderFrame.url.startsWith(URL)) return null;
  const r = await dialog.showOpenDialog(win, { properties: ['openDirectory', 'createDirectory'] });
  return r.canceled || !r.filePaths.length ? null : r.filePaths[0];
});

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on('second-instance', () => { if (win) { if (win.isMinimized()) win.restore(); win.focus(); } });
  app.whenReady().then(async () => {
    Menu.setApplicationMenu(null);
    nativeTheme.themeSource = 'dark'; // barra de título escura, como a página
    if (!(await startServer())) {
      dialog.showErrorBox('Encaixe Chapa', `O servidor não ligou. Outro programa pode estar usando a porta ${PORT}.`);
      stopServer();
      app.quit();
      return;
    }
    createWindow();
  });
  app.on('window-all-closed', async () => {
    await sleep(2500); // tempo para a página terminar de gravar
    stopServer();
    app.quit();
  });
}
