/**
 * O módulo roda dentro de um Shadow DOM na página do Piu Core. Aqui fica tudo o que, num app sozinho,
 * seria `document`: onde abrir diálogos, qual elemento tem o foco, onde o evento nasceu e se a tela
 * do Fiscal está à vista. Sem configuração (testes de componente), vale o próprio documento.
 */
interface Ambiente {
  /** elemento que faz o papel do <body> dentro do Shadow DOM */
  corpo: HTMLElement;
  /** a tela do Fiscal está aberta no Piu Core? */
  ativo: () => boolean;
  /** elemento do Piu Core que rola a tela do módulo (no celular quem rola é a janela) */
  area?: () => Element | null;
}

let ambiente: Ambiente | null = null;

export function configurarDom(a: Ambiente | null) {
  ambiente = a;
}

/** Destino dos portais (diálogos): fica dentro do Shadow DOM, senão perderia o estilo. */
export const alvoPortal = (): HTMLElement => ambiente?.corpo ?? document.body;

/** Atalhos de teclado globais só valem com a tela do Fiscal aberta. */
export const moduloAtivo = () => ambiente?.ativo() ?? true;

/** document.activeElement para no Shadow DOM; este desce até o elemento realmente focado. */
export function elementoFocado(): HTMLElement | null {
  let el = document.activeElement;
  while (el?.shadowRoot?.activeElement) el = el.shadowRoot.activeElement;
  return el as HTMLElement | null;
}

/** Elemento em que o evento nasceu. Num ouvinte do documento, `target` seria só o quadro do módulo. */
export const origemDoEvento = (e: Event) => (e.composedPath()[0] ?? e.target) as Node;

export function rolarAoTopo() {
  const opcoes: ScrollToOptions = { top: 0, behavior: 'smooth' };
  ambiente?.area?.()?.scrollTo?.(opcoes);
  window.scrollTo?.(opcoes);
}
