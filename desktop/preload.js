// Ponte mínima entre a página e a janela: só o seletor de pasta (destino do backup).
// sandbox ligado: aqui só existe o "electron" restrito; nada de Node para a página.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('cutflow', { escolherPasta: () => ipcRenderer.invoke('escolher-pasta') });
