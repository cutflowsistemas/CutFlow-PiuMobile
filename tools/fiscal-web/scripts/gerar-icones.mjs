/**
 * Gera os estilos dos ícones Tabler que o módulo usa (o pacote traz mais de 5 mil regras):
 *   src/styles/icons.css  regras .ti-*, que vão para o Shadow DOM
 *   src/host/icones.css   as @font-face, que vão para fiscal-fontes.css (na página)
 *
 *   npm run estilos
 *
 * Os ícones já presentes continuam: alguns são escolhidos pelo servidor (avisos) e não aparecem no código daqui.
 * test/estilos.test.ts falha se algum dos dois arquivos ficar desatualizado.
 */
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..');
export const ICONS_CSS = join(WEB, 'src', 'styles', 'icons.css');
export const FACES_CSS = join(WEB, 'src', 'host', 'icones.css');

const AVISO = '/* GERADO por scripts/gerar-icones.mjs a partir de @tabler/icons-webfont (licenca MIT). Nao edite aqui: rode `npm run estilos`. */';

/** Todos os arquivos de codigo onde um nome de icone pode aparecer. */
function codigo(dir) {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) => {
    const p = join(dir, e.name);
    if (e.isDirectory()) return codigo(p);
    return /\.(ts|tsx)$/.test(e.name) ? [p] : [];
  });
}

/** Nomes citados no codigo: classes `ti-nome` e a propriedade `icon: 'nome'` (menu, em shared). */
export function nomesCitados() {
  const nomes = new Set();
  for (const f of [join(WEB, 'src'), join(WEB, 'shared')].flatMap(codigo)) {
    const s = readFileSync(f, 'utf8');
    for (const m of s.matchAll(/(?<![a-z0-9-])ti-([a-z0-9]+(?:-[a-z0-9]+)*)/g)) nomes.add(m[1]);
    for (const m of s.matchAll(/\bicon:\s*'([a-z0-9]+(?:-[a-z0-9]+)*)'/g)) nomes.add(m[1].replace(/^ti-/, ''));
  }
  return nomes;
}

export const nomesNoCss = (css) => [...css.matchAll(/\.ti-([a-z0-9-]+):before\{/g)].map((m) => m[1]);

const cobre = (faixas, ponto) =>
  faixas.split(',').some((f) => {
    const [a, b = a] = f.trim().replace(/^U\+/i, '').split('-');
    return ponto >= parseInt(a, 16) && ponto <= parseInt(b, 16);
  });

export function gerarIcones(nomes = new Set([...nomesCitados(), ...(existsSync(ICONS_CSS) ? nomesNoCss(readFileSync(ICONS_CSS, 'utf8')) : [])])) {
  const pacote = createRequire(join(WEB, 'package.json')).resolve('@tabler/icons-webfont/dist/tabler-icons.min.css');
  const css = readFileSync(pacote, 'utf8');
  const todos = new Map([...css.matchAll(/\.ti-([a-z0-9-]+):before\{content:"\\([0-9a-f]+)"\}/g)].map((m) => [m[1], m[2]]));
  const usados = [...nomes].filter((n) => todos.has(n)).sort();
  const pontos = usados.map((n) => parseInt(todos.get(n), 16));
  const base = css.match(/\.ti\{[^}]*\}/)?.[0]?.replace('"tabler-icons"', '"fiscal-tabler"');
  if (!base || !todos.size) throw new Error('O CSS do Tabler mudou de formato: ajuste scripts/gerar-icones.mjs.');

  // so as faces cuja faixa de caracteres tem algum icone usado; o navegador baixa cada uma quando precisa
  const faces = [...css.matchAll(/@font-face\{[^}]*\}/g)]
    .map((m) => m[0])
    .filter((face) => {
      const faixa = face.match(/unicode-range:([^;}]+)/)?.[1];
      return !!faixa && pontos.some((p) => cobre(faixa, p));
    })
    .map((face) => face
      .replace(/font-family:"tabler-icons"/, 'font-family:"fiscal-tabler"')
      .replace(/src:[^;}]*?url\("\.\/fonts\/tabler-icons\.([a-z0-9-]+)\.woff2[^"]*"\)[^;}]*/, 'src:url(/local/fiscal/fiscal-ti-$1.woff2) format("woff2")'));

  const regras = usados.map((n) => `.ti-${n}:before{content:"\\${todos.get(n)}"}`);
  return {
    icones: `${AVISO}\n${[base, ...regras].join('\n')}\n`,
    faces: `${AVISO}\n${faces.join('\n')}\n`,
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { icones, faces } = gerarIcones();
  writeFileSync(ICONS_CSS, icones);
  writeFileSync(FACES_CSS, faces);
  console.log(`icones: ${nomesNoCss(icones).length} em icons.css, ${faces.match(/@font-face/g)?.length ?? 0} fontes em icones.css`);
}
