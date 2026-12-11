/**
 * Rotas do módulo no fim do endereço: #fiscal/notas?nota=ID. Serve para link direto e para o botão
 * Voltar fechar a gaveta. Só o trecho depois de # muda, e só com a tela do Fiscal aberta: fora dela
 * o endereço volta a ser o do Piu Core, e a última tela do módulo fica guardada para a volta.
 */
import { useSyncExternalStore, type ReactNode } from 'react';
import { createPath, parsePath, Router, type Location, type Navigator, type To } from 'react-router-dom';

type Acao = 'POP' | 'PUSH' | 'REPLACE';
interface Estado { local: Location; acao: Acao }

const PREFIXO = '#fiscal';

/** Caminho do módulo escrito no hash, ou null se o hash não é do Fiscal. Aceita #fiscal... e #/fiscal... */
export function lerHash(hash: string) {
  const m = /^#\/?fiscal(?=$|[/?#])(.*)$/.exec(hash);
  if (!m) return null;
  const p = parsePath(m[1] ?? '');
  return { pathname: p.pathname || '/', search: p.search ?? '', hash: p.hash ?? '' };
}

const caminho = (to: To) => {
  const p = typeof to === 'string' ? parsePath(to) : to;
  return { pathname: p.pathname || '/', search: p.search ?? '', hash: p.hash ?? '' };
};

export const hashDe = (to: To) => PREFIXO + createPath(caminho(to));

export function criarRota(ativo: () => boolean) {
  let estado: Estado = { local: { ...caminho('/'), state: null, key: 'default' }, acao: 'POP' };
  const ouvintes = new Set<() => void>();

  const mudar = (local: Location, acao: Acao) => {
    estado = { local, acao };
    ouvintes.forEach((l) => l());
  };

  const endereco = (fim: string) => window.location.pathname + window.location.search + fim;

  const gravar = (modo: 'pushState' | 'replaceState') => {
    const { state, key } = estado.local;
    window.history[modo]({ fiscal: { usr: state, key } }, '', endereco(hashDe(estado.local)));
  };

  /** Adota o que está no endereço, se for do Fiscal. */
  const ler = () => {
    const p = lerHash(window.location.hash);
    if (!p) return false;
    const salvo = (window.history.state as { fiscal?: { usr?: unknown; key?: string } } | null)?.fiscal;
    const novo: Location = { ...p, state: salvo?.usr ?? null, key: salvo?.key ?? 'default' };
    const atual = estado.local;
    if (createPath(novo) !== createPath(atual) || novo.key !== atual.key) mudar(novo, 'POP');
    return true;
  };

  const ir = (to: To, state: unknown, acao: 'PUSH' | 'REPLACE') => {
    mudar({ ...caminho(to), state: state ?? null, key: Math.random().toString(36).slice(2, 10) }, acao);
    if (ativo()) gravar(acao === 'PUSH' ? 'pushState' : 'replaceState');
  };

  const navegador: Navigator = {
    createHref: hashDe,
    push: (to, state) => ir(to, state, 'PUSH'),
    replace: (to, state) => ir(to, state, 'REPLACE'),
    // fora da tela do Fiscal o histórico é do Piu Core
    go: (passos) => { if (ativo()) window.history.go(passos); },
  };

  return {
    navegador,
    assinar: (l: () => void) => {
      ouvintes.add(l);
      return () => { ouvintes.delete(l); };
    },
    estado: () => estado,
    ler,
    /** A tela abriu: vale o endereço, se for do Fiscal; senão grava nele a tela guardada. */
    ativar: () => { if (!ler()) gravar('replaceState'); },
    /** A tela fechou: tira o #fiscal do endereço. */
    sair: () => { if (lerHash(window.location.hash)) window.history.replaceState(null, '', endereco('')); },
    irPara: (to: To) => ir(to, null, 'PUSH'),
  };
}

export type Rota = ReturnType<typeof criarRota>;

export function RotaFiscal({ rota, children }: { rota: Rota; children: ReactNode }) {
  const { local, acao } = useSyncExternalStore(rota.assinar, rota.estado);
  return (
    <Router location={local} navigator={rota.navegador} navigationType={acao as Parameters<typeof Router>[0]['navigationType']}>
      {children}
    </Router>
  );
}
