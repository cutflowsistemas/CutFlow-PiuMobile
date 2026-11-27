import { fileURLToPath } from 'node:url';
import { defineConfig } from 'vitest/config';
import react from '@vitejs/plugin-react';
import { saidaCutflow } from './scripts/saida-cutflow.mjs';

const aqui = (p: string) => fileURLToPath(new URL(p, import.meta.url));
const destino = aqui('../../local/fiscal');

export default defineConfig(({ mode }) => ({
  plugins: [react(), saidaCutflow({ web: aqui('.'), destino })],
  resolve: { alias: { '@nay/shared': aqui('./shared/index.ts') } },
  // no modo de testes o React precisa da versão de desenvolvimento (act)
  define: mode === 'test' ? {} : { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    // um arquivo só, para entrar na página do CutFlow como os outros módulos
    lib: { entry: aqui('./src/main.tsx'), formats: ['iife' as const], name: 'CutFlowFiscal', fileName: () => 'fiscal.js' },
    outDir: destino,
    emptyOutDir: false,
    target: ['chrome111', 'edge111', 'firefox113', 'safari16.4'],
    copyPublicDir: false,
    reportCompressedSize: false,
    chunkSizeWarningLimit: 5000,
  },
  test: {
    environment: 'jsdom',
    setupFiles: ['./test/setup.ts'],
    css: false,
  },
}));
