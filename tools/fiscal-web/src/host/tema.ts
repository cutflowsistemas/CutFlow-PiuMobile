/**
 * Tema: quem manda é o CutFlow (html[data-tema]; '' é o escuro padrão). O módulo copia o tema para a
 * raiz do Shadow DOM e o botão de tema dele chama o aplicarTema do app.
 */
import { useSyncExternalStore } from 'react';
import { cutflow } from './cutflow';

export const temaAtual = () => document.documentElement.dataset.tema ?? '';

export function assinarTema(avisar: () => void) {
  const observador = new MutationObserver(avisar);
  observador.observe(document.documentElement, { attributes: true, attributeFilter: ['data-tema'] });
  document.addEventListener('cf-tema', avisar);
  return () => {
    observador.disconnect();
    document.removeEventListener('cf-tema', avisar);
  };
}

/** O CSS original depende de data-theme: todo tema CutFlow é escuro, menos o claro. */
export function espelharTema(raiz: HTMLElement) {
  const tema = temaAtual();
  if (tema) raiz.dataset.tema = tema;
  else delete raiz.dataset.tema;
  raiz.dataset.theme = tema === 'claro' ? 'light' : 'dark';
}

export const useTemaClaro = () => useSyncExternalStore(assinarTema, () => temaAtual() === 'claro');

export function alternarTema() {
  cutflow().aplicarTema?.(temaAtual() === 'claro' ? '' : 'claro');
}
