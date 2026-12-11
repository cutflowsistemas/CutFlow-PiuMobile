import { act } from 'react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, waitFor, within } from '@testing-library/react';
import { SCREENS } from '@nay/shared';
import { instalar, type ModuloFiscal } from '../src/host/modulo';
import { elementoFocado } from '../src/host/dom';
import { criarRota, hashDe, lerHash } from '../src/host/rota';
import type { TelaModulo } from '../src/host/cutflow';

// O fiscal.js dentro de uma pagina que imita a do Piu Core: barra, <main data-view>, api(), showView() e aplicarTema().
(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = false;

const PAGINA = `
<svg hidden><defs><symbol id="i-box"></symbol></defs></svg>
<div class="app" id="app">
  <nav class="rail">
    <button class="nav on" data-view="produtos">Produtos</button>
    <button class="nav" data-view="custos" data-local="custos">Custos</button>
    <button class="nav" data-view="presets">Presets</button>
    <button class="nav" id="railToggle"><span>Recolher menu</span></button>
  </nav>
  <header class="top"></header>
  <main data-view="produtos"><aside class="panel"></aside><div class="mid"><div class="viewbar"></div><section class="board" id="planboard"></section></div></main>
</div>`;

const nota = { id: 'n1', number: '4498', series: '1', model: '55', key: 'k', direction: 'entrada', issuedAt: '2026-11-09T12:00:00-03:00', counterpart: 'Espumas Nordeste', counterpartCnpj: '1', cfop: '6912', total: 27112, status: 'erro', verdict: '', findings: [] };

let pedidos: { path: string; m?: string }[];
let rev: number;
let nomeCliente: string;

const respostas = (path: string): unknown => {
  const rota = path.replace('/api/local/fiscal/', '');
  if (rota === 'me') return { id: 'u1', name: 'Ana Souza', email: 'ana@x', role: 'ADMIN', permissions: [...SCREENS.map((s) => s.key), 'dados.apagar', 'clientes.gerenciar'] };
  if (rota === 'clients') return [{ id: 'c1', name: nomeCliente, cnpj: '11222333000181', conformity: 90, totalNotes: 1, establishments: [], regime: 'A_DEFINIR' }];
  if (rota === 'notifications') return [];
  if (rota === 'dashboard') return { totals: { audited: 1, ok: 1, erro: 0, atencao: 0, cancelada: 0 }, barcode: [], topErrors: [], lastAuditAt: null, verdicts: { entradas: { pode_creditar: 1, credito_em_risco: 0, nao_creditar: 0 }, saidas: { correta: 0, corrigir: 0, cancelar_reemitir: 0, cancelada: 0 } } };
  if (rota === 'notes') return { total: 1, rows: [nota] };
  if (rota === 'uploads') return [];
  throw Object.assign(new Error('não encontrado: ' + rota), { status: 404 });
};

const principal = () => document.querySelector('main')!;
const app = () => document.getElementById('app')!;
const botao = () => document.querySelector<HTMLButtonElement>('.nav[data-view="fiscal"]')!;
const sombra = () => document.getElementById('fiscalboard')!.shadowRoot!;
const raiz = () => sombra().querySelector('fx-html') as HTMLElement;
const tela = () => within(sombra().querySelector('fx-body') as HTMLElement);
const tick = () => new Promise((ok) => setTimeout(ok, 0));

let modulo: ModuloFiscal | null;
/** Igual ao showView do app: chama open() antes de trocar data-view. */
async function showView(v: string) {
  const w = window as unknown as { NestLocal: { views: Record<string, TelaModulo> } };
  w.NestLocal.views[v]?.open();
  principal().dataset.view = v;
  await tick();
}

beforeEach(() => {
  document.body.innerHTML = PAGINA;
  delete document.documentElement.dataset.tema;
  window.history.replaceState(null, '', '/');
  pedidos = [];
  rev = 3;
  nomeCliente = 'Ateliê Sertão';
  const guardado = new Map<string, string>(); // o Node novo tem um localStorage proprio, vazio, no lugar do do jsdom
  vi.stubGlobal('localStorage', { getItem: (k: string) => guardado.get(k) ?? null, setItem: (k: string, v: string) => { guardado.set(k, v); }, removeItem: (k: string) => { guardado.delete(k); } });
  vi.stubGlobal('NestLocal', { views: {} });
  vi.stubGlobal('showView', vi.fn((v: string) => { void showView(v); }));
  vi.stubGlobal('aplicarTema', vi.fn((id: string) => {
    if (id) document.documentElement.dataset.tema = id; else delete document.documentElement.dataset.tema;
    document.dispatchEvent(new CustomEvent('cf-tema', { detail: id }));
  }));
  vi.stubGlobal('api', vi.fn(async (path: string, body?: { m: string }) => {
    pedidos.push({ path, m: body?.m });
    if (path === '/api/local/fiscal') return { rev };
    return { data: respostas(path) };
  }));
  vi.spyOn(window, 'scrollTo').mockImplementation(() => {});
  modulo = null;
});
afterEach(() => { modulo?.remover(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

describe('registro na página do Piu Core', () => {
  it('cria ícone, botão e tela e registra a tela na hora, sem montar o app', () => {
    modulo = instalar();
    expect((window as unknown as { NestLocal: { views: Record<string, unknown> } }).NestLocal.views.fiscal).toBe(modulo);
    expect(document.getElementById('i-fiscal')).not.toBeNull();
    expect(botao().dataset.local).toBe('fiscal');
    expect(botao()).toHaveTextContent('Fiscal');
    // antes de Custos, como no mockup
    expect(botao().nextElementSibling).toBe(document.querySelector('.nav[data-view="custos"]'));
    const quadro = document.getElementById('fiscalboard')!;
    expect(quadro.className).toBe('board');
    expect(quadro.nextElementSibling?.id).toBe('planboard');
    expect(quadro.shadowRoot).toBeNull();
    expect(pedidos).toEqual([]);
    expect(modulo!.rev()).toBeNull();
  });

  it('fora do Piu Core ou já registrado, não faz nada', () => {
    modulo = instalar();
    expect(instalar()).toBeNull();
    vi.stubGlobal('NestLocal', undefined);
    expect(instalar()).toBeNull();
    expect(document.querySelectorAll('#fiscalboard')).toHaveLength(1);
  });

  it('link direto (#fiscal/...) pede ao Piu Core para abrir a tela, na rota do endereço', async () => {
    window.history.replaceState(null, '', '/#fiscal/notas');
    modulo = instalar();
    expect((window as unknown as { showView: unknown }).showView).toHaveBeenCalledWith('fiscal');
    await waitFor(() => expect(tela().getByRole('heading', { name: 'Notas' })).toBeInTheDocument());
    expect(window.location.hash).toBe('#fiscal/notas');
  });
});

describe('tela aberta', () => {
  beforeEach(async () => {
    modulo = instalar();
    await showView('fiscal');
    await waitFor(() => expect(tela().getByRole('heading', { name: /Ana$/ })).toBeInTheDocument());
  });

  it('monta dentro do Shadow DOM, com o menu próprio, sem a barra falsa do mockup e sem "Sair"', () => {
    expect(document.querySelector('.app .app')).toBeNull();
    expect(sombra().querySelector('style')).not.toBeNull();
    expect(raiz().className).toBe('fx-root');
    expect(raiz().dataset.theme).toBe('dark');
    expect(tela().getByRole('navigation', { name: 'Menu principal' })).toBeInTheDocument();
    expect(sombra().querySelector('.cf-rail')).toBeNull();
    expect(tela().queryByText('Sair')).toBeNull();
    expect(window.location.hash).toBe('#fiscal/');
    expect(botao()).toHaveAttribute('data-view', 'fiscal');
  });

  it('o menu navega pelo endereço #fiscal/... e Voltar do navegador volta', async () => {
    const menu = within(sombra().querySelector('.side') as HTMLElement);
    expect(menu.getByRole('link', { name: 'Notas' })).toHaveAttribute('href', '#fiscal/notas');
    fireEvent.click(menu.getByRole('link', { name: 'Notas' }));
    await waitFor(() => expect(tela().getByRole('heading', { name: 'Notas' })).toBeInTheDocument());
    expect(window.location.hash).toBe('#fiscal/notas');
    window.history.back();
    await waitFor(() => expect(window.location.hash).toBe('#fiscal/'));
    await waitFor(() => expect(tela().queryByRole('heading', { name: 'Notas' })).toBeNull());
  });

  it('recolhe a barra do Piu Core e devolve ao sair; o endereço perde o #fiscal e a rota fica guardada', async () => {
    expect(app()).toHaveClass('rail-min');
    expect(document.querySelector('#railToggle span')).toHaveTextContent('Expandir menu');
    fireEvent.click(within(sombra().querySelector('.side') as HTMLElement).getByRole('link', { name: 'Notas' }));
    await showView('produtos');
    expect(app()).not.toHaveClass('rail-min');
    expect(app()).not.toHaveClass('rail-max');
    expect(document.querySelector('#railToggle span')).toHaveTextContent('Recolher menu');
    expect(window.location.hash).toBe('');
    await showView('fiscal');
    expect(window.location.hash).toBe('#fiscal/notas');
    expect(app()).toHaveClass('rail-min');
  });

  it('se a pessoa usar o botão de recolher dentro do Fiscal, a escolha dela fica', async () => {
    document.getElementById('railToggle')!.click();
    app().classList.replace('rail-min', 'rail-max');
    await showView('produtos');
    expect(app()).toHaveClass('rail-max');
  });

  it('clicar de novo no botão Fiscal volta ao Início e mantém o destaque', async () => {
    fireEvent.click(within(sombra().querySelector('.side') as HTMLElement).getByRole('link', { name: 'Notas' }));
    await waitFor(() => expect(window.location.hash).toBe('#fiscal/notas'));
    modulo!.open();
    expect(window.location.hash).toBe('#fiscal/');
    principal().classList.add('nopanel'); // o Piu Core tira o destaque no segundo clique
    botao().classList.remove('on');
    await tick();
    await waitFor(() => expect(botao()).toHaveClass('on'));
  });

  it('o tema segue o do Piu Core e o botão do módulo usa o aplicarTema do app', async () => {
    fireEvent.click(tela().getByRole('button', { name: 'Alternar tema' }));
    expect((window as unknown as { aplicarTema: unknown }).aplicarTema).toHaveBeenLastCalledWith('claro');
    await waitFor(() => expect(raiz().dataset.theme).toBe('light'));
    expect(raiz().dataset.tema).toBe('claro');
    expect(sombra().querySelector('[aria-label="Alternar tema"] i')).toHaveClass('ti-moon');
    fireEvent.click(tela().getByRole('button', { name: 'Alternar tema' }));
    await waitFor(() => expect(raiz().dataset.theme).toBe('dark'));
    expect(raiz().dataset.tema).toBeUndefined();
    document.documentElement.dataset.tema = 'rubi'; // escolhido em Sistema > Tema
    await waitFor(() => expect(raiz().dataset.tema).toBe('rubi'));
    expect(raiz().dataset.theme).toBe('dark');
    document.documentElement.dataset.tema = 'piucore'; // o Piu Core também é de fundo claro
    await waitFor(() => expect(raiz().dataset.tema).toBe('piucore'));
    expect(raiz().dataset.theme).toBe('light');
    expect(sombra().querySelector('[aria-label="Alternar tema"] i')).toHaveClass('ti-moon');
    fireEvent.click(tela().getByRole('button', { name: 'Alternar tema' })); // de um tema claro, o botão volta ao padrão escuro
    expect((window as unknown as { aplicarTema: unknown }).aplicarTema).toHaveBeenLastCalledWith('');
  });

  it('Ctrl K abre a busca só com a tela do Fiscal aberta', async () => {
    await showView('produtos');
    const fora = new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true });
    act(() => { document.body.dispatchEvent(fora); });
    expect(fora.defaultPrevented).toBe(false);
    expect(sombra().querySelector('.cmdk.on')).toBeNull();
    await showView('fiscal');
    const dentro = new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, cancelable: true });
    act(() => { document.body.dispatchEvent(dentro); });
    expect(dentro.defaultPrevented).toBe(true);
    await waitFor(() => expect(sombra().querySelector('.cmdk.on')).not.toBeNull());
    await waitFor(() => expect(elementoFocado()?.tagName).toBe('INPUT'));
  });

  it('o que se digita no módulo não chega aos atalhos do Piu Core; Esc, Tab e Ctrl K passam', async () => {
    fireEvent.click(within(sombra().querySelector('.side') as HTMLElement).getByRole('link', { name: 'Notas' }));
    const campo = await waitFor(() => tela().getByRole('textbox', { name: 'Filtrar notas' }));
    const ouvidas: string[] = [];
    const ouvir = (e: KeyboardEvent) => ouvidas.push(e.key);
    document.addEventListener('keydown', ouvir);
    for (const key of ['r', 'Delete', 'Escape', 'Tab']) fireEvent.keyDown(campo, { key });
    fireEvent.keyDown(campo, { key: 'z', ctrlKey: true });
    fireEvent.keyDown(campo, { key: 'k', ctrlKey: true });
    fireEvent.keyDown(tela().getByRole('button', { name: 'Alternar tema' }), { key: 'r' });
    document.removeEventListener('keydown', ouvir);
    expect(ouvidas).toEqual(['Escape', 'Tab', 'k', 'r']);
  });

  it('menu do cliente fecha com clique fora, inclusive fora do módulo, e não com clique dentro', async () => {
    const abrir = () => fireEvent.click(sombra().querySelector('button.client')!);
    const menu = () => sombra().querySelector('.menu[aria-label="Clientes"]')!;
    abrir();
    await waitFor(() => expect(menu()).toHaveClass('open'));
    fireEvent.click(menu());
    expect(menu()).toHaveClass('open');
    fireEvent.click(botao().parentElement!);
    await waitFor(() => expect(menu()).not.toHaveClass('open'));
    abrir();
    await waitFor(() => expect(menu()).toHaveClass('open'));
    fireEvent.click(sombra().querySelector('h1')!);
    await waitFor(() => expect(menu()).not.toHaveClass('open'));
  });

  it('a gaveta guarda a nota no endereço; o diálogo abre dentro do Shadow DOM', async () => {
    fireEvent.click(within(sombra().querySelector('.side') as HTMLElement).getByRole('link', { name: 'Clientes' }));
    fireEvent.click(await waitFor(() => tela().getByRole('button', { name: /Excluir/ })));
    const dialogo = await waitFor(() => tela().getByRole('alertdialog'));
    expect(dialogo.getRootNode()).toBe(sombra());
    expect(document.body.querySelector(':scope > .scrim2')).toBeNull();
    await waitFor(() => expect(elementoFocado()?.getAttribute('aria-label')).toBe('Digite APAGAR para confirmar'));
    fireEvent.keyDown(elementoFocado()!, { key: 'Escape' });
    await waitFor(() => expect(tela().queryByText('Excluir cliente', { selector: 'h2' })).toBeNull());

    fireEvent.click(within(sombra().querySelector('.side') as HTMLElement).getByRole('link', { name: 'Notas' }));
    fireEvent.click(await waitFor(() => tela().getByText('NF-e 4498')));
    await waitFor(() => expect(window.location.hash).toBe('#fiscal/notas?nota=n1'));
    window.history.back();
    await waitFor(() => expect(window.location.hash).toBe('#fiscal/notas'));
    await waitFor(() => expect(sombra().querySelector('.drawer.on')).toBeNull());
  });

  it('Voltar para um endereço do Fiscal com a tela fechada reabre a tela', async () => {
    fireEvent.click(within(sombra().querySelector('.side') as HTMLElement).getByRole('link', { name: 'Notas' }));
    await showView('produtos');
    window.history.pushState(null, '', '/#fiscal/clientes');
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect((window as unknown as { showView: unknown }).showView).toHaveBeenCalledWith('fiscal');
    await waitFor(() => expect(tela().getByRole('heading', { name: 'Clientes' })).toBeInTheDocument());
    window.history.pushState(null, '', '/#outra');
    (window as unknown as { showView: ReturnType<typeof vi.fn> }).showView.mockClear();
    window.dispatchEvent(new PopStateEvent('popstate'));
    expect((window as unknown as { showView: unknown }).showView).not.toHaveBeenCalled();
  });

  it('refresh relê os dados quando a revisão muda, sem remontar a tela; fechada, não pede nada', async () => {
    await waitFor(() => expect(modulo!.rev()).toBe(3));
    const titulo = tela().getByRole('heading', { name: /Ana$/ });
    pedidos = [];
    await modulo!.refresh();
    expect(pedidos.map((p) => p.path)).toEqual(['/api/local/fiscal']); // mesma revisao: nada a reler
    rev = 4;
    nomeCliente = 'Couros Novos';
    await modulo!.refresh();
    expect(modulo!.rev()).toBe(4);
    await waitFor(() => expect(sombra().querySelector('button.client strong')).toHaveTextContent('Couros Novos'));
    expect(tela().getByRole('heading', { name: /Ana$/ })).toBe(titulo);
    await showView('produtos');
    pedidos = [];
    rev = 5;
    await modulo!.refresh();
    expect(pedidos).toEqual([]);
    expect(modulo!.rev()).toBe(4);
  });
});

describe('sem acesso', () => {
  it('quando o servidor recusa, mostra o motivo e deixa tentar de novo', async () => {
    let recusar = true;
    vi.stubGlobal('api', async (path: string) => {
      if (path === '/api/local/fiscal') return { rev: 1 };
      if (recusar) throw Object.assign(new Error('Seu usuário não tem acesso a este módulo.'), { status: 403 });
      return { data: respostas(path) };
    });
    modulo = instalar();
    await showView('fiscal');
    await waitFor(() => expect(tela().getByRole('alert')).toHaveTextContent('Seu usuário não tem acesso'));
    recusar = false;
    fireEvent.click(tela().getByRole('button', { name: /Tentar de novo/ }));
    await waitFor(() => expect(tela().getByRole('heading', { name: /Ana$/ })).toBeInTheDocument());
  });
});

describe('endereço do módulo', () => {
  it('reconhece só o que é do Fiscal', () => {
    expect(lerHash('#fiscal')).toEqual({ pathname: '/', search: '', hash: '' });
    expect(lerHash('#/fiscal/notas?nota=1')).toEqual({ pathname: '/notas', search: '?nota=1', hash: '' });
    expect(lerHash('#fiscal?nota=1')).toEqual({ pathname: '/', search: '?nota=1', hash: '' });
    for (const h of ['', '#', '#fiscalizacao', '#outra', '#x/fiscal']) expect(lerHash(h), h).toBeNull();
    expect(hashDe('/')).toBe('#fiscal/');
    expect(hashDe({ pathname: '/auditoria', search: '?regra=x' })).toBe('#fiscal/auditoria?regra=x');
  });

  it('com a tela fechada, navegar não mexe no endereço nem no histórico do Piu Core', () => {
    const rota = criarRota(() => false);
    const ir = vi.spyOn(window.history, 'go');
    rota.navegador.push('/notas');
    rota.navegador.go(-1);
    expect(window.location.hash).toBe('');
    expect(ir).not.toHaveBeenCalled();
    expect(rota.estado().local.pathname).toBe('/notas');
  });
});
