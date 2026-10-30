// Otimizador de geometria (Modo 1: sem perda). ES module puro, sem DOM e sem dependências; mm.
// Contorno = lista cíclica de segmentos nativos: L {t:'L',a,b} e A {t:'A',a,b,c,r,ccw,sw} (arco de a até b em volta de c).
// `join:true` marca micro-linha de junção (fresta que o chain uniu): nunca é fundida nem apagada.
// Toda redução é conferida contra o contorno ORIGINAL (bbox, área, perímetro, sentido, fechamento, Hausdorff simétrico, cruzamentos);
// qualquer falha devolve o original e grava o motivo.

export const DEFAULTS = { enabled: true, mode: 1, eps: 1e-6, tol: 0.005, lockAngle: 20, partMs: 250, totalMs: 1500 };

const TAU = 2 * Math.PI;
const dist = (p, q) => { const dx = q[0] - p[0], dy = q[1] - p[1]; return Math.sqrt(dx * dx + dy * dy); };   // hypot é lento demais para o laço quente
const n2pi = d => ((d % TAU) + TAU) % TAU;
const ang = (c, p) => Math.atan2(p[1] - c[1], p[0] - c[0]);
const now = () => (globalThis.performance || Date).now();

export const L = (a, b, join) => (join ? { t: 'L', a, b, join: true } : { t: 'L', a, b });
export function A(a, b, c, r, ccw) {
  const d = ccw ? ang(c, b) - ang(c, a) : ang(c, a) - ang(c, b), w = n2pi(d);
  return { t: 'A', a, b, c, r, ccw, sw: w < 1e-12 ? TAU : w };
}
export const segLen = s => (s.t === 'L' ? dist(s.a, s.b) : s.r * s.sw);
function at(s, u) {
  if (s.t === 'L') { const l = dist(s.a, s.b), k = l ? u / l : 0; return [s.a[0] + (s.b[0] - s.a[0]) * k, s.a[1] + (s.b[1] - s.a[1]) * k]; }
  const a = ang(s.c, s.a) + (s.ccw ? 1 : -1) * u / s.r; return [s.c[0] + s.r * Math.cos(a), s.c[1] + s.r * Math.sin(a)];
}
function dPt(p, s) {   // distância analítica de um ponto ao segmento
  if (s.t === 'L') {
    const dx = s.b[0] - s.a[0], dy = s.b[1] - s.a[1], l2 = dx * dx + dy * dy; if (!l2) return dist(p, s.a);
    const t = Math.max(0, Math.min(1, ((p[0] - s.a[0]) * dx + (p[1] - s.a[1]) * dy) / l2));
    const ex = p[0] - s.a[0] - t * dx, ey = p[1] - s.a[1] - t * dy; return Math.sqrt(ex * ex + ey * ey);
  }
  const rel = n2pi(s.ccw ? ang(s.c, p) - ang(s.c, s.a) : ang(s.c, s.a) - ang(s.c, p));
  return rel <= s.sw ? Math.abs(dist(p, s.c) - s.r) : Math.min(dist(p, s.a), dist(p, s.b));
}
function boxOf(segs) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  const add = p => { if (p[0] < x0) x0 = p[0]; if (p[0] > x1) x1 = p[0]; if (p[1] < y0) y0 = p[1]; if (p[1] > y1) y1 = p[1]; };
  for (const s of segs) {
    add(s.a); add(s.b);
    if (s.t === 'A') for (let k = 0; k < 4; k++) {   // extremos do círculo que caem dentro do arco
      const th = k * Math.PI / 2, rel = n2pi(s.ccw ? th - ang(s.c, s.a) : ang(s.c, s.a) - th);
      if (rel <= s.sw) add([s.c[0] + s.r * Math.cos(th), s.c[1] + s.r * Math.sin(th)]);
    }
  }
  return { x0, y0, x1, y1 };
}
export const perimeter = segs => segs.reduce((m, s) => m + segLen(s), 0);
export function area(segs) {   // com sinal: anti-horário positivo
  let a = 0;
  for (const s of segs) {
    a += (s.a[0] * s.b[1] - s.b[0] * s.a[1]) / 2;
    if (s.t === 'A') a += (s.ccw ? 1 : -1) * s.r * s.r / 2 * (s.sw - Math.sin(s.sw));
  }
  return a;
}

/* ---------- grade espacial: nenhuma comparação todos × todos ---------- */
class Grid {
  constructor(segs) {
    const b = boxOf(segs), tot = perimeter(segs);
    this.x0 = b.x0; this.y0 = b.y0;
    this.cell = Math.max(2 * tot / Math.max(1, segs.length), Math.max(b.x1 - b.x0, b.y1 - b.y0) / 1e5, 1e-9);
    this.m = new Map();
    for (const s of segs) {
      const l = segLen(s), n = Math.max(1, Math.ceil(l / (this.cell / 2)));
      for (let i = 0; i <= n; i++) {
        const k = this.key(...this.ij(at(s, l * i / n))), c = this.m.get(k);
        if (!c) this.m.set(k, [s]); else if (c[c.length - 1] !== s) c.push(s);
      }
    }
  }
  ij(p) { return [Math.floor((p[0] - this.x0) / this.cell), Math.floor((p[1] - this.y0) / this.cell)]; }
  key(i, j) { return (i + 1e6) * 4194304 + (j + 1e6); }
  /** segmentos registrados em células que cobrem a caixa [p ± r] (sem repetição) */
  near(p, r, out = []) {
    const [i0, j0] = this.ij([p[0] - r, p[1] - r]), [i1, j1] = this.ij([p[0] + r, p[1] + r]), mk = ++MARK;
    for (let i = i0; i <= i1; i++) for (let j = j0; j <= j1; j++) {
      const c = this.m.get(this.key(i, j));
      if (c) for (const s of c) if (s.mk !== mk) { s.mk = mk; out.push(s); }
    }
    return out;
  }
}
let MARK = 0;

class Timeout extends Error {}
class Budget {   // orçamento de tempo: estourou, lança e a peça segue original
  constructor(ms) { this.t = ms == null ? Infinity : now() + ms; this.n = 0; }
  tick() { if (!(++this.n & 255) && now() > this.t) throw new Timeout(); }
}

/** Parte de uma reta `s` (a, direção t, comprimento len) que fica a ≤ cap de uma reta `j`: intervalo [lo, hi] em comprimento de arco
 *  ou null. É a interseção da reta com a cápsula de `j` (retângulo + dois discos); como a cápsula é convexa, o resultado é um intervalo. */
function capsule(a, t, j, cap) {
  const dx = j.b[0] - j.a[0], dy = j.b[1] - j.a[1], lj = Math.hypot(dx, dy);
  const wx = a[0] - j.a[0], wy = a[1] - j.a[1];
  let lo = Infinity, hi = -Infinity;
  const take = (l, h) => { if (l <= h) { if (l < lo) lo = l; if (h > hi) hi = h; } };
  const disc = (px, py) => {   // |a + u t - p|² ≤ cap²
    const qx = a[0] - px, qy = a[1] - py, bq = t[0] * qx + t[1] * qy, cq = qx * qx + qy * qy - cap * cap, d = bq * bq - cq;
    if (d >= 0) { const sq = Math.sqrt(d); take(-bq - sq, -bq + sq); }
  };
  disc(j.a[0], j.a[1]); disc(j.b[0], j.b[1]);
  if (lj > 0) {
    const ux = dx / lj, uy = dy / lj;
    let l = -Infinity, h = Infinity;
    const lin = (c0, c1, mn, mx) => {   // mn ≤ c0 + u c1 ≤ mx
      if (Math.abs(c1) < 1e-15) return c0 >= mn && c0 <= mx;
      const u0 = (mn - c0) / c1, u1 = (mx - c0) / c1; l = Math.max(l, Math.min(u0, u1)); h = Math.min(h, Math.max(u0, u1)); return true;
    };
    if (lin(wx * ux + wy * uy, t[0] * ux + t[1] * uy, 0, lj) && lin(wx * uy - wy * ux, t[0] * uy - t[1] * ux, -cap, cap)) take(l, h);
  }
  return lo <= hi ? [lo, hi] : null;
}

/** Desvio de A até B (lado único): para cada segmento de A, certifica que todo ponto fica a ≤ cap de B.
 *  Reta contra retas: união exata dos intervalos de cobertura (sem amostragem). Buracos, e arcos de A ou de B, vão por bissecção no
 *  comprimento de arco: o trecho é aceito quando algum segmento de B o cobre ≤ cap (reta alvo: a distância é convexa, máximo nas pontas;
 *  arco alvo: limite de Lipschitz). Devolve {dev, ok}: dev = maior distância medida; ok = certificado de que tudo está dentro de cap. */
function oneSide(SA, SB, gB, cap, bud) {
  let dev = 0;
  const res = Math.max(cap * 1e-3, 1e-12), R = cap + gB.cell / 2;
  const ub = (p0, p1, du) => {
    let best = Infinity;
    for (const P of [p0, p1]) for (const j of gB.near(P, R)) {
      const g0 = dPt(p0, j), g1 = dPt(p1, j);
      best = Math.min(best, j.t === 'L' ? Math.max(g0, g1) : (g0 + g1 + du) / 2);
    }
    return best;
  };
  const dmin = p => { let m = 1e18; for (const j of gB.near(p, R)) m = Math.min(m, dPt(p, j)); return m; };
  const bisect = (s, u0, u1) => {
    const st = [[u0, u1, at(s, u0), at(s, u1)]];
    while (st.length) {
      bud && bud.tick();
      const [v0, v1, q0, q1] = st.pop(), du = v1 - v0, u = ub(q0, q1, du);
      if (u <= cap) continue;
      if (du < res) return Math.max(dev, u) > cap ? false : true;
      const um = (v0 + v1) / 2, pm = at(s, um);
      dev = Math.max(dev, dmin(pm)); if (dev > cap) return false;
      st.push([v0, um, q0, pm], [um, v1, pm, q1]);
    }
    return true;
  };
  const stride = Math.ceil(SA.length / 64);   // o desvio relatado é medido em ~64 segmentos; a certificação (≤ cap) cobre todos
  for (let k = 0; k < SA.length; k++) {
    const s = SA[k]; bud && bud.tick();
    const len = segLen(s), p0 = at(s, 0), p1 = at(s, len);
    if (!(k % stride)) { dev = Math.max(dev, dmin(p0), dmin(p1)); if (dev > cap) return { dev, ok: false }; }
    if (s.t !== 'L' || len === 0) { if (!bisect(s, 0, len)) return { dev, ok: false }; continue; }
    const t = [(s.b[0] - s.a[0]) / len, (s.b[1] - s.a[1]) / len], cand = [], step = gB.cell / 2, n = Math.max(1, Math.ceil(len / step));
    for (let i = 0; i <= n; i++) gB.near(at(s, len * i / n), R, cand);   // sem repetir entre amostras: `near` marca por chamada, então filtra aqui
    const seen = new Set(), iv = [];
    for (const j of cand) { if (seen.has(j)) continue; seen.add(j); if (j.t === 'L') { const c = capsule(s.a, t, j, cap); if (c) iv.push(c); } }
    iv.sort((x, y) => x[0] - y[0]);
    let reach = 0, gaps = [];
    for (const [lo, hi] of iv) {
      if (lo > reach + 1e-12) gaps.push([reach, Math.min(lo, len)]);
      if (hi > reach) reach = hi;
      if (reach >= len) break;
    }
    if (reach < len - 1e-12) gaps.push([Math.max(0, reach), len]);
    for (const [g0, g1] of gaps) if (g1 > g0 && !bisect(s, g0, g1)) return { dev, ok: false };
  }
  return { dev, ok: true };
}
/** Hausdorff simétrico entre dois contornos (listas de segmentos), com certificado de que ≤ cap. */
export function hausdorff(SA, SB, cap, bud) {
  const a = oneSide(SA, SB, new Grid(SB), cap, bud);
  if (!a.ok) return a;
  const b = oneSide(SB, SA, new Grid(SA), cap, bud);
  return { dev: Math.max(a.dev, b.dev), ok: b.ok };
}

/* ---------- cruzamentos (autointerseção e entre contornos) ---------- */
function pieces(rings) {   // rings = lista de contornos (listas de segmentos); arcos viram retas de flecha ≤ 1e-3 mm
  const out = [];
  rings.forEach((segs, ri) => {
    const start = out.length;
    for (const s of segs) {
      if (s.t === 'L') { out.push({ t: 'L', a: s.a, b: s.b, ri }); continue; }
      const n = Math.max(2, Math.ceil(s.sw / (2 * Math.acos(Math.max(0, 1 - 1e-3 / s.r))))), pts = [s.a];
      for (let i = 1; i < n; i++) pts.push(at(s, s.r * s.sw * i / n));
      pts.push(s.b); for (let i = 0; i < n; i++) out.push({ t: 'L', a: pts[i], b: pts[i + 1], ri });
    }
    for (let k = start; k < out.length; k++) { out[k].k = k - start; out[k].n = out.length - start; }
  });
  return out;
}
const orient = (p, q, r) => (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
const within = (p, q, r) => Math.min(p[0], q[0]) <= r[0] && r[0] <= Math.max(p[0], q[0]) && Math.min(p[1], q[1]) <= r[1] && r[1] <= Math.max(p[1], q[1]);
function hit(s, t) {   // interseção ou toque
  const o1 = orient(s.a, s.b, t.a), o2 = orient(s.a, s.b, t.b), o3 = orient(t.a, t.b, s.a), o4 = orient(t.a, t.b, s.b);
  if (((o1 > 0 && o2 < 0) || (o1 < 0 && o2 > 0)) && ((o3 > 0 && o4 < 0) || (o3 < 0 && o4 > 0))) return true;
  return (o1 === 0 && within(s.a, s.b, t.a)) || (o2 === 0 && within(s.a, s.b, t.b)) || (o3 === 0 && within(t.a, t.b, s.a)) || (o4 === 0 && within(t.a, t.b, s.b));
}
export function crossCount(rings, bud) {
  const P = pieces(rings); if (P.length < 4) return 0;
  const g = new Grid(P), seen = new Set(); let n = 0;
  P.forEach((s, i) => { s.id = i; });
  for (const s of P) {
    bud && bud.tick();
    for (const t of g.near([(s.a[0] + s.b[0]) / 2, (s.a[1] + s.b[1]) / 2], segLen(s) / 2 + g.cell)) {
      if (t.id <= s.id) continue;
      if (s.ri === t.ri) { const d = Math.abs(s.k - t.k); if (d === 1 || d === s.n - 1) continue; }
      const key = s.id * P.length + t.id; if (seen.has(key)) continue; seen.add(key);
      if (hit(s, t)) n++;
    }
  }
  return n;
}

/* ---------- anel <-> segmentos ---------- */
export const ringToSegs = r => r.map((p, i) => L(p, r[(i + 1) % r.length]));
export function segsToRing(segs) {   // arco vira polilinha com flecha ≤ 0,01 mm (mais fina que o passo de 5° de hoje a partir de r ~ 10 mm)
  const out = [];
  for (const s of segs) {
    out.push(s.a);
    if (s.t === 'A') {
      const n = Math.max(2, Math.ceil(s.sw / (2 * Math.acos(Math.max(0, 1 - 0.01 / s.r)))));
      for (let i = 1; i < n; i++) out.push(at(s, s.r * s.sw * i / n));
    }
  }
  return out;
}

/* ---------- Modo 1: sem perda ---------- */
function tryMerge(p, q, eps, locked) {
  if (p.join || q.join || (locked && locked(p.b))) return null;
  if (p.t === 'L' && q.t === 'L') {
    const u = [p.b[0] - p.a[0], p.b[1] - p.a[1]], v = [q.b[0] - q.a[0], q.b[1] - q.a[1]];
    if (u[0] * v[0] + u[1] * v[1] <= 0) return null;
    const m = L(p.a, q.b), rem = [...(p.rem || []), ...(q.rem || []), p.b];
    if (dist(m.a, m.b) <= eps || rem.some(x => dPt(x, m) > eps)) return null;
    m.rem = rem; return m;
  }
  if (p.t === 'A' && q.t === 'A') {
    if (p.ccw !== q.ccw || dist(p.c, q.c) > eps || Math.abs(p.r - q.r) > eps || p.sw + q.sw >= TAU - 1e-9) return null;
    return A(p.a, q.b, p.c, p.r, p.ccw);
  }
  return null;
}
/** Contorno fechado: tira segmentos de comprimento zero, funde retas colineares e arcos de mesmo centro/raio/sentido.
 *  `locked(ponto)` trava nós (pontas de entidades, cantos vivos, vértices compartilhados). Não muta a entrada. */
export function mode1(segs, cfg = {}, locked) {
  const eps = cfg.eps ?? DEFAULTS.eps, out = [];
  for (const s of segs) {
    if (!s.join && segLen(s) <= eps) continue;
    let cur = s;
    while (out.length) { const m = tryMerge(out[out.length - 1], cur, eps, locked); if (!m) break; out.pop(); cur = m; }
    out.push(cur);
  }
  for (let go = true; go && out.length > 2;) {   // emenda do fim com o começo
    go = false;
    let m = tryMerge(out[out.length - 1], out[0], eps, locked);
    if (m) { out.pop(); out[0] = m; go = true; continue; }
    m = tryMerge(out[0], out[1], eps, locked);
    if (m) { out.splice(0, 2, m); go = true; }
  }
  return out.map(({ rem, ...s }) => s);
}

/** Junta segmentos soltos cujas pontas coincidem (≤ eps) em contornos. -> {loops, open}. Inverte quando preciso; move pontas no máximo eps. */
export function chainSegments(list, cfg = {}) {
  const eps = cfg.eps ?? DEFAULTS.eps, cell = Math.max(eps * 4, 1e-9), M = new Map();
  const rev = s => (s.t === 'L' ? { ...s, a: s.b, b: s.a } : A(s.b, s.a, s.c, s.r, !s.ccw));
  const find = (p, used) => {
    const i0 = Math.round(p[0] / cell), j0 = Math.round(p[1] / cell);
    for (let i = i0 - 1; i <= i0 + 1; i++) for (let j = j0 - 1; j <= j0 + 1; j++)
      for (const [k, e] of M.get(i + ',' + j) || []) if (!used[k] && dist(e === 0 ? list[k].a : list[k].b, p) <= eps) return [k, e];
    return null;
  };
  list.forEach((s, k) => {
    for (const [e, p] of [[0, s.a], [1, s.b]]) { const kk = Math.round(p[0] / cell) + ',' + Math.round(p[1] / cell); (M.get(kk) || M.set(kk, []).get(kk)).push([k, e]); }
  });
  const used = new Uint8Array(list.length), loops = [], open = [];
  for (let i = 0; i < list.length; i++) {
    if (used[i]) continue; used[i] = 1; const path = [list[i]];
    const closed = () => dist(path[path.length - 1].b, path[0].a) <= eps && (path.length > 1 || path[0].t === 'A');
    while (!closed()) { const f = find(path[path.length - 1].b, used); if (!f) break; used[f[0]] = 1; path.push(f[1] === 0 ? list[f[0]] : rev(list[f[0]])); }
    while (!closed()) { const f = find(path[0].a, used); if (!f) break; used[f[0]] = 1; path.unshift(f[1] === 1 ? list[f[0]] : rev(list[f[0]])); }
    if (!closed()) { open.push(path); continue; }
    const w = path.map((s, k) => ({ ...s, a: k ? path[k - 1].b : path[path.length - 1].b }));   // encosta as pontas (move ≤ eps)
    loops.push(w.map(s => (s.t === 'A' ? A(s.a, s.b, s.c, s.r, s.ccw) : s)));
  }
  return { loops, open };
}

/* ---------- validação (barata primeiro) ---------- */
/** Confere `opt` contra `orig` (contornos fechados). -> {ok, reason, dev}. */
export function validateRing(orig, opt, cfg = {}, bud) {
  const eps = cfg.eps ?? DEFAULTS.eps, tol = cfg.tolValidate ?? cfg.tol ?? eps, no = reason => ({ ok: false, reason, dev: 0 });
  if (opt.length < 3 && !(opt.length === 2 && opt.every(s => s.t === 'A'))) return no('contorno degenerou');
  for (let i = 0; i < opt.length; i++) if (dist(opt[i].b, opt[(i + 1) % opt.length].a) > 10 * eps) return no('contorno aberto');
  const b0 = boxOf(orig), b1 = boxOf(opt);
  if (['x0', 'y0', 'x1', 'y1'].some(k => Math.abs(b0[k] - b1[k]) > tol)) return no('caixa mudou');
  const p0 = perimeter(orig), p1 = perimeter(opt), a0 = area(orig), a1 = area(opt);
  if (Math.sign(a0) !== Math.sign(a1)) return no('sentido mudou');
  if (Math.abs(a0 - a1) > p0 * tol + eps) return no('área mudou');
  if (Math.abs(p0 - p1) > 2 * tol * opt.length + eps) return no('perímetro mudou');
  const h = hausdorff(orig, opt, tol, bud);
  return h.ok ? { ok: true, reason: '', dev: h.dev } : { ok: false, reason: 'desvio acima da tolerância', dev: h.dev };
}

/* ---------- peça e conjunto ---------- */
const nodes = rings => rings.reduce((s, r) => s + r.length, 0);
const keep = (part, status, reason, dev = 0) => { const n = nodes(part.rings); return { rings: part.rings, status, reason, dev, before: n, after: n }; };
/** Uma peça {rings:[externo, furos...]} -> {rings, status, reason, dev, before, after}. `lock(p)` trava nós. */
export function optimizePart(part, cfg = {}, lock, bud) {
  const orig = part.rings.map(ringToSegs), opt = [];
  let dev = 0;
  for (let i = 0; i < orig.length; i++) {
    const o = mode1(orig[i], cfg, lock);
    if (o.length === orig[i].length) { opt.push(orig[i]); continue; }   // nada a reduzir: nem confere
    const v = validateRing(orig[i], o, cfg, bud);
    if (!v.ok) return keep(part, 'revertida', `contorno ${i}: ${v.reason}`, v.dev);
    dev = Math.max(dev, v.dev); opt.push(o);
  }
  if (opt.every((o, i) => o === orig[i])) return keep(part, 'igual', '');
  const cx = crossCount(opt, bud);   // sem cruzamento no resultado: nada a comparar (o caso comum)
  if (cx > 0 && cx > crossCount(orig, bud)) return keep(part, 'revertida', 'novo cruzamento entre contornos', dev);
  const rings = opt.map(segsToRing);
  return { rings, status: 'otimizada', reason: '', dev, before: nodes(part.rings), after: nodes(rings) };
}

const vkey = (p, at0) => (Math.round((p[0] + at0[0]) * 1e3) + 16777216) * 33554432 + Math.round((p[1] + at0[1]) * 1e3) + 16777216;   // grade de 1e-3 mm: trava a mais, nunca a menos
function absBox(p) {
  const at0 = p.at || [0, 0]; let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const q of p.rings[0] || []) { if (q[0] < x0) x0 = q[0]; if (q[0] > x1) x1 = q[0]; if (q[1] < y0) y0 = q[1]; if (q[1] > y1) y1 = q[1]; }
  return [x0 + at0[0] - 1e-3, y0 + at0[1] - 1e-3, x1 + at0[0] + 1e-3, y1 + at0[1] + 1e-3];
}
/** Vizinhas por caixa (varredura em x) e, para cada peça, o conjunto de vértices que ela divide com alguma vizinha. Peças afastadas não custam nada. */
function sharing(parts) {
  const box = parts.map(absBox), ord = parts.map((_, i) => i).sort((i, j) => box[i][0] - box[j][0]), nb = parts.map(() => new Set()), keys = parts.map(() => new Set());
  const inBox = (p, i, x0, y0, x1, y1) => { const at0 = p.at || [0, 0], out = []; for (const r of p.rings) for (const q of r) { const x = q[0] + at0[0], y = q[1] + at0[1]; if (x >= x0 && x <= x1 && y >= y0 && y <= y1) out.push(vkey(q, at0)); } return out; };
  for (let a = 0; a < ord.length; a++) for (let b = a + 1; b < ord.length; b++) {
    const i = ord[a], j = ord[b];
    if (box[j][0] > box[i][2]) break;
    if (box[j][1] > box[i][3] || box[j][3] < box[i][1]) continue;
    const x0 = Math.max(box[i][0], box[j][0]), y0 = Math.max(box[i][1], box[j][1]), x1 = Math.min(box[i][2], box[j][2]), y1 = Math.min(box[i][3], box[j][3]);
    const ki = inBox(parts[i], i, x0, y0, x1, y1), kj = new Set(inBox(parts[j], j, x0, y0, x1, y1));
    let any = false; for (const k of ki) if (kj.has(k)) { keys[i].add(k); keys[j].add(k); any = true; }
    if (any) { nb[i].add(j); nb[j].add(i); }
  }
  return { nb, keys };
}
/** Conjunto de peças [{rings, at?}] (at = posição da caixa no desenho, para achar vértices compartilhados). -> {parts, report}.
 *  Vértice presente em 2+ peças fica travado. Peça revertida por geometria arrasta as vizinhas: os nós delas sobre o contorno
 *  revertido ficam travados (a aresta compartilhada volta ao original dos dois lados). */
export function optimizeParts(parts, cfgIn = {}) {
  const cfg = { ...DEFAULTS, ...cfgIn }, T0 = now(), { nb, keys } = sharing(parts);
  const lockOf = (i, extra) => q => keys[i].has(vkey(q, parts[i].at || [0, 0])) || !!(extra && extra(q));
  const run = (i, extra) => {
    if (now() - T0 > cfg.totalMs) return keep(parts[i], 'revertida', 'orçamento total de tempo');
    try { return optimizePart(parts[i], cfg, lockOf(i, extra), new Budget(cfg.partMs)); }
    catch (e) { if (e instanceof Timeout) return keep(parts[i], 'revertida', 'orçamento de tempo da peça'); throw e; }
  };
  const done = parts.map((_, i) => run(i)), clusters = [];
  parts.forEach((p, i) => {
    if (done[i].status !== 'revertida' || /orçamento/.test(done[i].reason)) return;
    const at0 = p.at || [0, 0], g = new Grid(p.rings.flatMap(ringToSegs));
    const onIt = at1 => q => { const w = [q[0] + at1[0] - at0[0], q[1] + at1[1] - at0[1]]; for (const s of g.near(w, cfg.eps + g.cell / 2)) if (dPt(w, s) <= cfg.eps) return true; return false; };
    const vz = [...nb[i]];
    for (const j of vz) if (done[j].status === 'otimizada') done[j] = run(j, onIt(parts[j].at || [0, 0]));
    clusters.push({ peca: i, vizinhas: vz, motivo: done[i].reason });
  });
  const rep = done.map((d, i) => ({ i, before: d.before, after: d.after, status: d.status, reason: d.reason, dev: d.dev }));
  const b = rep.reduce((s, r) => s + r.before, 0), a = rep.reduce((s, r) => s + r.after, 0);
  return { parts: parts.map((p, i) => ({ ...p, rings: done[i].rings })), report: { mode: cfg.mode, eps: cfg.eps, tol: cfg.tol, ms: Math.round((now() - T0) * 10) / 10,
    before: b, after: a, pct: b ? Math.round((1 - a / b) * 1000) / 10 : 0, maxDev: rep.reduce((m, r) => Math.max(m, r.dev), 0),
    reverted: rep.filter(r => r.status === 'revertida'), changed: rep.filter(r => r.status === 'otimizada').length, clusters, parts: rep } };
}
