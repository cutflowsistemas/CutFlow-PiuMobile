// Linha de base de tempo da importação (parseDXF -> chain -> makeParts) e custo do núcleo do editor (fromRings + reduceNodes).
// Não é teste: imprime tempos. Rodar: node tests/bench_import.js [--json] [--editor]  (--editor mede também o reduceNodes do editor)
// As funções vêm do próprio app.js (trechos de geometria, sem DOM), então o número é o do código real.
const fs = require('fs'), path = require('path'), vm = require('vm');
const REPO = path.resolve(__dirname, '..');
const L = fs.readFileSync(path.join(REPO, 'app.js'), 'utf8').split('\n');
const take = (a, b) => L.slice(a - 1, b).join('\n');
const code = [take(11, 84), take(90, 135), 'this.api={parseDXF,chain,makeParts,area}'].join('\n');
const ctx = { Math, Map, Set, Uint8Array, Number, String, Object, Array, JSON, parseFloat, parseInt, isFinite, Infinity, NaN, console };
vm.createContext(ctx); vm.runInContext(code, ctx);
const { parseDXF, chain, makeParts } = ctx.api;

const hdr = '0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n', ftr = '0\nENDSEC\n0\nEOF\n';
const lw = (pts, layer = '0') => `0\nLWPOLYLINE\n8\n${layer}\n90\n${pts.length}\n70\n1\n` + pts.map(p => `10\n${p[0].toFixed(5)}\n20\n${p[1].toFixed(5)}\n`).join('');
const circPts = (cx, cy, r, n) => Array.from({ length: n }, (_, i) => [cx + r * Math.cos(2 * Math.PI * i / n), cy + r * Math.sin(2 * Math.PI * i / n)]);
// retângulo com cantos arredondados tesselados em k pontos por canto, lados com nós colineares extras
function rounded(x, y, w, h, r, k, extra) {
  const P = [], corner = (cx, cy, a0) => { for (let i = 0; i <= k; i++) { const a = a0 + (Math.PI / 2) * i / k; P.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); } };
  const side = (a, b) => { for (let i = 1; i <= extra; i++) P.push([a[0] + (b[0] - a[0]) * i / (extra + 1), a[1] + (b[1] - a[1]) * i / (extra + 1)]); };
  corner(x + w - r, y + r, -Math.PI / 2); side([x + w, y + r], [x + w, y + h - r]);
  corner(x + w - r, y + h - r, 0); side([x + w - r, y + h], [x + r, y + h]);
  corner(x + r, y + h - r, Math.PI / 2); side([x, y + h - r], [x, y + r]);
  corner(x + r, y + r, Math.PI); side([x + r, y], [x + w - r, y]);
  return P;
}
function build(nParts, k, extra, holeN) {
  let o = hdr; const cols = Math.ceil(Math.sqrt(nParts));
  for (let i = 0; i < nParts; i++) {
    const x = (i % cols) * 400, y = Math.floor(i / cols) * 300;
    o += lw(rounded(x, y, 300, 200, 40, k, extra));
    o += lw(circPts(x + 150, y + 100, 30, holeN));
    if (i % 5 === 0) o += `0\nCIRCLE\n8\n0\n10\n${x + 60}\n20\n${y + 40}\n40\n8\n`;
  }
  return o + ftr;
}
const files = {
  'pequeno (fixture CDR)': fs.readFileSync(path.join(REPO, 'tests/fixtures/amostra_cdr.dxf'), 'utf8'),
  'médio (150 peças, ~330 nós/peça)': build(150, 60, 20, 90),
  'pesado (600 peças, ~1300 nós/peça)': build(600, 250, 60, 360),
};
const med = a => a.slice().sort((x, y) => x - y)[a.length >> 1];
const now = () => Number(process.hrtime.bigint()) / 1e6;
function run(txt) {
  const t = {}; let t0 = now();
  const r = parseDXF(txt, 'auto'); t.parse = now() - t0; t0 = now();
  const c = chain(r.segs, 0.05); t.chain = now() - t0; t0 = now();
  const parts = makeParts([...r.closed, ...c.loops], 'x.dxf', r.src, c.lines); t.parts = now() - t0;
  t.total = t.parse + t.chain + t.parts; t.nPartes = parts.length; t.nos = parts.reduce((s, p) => s + p.rings.reduce((a, q) => a + q.length, 0), 0);
  return { t, parts };
}
async function core(parts, mode, limitMs) {   // reduceNodes do editor (referência da Fase 0)
  const sk = await import(require('url').pathToFileURL(path.join(REPO, 'editor/sketch.js')).href);
  const t = { from: 0, reduce: 0, n: 0, antes: 0, depois: 0, abortou: false }; const T0 = now();
  for (const p of parts) {
    if (now() - T0 > limitMs) { t.abortou = true; break; }
    let a = now(); const s = sk.fromRings(p.rings, p.pk, p.ln); t.from += now() - a; a = now();
    const r = sk.ops.reduceNodes(s, mode === 'exact' ? { mode } : { mode, tol: 0.005 }); t.reduce += now() - a;
    const cnt = x => x.ents.filter(e => e.t === 'pt').length;
    t.antes += cnt(s); t.depois += cnt(r.sketch); t.n++;
  }
  return t;
}
async function geomopt(parts) {   // geomopt.js (Modo 1) sem orçamento, depois com o orçamento padrão
  const G = await import(require('url').pathToFileURL(path.join(REPO, 'geomopt.js')).href);
  const inp = parts.map(p => ({ rings: p.rings, at: p.at }));
  const free = (() => { const t0 = now(); const r = G.optimizeParts(inp, { totalMs: 1e9, partMs: 1e9 }); return { ms: Math.round(now() - t0), nos: r.report.before + ' -> ' + r.report.after, pct: r.report.pct, revertidas: r.report.reverted.length, maxDev: r.report.maxDev }; })();
  const t1 = now(), r2 = G.optimizeParts(inp, {});
  return { semOrcamento: free, comOrcamentoPadrao: { ms: Math.round(now() - t1), otimizadas: r2.report.changed, deixadasPeloOrcamento: r2.report.reverted.length } };
}
(async () => {
  const out = [], json = process.argv.includes('--json');
  for (const [nome, txt] of Object.entries(files)) {
    const runs = Array.from({ length: nome.startsWith('pesado') ? 1 : 7 }, () => run(txt));
    const t = {}; for (const k of ['parse', 'chain', 'parts', 'total']) t[k] = med(runs.map(r => r.t[k]));
    const parts = runs[0].parts, row = { arquivo: nome, KB: Math.round(txt.length / 1024), pecas: runs[0].t.nPartes, nos: runs[0].t.nos, ms: Object.fromEntries(Object.entries(t).map(([k, v]) => [k, Math.round(v * 10) / 10])) };
    const lim = 8000, sub = parts.slice(0, nome.startsWith('pesado') ? 40 : parts.length);   // pesado: amostra de 40 peças e extrapola
    if (process.argv.includes('--editor')) for (const m of ['exact', 'max']) {   // referência da Fase 0 (lento)
      const c = await core(sub, m, lim), esc = parts.length / Math.max(1, c.n);
      row['nucleo_' + m] = { pecasMedidas: c.n, fromRings_ms: Math.round(c.from), reduceNodes_ms: Math.round(c.reduce), total_extrapolado_ms: Math.round((c.from + c.reduce) * esc), nos: c.antes + ' -> ' + c.depois };
    }
    row.geomopt = await geomopt(parts);
    out.push(row);
  }
  if (json) console.log(JSON.stringify(out, null, 1)); else for (const r of out) console.log(JSON.stringify(r));
})();
