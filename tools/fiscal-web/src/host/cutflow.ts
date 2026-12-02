/**
 * O que o módulo usa do app do Piu Core (app.js). São funções e objetos globais de um script clássico,
 * então só são lidos na hora do uso.
 */
export interface TelaModulo {
  open: () => void;
  rev: () => number | null;
  refresh: () => Promise<void>;
}

export interface JanelaCutflow {
  /** GET sem corpo, POST com corpo; põe os cabeçalhos que o servidor exige. Erro = Error com `status`. */
  api?: (path: string, body?: unknown) => Promise<unknown>;
  showView?: (view: string) => void;
  aplicarTema?: (id: string) => void;
  NestLocal?: { views: Record<string, unknown> };
}

export const cutflow = () => window as unknown as JanelaCutflow;
