// @vitest-environment node
import { readdirSync, readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { SCREENS } from '@nay/shared';
import { FACES_CSS, gerarIcones, ICONS_CSS, nomesCitados } from '../scripts/gerar-icones.mjs';
import { paraSombra } from '../src/host/sombra';

// Os estilos que vem de outro lugar (pacote de icones) nao podem ficar para tras, e o CSS do app precisa valer dentro do Shadow DOM.
const ler = (p: string) => readFileSync(p, 'utf8').replace(/\r\n/g, '\n');
const fonte = (nome: string) => ler(fileURLToPath(new URL(`../src/${nome}`, import.meta.url)));
const RODE = 'desatualizado: rode `npm run estilos`';
const todosOsCss = ['styles', 'tema-cutflow', 'host'].flatMap((d) =>
  readdirSync(fileURLToPath(new URL(`../src/${d}`, import.meta.url))).filter((f) => f.endsWith('.css')).map((f) => `${d}/${f}`));

describe('arquivos gerados', () => {
  it('icons.css e icones.css têm exatamente os ícones citados no código', () => {
    const { icones, faces } = gerarIcones();
    expect(ler(ICONS_CSS), RODE).toBe(icones);
    expect(ler(FACES_CSS), RODE).toBe(faces);
  });

  it('todo ícone citado existe no CSS (um nome errado vira um quadrado em branco na tela)', () => {
    const css = ler(ICONS_CSS);
    const faltam = [...nomesCitados()].filter((n) => !css.includes(`.ti-${n}:before`));
    expect(faltam).toEqual([]);
  });

  it('os ícones do menu estão incluídos', () => {
    const css = ler(ICONS_CSS);
    for (const s of SCREENS) expect(css, s.icon).toContain(`.ti-${s.icon}:before`);
  });

  it('as fontes dos ícones apontam para arquivos que o Piu Core serve', () => {
    const urls = [...ler(FACES_CSS).matchAll(/url\(([^)]+)\)/g)].map((m) => m[1]);
    expect(urls.length).toBeGreaterThan(0);
    for (const u of urls) expect(u).toMatch(/^\/local\/fiscal\/fiscal-ti-[a-z0-9-]+\.woff2$/);
  });
});

describe('cores num lugar só', () => {
  it('o app não redeclara os tokens do mockup', () => {
    expect(fonte('styles/base.css')).not.toMatch(/--(uva|caju|limao|maracuja|jabuticaba|surface|muted|text|line|bg):/);
  });

  it('o Início só declara cor em variável (branco à parte)', () => {
    const semVariaveis = fonte('styles/painel.css').replace(/--[a-z0-9-]+:\s*#[0-9a-fA-F]{3,8}/g, '');
    expect(semVariaveis.match(/#(?!fff\b)[0-9a-fA-F]{3,8}\b/gi)).toBeNull();
  });
});

describe('CSS dentro do Shadow DOM', () => {
  it('html, body e :root passam a apontar para os elementos do módulo, com a mesma especificidade', () => {
    expect(paraSombra('html,body{margin:0}')).toBe('fx-html,fx-body{margin:0}');
    expect(paraSombra(':root{--a:1}[data-theme="dark"]{--a:2}')).toBe('.fx-root{--a:1}[data-theme="dark"]{--a:2}');
    expect(paraSombra('html:root[data-tema=lima] .side{color:red}')).toBe('fx-html.fx-root[data-tema=lima] .side{color:red}');
    expect(paraSombra('@media (max-width:820px){html:root .app{x:1}body>.a{y:2}}')).toBe('@media (max-width:820px){fx-html.fx-root .app{x:1}fx-body>.a{y:2}}');
    expect(paraSombra('.a{x:1}\nbody{y:2}:not(body) p{z:3}')).toBe('.a{x:1}\nfx-body{y:2}:not(fx-body) p{z:3}');
  });

  it('não mexe em nomes parecidos, declarações, textos nem comentários', () => {
    const css = '.d-body,tbody tr,.body .html-x{content:"body html:root";background:url("a;b{.png")}@keyframes x{from{o:0}to{o:1}}';
    expect(paraSombra(css)).toBe(css);
    expect(paraSombra('/* body { */.a{b:c}')).toBe('.a{b:c}');
    expect(paraSombra(".a{content:'\\'}body{'}body{c:d}")).toBe(".a{content:'\\'}body{'}fx-body{c:d}");
  });

  it('depois da troca, nenhum seletor de documento sobra no CSS do app', () => {
    for (const nome of todosOsCss.filter((n) => n !== 'host/pagina.css')) {
      const seletores = paraSombra(fonte(nome)).match(/[^{};]+(?=\{)/g) ?? [];
      const sobra = seletores.filter((s) => /:root|(^|[\s,>+~(])(html|body)(?![\w-])/.test(s));
      expect(sobra, nome).toEqual([]);
    }
  });

  it('@font-face só existe no CSS da página (dentro do Shadow DOM o navegador ignora), com nomes próprios', () => {
    for (const nome of todosOsCss.filter((n) => n !== 'host/pagina.css' && n !== 'host/icones.css')) {
      expect(fonte(nome), nome).not.toContain('@font-face');
    }
    const familias = [...(fonte('host/pagina.css') + fonte('host/icones.css')).matchAll(/@font-face\{font-family:['"]([^'"]+)/g)].map((m) => m[1]!);
    expect(familias.length).toBeGreaterThan(2);
    // "Inter" ou "Bricolage Grotesque" aqui trocaria a fonte do Piu Core e dos outros modulos
    for (const f of familias) expect(f).toMatch(/^(Fiscal |fiscal-)/);
  });

  it('todo CSS do app entra no texto do Shadow DOM, com o tema depois das telas e verdict/painel depois do tema', () => {
    const lista = [...fonte('host/estilos.ts').matchAll(/from '([^']+)\.css\?inline'/g)].map((m) => m[1]!.split('/').pop()!);
    const esperados = todosOsCss.filter((n) => !['host/pagina.css', 'host/icones.css'].includes(n)).map((n) => n.split('/').pop()!.replace('.css', ''));
    expect([...lista].sort()).toEqual(esperados.sort());
    expect(lista.indexOf('cutflow-tema')).toBeGreaterThan(lista.indexOf('telas'));
    expect(lista.indexOf('painel')).toBeGreaterThan(lista.indexOf('tema-demais'));
    expect(lista[0]).toBe('sombra-antes');
    expect(lista.at(-1)).toBe('sombra-depois');
  });
});
