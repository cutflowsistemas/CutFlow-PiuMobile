/**
 * Liga o Fiscal ao Piu Core como os outros módulos: cria o ícone, o botão da barra e a tela, e registra
 * NestLocal.views.fiscal = {open, rev, refresh}. O app React só é montado na primeira abertura, dentro
 * de um Shadow DOM, para o CSS do Fiscal e o do Piu Core não se misturarem.
 */
import { createRoot } from 'react-dom/client';
import { QueryClient } from '@tanstack/react-query';
import { App } from '../App';
import { cutflow, type TelaModulo } from './cutflow';
import { configurarDom } from './dom';
import { CSS } from './estilos';
import { criarRota, lerHash } from './rota';
import { assinarTema, espelharTema } from './tema';

const VISTA = 'fiscal';

const ICONE = '<rect x="25" y="27" width="5" height="4" rx="1" fill="var(--ac)" stroke="none"/>'
  + '<path d="M14 12h20v25l-3.3-2.2-3.4 2.2-3.3-2.2-3.3 2.2-3.4-2.2L14 37ZM19 18.5h10M19 23.5h10M19 29h2"/>';

function criarIcone() {
  const defs = document.querySelector('svg symbol')?.parentNode;
  if (!defs || document.getElementById('i-fiscal')) return;
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'symbol');
  s.id = 'i-fiscal';
  s.setAttribute('viewBox', '9 9 30 30');
  s.setAttribute('stroke-width', '2.3');
  s.innerHTML = ICONE;
  defs.appendChild(s);
}

/** Na barra, o Fiscal vem antes dos outros módulos de gestão (ordem do mockup); sem eles, antes de Presets. */
function criarBotao() {
  const antes = document.querySelector('.nav[data-view="indicadores"],.nav[data-view="custos"],.nav[data-view="producao"]')
    ?? document.querySelector('.nav[data-view="presets"]');
  if (!antes || document.querySelector(`.nav[data-view="${VISTA}"]`)) return;
  const b = document.createElement('button');
  b.type = 'button';
  b.className = 'nav';
  b.dataset.view = VISTA;
  b.dataset.local = VISTA;
  b.dataset.tip = 'Fiscal';
  b.setAttribute('aria-label', 'Fiscal');
  b.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-fiscal"/></svg><span>Fiscal</span>';
  antes.parentNode!.insertBefore(b, antes);
}

function criarQuadro(principal: HTMLElement) {
  const existente = document.getElementById('fiscalboard');
  if (existente) return existente;
  const quadro = document.createElement('section');
  quadro.className = 'board';
  quadro.id = 'fiscalboard';
  quadro.setAttribute('aria-label', 'Fiscal');
  const plano = document.getElementById('planboard');
  if (plano) plano.parentNode!.insertBefore(quadro, plano);
  else principal.appendChild(quadro);
  return quadro;
}

/** Como no mockup, a barra do Piu Core fica recolhida ao lado do menu do Fiscal; ao sair, volta como estava. */
function criarRecolhedor() {
  let guardado: { larga: boolean } | null = null;
  const rotulo = (texto: string) => {
    const s = document.querySelector('#railToggle span');
    if (s) s.textContent = texto;
  };
  // se a pessoa mexer no botão de recolher enquanto está no Fiscal, vale a escolha dela
  document.getElementById('railToggle')?.addEventListener('click', () => { guardado = null; });
  return {
    recolher() {
      const app = document.querySelector('.app');
      if (!app || app.classList.contains('rail-min')) return;
      const larga = app.classList.contains('rail-max');
      // sem escolha da pessoa, o index.html já recolhe a barra abaixo de 1360px
      if (!larga && window.matchMedia?.('(max-width:1359px)').matches) return;
      guardado = { larga };
      app.classList.remove('rail-max');
      app.classList.add('rail-min');
      rotulo('Expandir menu');
    },
    devolver() {
      const app = document.querySelector('.app');
      if (!guardado || !app) return;
      app.classList.remove('rail-min');
      app.classList.toggle('rail-max', guardado.larga);
      guardado = null;
      rotulo('Recolher menu');
    },
  };
}

/** Atalhos do app do Piu Core não podem agir sobre o que se digita aqui dentro (de fora, o alvo parece o quadro). */
function guardarTeclas(quadro: HTMLElement) {
  quadro.addEventListener('keydown', (e) => {
    const alvo = e.composedPath()[0] as HTMLElement;
    const digitando = alvo.isContentEditable || /^(INPUT|SELECT|TEXTAREA)$/.test(alvo.tagName);
    const doModulo = e.key === 'Escape' || e.key === 'Tab' || ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k');
    if (digitando && !doModulo) e.stopPropagation();
  });
}

export type ModuloFiscal = TelaModulo & {
  /** desfaz ouvintes e desmonta o app (a página do Piu Core nunca chama; os testes sim) */
  remover: () => void;
};

export function instalar(): ModuloFiscal | null {
  const w = cutflow();
  const principal = document.querySelector<HTMLElement>('main');
  if (!w.NestLocal || !principal || w.NestLocal.views[VISTA]) return null;

  criarIcone();
  criarBotao();
  const quadro = criarQuadro(principal);
  const recolhedor = criarRecolhedor();
  const visivel = () => principal.dataset.view === VISTA;
  const rota = criarRota(visivel);
  const consultas = new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, refetchOnWindowFocus: false } } });
  let montado = false;
  let rev: number | null = null;
  const desfazer: (() => void)[] = [];

  const lerRev = async () => {
    try {
      const r = (await cutflow().api?.('/api/local/fiscal')) as { rev?: unknown } | undefined;
      return typeof r?.rev === 'number' ? r.rev : null;
    } catch {
      return null; // sem resposta: o próximo pedido de presença tenta de novo
    }
  };

  const montar = () => {
    if (montado) return;
    montado = true;
    const sombra = quadro.attachShadow({ mode: 'open' });
    const estilo = document.createElement('style');
    estilo.textContent = CSS;
    const html = document.createElement('fx-html');
    html.className = 'fx-root';
    const corpo = document.createElement('fx-body');
    const raiz = document.createElement('div');
    raiz.id = 'root';
    corpo.appendChild(raiz);
    html.appendChild(corpo);
    sombra.append(estilo, html);
    espelharTema(html);
    desfazer.push(assinarTema(() => espelharTema(html)));
    configurarDom({ corpo, ativo: visivel, area: () => quadro.parentElement });
    guardarTeclas(quadro);
    void lerRev().then((r) => { rev ??= r; });
    const app = createRoot(raiz);
    app.render(<App consultas={consultas} rota={rota} />);
    desfazer.push(() => { app.unmount(); consultas.clear(); configurarDom(null); });
  };

  let aberta = false;
  const aoTrocarDeTela = () => {
    const agora = visivel();
    // clicar de novo no botão faz o Piu Core tirar o destaque (painel recolhido); a tela segue aberta
    const botao = document.querySelector(`.nav[data-view="${VISTA}"]`);
    if (agora && botao && !botao.classList.contains('on')) {
      botao.classList.add('on');
      botao.setAttribute('aria-current', 'page');
    }
    if (agora === aberta) return;
    aberta = agora;
    if (agora) recolhedor.recolher();
    else {
      recolhedor.devolver();
      rota.sair();
    }
  };
  const observador = new MutationObserver(aoTrocarDeTela);
  observador.observe(principal, { attributes: true, attributeFilter: ['data-view', 'class'] });
  desfazer.push(() => observador.disconnect());

  const tela: ModuloFiscal = {
    // o Piu Core chama antes de pôr data-view: já visível aqui quer dizer clique no botão com a tela aberta
    open: () => {
      const jaAberta = visivel();
      montar();
      rota.ativar();
      if (jaAberta) rota.irPara('/');
    },
    rev: () => rev,
    refresh: async () => {
      if (!montado || !visivel()) return; // ao voltar para a tela, o próximo pedido de presença chama de novo
      const novo = await lerRev();
      if (novo === null || novo === rev) return;
      rev = novo;
      await consultas.invalidateQueries(); // relê os dados sem desmontar nada (as animações não repetem)
    },
    remover: () => desfazer.splice(0).forEach((f) => f()),
  };
  w.NestLocal.views[VISTA] = tela;

  // Voltar do navegador ou link #fiscal: a rota acompanha e, se a tela estiver fechada, abre
  const aoVoltar = () => {
    if (!lerHash(window.location.hash)) return;
    rota.ler();
    if (!visivel()) cutflow().showView?.(VISTA);
  };
  window.addEventListener('popstate', aoVoltar);
  desfazer.push(() => window.removeEventListener('popstate', aoVoltar));

  if (visivel()) {
    montar();
    rota.ativar();
    aoTrocarDeTela();
  } else if (lerHash(window.location.hash)) {
    cutflow().showView?.(VISTA); // link direto: a página abriu já num endereço do Fiscal
  }
  return tela;
}
