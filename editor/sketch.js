// Editor de Peças — geometria do esboço (contrato: docs/EDITOR-CONTRATO.md §2, §3, §5).
// ES module, funções puras, sem DOM e sem dependências. Nenhuma função muta a entrada.
// mm e graus; Y para cima; arco anti-horário de `a` para `b` em volta de `c`.
// `solved` = resultado do solver ({ents:[{id,x,y}|{id,r}]} ou só a lista); sem ele valem as coordenadas gravadas.
// Anéis saem como em app.js/makeParts: [[x,y]...] sem repetir o 1º ponto; pk = [{r, d, k:'rebaixo'|'furo'}].

export const TOL = 0.05;                 // erro de corda máximo da tessellation (mm)
const AREA_STEP = 0.0775;                // rad: polígono inscrito perde no máx. 0,1% da área do círculo
const MIN_D = 1;                         // menor furo/rasgo fabricável (mm)
const MIN_WALL = 1;                      // parede mínima entre furos e até a borda (mm)
const MAX_LEN = 20000, MAX_N = 500, MAX_ENTS = 2000, MAX_SPL = 500;
const TAU = 2 * Math.PI, D2R = Math.PI / 180;
const CURVE = new Set(['line', 'arc', 'circle', 'spline']);
const PFX = { pt: 'p', line: 'l', arc: 'a', circle: 'c', spline: 's' };
const SPL = 'Converta a spline em linhas antes (Ferramentas › Spline em linhas)';

class GeoErr extends Error {}
const fail = m => { throw new GeoErr(m); };
const fmt = x => String(Math.round(x * 100) / 100).replace('.', ',');

/* ---------- vetores ---------- */
const sub = (p, q) => [p[0] - q[0], p[1] - q[1]];
const add = (p, q) => [p[0] + q[0], p[1] + q[1]];
const mul = (p, k) => [p[0] * k, p[1] * k];
const dot = (p, q) => p[0] * q[0] + p[1] * q[1];
const crs = (p, q) => p[0] * q[1] - p[1] * q[0];
const len = p => Math.hypot(p[0], p[1]);
const dist = (p, q) => Math.hypot(q[0] - p[0], q[1] - p[1]);
const unit = p => { const l = len(p); return l ? [p[0] / l, p[1] / l] : [0, 0]; };
const left = p => [-p[1], p[0]];
const mid = (p, q) => [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
const n2pi = a => ((a % TAU) + TAU) % TAU;
const clamp1 = x => Math.max(-1, Math.min(1, x));
const angOf = (p, c) => Math.atan2(p[1] - c[1], p[0] - c[0]);

export function ringArea(r) { let a = 0; for (let i = 0, n = r.length; i < n; i++) { const q = r[(i + 1) % n]; a += r[i][0] * q[1] - q[0] * r[i][1]; } return a / 2; }
function pip(pt, poly) { let c = false; const [x, y] = pt; for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) { const a = poly[i], b = poly[j]; if ((a[1] > y) != (b[1] > y) && x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]) c = !c; } return c; }
const BB = new WeakMap();
function bb(r) { let b = BB.get(r); if (b) return b; let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity; for (const [x, y] of r) { if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y; } b = { x0, y0, x1, y1, w: x1 - x0, h: y1 - y0 }; BB.set(r, b); return b; }
const near = (a, b, m) => a.x0 - m <= b.x1 && b.x0 - m <= a.x1 && a.y0 - m <= b.y1 && b.y0 - m <= a.y1;
function dedupe(r) { const o = []; for (const p of r) if (!o.length || dist(o[o.length - 1], p) > 1e-9) o.push(p); while (o.length > 1 && dist(o[0], o[o.length - 1]) <= 1e-9) o.pop(); return o; }
function segPt(p, a, b) { const d = sub(b, a), l = dot(d, d); const t = l ? Math.max(0, Math.min(1, dot(sub(p, a), d) / l)) : 0; return dist(p, add(a, mul(d, t))); }
// Contato entre segmentos (inclui encostar e sobrepor colinear) -> ponto ou null.
function segHit(p1, p2, p3, p4) {
  const r = sub(p2, p1), s = sub(p4, p3), e = sub(p3, p1), den = crs(r, s), L = Math.max(len(r), len(s)) || 1;
  if (Math.abs(den) <= 1e-12 * L * L) {
    if (Math.abs(crs(e, r)) > 1e-9 * L * L) return null;
    const l2 = dot(r, r); if (!l2) return null;
    const t0 = dot(e, r) / l2, t1 = dot(sub(p4, p1), r) / l2, lo = Math.max(0, Math.min(t0, t1)), hi = Math.min(1, Math.max(t0, t1));
    return lo <= hi + 1e-12 ? add(p1, mul(r, lo)) : null;
  }
  const t = crs(e, s) / den, u = crs(e, r) / den;
  return t < -1e-12 || t > 1 + 1e-12 || u < -1e-12 || u > 1 + 1e-12 ? null : add(p1, mul(r, t));
}
const segDist = (a, b, c, d) => segHit(a, b, c, d) ? 0 : Math.min(segPt(a, c, d), segPt(b, c, d), segPt(c, a, b), segPt(d, a, b));
function clearance(A, B) { let m = Infinity; for (let i = 0; i < A.length; i++) { const a = A[i], b = A[(i + 1) % A.length]; for (let j = 0; j < B.length; j++) { const d = segDist(a, b, B[j], B[(j + 1) % B.length]); if (d < m) { m = d; if (!m) return 0; } } } return m; }

/* ---------- arcos e tessellation ---------- */
function steps(r, sw) { const st = r > TOL / 2 ? Math.min(AREA_STEP, 2 * Math.acos(1 - TOL / r)) : AREA_STEP; return Math.max(1, Math.ceil(sw / st - 1e-9)); }
function arcPts(c, r, a0, sw) { const n = steps(r, sw), o = []; for (let i = 0; i <= n; i++) { const t = a0 + sw * i / n; o.push([c[0] + r * Math.cos(t), c[1] + r * Math.sin(t)]); } return o; }
// Catmull-Rom centrípeta (alfa 0,5, forma de Barry-Goldman): um trecho por intervalo de nós, cada um [nó k, ..., nó k+1].
// Aberta: nós fantasmas por reflexão. Subdivide até o meio de cada corda ficar a ≤ tol da curva (mínimo 8 cordas por trecho,
// para a estimativa pelo meio valer também perto de inflexão).
function splineSegs(P, closed, tol = TOL) {
  const n = P.length, Q = i => closed ? P[(i % n + n) % n] : i < 0 ? sub(mul(P[0], 2), P[1]) : i >= n ? sub(mul(P[n - 1], 2), P[n - 2]) : P[i];
  const kn = (p, q) => Math.max(Math.sqrt(dist(p, q)), 1e-6), out = [];
  for (let k = 0, m = closed ? n : n - 1; k < m; k++) {
    const p0 = Q(k - 1), p1 = Q(k), p2 = Q(k + 1), p3 = Q(k + 2), t1 = kn(p0, p1), t2 = t1 + kn(p1, p2), t3 = t2 + kn(p2, p3);
    const L = (a, b, ta, tb, t) => add(mul(a, (tb - t) / (tb - ta)), mul(b, (t - ta) / (tb - ta)));
    const C = t => { const A1 = L(p0, p1, 0, t1, t), A2 = L(p1, p2, t1, t2, t), A3 = L(p2, p3, t2, t3, t); return L(L(A1, A2, 0, t2, t), L(A2, A3, t1, t3, t), t1, t2, t); };
    const seg = [p1], rec = (ta, pa, tb, pb, d) => { const tm = (ta + tb) / 2, pm = C(tm);
      if (d < 3 || (d < 20 && segPt(pm, pa, pb) > tol)) { rec(ta, pa, tm, pm, d + 1); rec(tm, pm, tb, pb, d + 1); } else seg.push(pb); };
    rec(t1, p1, t2, p2, 0); seg[seg.length - 1] = p2; out.push(seg);
  }
  return out;
}
function splinePts(P, closed, tol) { const o = []; for (const s of splineSegs(P, closed, tol)) o.push(...(o.length ? s.slice(1) : s)); return o; }   // fechada: último = primeiro
function polyNear(r, p) { let best = r[0], bd = Infinity; for (let i = 1; i < r.length; i++) { const a = r[i - 1], d = sub(r[i], a), l = dot(d, d), q = add(a, mul(d, l ? Math.max(0, Math.min(1, dot(sub(p, a), d) / l)) : 0)), e = dist(p, q); if (e < bd) { bd = e; best = q; } } return best; }
const plen = r => r.reduce((s, p, i) => i ? s + dist(r[i - 1], p) : 0, 0);
// shortcut: Hausdorff amostrado nos vértices e meios de aresta das duas polilinhas; basta para cadeias de retas/arcos tesselados.
function haus(A, B) { const d = (X, Y) => { let m = 0; for (let i = 0; i < X.length; i++) for (const p of i ? [X[i], mid(X[i - 1], X[i])] : [X[0]]) { let b = Y.length > 1 ? Infinity : dist(p, Y[0]); for (let j = 1; j < Y.length; j++) b = Math.min(b, segPt(p, Y[j - 1], Y[j])); m = Math.max(m, b); } return m; };
  return Math.max(d(A, B), d(B, A)); }
// Distância de p à curva resolvida s (geometria exata, não a tesselada) e desvio de Hausdorff entre duas curvas pelos nós da tessellation.
function curveD(p, s) {
  if (s.t === 'pt') return dist(p, s.p); if (s.t === 'line') return segPt(p, s.a, s.b); if (s.t === 'circle') return Math.abs(dist(p, s.c) - s.r);
  if (s.t === 'arc') { const u = n2pi(angOf(p, s.c) - s.a0); return u <= s.sw + 1e-9 || u >= TAU - 1e-9 ? Math.abs(dist(p, s.c) - s.r) : Math.min(dist(p, s.pa), dist(p, s.pb)); }
  let m = Infinity; for (let i = 1; i < s.pts.length; i++) m = Math.min(m, segPt(p, s.pts[i - 1], s.pts[i])); return m;
}
const nodesOf = s => s.t === 'pt' ? [s.p] : s.t === 'spline' ? s.pts : polyOf(s);
const shapeDev = (s0, s1) => Math.max(0, ...nodesOf(s0).map(p => curveD(p, s1)), ...nodesOf(s1).map(p => curveD(p, s0)));
function circlePts(c, r) { const o = arcPts(c, r, 0, TAU); o.pop(); o.circ = { c, r }; return o; }   // anti-horário; .circ marca círculo (DXF de desenho)

/* ---------- entidades resolvidas ---------- */
const refs = e => e.t === 'line' ? [e.a, e.b] : e.t === 'arc' ? [e.c, e.a, e.b] : e.t === 'circle' ? [e.c] : e.t === 'spline' ? [...e.p] : [];
const reref = (e, f) => { for (const k of ['a', 'b', 'c']) if (e[k] != null) e[k] = f(e[k]); if (Array.isArray(e.p)) e.p = e.p.map(f); };   // troca ids de ponto
const tips = e => e.t === 'spline' ? (e.closed ? [] : [e.p[0], e.p[e.p.length - 1]]) : [e.a, e.b];                              // pontas de cadeia
function solvedMap(solved) { const l = Array.isArray(solved) ? solved : solved && solved.ents, m = new Map(); if (l) for (const e of l) m.set(e.id, e); return m; }
function view(sketch, solved) {
  const S = solvedMap(solved), E = new Map(), memo = new Map();
  for (const e of sketch.ents || []) E.set(e.id, e);
  const P = id => { const e = E.get(id); if (!e || e.t !== 'pt') fail(`Ponto ${id} não existe`); const s = S.get(id);
    const x = s && Number.isFinite(s.x) ? s.x : e.x, y = s && Number.isFinite(s.y) ? s.y : e.y;
    if (!Number.isFinite(x) || !Number.isFinite(y)) fail(`Ponto ${id} sem coordenadas`); return [x, y]; };
  const R = id => { const s = S.get(id); return s && Number.isFinite(s.r) ? s.r : E.get(id).r; };
  const Sh = id => { if (memo.has(id)) return memo.get(id); const e = E.get(id); if (!e) fail(`Entidade ${id} não existe`);
    let s;
    if (e.t === 'pt') s = { t: 'pt', id, p: P(id) };
    else if (e.t === 'line') s = { t: 'line', id, a: P(e.a), b: P(e.b) };
    else if (e.t === 'circle') { s = { t: 'circle', id, c: P(e.c), r: R(id), a0: 0, sw: TAU }; if (!(s.r > 0)) fail(`Círculo ${id} sem raio`); }
    else if (e.t === 'arc') { const c = P(e.c), pa = P(e.a), pb = P(e.b), a0 = angOf(pa, c); let sw = n2pi(angOf(pb, c) - a0); if (sw < 1e-12) sw = TAU;
      s = { t: 'arc', id, c, r: dist(c, pa), a0, sw, pa, pb }; }
    else if (e.t === 'spline') { const ids = e.p, cl = !!e.closed;
      if (!Array.isArray(ids) || ids.length < (cl ? 3 : 2) || ids.length > MAX_SPL || new Set(ids).size !== ids.length) fail(`Spline ${id} precisa de ${cl ? 3 : 2} a ${MAX_SPL} pontos distintos`);
      const ctrl = ids.map(P); s = { t: 'spline', id, ctrl, closed: cl, pts: splinePts(ctrl, cl) }; }
    else fail(`Tipo de entidade desconhecido “${e.t}”`);
    memo.set(id, s); return s; };
  return { E, P, R, S: Sh };
}
/** Entidade resolvida: {t:'pt',p} | {t:'line',a,b} | {t:'arc',c,r,a0,sw,pa,pb} | {t:'circle',c,r} | {t:'spline',pts (tesselado),ctrl,closed}. Para measure() e a interface. */
export function shape(sketch, solved, id) { return view(sketch, solved).S(id); }

function param(s, p) { if (s.t === 'line') { const d = sub(s.b, s.a), l = dot(d, d); return l ? dot(sub(p, s.a), d) / l : 0; } return n2pi(angOf(p, s.c) - (s.a0 || 0)); }
function at(s, u) { return s.t === 'line' ? add(s.a, mul(sub(s.b, s.a), u)) : [s.c[0] + s.r * Math.cos((s.a0 || 0) + u), s.c[1] + s.r * Math.sin((s.a0 || 0) + u)]; }
function within(s, p) { if (s.t === 'circle') return true; const u = param(s, p); return s.t === 'line' ? u >= -1e-9 && u <= 1 + 1e-9 : u <= s.sw + 1e-9 || u >= TAU - 1e-9; }
function xLL(a, b, c, d) { const r = sub(b, a), s = sub(d, c), den = crs(r, s); if (Math.abs(den) <= 1e-12 * len(r) * len(s)) return []; return [add(a, mul(r, crs(sub(c, a), s) / den))]; }
function xLC(a, b, c, R) { const u = unit(sub(b, a)); if (!u[0] && !u[1]) return []; const foot = add(a, mul(u, dot(sub(c, a), u))), h = dist(c, foot);
  if (h > R + 1e-7) return []; const w = Math.sqrt(Math.max(0, R * R - h * h)); return w < 1e-9 ? [foot] : [add(foot, mul(u, -w)), add(foot, mul(u, w))]; }
function xCC(c1, r1, c2, r2) { const d = dist(c1, c2); if (d < 1e-12 || d > r1 + r2 + 1e-7 || d < Math.abs(r1 - r2) - 1e-7) return [];
  const a = (r1 * r1 - r2 * r2 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, r1 * r1 - a * a)), u = unit(sub(c2, c1)), m = add(c1, mul(u, a));
  return h < 1e-9 ? [m] : [add(m, mul(left(u), h)), add(m, mul(left(u), -h))]; }
function carrierX(s1, s2) { const l1 = s1.t === 'line', l2 = s2.t === 'line';
  return l1 && l2 ? xLL(s1.a, s1.b, s2.a, s2.b) : l1 ? xLC(s1.a, s1.b, s2.c, s2.r) : l2 ? xLC(s2.a, s2.b, s1.c, s1.r) : xCC(s1.c, s1.r, s2.c, s2.r); }
// shortcut: spline cruza por polilinha tesselada, O(n·m) segmentos; trocar por grade espacial se splines longas pesarem no snap.
function polyX(A, B) { const o = [], b = bb(B); for (let i = 1; i < A.length; i++) { const p = A[i - 1], q = A[i];
  if (Math.max(p[0], q[0]) < b.x0 - 1e-9 || Math.min(p[0], q[0]) > b.x1 + 1e-9 || Math.max(p[1], q[1]) < b.y0 - 1e-9 || Math.min(p[1], q[1]) > b.y1 + 1e-9) continue;
  for (let j = 1; j < B.length; j++) { const x = segHit(p, q, B[j - 1], B[j]); if (x && !o.some(y => dist(x, y) < 1e-9)) o.push(x); } } return o; }
const inter = (s1, s2) => s1.t === 'spline' || s2.t === 'spline' ? polyX(polyOf(s1), polyOf(s2)) : carrierX(s1, s2).filter(p => within(s1, p) && within(s2, p));
function closest(s, p) {
  if (s.t === 'pt') return s.p;
  if (s.t === 'line') return at(s, Math.max(0, Math.min(1, param(s, p))));
  if (s.t === 'spline') return polyNear(s.pts, p);
  const d = sub(p, s.c), l = len(d), q = l ? add(s.c, mul(d, s.r / l)) : add(s.c, [s.r, 0]);
  return s.t === 'circle' || within(s, q) ? q : dist(p, s.pa) <= dist(p, s.pb) ? s.pa : s.pb;
}
const ends = s => s.t === 'pt' ? [s.p] : s.t === 'line' ? [s.a, s.b] : s.t === 'arc' ? [s.pa, s.pb] : s.t === 'spline' && !s.closed ? [s.ctrl[0], s.ctrl[s.ctrl.length - 1]] : [];
function polyOf(s) { if (s.t === 'line') return [s.a, s.b]; if (s.t === 'spline') return s.pts; if (s.t === 'circle') return arcPts(s.c, s.r, 0, TAU); const o = arcPts(s.c, s.r, s.a0, s.sw); o[0] = s.pa; o[o.length - 1] = s.pb; return o; }

/* ---------- contornos a partir das entidades ---------- */
// shortcut: nós se unem por posição numa grade de 0,1 µm; dois pontos que caiam em lados opostos de uma célula não se unem (raro com o solver).
const K = p => Math.round(p[0] * 1e4) + ',' + Math.round(p[1] * 1e4);
function loops(v, ents) {
  const rings = [], errs = [], open = [], edges = [], adj = new Map();
  for (const e of ents) {
    if (!CURVE.has(e.t)) continue;
    const s = v.S(e.id);
    if (e.t === 'circle') { rings.push(circlePts(s.c, s.r)); continue; }
    const pts = polyOf(s), ka = K(pts[0]), kb = K(pts[pts.length - 1]);
    if (ka === kb) { if (e.t !== 'line') rings.push(pts.slice(0, -1)); else errs.push({ msg: 'Linha de comprimento zero', at: pts[0], id: e.id }); continue; }
    const i = edges.push({ id: e.id, pts, ka, kb }) - 1;
    for (const k of [ka, kb]) (adj.get(k) || adj.set(k, []).get(k)).push(i);
  }
  const bad = new Set();
  for (const [k, l] of adj) if (l.length !== 2) { bad.add(k); const e = edges[l[0]];
    errs.push({ msg: l.length === 1 ? 'Extremidade solta: o contorno não fecha' : `${l.length} entidades se encontram no mesmo ponto`, at: e.ka === k ? e.pts[0] : e.pts[e.pts.length - 1] }); }
  const used = new Uint8Array(edges.length);
  for (let i = 0; i < edges.length; i++) {
    if (used[i]) continue;
    const ring = [], ids = [], start = edges[i].ka; let j = i, k = start, ok = false;
    for (;;) {
      used[j] = 1; const e = edges[j], fwd = e.ka === k, pts = fwd ? e.pts : e.pts.slice().reverse();
      ring.push(...(ring.length ? pts.slice(1) : pts)); ids.push(e.id); k = fwd ? e.kb : e.ka;
      if (k === start) { ok = !bad.has(start); break; }
      if (bad.has(k)) break;
      const nx = adj.get(k).find(x => !used[x]); if (nx == null) break; j = nx;
    }
    if (ok) { ring.pop(); rings.push(ring); } else open.push(...ids);
  }
  return { rings, errs, open };
}
// Maior área primeiro; profundidade par = anti-horário (material), ímpar = horário (furo).
function orient(rs, errs) {
  const ok = [];
  for (const r0 of rs) { const r = dedupe(r0); if (r.length > 2 && Math.abs(ringArea(r)) > 1e-6) ok.push(r); else errs.push({ msg: 'Contorno sem área', at: r0[0] || [0, 0] }); }
  ok.sort((a, b) => Math.abs(ringArea(b)) - Math.abs(ringArea(a)));
  return ok.map((r, i) => { let d = 0; for (let j = 0; j < i; j++) if (pip(r[0], ok[j])) d++; return (ringArea(r) > 0) === (d % 2 === 0) ? r : r.slice().reverse(); });
}
const profIds = sk => new Set((sk.feats || []).filter(f => f.t === 'pocket' || f.t === 'blind').flatMap(f => f.ref || []));
function base(sketch, solved) {
  try {
    const v = view(sketch, solved), prof = profIds(sketch);
    const L = loops(v, (sketch.ents || []).filter(e => !e.aux && !e.pq && !prof.has(e.id)));
    return { v, rings: orient(L.rings, L.errs), errs: L.errs, open: L.open, ln: piques(v, sketch.ents || []) };
  } catch (e) { if (!(e instanceof GeoErr)) throw e; return { v: null, rings: [], errs: [{ msg: e.message, at: [0, 0] }], open: [], ln: [] }; }
}
/** Piques (entidades pq, fora do contorno): polilinhas abertas, encadeadas pelas pontas (uma polilinha importada volta inteira). */
function piques(v, ents) {
  const L = ents.filter(e => e.pq && CURVE.has(e.t)).map(e => polyOf(v.S(e.id))), at = new Map(), used = new Uint8Array(L.length), out = [];
  L.forEach((l, i) => { for (const k of [K(l[0]), K(l[l.length - 1])]) (at.get(k) || at.set(k, []).get(k)).push(i); });
  const grow = (pts, rev) => { for (;;) { const k = K(rev ? pts[0] : pts[pts.length - 1]), l = at.get(k);
      if (l.length !== 2) return; const j = l.find(x => !used[x]); if (j == null) return; used[j] = 1;   // só junta onde 2 pontas se encontram
      const q = K(L[j][0]) === k ? L[j] : L[j].slice().reverse(); if (rev) pts.unshift(...q.slice(1).reverse()); else pts.push(...q.slice(1)); } };
  for (let i = 0; i < L.length; i++) { if (used[i]) continue; used[i] = 1; const pts = L[i].slice(); grow(pts, false); grow(pts, true); out.push(pts); }   // fechado: volta ao 1º ponto
  return out;
}

export function newSketch(name) { return { v: 1, name: name || 'Esboço1', ents: [], cons: [], dims: [], feats: [], groups: [] }; }

/** Contorno da peça (anéis) e rebaixos/furos cegos cujos parâmetros já são números.
 *  -> {rings, pk, open:[ids fora de contorno fechado], errs:[{msg,at}]}. Recursos com expressão: use applyFeatures. */
export function tessellate(sketch, solved) {
  const r = run(sketch, solved, {}, new Set(['pocket', 'blind']), true);
  return { rings: r.base, pk: r.pk, open: r.open, errs: r.contour, ln: r.ln };
}

/* ---------- recursos de marcenaria ---------- */
// p (valores já avaliados em vals[f.id][chave], senão o literal numérico de f.p):
//  hole {x,y,d,depth?} · holeRow {n,pitch,x,y,d,depth?} ref [linha|ponto] = eixo X local (x ao longo, y à esquerda)
//  holeCirc {n,R,d,a0?,ang?=360,depth?, cx,cy | ref [círculo|arco|ponto]} · slot {x,y,len,w,ang?,depth?}
//  pocket {depth} ref [perfil fechado] · blind {depth, x,y,d | ref [perfil]} · fillet {r} / chamfer {d,d2?} ref [pontos de canto] (vazio = todos os cantos vivos)
//  offset {d} (>0 engorda a peça) · cpattern {n,cx,cy,ang?=360} ref [recursos]
//  lpattern {n1, d1, ang1?=0, n2?=1, d2, ang2?=ang1+90, total?=0|1 (d = semente até a última), seed?=0|1 (direção 2 só repete a semente)} ref [recursos];
//    fora de p: skip [[i,j]...] (fora da grade = ignorado), dir [idLinha|null, idLinha|null] (sobrepõe ang). Sem n1: {n,dx,dy} antigo.
//  mirror {am?=0 (0 linha, 1 horizontal, 2 vertical, 3 ponto), ax?=0, ay?=0}: am 0 = ref [linha eixo, ...recursos]; am > 0 = ref [recursos], eixo/centro por (ax, ay)
//  depth > 0 e menor que vals.th (espessura, se informada) = furo cego (pk); senão passante.
const reflect = (A, u) => p => sub(mul(add(A, mul(u, dot(sub(p, A), u))), 2), p);       // espelho na reta por A com direção unitária u
const reflector = (m, O) => m === 3 ? p => sub(mul(O, 2), p) : reflect(O, m === 1 ? [1, 0] : [0, 1]);   // 1 h, 2 v, 3 ponto
// Deslocamentos do padrão linear -> [[i, j, [dx, dy]]...] sem a semente e sem os pulados; seedOnly: direção 2 só na coluna 0.
function grid(n1, v1, n2, v2, skip, seedOnly) {
  if (n1 * n2 > MAX_N) fail(`o padrão passaria de ${MAX_N} instâncias`);
  const sk = new Set((skip || []).map(q => { const [i, j] = Array.isArray(q) ? q : [];
    if (!Number.isInteger(i) || !Number.isInteger(j)) fail('instância pulada precisa ser um par de inteiros [i, j]');
    if (!i && !j) fail('a semente [0, 0] não pode ser pulada'); return i + ',' + j; }));
  const o = []; for (let j = 0; j < n2; j++) for (let i = 0; i < n1; i++) if ((i || j) && !sk.has(i + ',' + j) && !(seedOnly && i && j)) o.push([i, j, add(mul(v1, i), mul(v2, j))]);
  return o;
}
const FEAT = {
  hole: c => holes(c, [c.pt('x', 'y')], c.num('d'), c.num('depth', 0)),
  holeRow: c => {
    const n = c.int('n'), d = c.num('d'), pitch = n > 1 ? c.num('pitch') : c.num('pitch', 0), x = c.num('x'), y = c.num('y');
    if (n > 1 && !(pitch > d)) fail(`furos sobrepostos: Ø ${fmt(d)} mm não cabe no passo de ${fmt(pitch)} mm`);
    const [o, u, nr] = c.frame();
    return holes(c, Array.from({ length: n }, (_, i) => add(o, add(mul(u, x + i * pitch), mul(nr, y)))), d, c.num('depth', 0));
  },
  holeCirc: c => {
    const n = c.int('n'), R = c.num('R'), d = c.num('d'), a0 = c.num('a0', 0) * D2R, A = c.num('ang', 360);
    if (!(R > 0 && R <= MAX_LEN)) fail('o raio da furação precisa ser maior que zero');
    const step = (A >= 360 - 1e-9 ? 360 / n : n > 1 ? A / (n - 1) : 0) * D2R, C = (c.f.ref || []).length ? c.center(0) : c.pt('cx', 'cy');
    if (n > 1 && 2 * R * Math.abs(Math.sin(step / 2)) <= d) fail(`furos sobrepostos: Ø ${fmt(d)} mm maior que a distância entre furos`);
    return holes(c, Array.from({ length: n }, (_, i) => [C[0] + R * Math.cos(a0 + i * step), C[1] + R * Math.sin(a0 + i * step)]), d, c.num('depth', 0));
  },
  slot: c => {
    const [x, y] = c.pt('x', 'y'), L = c.num('len'), w = c.num('w'), a = c.num('ang', 0) * D2R, depth = c.num('depth', 0);
    if (!(w >= MIN_D)) fail(`largura de ${fmt(w)} mm abaixo do mínimo de ${MIN_D} mm`);
    if (!(L > w)) fail('a largura do rasgo precisa ser menor que o comprimento');
    if (L > MAX_LEN) fail('comprimento fora do limite de 20000 mm');
    const u = [Math.cos(a), Math.sin(a)], h = (L - w) / 2, r = w / 2;
    const ring = [...arcPts([x + u[0] * h, y + u[1] * h], r, a - Math.PI / 2, Math.PI), ...arcPts([x - u[0] * h, y - u[1] * h], r, a + Math.PI / 2, Math.PI)];
    return depth > 0 && !(c.th && depth >= c.th) ? { pk: [{ r: ring, d: depth, k: 'rebaixo' }], kind: 'rasgo' } : { holes: [ring.reverse()], kind: 'rasgo' };
  },
  pocket: c => { const depth = c.depth('rebaixo'); return { pk: [{ r: c.profile(), d: depth, k: 'rebaixo' }], kind: 'rebaixo' }; },
  blind: c => {
    const depth = c.depth('furo cego');
    if ((c.f.ref || []).length) return { pk: [{ r: c.profile(), d: depth, k: 'furo' }], kind: 'furo cego' };
    const d = c.num('d'); if (!(d >= MIN_D && d <= MAX_LEN)) fail(`diâmetro de ${fmt(d)} mm fora do limite (${MIN_D} a 20000 mm)`);
    return { pk: [{ r: circlePts(c.pt('x', 'y'), d / 2), d: depth, k: 'furo' }], kind: 'furo cego' };
  },
  fillet: c => ({ rings: corners(c, true, c.num('r')) }),
  chamfer: c => ({ rings: corners(c, false, c.num('d'), c.num('d2', NaN)) }),
  offset: c => { const d = c.num('d'); if (!(Math.abs(d) > 0 && Math.abs(d) <= MAX_LEN)) fail('distância de offset inválida');
    return { rings: c.rings.map((r, i) => { const o = offsetRing(r, d);   // anel que inverte o sentido sumiu (checkContour não vê isso)
      if (o.length < 3 || ringArea(o) * ringArea(r) <= 0) fail(`offset de ${fmt(d)} mm faz ${i ? 'um furo' : 'o contorno'} desaparecer`); return o; }) }; },
  lpattern: c => { const has = k => !Number.isNaN(c.num(k, NaN)), mv = g => p => add(p, g[2]);
    if (!has('n1')) { const n = c.int('n'), dx = c.num('dx', 0), dy = c.num('dy', 0); if (!dx && !dy) fail('informe o espaçamento do padrão (dx, dy)');
      return c.repeat(c.f.ref || [], grid(n, [dx, dy], 1, [0, 0]).map(mv), false); }
    const dir = c.f.dir || [], tot = !!c.num('total', 0), n1 = c.int('n1'), n2 = has('n2') ? c.int('n2') : 1;
    const dv = (id, a) => { if (!id) return [Math.cos(a * D2R), Math.sin(a * D2R)]; const s = c.v.S(id), u = s.t === 'line' ? unit(sub(s.b, s.a)) : fail('a direção do padrão precisa ser uma linha');
      return u[0] || u[1] ? u : fail('linha de direção com comprimento zero'); };
    const st = (k, n) => { if (n < 2) return 0; const d = c.num(k); if (!(d && Math.abs(d) <= MAX_LEN)) fail(`o passo “${k}” precisa ser diferente de zero (até 20000 mm)`); return tot ? d / (n - 1) : d; };
    const u1 = dv(dir[0], c.num('ang1', 0)), u2 = dir[1] ? dv(dir[1]) : has('ang2') ? dv(null, c.num('ang2')) : left(u1);
    return c.repeat(c.f.ref || [], grid(n1, mul(u1, st('d1', n1)), n2, mul(u2, st('d2', n2)), c.f.skip, !!c.num('seed', 0)).map(mv), false); },
  cpattern: c => { const n = c.int('n'), C = c.pt('cx', 'cy'), A = c.num('ang', 360), st = (A >= 360 - 1e-9 ? 360 / n : n > 1 ? A / (n - 1) : 0) * D2R;
    return c.repeat(c.f.ref || [], Array.from({ length: n - 1 }, (_, i) => { const t = st * (i + 1), co = Math.cos(t), si = Math.sin(t); return p => { const q = sub(p, C); return [C[0] + q[0] * co - q[1] * si, C[1] + q[0] * si + q[1] * co]; }; }), false); },
  mirror: c => { const ref = c.f.ref || [], am = c.num('am', 0);
    if (am) { if (![1, 2, 3].includes(am)) fail('modo do espelho inválido (0 linha, 1 horizontal, 2 vertical, 3 ponto)');
      return c.repeat(ref, [reflector(am, [c.num('ax', 0), c.num('ay', 0)])], am !== 3); }   // simetria central não inverte o sentido do anel
    const ax = c.v.E.get(ref[0]); if (!ax || ax.t !== 'line') fail('o primeiro item precisa ser a linha do eixo');
    const s = c.v.S(ax.id), u = unit(sub(s.b, s.a)); if (!u[0] && !u[1]) fail('eixo de comprimento zero');
    return c.repeat(ref.slice(1), [reflect(s.a, u)], true); },
};
function holes(c, centers, d, depth) {
  if (!(d >= MIN_D && d <= MAX_LEN)) fail(`diâmetro de ${fmt(d)} mm fora do limite (${MIN_D} a 20000 mm)`);
  if (depth < 0) fail('profundidade negativa');
  return depth > 0 && !(c.th && depth >= c.th) ? { pk: centers.map(p => ({ r: circlePts(p, d / 2), d: depth, k: 'furo' })), kind: 'furo cego' }
    : { holes: centers.map(p => circlePts(p, d / 2).reverse()), kind: 'furo' };
}
// Arredonda/chanfra cantos dos anéis já tessellados. Chanfro: d no lado do vértice anterior, d2 no do seguinte.
function corners(c, round, s1, s2) {
  const b2 = Number.isFinite(s2) ? s2 : s1;
  if (!(s1 > 0 && s1 <= MAX_LEN && b2 > 0 && b2 <= MAX_LEN)) fail(round ? 'raio inválido' : 'distância de chanfro inválida');
  const tg = (c.f.ref || []).map(id => ({ id, p: c.v.P(id), hit: false }));
  const out = c.rings.map(r => {
    const n = r.length;
    const sel = r.map((q, i) => {
      if (tg.length) { const t = tg.find(t => dist(t.p, q) <= TOL); if (!t) return null; t.hit = true; }
      const u1 = unit(sub(r[(i - 1 + n) % n], q)), u2 = unit(sub(r[(i + 1) % n], q)), th = Math.acos(clamp1(dot(u1, u2)));
      if (!tg.length && th > Math.PI - 10 * D2R) return null;          // automático: só cantos vivos
      if (th < 0.5 * D2R || th > Math.PI - 0.5 * D2R) fail(`não há canto em X ${fmt(q[0])} · Y ${fmt(q[1])}`);
      const t1 = round ? s1 / Math.tan(th / 2) : s1;
      return { q, u1, u2, th, t1, t2: round ? t1 : b2 };
    });
    for (let i = 0; i < n; i++) { const a = sel[i], b = sel[(i + 1) % n];
      if ((a ? a.t2 : 0) + (b ? b.t1 : 0) > dist(r[i], r[(i + 1) % n]) + 1e-9) { const q = (a || b).q; fail(`${round ? 'raio' : 'distância'} grande demais para o canto em X ${fmt(q[0])} · Y ${fmt(q[1])}`); } }
    const o = [];
    r.forEach((q, i) => {
      const s = sel[i]; if (!s) { o.push(q); return; }
      const T1 = add(q, mul(s.u1, s.t1)), T2 = add(q, mul(s.u2, s.t2));
      if (!round) { o.push(T1, T2); return; }
      const C = add(q, mul(unit(add(s.u1, s.u2)), s1 / Math.sin(s.th / 2))), a1 = angOf(T1, C);
      let d = angOf(T2, C) - a1; while (d > Math.PI) d -= TAU; while (d < -Math.PI) d += TAU;
      const m = steps(s1, Math.abs(d)); o.push(T1); for (let k = 1; k < m; k++) o.push([C[0] + s1 * Math.cos(a1 + d * k / m), C[1] + s1 * Math.sin(a1 + d * k / m)]); o.push(T2);
    });
    return dedupe(o);
  });
  const miss = tg.find(t => !t.hit); if (miss) fail(`o ponto ${miss.id} não é um canto do contorno`);
  return out;
}
// Desloca para a direita do percurso: com externo anti-horário e furos horários, d > 0 engorda a peça. Cantos em esquadria.
function offsetRing(r, d) {
  const n = r.length, o = [];
  for (let i = 0; i < n; i++) {
    const q = r[i], u1 = unit(sub(q, r[(i - 1 + n) % n])), u2 = unit(sub(r[(i + 1) % n], q)), n1 = [u1[1], -u1[0]], n2 = [u2[1], -u2[0]], k = 1 + dot(n1, n2);
    const m = k > 1e-6 ? mul(add(n1, n2), d / k) : null, outer = crs(u1, u2) * d > 0;   // chanfra só o lado de fora; por dentro a esquadria é a interseção certa
    if (!m || (outer && len(m) > 4 * Math.abs(d))) o.push(add(q, mul(n1, d)), add(q, mul(n2, d))); else o.push(add(q, m));
  }
  return dedupe(o);
}
function fitHole(h, rings) {
  const outer = rings[0]; if (!outer) return 'não tem contorno externo onde ficar';
  if (!h.every(p => pip(p, outer))) return 'sai da peça';
  const bh = bb(h);
  for (let i = 0; i < rings.length; i++) { const R = rings[i]; if (!near(bh, bb(R), MIN_WALL)) continue;
    if (i && (pip(h[0], R) || pip(R[0], h))) return 'fica sobre outro furo ou recorte';
    if (clearance(h, R) < MIN_WALL) return i ? `fica a menos de ${MIN_WALL} mm de outro furo ou recorte` : `fica a menos de ${MIN_WALL} mm da borda`; }
  return null;
}
// shortcut: rebaixo é conferido pelos vértices e meios de aresta (dentro ou na borda); um perfil que cruze um entalhe fino entre amostras passa — trocar por interseção exata se aparecer caso real.
function fitPk(r, rings) {
  const outer = rings[0]; if (!outer) return 'não tem contorno externo onde ficar';
  const inside = p => pip(p, outer) || outer.some((q, i) => segPt(p, q, outer[(i + 1) % outer.length]) <= TOL);
  return r.every((p, i) => inside(p) && inside(mid(p, r[(i + 1) % r.length]))) ? null : 'sai da peça';
}
function run(sketch, solved, vals, only, lenient) {
  const b = base(sketch, solved), th = vals && +vals.th > 0 ? +vals.th : 0, out = new Map(), pk = [], errs = [];
  let rings = b.rings.map(r => r.slice());
  for (const f of b.v ? sketch.feats || [] : []) {
    if (f.on === false || (only && !only.has(f.t))) continue;
    const name = f.name || f.id;
    try {
      const fn = FEAT[f.t]; if (!fn) fail(`tipo de recurso desconhecido “${f.t}”`);
      const c = ctxFeat(f, vals, b.v, rings, out, th), R = fn(c);
      if (R.rings) { const k = checkContour(R.rings); if (!k.ok) fail(`o contorno fica inválido (${k.errs[0].msg})`); rings = R.rings; out.set(f.id, { contour: true }); continue; }
      const hs = R.holes || [], ps = R.pk || [], tot = hs.length + ps.length, acc = rings.slice();
      const lab = (i, r) => { const q = bb(r); return `${R.kind || 'furo'}${tot > 1 ? ' ' + (i + 1) : ''} (X ${fmt((q.x0 + q.x1) / 2)} · Y ${fmt((q.y0 + q.y1) / 2)})`; };
      hs.forEach((h, i) => { const why = fitHole(h, acc); if (why) fail(`${lab(i, h)} ${why}`); acc.push(h); });
      hs.forEach(h => { h.feat = true; });
      ps.forEach((p, i) => { const why = fitPk(p.r, acc); if (why) fail(`${lab(hs.length + i, p.r)} ${why}`); });
      rings = acc; pk.push(...ps); out.set(f.id, { holes: hs, pk: ps });
    } catch (e) { if (!(e instanceof GeoErr)) throw e; if (!lenient) errs.push({ id: f.id, msg: `${name}: ${e.message}` }); }
  }
  return { base: b.rings, rings, pk, errs, open: b.open, contour: b.errs, ln: b.ln };
}
function ctxFeat(f, vals, v, rings, out, th) {
  const c = {
    f, v, rings, th,
    num(k, def) {
      const o = vals && vals[f.id], x = o && o[k] != null ? o[k] : f.p && f.p[k];
      if (x == null || x === '') { if (def !== undefined) return def; fail(`parâmetro “${k}” sem valor`); }
      const y = typeof x === 'number' ? x : Number(String(x).trim().replace(',', '.'));
      if (!Number.isFinite(y)) fail(`parâmetro “${k}” sem valor numérico (avalie “${x}”)`);
      return y;
    },
    int(k) { const x = c.num(k); if (Math.abs(x - Math.round(x)) > 1e-9 || x < 1 || x > MAX_N) fail(`a quantidade “${k}” precisa ser inteira de 1 a ${MAX_N}`); return Math.round(x); },
    pt: (kx, ky) => [c.num(kx), c.num(ky)],
    depth(what) { const d = c.num('depth'); if (!(d > 0 && d <= MAX_LEN)) fail(`a profundidade do ${what} precisa ser maior que zero`);
      if (th && d >= th) fail(`${what} de ${fmt(d)} mm atravessa a chapa de ${fmt(th)} mm: use furo ou recorte passante`); return d; },
    frame() { const id = (f.ref || [])[0]; if (!id) return [[0, 0], [1, 0], [0, 1]]; const s = v.S(id);
      if (s.t === 'pt') return [s.p, [1, 0], [0, 1]]; if (s.t !== 'line') fail('a referência precisa ser uma linha ou um ponto');
      const u = unit(sub(s.b, s.a)); if (!u[0] && !u[1]) fail('linha de referência com comprimento zero'); return [s.a, u, left(u)]; },
    center(i) { const s = v.S(f.ref[i]); return s.t === 'pt' ? s.p : s.c || fail('a referência precisa ser círculo, arco ou ponto'); },
    profile() { const ids = f.ref || []; if (!ids.length) fail('selecione o perfil fechado');
      const L = loops(v, ids.map(id => v.E.get(id) || fail(`entidade ${id} não existe`)));
      if (L.rings.length !== 1 || L.errs.length || L.open.length) fail('o perfil precisa ser um único contorno fechado');
      const r = dedupe(L.rings[0]); return ringArea(r) < 0 ? r.reverse() : r; },
    repeat(ids, xfs, flip) {
      if (!ids.length) fail('selecione os recursos a repetir');
      const src = ids.map(id => { const o = out.get(id); if (!o) fail(`o recurso ${id} não existe, está suprimido, falhou ou vem depois`);
        if (o.contour) fail('só furos, rasgos, rebaixos e furos cegos podem ser repetidos'); return o; });
      const T = (r, xf) => { const q = r.map(xf); if (flip) q.reverse(); if (r.circ) q.circ = { c: xf(r.circ.c), r: r.circ.r }; return q; }, R = { holes: [], pk: [] };
      for (const xf of xfs) for (const o of src) { o.holes.forEach(h => R.holes.push(T(h, xf))); o.pk.forEach(p => R.pk.push({ ...p, r: T(p.r, xf) })); }
      return R;
    },
  };
  return c;
}
/** Contorno + todos os recursos ativos -> {rings, pk, errs:[{id,msg}], ok, open}. vals[featId][param] = número avaliado; vals.th = espessura opcional.
 *  Recurso com erro fica de fora e aparece em errs (nunca entra geometria inválida). */
export function applyFeatures(sketch, solved, vals) {
  const r = run(sketch, solved, vals || {}, null, false);
  const errs = [...r.contour.map(e => ({ id: null, msg: e.msg, at: e.at })), ...r.errs];
  return { rings: r.rings, pk: r.pk, errs, ok: !errs.length, open: r.open, ln: r.ln };
}

/* ---------- verificação e propriedades ---------- */
/** Anel 0 = externo. Fechado, sem autointerseção, furos dentro do externo, sem se cruzar nem se conter. */
export function checkContour(rings) {
  const errs = [];
  if (!rings || !rings.length) return { ok: false, errs: [{ msg: 'Nenhum contorno fechado', at: [0, 0] }] };
  const rs = rings.map(dedupe);
  rs.forEach((r, i) => { if (r.length < 3 || Math.abs(ringArea(r)) < 1e-6) errs.push({ msg: i ? 'Furo sem área' : 'Contorno externo sem área', at: rings[i][0] || [0, 0] }); });
  if (errs.length) return { ok: false, errs };
  const segs = [];
  rs.forEach((r, i) => r.forEach((a, k) => { const b = r[(k + 1) % r.length]; segs.push({ i, k, n: r.length, a, b, x0: Math.min(a[0], b[0]), x1: Math.max(a[0], b[0]) }); }));
  segs.sort((p, q) => p.x0 - q.x0);
  const act = [], bad = new Set();
  for (const s of segs) {
    for (let j = act.length - 1; j >= 0; j--) if (act[j].x1 < s.x0 - 1e-9) act.splice(j, 1);
    for (const t of act) {
      if (errs.length >= 20) break;
      if (Math.max(s.a[1], s.b[1]) < Math.min(t.a[1], t.b[1]) - 1e-9 || Math.max(t.a[1], t.b[1]) < Math.min(s.a[1], s.b[1]) - 1e-9) continue;
      const same = s.i === t.i, adj = same && ((s.k + 1) % s.n === t.k || (t.k + 1) % t.n === s.k);
      let p = null;
      if (adj) { const [f, g] = (s.k + 1) % s.n === t.k ? [s, t] : [t, s]; const u = sub(f.b, f.a), w = sub(g.b, g.a);
        if (s.n > 2 && Math.abs(crs(u, w)) <= 1e-12 * len(u) * len(w) && dot(u, w) < 0) p = f.b; }
      else p = segHit(s.a, s.b, t.a, t.b);
      if (!p) continue;
      bad.add(s.i); bad.add(t.i);
      errs.push({ msg: same ? (s.i ? 'O furo se cruza' : 'O contorno se cruza') : (s.i && t.i ? 'Dois furos se cruzam ou se tocam' : 'Furo cruza ou toca o contorno externo'), at: p });
    }
    act.push(s);
  }
  for (let i = 1; i < rs.length; i++) {
    if (bad.has(i)) continue;
    if (!pip(rs[i][0], rs[0])) { errs.push({ msg: 'Contorno fora do contorno externo (a peça precisa ser uma só)', at: rs[i][0] }); continue; }
    const [x, y] = rs[i][0];
    for (let j = 1; j < rs.length; j++) { const b = bb(rs[j]); if (j !== i && !bad.has(j) && x >= b.x0 && x <= b.x1 && y >= b.y0 && y <= b.y1 && pip(rs[i][0], rs[j])) { errs.push({ msg: 'Furo dentro de outro furo', at: rs[i][0] }); break; } }
  }
  return { ok: !errs.length, errs };
}
export function props(rings, pk) {
  const z = { A: 0, w: 0, h: 0, perim: 0, holes: 0, cx: 0, cy: 0, pockets: (pk || []).length };
  if (!rings || !rings.length) return z;
  let A = 0, mx = 0, my = 0, per = 0;
  rings.forEach((r, i) => {
    let a = 0, sx = 0, sy = 0;
    for (let k = 0, n = r.length; k < n; k++) { const p = r[k], q = r[(k + 1) % n], x = p[0] * q[1] - q[0] * p[1]; a += x; sx += (p[0] + q[0]) * x; sy += (p[1] + q[1]) * x; per += dist(p, q); }
    a /= 2; if (!a) return;
    const w = (i ? -1 : 1) * Math.abs(a); A += w; mx += w * sx / (6 * a); my += w * sy / (6 * a);
  });
  const b = bb(rings[0]);
  return { ...z, A, w: b.w, h: b.h, perim: per, holes: rings.length - 1, cx: A ? mx / A : 0, cy: A ? my / A : 0 };
}
/** Distância/ângulo entre duas entidades resolvidas (shape()) ou pontos [x,y]. Uma só: comprimento/raio.
 *  -> {d, p, q, dx, dy, ang?(0–90°, duas linhas), dl?(entre retas paralelas), dc?(entre centros)} */
export function measure(a, b) {
  const S = x => Array.isArray(x) ? { t: 'pt', p: x } : x, A = S(a);
  if (b == null) return A.t === 'line' ? { len: dist(A.a, A.b), dx: A.b[0] - A.a[0], dy: A.b[1] - A.a[1], ang: Math.atan2(A.b[1] - A.a[1], A.b[0] - A.a[0]) / D2R }
    : A.t === 'arc' ? { r: A.r, len: A.r * A.sw, ang: A.sw / D2R } : A.t === 'spline' ? { len: plen(A.pts) } : A.t === 'circle' ? { r: A.r, len: TAU * A.r } : { x: A.p[0], y: A.p[1] };
  const B = S(b), res = r => ({ ...r, dx: r.q[0] - r.p[0], dy: r.q[1] - r.p[1] });
  let best = null;
  const hit = A.t !== 'pt' && B.t !== 'pt' ? inter(A, B) : [];
  if (hit.length) best = { d: 0, p: hit[0], q: hit[0] };
  else {
    const on = (X, Y) => [...ends(X), ...[...ends(Y), ...(Y.c ? [Y.c] : [])].map(x => closest(X, x))];   // candidatos sobre X
    for (const p of on(A, B)) { const q = closest(B, p), d = dist(p, q); if (!best || d < best.d) best = { d, p, q }; }
    for (const q of on(B, A)) { const p = closest(A, q), d = dist(p, q); if (!best || d < best.d) best = { d, p, q }; }
  }
  const r = res(best);
  if (A.t === 'line' && B.t === 'line') { const u = unit(sub(A.b, A.a)), w = unit(sub(B.b, B.a)); r.ang = Math.acos(Math.min(1, Math.abs(dot(u, w)))) / D2R;
    if (r.ang < 1e-6) r.dl = Math.abs(crs(u, sub(B.a, A.a))); }
  if (A.c && B.c) r.dc = dist(A.c, B.c); else if (A.c && B.t === 'pt') r.dc = dist(A.c, B.p); else if (B.c && A.t === 'pt') r.dc = dist(B.c, A.p);
  return r;
}

/* ---------- snaps e inferência ---------- */
const SNAP_ORDER = { end: 0, int: 1, mid: 2, center: 3, tan: 4, near: 5, grid: 6 };
/** opts: {r=10 raio de busca mm, grid=0 passo, kinds:[end,mid,center,int,tan,near,grid], from:[x,y] para tangente, ignore:[ids]}
 *  -> [{kind,x,y,id|ids,d}] do mais forte/próximo ao mais fraco. */
export function snapCandidates(sketch, solved, p, opts = {}) {
  const r = opts.r ?? 10, kinds = new Set(opts.kinds || ['end', 'mid', 'center', 'int', 'tan', 'grid']), ign = new Set(opts.ignore || []);
  const v = view(sketch, solved), out = [], put = (kind, q, id) => { const d = dist(p, q); if (d <= r) out.push({ kind, x: q[0], y: q[1], ...(Array.isArray(id) ? { ids: id } : { id }), d }); };
  const sh = (sketch.ents || []).filter(e => !ign.has(e.id)).map(e => v.S(e.id));
  for (const s of sh) {
    if (kinds.has('end')) for (const q of ends(s)) put('end', q, s.id);
    if (kinds.has('mid')) { if (s.t === 'line') put('mid', mid(s.a, s.b), s.id); else if (s.t === 'arc') put('mid', at(s, s.sw / 2), s.id); }
    if (kinds.has('center') && s.c) put('center', s.c, s.id);
    if (kinds.has('near') && s.t !== 'pt') put('near', closest(s, p), s.id);
    if (kinds.has('tan') && opts.from && s.c) { const f = opts.from, dc = dist(f, s.c);
      if (dc > s.r) { const b = Math.acos(s.r / dc), a = angOf(f, s.c); for (const t of [a + b, a - b]) { const q = [s.c[0] + s.r * Math.cos(t), s.c[1] + s.r * Math.sin(t)]; if (within(s, q)) put('tan', q, s.id); } } }
  }
  if (kinds.has('int')) { const cs = sh.filter(s => s.t !== 'pt' && dist(p, closest(s, p)) <= r);
    for (let i = 0; i < cs.length; i++) for (let j = i + 1; j < cs.length; j++) for (const q of inter(cs[i], cs[j])) put('int', q, [cs[i].id, cs[j].id]); }
  if (kinds.has('grid') && opts.grid > 0) put('grid', [Math.round(p[0] / opts.grid) * opts.grid, Math.round(p[1] / opts.grid) * opts.grid], null);
  return out.sort((a, b) => (a.kind === 'grid') - (b.kind === 'grid') || a.d - b.d || SNAP_ORDER[a.kind] - SNAP_ORDER[b.kind]);
}
/** Relações sugeridas ao desenhar o segmento p0→p1. opts: {ang=2 graus, r=5 mm, ignore:[ids]}.
 *  -> [{t:'horizontal'|'vertical'|'coincident'|'pointOn'|'parallel'|'perpendicular'|'tangent', id?, end?:'a'|'b', p:[x,y] ponto final ajustado}] */
export function infer(sketch, solved, p0, p1, opts = {}) {
  const tol = (opts.ang ?? 2) * D2R, r = opts.r ?? 5, ign = new Set(opts.ignore || []), v = view(sketch, solved), out = [];
  const d = sub(p1, p0), L = len(d); if (L < 1e-9) return out;
  const u = mul(d, 1 / L), sinT = Math.sin(tol);
  const sh = (sketch.ents || []).filter(e => !ign.has(e.id)).map(e => v.S(e.id));
  const pts = [];
  for (const s of sh) { if (s.t === 'pt') pts.push([s.id, s.p]); else if (s.t === 'line') { const e = v.E.get(s.id); pts.push([e.a, s.a], [e.b, s.b]); } else if (s.t === 'arc') { const e = v.E.get(s.id); pts.push([e.a, s.pa], [e.b, s.pb]); } }
  let hv = false;
  if (Math.abs(u[1]) <= sinT) { out.push({ t: 'horizontal', p: [p1[0], p0[1]] }); hv = true; }
  else if (Math.abs(u[0]) <= sinT) { out.push({ t: 'vertical', p: [p0[0], p1[1]] }); hv = true; }
  for (const [end, q] of [['a', p0], ['b', p1]]) {
    let best = null; for (const [id, x] of pts) { const dd = dist(q, x); if (dd <= r && (!best || dd < best.d)) best = { id, x, d: dd }; }
    if (best) { out.push({ t: 'coincident', id: best.id, end, p: end === 'b' ? best.x : p1 }); continue; }
    if (end === 'b') { let on = null; for (const s of sh) if (s.t !== 'pt') { const c = closest(s, q), dd = dist(q, c); if (dd <= r && (!on || dd < on.d)) on = { id: s.id, c, d: dd }; }
      if (on) out.push({ t: 'pointOn', id: on.id, end, p: on.c }); }
  }
  if (!hv) for (const kind of ['parallel', 'perpendicular']) {
    let best = null;
    for (const s of sh) if (s.t === 'line') { const w = unit(sub(s.b, s.a)), ok = kind === 'parallel' ? Math.abs(crs(u, w)) <= sinT : Math.abs(dot(u, w)) <= sinT;
      if (ok) { const dd = dist(p1, closest(s, p1)); if (!best || dd < best.d) best = { id: s.id, w, d: dd }; } }
    if (best) { const w = kind === 'parallel' ? best.w : left(best.w); out.push({ t: kind, id: best.id, p: add(p0, mul(w, dot(d, w))) }); }
  }
  for (const s of sh) if (s.c && dist(p0, closest(s, p0)) <= r) {
    const rad = unit(sub(p0, s.c)); if (Math.abs(dot(rad, u)) <= sinT) { out.push({ t: 'tangent', id: s.id, p: add(p0, mul(left(rad), dot(d, left(rad)))) }); break; }
  }
  return out;
}

/** Hash estável (hex, 32 caracteres) de rings+pk, arredondado a 0,001 mm. */
export function geoHash(rings, pk) {
  const q = x => { const r = Math.round(x * 1000); return r === 0 ? 0 : r; };
  let s = '';
  for (const r of rings || []) { s += 'R'; for (const p of r) s += q(p[0]) + ',' + q(p[1]) + ';'; }
  for (const k of pk || []) { s += 'K' + k.k + ':' + q(k.d) + ':'; for (const p of k.r) s += q(p[0]) + ',' + q(p[1]) + ';'; }
  return h53(s, 1) + h53(s, 2);
}
function h53(str, seed) {
  let h1 = 0xdeadbeef ^ seed, h2 = 0x41c6ce57 ^ seed;
  for (let i = 0; i < str.length; i++) { const ch = str.charCodeAt(i); h1 = Math.imul(h1 ^ ch, 2654435761); h2 = Math.imul(h2 ^ ch, 1597334677); }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (h2 >>> 0).toString(16).padStart(8, '0') + (h1 >>> 0).toString(16).padStart(8, '0');
}

/* ---------- peça antiga -> esboço ---------- */
function simplify(r) {
  let o = dedupe(r), ch = true;
  while (ch && o.length > 3) { ch = false; const k = [];
    for (let i = 0; i < o.length; i++) { const a = k.length ? k[k.length - 1] : o[o.length - 1], b = o[i], c = o[(i + 1) % o.length], u = sub(b, a), w = sub(c, b);
      if (Math.abs(crs(u, w)) <= 1e-9 * len(u) * len(w) && dot(u, w) > 0) ch = true; else k.push(b); }
    o = k; }
  return o;
}
function addRing(c, r, aux) {
  const q = simplify(r); if (q.length < 3) return [];
  const p = q.map(x => newPt(c, x)), ids = [...p];
  p.forEach((a, i) => { const l = { id: c.nid('l'), t: 'line', a, b: p[(i + 1) % p.length], ...(aux ? { aux: true } : {}) }; c.sk.ents.push(l); ids.push(l.id); });
  return ids;
}
/** Pique (polilinha aberta) -> linhas pq que compartilham os pontos; dx/dy deslocam (ln vem no referencial da peça). */
export function addPiques(sk, ln, dx = 0, dy = 0) {
  const c = { sk, nid: idGen(sk) }, ids = [];
  for (const l of ln || []) { if (!Array.isArray(l) || l.length < 2) continue;
    const p = l.map(q => newPt(c, [q[0] + dx, q[1] + dy])); ids.push(...p);
    for (let i = 0; i + 1 < p.length; i++) { const id = c.nid('l'); sk.ents.push({ id, t: 'line', a: p[i], b: p[i + 1], pq: true }); ids.push(id); } }
  return ids;
}
/** rings/pk/ln do formato de makeParts -> esboço livre (só linhas, sem cotas); pk vira recurso pocket/blind com perfil; ln vira linhas pq. */
export function fromRings(rings, pk, ln) {
  const sk = newSketch(), c = { sk, nid: idGen(sk) }, nm = { pocket: 0, blind: 0 };
  for (const r of rings || []) addRing(c, r, false);
  addPiques(sk, ln);
  for (const x of pk || []) {
    const t = x.k === 'furo' ? 'blind' : 'pocket', ref = addRing(c, x.r, false).filter(id => sk.ents.find(e => e.id === id).t === 'line');
    if (ref.length) sk.feats.push({ id: c.nid('f'), name: (t === 'blind' ? 'Furo cego' : 'Rebaixo') + ++nm[t], t, on: true, p: { depth: String(x.d) }, ref });
  }
  return sk;
}

/* ---------- operações de edição ---------- */
function idGen(sk) {
  const max = {};
  for (const k of ['ents', 'cons', 'dims', 'feats', 'groups']) for (const o of sk[k] || []) { const m = /^([a-z]+)(\d+)$/i.exec(o.id || ''); if (m) max[m[1]] = Math.max(max[m[1]] || 0, +m[2]); }
  return pre => pre + (max[pre] = (max[pre] || 0) + 1);
}
function newPt(c, p) { const id = c.nid('p'); c.sk.ents.push({ id, t: 'pt', x: p[0], y: p[1] }); return id; }
function addRel(c, t, e) { const id = c.nid('k'); c.sk.cons.push({ id, t, e }); c.fresh.add(id); return id; }
const ent = (c, id) => c.sk.ents.find(e => e.id === id);
function ptPos(c, id) { const e = ent(c, id); if (!e || e.t !== 'pt') fail(`Ponto ${id} não existe`); return [e.x, e.y]; }
function remove(c, e) { c.sk.ents = c.sk.ents.filter(x => x !== e); refs(e).forEach(x => c.orphan.add(x)); }
const P = (c, x) => typeof x === 'string' ? x : newPt(c, x);           // id existente (compartilha o ponto) ou [x,y]
const XY = (c, x) => typeof x === 'string' ? ptPos(c, x) : x;
function lenOk(x, what) { if (!(x > 0 && x <= MAX_LEN)) fail(`${what} precisa estar entre 0 e 20000 mm`); return x; }
function nOk(n) { if (!Number.isInteger(n) || n < 1 || n > MAX_N) fail(`A quantidade precisa ser inteira de 1 a ${MAX_N}`); return n; }

// Valor medido de uma restrição/cota: comparado antes × depois da operação para saber o que deixou de valer.
function relVal(V, k) {
  try {
    const S = (k.e || []).map(id => V.S(id)), [a, b, c] = S;
    const pos = s => s.t === 'pt' ? s.p : s.c || fail('');
    const dir = s => s.t === 'line' ? unit(sub(s.b, s.a)) : fail('');
    const lineDist = (L, p) => Math.abs(crs(dir(L), sub(p, L.a)));
    const size = s => s.t === 'line' ? dist(s.a, s.b) : s.r ?? fail('');
    const md = (x, y) => y == null ? size(x) : x.t === 'pt' && y.t === 'pt' ? dist(x.p, y.p) : x.t === 'line' && y.t !== 'line' ? lineDist(x, pos(y)) : y.t === 'line' ? (x.t === 'line' ? lineDist(y, x.a) : lineDist(y, pos(x))) : dist(pos(x), pos(y));
    const onDist = (s, p) => s.t === 'line' ? lineDist(s, p) : s.c ? Math.abs(dist(s.c, p) - s.r) : dist(s.p, p);
    const axis = (s, i) => s.t === 'line' ? Math.abs(s.a[i] - s.b[i]) : fail('');
    switch (k.t) {
      case 'fix': return S.flatMap(s => s.t === 'pt' ? s.p : s.t === 'line' ? [...s.a, ...s.b] : [...s.c, s.r]);
      case 'coincident': return [b.t === 'pt' ? dist(a.p, b.p) : onDist(b, a.p)];
      case 'pointOn': return [onDist(b, pos(a))];
      case 'horizontal': return [b ? Math.abs(pos(a)[1] - pos(b)[1]) : axis(a, 1)];
      case 'vertical': return [b ? Math.abs(pos(a)[0] - pos(b)[0]) : axis(a, 0)];
      case 'parallel': return [Math.abs(crs(dir(a), dir(b)))];
      case 'perpendicular': return [Math.abs(dot(dir(a), dir(b)))];
      case 'collinear': return [lineDist(a, b.a) + lineDist(a, b.b)];
      case 'tangent': { if (a.t === 'line' || b.t === 'line') { const [L, C] = a.t === 'line' ? [a, b] : [b, a]; if (!C.c) return null; return [Math.abs(lineDist(L, C.c) - C.r)]; }
        const d = dist(a.c, b.c); return [Math.min(Math.abs(d - a.r - b.r), Math.abs(d - Math.abs(a.r - b.r)))]; }
      case 'concentric': return [dist(a.c, b.c)];
      case 'equal': return [Math.abs(size(a) - size(b))];
      case 'symmetric': return [lineDist(c, mid(a.p, b.p)) + Math.abs(dot(sub(b.p, a.p), dir(c)))];
      case 'midpoint': return [dist(a.p, mid(b.a, b.b))];
      case 'dist': case 'len': return [md(a, b)];
      case 'hdist': return [b ? Math.abs(pos(a)[0] - pos(b)[0]) : axis(a, 0)];
      case 'vdist': return [b ? Math.abs(pos(a)[1] - pos(b)[1]) : axis(a, 1)];
      case 'radius': return [a.r ?? fail('')];
      case 'diameter': return [2 * (a.r ?? fail(''))];
      case 'angle': return [Math.acos(clamp1(dot(dir(a), dir(b)))) / D2R];
      case 'arclen': return [a.t === 'arc' ? a.r * a.sw : fail('')];
      case 'arcangle': return [a.t === 'arc' ? a.sw / D2R : fail('')];
      case 'slotlen': return [b ? dist(pos(a), pos(b)) + (a.r || 0) + (b.r || 0) : NaN];   // como o solver: centros + r1 + r2
      default: return [];
    }
  } catch { return null; }          // tipo de entidade mudou: a relação não se mede mais
}
function begin(sketch, args) {
  const sk = structuredClone(sketch);
  for (const k of ['ents', 'cons', 'dims', 'feats', 'groups']) sk[k] = sk[k] || [];
  if (args && args.solved) { const m = solvedMap(args.solved); for (const e of sk.ents) { const s = m.get(e.id); if (!s) continue;
    if (e.t === 'pt' && Number.isFinite(s.x) && Number.isFinite(s.y)) { e.x = s.x; e.y = s.y; } if (e.t === 'circle' && Number.isFinite(s.r)) e.r = s.r; } }
  return { sk, before: structuredClone(sk), nid: idGen(sk), orphan: new Set(), fresh: new Set() };
}
function finish(c, created) {
  const sk = c.sk;
  if (c.orphan.size) { const used = new Set(sk.ents.flatMap(refs)); sk.ents = sk.ents.filter(e => !(e.t === 'pt' && c.orphan.has(e.id) && !used.has(e.id))); }
  if (c.extra && c.extra.info) c.extra.info.after = sk.ents.filter(e => e.t === 'pt').length;   // depois de sair o ponto órfão
  if (sk.ents.length > MAX_ENTS) fail(`O esboço passaria de ${MAX_ENTS} entidades`);
  const ids = new Set(sk.ents.map(e => e.id)), fids = new Set(sk.feats.map(f => f.id)), V0 = view(c.before), V1 = view(sk);
  const dropped = { cons: [], dims: [], feats: [] };
  const keep = (k, dim) => {
    if (c.fresh.has(k.id)) return true;
    if (!(k.e || []).every(x => ids.has(x))) return false;
    if (dim && k.driven) return true;
    const b = relVal(V0, k); if (!b) return true;
    const a = relVal(V1, k); if (!a || a.length !== b.length) return false;
    const res = !dim && k.t !== 'fix';           // restrição: só conta se piorou; cota/fixo: qualquer mudança
    return a.every((x, i) => Number.isNaN(x) && Number.isNaN(b[i]) || (res ? x <= b[i] + 1e-6 : Math.abs(x - b[i]) <= 1e-6));
  };
  sk.cons = sk.cons.filter(k => keep(k, false) || (dropped.cons.push(k.id), false));
  sk.dims = sk.dims.filter(k => keep(k, true) || (dropped.dims.push(k.id), false));
  for (const f of sk.feats) if ((f.ref || []).some(x => !ids.has(x) && !fids.has(x))) dropped.feats.push(f.id);
  for (const f of sk.feats) if (f.t === 'lpattern' && Array.isArray(f.dir)) f.dir = f.dir.map(x => x != null && (ent(c, x) || {}).t === 'line' ? x : null);
  sk.groups = sk.groups.map(g => ({ ...g, e: (g.e || []).filter(x => ids.has(x)) })).filter(g => g.e.length);
  return { sketch: sk, created: [...new Set(created)], dropped, ...c.extra };
}
// Copia entidades com a transformação xf. keep(p): ponto que fica (sobre o eixo do espelho). flip: inverte arcos. o.map recebe id original -> id da cópia.
function copyEnts(c, ids, xf, o = {}) {
  const map = o.map || new Map(), created = [];
  const Pm = id => { if (map.has(id)) return map.get(id); const p = ptPos(c, id); let n;
    if (o.keep && o.keep(p)) { n = id; if (o.pin) o.pin(id); } else { n = newPt(c, xf(p)); created.push(n); if (o.sym) addRel(c, 'symmetric', [id, n, o.sym]); }
    map.set(id, n); return n; };
  for (const id of ids) {
    const e = ent(c, id); if (!e) fail(`Entidade ${id} não existe`);
    if (e.t === 'pt') { Pm(id); continue; }
    const n = { ...e, id: c.nid(PFX[e.t]) };
    if (e.t === 'line') { n.a = Pm(e.a); n.b = Pm(e.b); }
    else if (e.t === 'arc') { const a = Pm(e.a), b = Pm(e.b); n.c = Pm(e.c); [n.a, n.b] = o.flip ? [b, a] : [a, b]; }
    else if (e.t === 'circle') { n.c = Pm(e.c); if (o.k) n.r = e.r * o.k; }
    else if (e.t === 'spline') n.p = e.p.map(Pm);
    c.sk.ents.push(n); created.push(n.id);
  }
  return created;
}
// Transforma no lugar. detach: pontos compartilhados com entidades fora da seleção ganham cópia (a vizinha fica onde está).
function xformEnts(c, ids, xf, o = {}) {
  const sel = ids.map(id => ent(c, id) || fail(`Entidade ${id} não existe`)), selSet = new Set(sel), created = [];
  if (o.detach) for (const e of sel) for (const pid of refs(e)) {
    if (c.sk.ents.some(x => !selSet.has(x) && refs(x).includes(pid)) && !ids.includes(pid)) {
      const n = newPt(c, ptPos(c, pid)); created.push(n);
      for (const s of sel) reref(s, x => x === pid ? n : x);
    }
  }
  const pts = new Set(sel.flatMap(e => e.t === 'pt' ? [e.id] : refs(e)));
  for (const id of pts) { const e = ent(c, id), q = xf([e.x, e.y]); e.x = q[0]; e.y = q[1]; }
  for (const e of sel) { if (o.flip && e.t === 'arc') [e.a, e.b] = [e.b, e.a]; if (o.k && e.t === 'circle') e.r *= o.k; }
  return created;
}
const rot = (C, deg) => { const t = deg * D2R, co = Math.cos(t), si = Math.sin(t); return p => { const q = sub(p, C); return [C[0] + q[0] * co - q[1] * si, C[1] + q[0] * si + q[1] * co]; }; };
function chain(items) {
  const adj = new Map(); items.forEach((it, i) => { for (const k of [it.ka, it.kb]) (adj.get(k) || adj.set(k, []).get(k)).push(i); });
  for (const [, l] of adj) if (l.length > 2) return null;
  let s = items.findIndex(it => adj.get(it.ka).length === 1 || adj.get(it.kb).length === 1); const closed = s < 0; if (closed) s = 0;
  const seq = [], used = new Set(); let i = s, fwd = closed || adj.get(items[s].ka).length === 1;
  while (i != null && !used.has(i)) { used.add(i); seq.push({ i, fwd }); const end = fwd ? items[i].kb : items[i].ka, nx = adj.get(end).find(j => !used.has(j)); if (nx == null) break; fwd = items[nx].ka === end; i = nx; }
  return seq.length === items.length ? { seq, closed } : null;
}
function corner(c, a) {
  let pid = a.pt;
  if (!pid && a.at) { let best = Infinity; for (const e of c.sk.ents) if (e.t === 'line') for (const id of [e.a, e.b]) { const d = dist(ptPos(c, id), a.at); if (d < best) { best = d; pid = id; } } }
  if (c.sk.ents.some(e => e.t === 'spline' && e.p.includes(pid))) fail(SPL);
  const ls = c.sk.ents.filter(e => e.t === 'line' && (e.a === pid || e.b === pid));
  if (ls.length !== 2) fail('O canto precisa unir exatamente duas linhas');
  const Pp = ptPos(c, pid), far = ls.map(l => ptPos(c, l.a === pid ? l.b : l.a)), u = far.map(f => unit(sub(f, Pp))), L = far.map(f => dist(f, Pp)), th = Math.acos(clamp1(dot(u[0], u[1])));
  if (th < 0.5 * D2R || th > Math.PI - 0.5 * D2R) fail('As linhas são paralelas: não há canto');
  return { pid, ls, P: Pp, u, L, th };
}
const boxOf = (V, ids) => bb(ids.flatMap(id => { const s = V.S(id); return s.t === 'pt' ? [s.p] : polyOf(s); }));
function anchor(c, at) {     // 'origin' | 'center' (caixa da geometria que não é construção) | [x,y]
  if (at == null || at === 'origin') return [0, 0];
  if (at === 'center') { const es = c.sk.ents.filter(e => CURVE.has(e.t) && !e.aux).map(e => e.id); if (!es.length) fail('O esboço não tem geometria para achar o centro');
    const b = boxOf(view(c.sk), es); return [(b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2]; }
  if (Array.isArray(at) && at.length === 2 && at.every(Number.isFinite)) return [at[0], at[1]];
  fail('Ponto do espelho inválido');
}
// Arcos de mesmo centro contínuos no nó pid viram x (y sai); fechando a volta, x vira círculo. false = não são contínuos.
function joinArcs(c, x, y, pid) {
  if (x.b === pid && y.a === pid) x.b = y.b; else if (x.a === pid && y.b === pid) x.a = y.a; else return false;
  remove(c, y); c.orphan.add(pid);
  if (x.a === x.b) { c.orphan.add(x.a); x.r = dist(ptPos(c, x.c), ptPos(c, x.a)); x.t = 'circle'; delete x.a; delete x.b; }
  return true;
}
// Arco pelas pontas de Pp (centro por mínimos quadrados na mediatriz da corda) -> {C, R, ccw}; GeoErr se os nós não seguem um arco dentro de tol.
function arcFit(Pp, tol) {
  const A = Pp[0], B = Pp[Pp.length - 1], M = mid(A, B), h = dist(A, B) / 2, n = left(unit(sub(B, A)));
  if (h < TOL) fail('As pontas da cadeia coincidem');
  let far = A, fh = 0; for (const p of Pp) { const y = Math.abs(dot(sub(p, M), n)); if (y > fh) { fh = y; far = p; } }
  if (fh < 1e-3) fail('As linhas estão alinhadas: não formam arco');
  const Ct = t => add(M, mul(n, t)), err = t => { const C = Ct(t), R = Math.hypot(h, t); let s = 0; for (const p of Pp) { const d = dist(p, C) - R; s += d * d; } return s; };
  const t0 = dot(sub(circum(A, far, B), M), n), w = Math.hypot(h, t0);
  let lo = t0 - w, hi = t0 + w;                   // seção áurea em volta do círculo pelas pontas e o nó mais afastado da corda
  for (let k = 0; k < 100; k++) { const m1 = hi - (hi - lo) * 0.618, m2 = lo + (hi - lo) * 0.618; if (err(m1) < err(m2)) hi = m2; else lo = m1; }
  const t = (lo + hi) / 2, C = Ct(t), R = Math.hypot(h, t), ccw = dot(sub(far, M), n) < 0;   // arco que bojeia à direita de A→B é anti-horário
  let dev = 0, u0 = -1; const a0 = angOf(A, C);
  for (const p of Pp) { dev = Math.max(dev, Math.abs(dist(p, C) - R)); const u = n2pi((ccw ? 1 : -1) * (angOf(p, C) - a0)), uu = p === A ? 0 : p === B && u < 1e-9 ? TAU : u;
    if (uu < u0 - 1e-9) fail('Os nós não seguem um arco (a cadeia vai e volta)'); u0 = uu; }
  // desvio só nos nós (a flecha da tessellation original não conta); canto vivo é barrado pela virada entre segmentos
  let sg = 0; for (let i = 1; i < Pp.length - 1; i++) { const u = sub(Pp[i], Pp[i - 1]), v = sub(Pp[i + 1], Pp[i]), th = Math.atan2(crs(u, v), dot(u, v));
    if (Math.abs(th) > 25 * D2R) fail(`Canto de ${fmt(Math.abs(th) / D2R)}° entre segmentos: não é arco`);
    if (Math.abs(th) > 1e-9) { if (sg && Math.sign(th) !== sg) fail('Os segmentos viram para lados diferentes: não é arco'); sg = Math.sign(th); } }
  if (dev > tol) fail(`Desvio de ${fmt(dev)} mm passa da tolerância de ${fmt(tol)} mm`);
  return { C, R, ccw };
}
const arcPoly = (C, A, B, ccw) => { const [S, E] = ccw ? [A, B] : [B, A], a0 = angOf(S, C); return polyOf({ t: 'arc', c: C, r: dist(C, S), a0, sw: n2pi(angOf(E, C) - a0) || TAU, pa: S, pb: E }); };
function cut(c, id, at) {
  const e = ent(c, id); if (!e || (e.t !== 'line' && e.t !== 'arc')) fail('Selecione uma linha ou arco');
  if (!at) fail('Informe o ponto (at)');
  const s = view(c.sk).S(e.id), q = closest(s, at);
  if (ends(s).some(x => dist(x, q) < TOL)) fail('O ponto coincide com uma extremidade');
  const p = newPt(c, q), n = { ...e, id: c.nid(PFX[e.t]), a: p, b: e.b }; e.b = p; c.sk.ents.push(n);
  return [p, n.id];
}
function circum(A, B, C) { const d = 2 * (A[0] * (B[1] - C[1]) + B[0] * (C[1] - A[1]) + C[0] * (A[1] - B[1])); if (Math.abs(d) < 1e-12) return null;
  const a2 = dot(A, A), b2 = dot(B, B), c2 = dot(C, C);
  return [(a2 * (B[1] - C[1]) + b2 * (C[1] - A[1]) + c2 * (A[1] - B[1])) / d, (a2 * (C[0] - B[0]) + b2 * (A[0] - C[0]) + c2 * (B[0] - A[0])) / d]; }
function arcThrough(c, A, B, T) {      // arco de A a B passando por T; ids ou [x,y]
  const a = XY(c, A), b = XY(c, B), t = XY(c, T), C = circum(a, t, b); if (!C) fail('Os três pontos estão alinhados');
  const ccw = crs(sub(t, a), sub(b, a)) > 0, ia = P(c, A), ib = P(c, B), ic = newPt(c, C);
  const arc = { id: c.nid('a'), t: 'arc', c: ic, a: ccw ? ia : ib, b: ccw ? ib : ia }; c.sk.ents.push(arc); return arc;
}
const LINE = (c, a, b, aux) => { const l = { id: c.nid('l'), t: 'line', a, b, ...(aux ? { aux: true } : {}) }; c.sk.ents.push(l); return l; };
const ARC = (c, ic, a, b, aux) => { const x = { id: c.nid('a'), t: 'arc', c: ic, a, b, ...(aux ? { aux: true } : {}) }; c.sk.ents.push(x); return x; };
function poly(c, pts, aux) { const ids = pts.map(p => P(c, p)), ls = ids.map((a, i) => LINE(c, a, ids[(i + 1) % ids.length], aux)); return { ids, ls }; }

const RAW = {
  /** Desenho: {kind (ou shape), pts:[[x,y]|idDePonto...], aux?}. shape: point line cline linemid rect rectc rect3 para circle circle3 arc arc3 arct(+tan: id da linha ou arco de partida) slot slotc slotarc spline(+closed). */
  draw(c, a) {
    const shp = a.kind || a.shape, pts = a.pts || [], need = n => { if (pts.length < n) fail(`Faltam pontos: “${shp}” usa ${n}`); }, aux = !!a.aux, out = [];
    const keep = (...xs) => { out.push(...xs.map(x => x.id || x)); };
    switch (shp) {
      case 'point': need(1); keep(P(c, pts[0])); break;
      case 'linemid': { need(2); const M = XY(c, pts[0]), Q = XY(c, pts[1]); if (dist(M, Q) < TOL) fail('Linha do ponto médio sem comprimento');
        const im = P(c, pts[0]), l = LINE(c, newPt(c, sub(mul(M, 2), Q)), P(c, pts[1]), aux); addRel(c, 'midpoint', [im, l.id]); keep(l, im, l.a, l.b); break; }
      case 'line': case 'cline': { need(2); const ids = pts.map(p => P(c, p)); for (let i = 0; i + 1 < ids.length; i++) keep(LINE(c, ids[i], ids[i + 1], aux || shp === 'cline')); keep(...ids); break; }
      case 'rect': case 'rectc': { need(2); const p0 = XY(c, pts[0]), p1 = XY(c, pts[1]), q0 = shp === 'rectc' ? sub(mul(p0, 2), p1) : p0;
        if (Math.abs(p1[0] - q0[0]) < TOL || Math.abs(p1[1] - q0[1]) < TOL) fail('Retângulo sem largura ou altura');
        const r = poly(c, [shp === 'rect' ? pts[0] : q0, [p1[0], q0[1]], shp === 'rect' ? pts[1] : p1, [q0[0], p1[1]]], aux);
        r.ls.forEach((l, i) => addRel(c, i % 2 ? 'vertical' : 'horizontal', [l.id])); keep(...r.ls, ...r.ids); break; }
      case 'rect3': case 'para': { need(3); const p0 = XY(c, pts[0]), p1 = XY(c, pts[1]), p2 = XY(c, pts[2]), u = unit(sub(p1, p0));
        if (!u[0] && !u[1]) fail('Os dois primeiros pontos coincidem');
        const off = shp === 'rect3' ? mul(left(u), dot(sub(p2, p1), left(u))) : sub(p2, p1); if (len(off) < TOL || Math.abs(crs(u, off)) < TOL) fail('Figura sem altura');
        const r = poly(c, [pts[0], pts[1], add(p1, off), add(p0, off)], aux);
        addRel(c, 'parallel', [r.ls[0].id, r.ls[2].id]); addRel(c, shp === 'rect3' ? 'perpendicular' : 'parallel', [r.ls[0].id, r.ls[1].id]);
        if (shp === 'rect3') addRel(c, 'perpendicular', [r.ls[1].id, r.ls[2].id]); else addRel(c, 'parallel', [r.ls[1].id, r.ls[3].id]);
        keep(...r.ls, ...r.ids); break; }
      case 'circle': { need(2); const ic = P(c, pts[0]), r = lenOk(dist(XY(c, pts[0]), XY(c, pts[1])), 'O raio'); const e = { id: c.nid('c'), t: 'circle', c: ic, r, ...(aux ? { aux } : {}) }; c.sk.ents.push(e); keep(e, ic); break; }
      case 'circle3': { need(3); const C = circum(XY(c, pts[0]), XY(c, pts[1]), XY(c, pts[2])); if (!C) fail('Os três pontos estão alinhados');
        const ic = newPt(c, C), e = { id: c.nid('c'), t: 'circle', c: ic, r: lenOk(dist(C, XY(c, pts[0])), 'O raio'), ...(aux ? { aux } : {}) }; c.sk.ents.push(e); keep(e, ic); break; }
      case 'arc': { need(3); const C = XY(c, pts[0]), A = XY(c, pts[1]), r = lenOk(dist(C, A), 'O raio'), t = angOf(XY(c, pts[2]), C), B = [C[0] + r * Math.cos(t), C[1] + r * Math.sin(t)];
        const x = ARC(c, P(c, pts[0]), P(c, pts[1]), newPt(c, B)); if (aux) x.aux = true; keep(x, x.c, x.a, x.b); break; }
      case 'arc3': { need(3); const x = arcThrough(c, pts[0], pts[1], pts[2]); if (aux) x.aux = true; keep(x, x.c, x.a, x.b); break; }
      case 'arct': { need(2); const L = ent(c, a.tan); if (!L || (L.t !== 'line' && L.t !== 'arc')) fail('Arco tangente: informe a linha ou o arco de partida (tan)');
        const p0 = XY(c, pts[0]), p1 = XY(c, pts[1]), Ls = view(c.sk).S(L.id), [A, B] = ends(Ls);
        // linha: segue a direção que sai da ponta; arco: tangente no ponto final, no sentido anti-horário gravado (no início, o inverso)
        const atB = dist(p0, B) <= dist(p0, A), t = L.t === 'line' ? unit(atB ? sub(B, A) : sub(A, B)) : mul(left(unit(sub(atB ? B : A, Ls.c))), atB ? 1 : -1);
        const d = sub(p1, p0), nn = left(t), den = 2 * dot(d, nn); if (Math.abs(den) < 1e-9) fail('O ponto final está na direção da linha: use uma linha');
        const C = add(p0, mul(nn, dot(d, d) / den)), i0 = P(c, pts[0]), i1 = P(c, pts[1]), ic = newPt(c, C), x = den > 0 ? ARC(c, ic, i0, i1) : ARC(c, ic, i1, i0);
        addRel(c, 'tangent', [L.id, x.id]); keep(x, ic, i0, i1); break; }
      case 'slot': case 'slotc': { need(3); let c1 = XY(c, pts[0]), c2 = XY(c, pts[1]); if (shp === 'slotc') c1 = sub(mul(c1, 2), c2);
        const u = unit(sub(c2, c1)); if (!u[0] && !u[1]) fail('Centros da ranhura coincidem');
        const n = left(u), h = lenOk(Math.abs(dot(sub(XY(c, pts[2]), c2), n)), 'A meia largura'), i1 = newPt(c, c1), i2 = newPt(c, c2);
        const q = [add(c1, mul(n, h)), add(c2, mul(n, h)), sub(c2, mul(n, h)), sub(c1, mul(n, h))].map(p => newPt(c, p));
        const l1 = LINE(c, q[0], q[1]), l2 = LINE(c, q[3], q[2]), a2 = ARC(c, i2, q[2], q[1]), a1 = ARC(c, i1, q[0], q[3]), cl = LINE(c, i1, i2, true);
        for (const [x, y] of [[l1, a1], [l1, a2], [l2, a1], [l2, a2]]) addRel(c, 'tangent', [x.id, y.id]);
        const g = { id: c.nid('g'), t: 'slot', e: [l1.id, l2.id, a1.id, a2.id] }; c.sk.groups.push(g); keep(l1, l2, a1, a2, cl, g, i1, i2, ...q); break; }
      case 'slotarc': { need(4); const A = XY(c, pts[0]), B = XY(c, pts[1]), C = circum(A, XY(c, pts[2]), B); if (!C) fail('Os três pontos estão alinhados');
        const ccw = crs(sub(XY(c, pts[2]), A), sub(B, A)) > 0, [S0, S1] = ccw ? [A, B] : [B, A], R = dist(C, S0), h = Math.abs(dist(XY(c, pts[3]), C) - R);
        if (!(h > TOL && h < R)) fail('Largura da ranhura inválida para esse raio');
        const ic = newPt(c, C), e0 = newPt(c, S0), e1 = newPt(c, S1), rad = p => unit(sub(p, C));
        const o0 = newPt(c, add(S0, mul(rad(S0), h))), o1 = newPt(c, add(S1, mul(rad(S1), h))), n0 = newPt(c, sub(S0, mul(rad(S0), h))), n1 = newPt(c, sub(S1, mul(rad(S1), h)));
        const out_ = ARC(c, ic, o0, o1), inn = ARC(c, ic, n0, n1), cap1 = ARC(c, e1, o1, n1), cap0 = ARC(c, e0, n0, o0), cen = ARC(c, ic, e0, e1); cen.aux = true;
        for (const [x, y] of [[out_, cap0], [out_, cap1], [inn, cap0], [inn, cap1]]) addRel(c, 'tangent', [x.id, y.id]);
        const g = { id: c.nid('g'), t: 'slot', e: [out_.id, inn.id, cap0.id, cap1.id] }; c.sk.groups.push(g); keep(out_, inn, cap0, cap1, cen, g, ic, e0, e1, o0, o1, n0, n1); break; }
      case 'spline': { const cl = !!a.closed; need(cl ? 3 : 2); if (pts.length > MAX_SPL) fail(`A spline aceita até ${MAX_SPL} pontos`);
        const xy = pts.map(p => XY(c, p)); if (xy.some((p, i) => (i || cl) && dist(p, xy[(i - 1 + xy.length) % xy.length]) < TOL)) fail('Dois pontos seguidos da spline coincidem');
        const ids = pts.map(p => P(c, p)); if (new Set(ids).size !== ids.length) fail('A spline não pode repetir ponto');
        const x = { id: c.nid('s'), t: 'spline', p: ids, closed: cl, ...(aux ? { aux } : {}) }; c.sk.ents.push(x); keep(x, ...ids); break; }
      default: fail(`Forma desconhecida “${shp}”`);
    }
    return out;
  },
  /** Aparar até o mais próximo {id, at:[x,y]}: remove o trecho clicado entre as interseções vizinhas; sem interseção apaga a entidade. */
  trim(c, a) {
    const e = ent(c, a.id); if (e && e.t === 'spline') fail(SPL); if (!e || !CURVE.has(e.t)) fail('Selecione uma linha, arco ou círculo para aparar');
    if (!a.at) fail('Informe o ponto clicado (at)');
    const V = view(c.sk), s = V.S(e.id), span = s.t === 'line' ? 1 : s.sw, cs = [];
    for (const o of c.sk.ents) if (o.id !== e.id && CURVE.has(o.t)) for (const p of inter(s, V.S(o.id))) {
      const u = param(s, p); if ((s.t === 'circle' || (u > 1e-9 && u < span - 1e-9)) && !cs.some(x => Math.abs(x.u - u) < 1e-9)) cs.push({ u, p, by: o.id }); }
    cs.sort((x, y) => x.u - y.u);
    let ua = param(s, a.at); if (s.t === 'arc' && ua > span) ua = ua - span < TAU - ua ? span : 0;
    if (s.t === 'circle') {
      if (cs.length < 2) { remove(c, e); return []; }
      const k = cs.findIndex(x => x.u > ua), hi = k <= 0 ? cs[0] : cs[k], lo = k <= 0 ? cs[cs.length - 1] : cs[k - 1];
      const pa = newPt(c, hi.p), pb = newPt(c, lo.p); e.t = 'arc'; e.a = pa; e.b = pb; delete e.r;
      addRel(c, 'pointOn', [pa, hi.by]); addRel(c, 'pointOn', [pb, lo.by]); return [pa, pb];
    }
    if (!cs.length) { remove(c, e); return []; }
    const k = cs.findIndex(x => x.u > ua), lo = k === 0 ? null : cs[k < 0 ? cs.length - 1 : k - 1], hi = k < 0 ? null : cs[k];
    if (!lo) { const p = newPt(c, hi.p); c.orphan.add(e.a); e.a = p; addRel(c, 'pointOn', [p, hi.by]); return [p]; }
    if (!hi) { const p = newPt(c, lo.p); c.orphan.add(e.b); e.b = p; addRel(c, 'pointOn', [p, lo.by]); return [p]; }
    const p1 = newPt(c, lo.p), p2 = newPt(c, hi.p), n = { ...e, id: c.nid(PFX[e.t]), a: p2, b: e.b }; e.b = p1; c.sk.ents.push(n);
    addRel(c, e.t === 'line' ? 'collinear' : 'equal', [e.id, n.id]); addRel(c, 'pointOn', [p1, lo.by]); addRel(c, 'pointOn', [p2, hi.by]);
    return [n.id, p1, p2];
  },
  /** Aparar inteligente {path:[[x,y]...]}: cada trecho que o traço cruza sai (como trim no ponto cruzado).
   *  Determinístico: cruzamentos achados no esboço original, aplicados na ordem do traço; passar sobre um nó
   *  (extremidade ou interseção existente) não apara nada ali. */
  smartTrim(c, a) {
    const path = a.path || []; if (path.length < 2) fail('Arraste um traço sobre as entidades a aparar');
    const V0 = view(c.sk), curves = c.sk.ents.filter(e => CURVE.has(e.t)).map(e => V0.S(e.id)), xs = [];
    const nodes = new Map(curves.map(s => [s.id, [...ends(s), ...curves.filter(o => o !== s).flatMap(o => inter(s, o))]]));
    let spl = false;   // spline só corta as outras; cruzada pelo traço, é ignorada (ou recusada se for a única)
    for (let i = 0; i + 1 < path.length; i++) { const seg = { t: 'line', a: path[i], b: path[i + 1] };
      for (const s of curves) for (const p of inter(seg, s)) if (!nodes.get(s.id).some(q => dist(q, p) < TOL)) { if (s.t === 'spline') spl = true; else xs.push({ k: i + param(seg, p), p }); } }
    if (!xs.length) fail(spl ? SPL : 'O traço não cruza nenhum trecho');
    xs.sort((x, y) => x.k - y.k);
    const out = [];
    for (const x of xs) {
      const V = view(c.sk), e = c.sk.ents.find(e => CURVE.has(e.t) && e.t !== 'spline' && (s => dist(closest(s, x.p), x.p) < 1e-7 && !ends(s).some(q => dist(q, x.p) < TOL))(V.S(e.id)));
      if (e) out.push(...RAW.trim(c, { id: e.id, at: x.p }));
    }
    return out;
  },
  /** {id, at?|end?:'a'|'b'}: leva a extremidade até a primeira entidade no caminho. */
  extend(c, a) {
    const e = ent(c, a.id); if (e && e.t === 'spline') fail(SPL); if (!e || (e.t !== 'line' && e.t !== 'arc')) fail('Selecione uma linha ou arco para estender');
    const V = view(c.sk), s = V.S(e.id), [ea, eb] = ends(s), endB = a.end ? a.end === 'b' : a.at ? dist(a.at, eb) < dist(a.at, ea) : true;
    let best = null;
    // shortcut: estender não para em spline (sem interseção com o prolongamento); fazer quando houver pedido
    for (const o of c.sk.ents) if (o.id !== e.id && CURVE.has(o.t) && o.t !== 'spline') { const so = V.S(o.id);
      for (const p of carrierX(s, so)) { if (!within(so, p)) continue; const u = param(s, p); let sc = null;
        if (s.t === 'line') sc = endB ? (u > 1 + 1e-9 ? u - 1 : null) : (u < -1e-9 ? -u : null);
        else if (u > s.sw + 1e-9 && u < TAU - 1e-9) sc = endB ? u - s.sw : TAU - u;
        if (sc != null && (!best || sc < best.sc)) best = { sc, p, by: o.id }; } }
    if (!best) fail('Nenhuma entidade no caminho para estender até ela');
    const key = endB ? 'b' : 'a', old = e[key], shared = c.sk.ents.some(x => x !== e && refs(x).includes(old));
    if (shared) e[key] = newPt(c, best.p); else { const pt = ent(c, old); pt.x = best.p[0]; pt.y = best.p[1]; }
    addRel(c, 'pointOn', [e[key], best.by]); return shared ? [e[key]] : [];
  },
  /** {ids, d, side?:[x,y]}: cópia deslocada. Sem side: d > 0 para fora (cadeia fechada) ou à esquerda (aberta). Arcos e círculos ficam concêntricos. */
  offset(c, a) {
    if ((a.ids || []).some(id => (ent(c, id) || {}).t === 'spline')) fail(SPL);
    const d = +a.d; if (!(Math.abs(d) > 0 && Math.abs(d) <= MAX_LEN)) fail('Distância de offset inválida');
    const es = (a.ids || []).map(id => ent(c, id)).filter(e => e && CURVE.has(e.t)); if (!es.length) fail('Selecione as entidades para o offset');
    const V = view(c.sk), created = [];
    for (const e of es.filter(e => e.t === 'circle')) { const s = V.S(e.id), r = s.r + (a.side ? (dist(a.side, s.c) > s.r ? 1 : -1) * Math.abs(d) : d);
      if (r <= 0) fail('Offset maior que o raio do círculo'); const n = { id: c.nid('c'), t: 'circle', c: e.c, r }; c.sk.ents.push(n); created.push(n.id); }
    const items = es.filter(e => e.t !== 'circle').map(e => { const s = V.S(e.id), [A, B] = ends(s); return { e, s, A, B, ka: K(A), kb: K(B) }; });
    if (!items.length) return created;
    const ch = chain(items); if (!ch) fail('As entidades precisam formar uma cadeia contínua, sem ramificações');
    const tr = ch.seq.map(({ i, fwd }) => ({ ...items[i], fwd })), poly_ = tr.flatMap(t => { const p = polyOf(t.s); return t.fwd ? p : p.slice().reverse(); });
    const ccw = ringArea(poly_) > 0;
    const lnorm = (t, p) => t.s.t === 'line' ? left(unit(t.fwd ? sub(t.B, t.A) : sub(t.A, t.B))) : mul(unit(sub(p, t.s.c)), t.fwd ? -1 : 1);
    let o;
    if (a.side) { if (ch.closed) o = pip(a.side, poly_) === ccw ? Math.abs(d) : -Math.abs(d);
      else { let nb = null; for (const t of tr) { const q = closest(t.s, a.side), dd = dist(q, a.side); if (!nb || dd < nb.dd) nb = { t, q, dd }; } o = dot(sub(a.side, nb.q), lnorm(nb.t, nb.q)) >= 0 ? Math.abs(d) : -Math.abs(d); } }
    else o = ch.closed ? (ccw ? -d : d) : d;
    const cur = tr.map(t => { if (t.s.t === 'line') { const n = mul(lnorm(t, t.A), o); return { t: 'line', a: add(t.A, n), b: add(t.B, n) }; }
      const r = t.s.r + (t.fwd ? -o : o); if (r <= 0) fail('Offset maior que o raio de um arco'); return { t: 'circle', c: t.s.c, r }; });
    const offP = (i, p) => cur[i].t === 'line' ? add(p, mul(lnorm(tr[i], p), o)) : add(cur[i].c, mul(unit(sub(p, cur[i].c)), cur[i].r));
    const map = new Map(), n = tr.length;
    for (let i = 0; i < n; i++) {
      const t = tr[i], startK = t.fwd ? t.ka : t.kb, endK = t.fwd ? t.kb : t.ka, endP = t.fwd ? t.B : t.A, startP = t.fwd ? t.A : t.B;
      if (i === 0 && !ch.closed) map.set(startK, newPt(c, offP(0, startP)));
      if (i === n - 1 && !ch.closed) { map.set(endK, newPt(c, offP(i, endP))); continue; }
      const j = (i + 1) % n, naive = offP(i, endP), xs = carrierX(cur[i], cur[j]);
      const q = xs.length ? xs.reduce((m, x) => dist(x, naive) < dist(m, naive) ? x : m) : mid(naive, offP(j, endP));
      map.set(endK, newPt(c, q));
    }
    created.push(...map.values());
    const nw = tr.map(t => { const x = { id: c.nid(PFX[t.e.t]), t: t.e.t, ...(t.e.t === 'arc' ? { c: t.e.c } : {}), a: map.get(t.ka), b: map.get(t.kb) }; c.sk.ents.push(x); created.push(x.id); return x.id; });
    // entidade que some/inverte ou cadeia que se cruza: recusa em vez de gravar contorno inválido
    const V2 = view(c.sk), big = `Offset de ${fmt(Math.abs(o))} mm grande demais`;
    const pl = dedupe(tr.flatMap((t, i) => { const s = V2.S(nw[i]);
      if (s.t === 'line' ? dot(sub(s.b, s.a), sub(t.s.b, t.s.a)) <= 0 : Math.abs(s.sw - t.s.sw) >= Math.PI) fail(`${big}: a entidade ${t.e.id} sumiria ou se inverteria`);
      const p = polyOf(s); return t.fwd ? p : p.slice().reverse(); }));
    if (ch.closed) { if (!checkContour([pl]).ok || (ringArea(pl) > 0) !== ccw) fail(`${big}: o contorno deslocado se cruza`); }
    else for (let i = 0; i < pl.length - 1; i++) for (let j = i + 2; j < pl.length - 1; j++) if (segHit(pl[i], pl[i + 1], pl[j], pl[j + 1])) fail(`${big}: a cadeia deslocada se cruza`);
    return created;
  },
  /** {pt | at, r}: filete entre duas linhas que se encontram no ponto. */
  fillet(c, a) {
    const r = lenOk(+a.r, 'O raio'), k = corner(c, a), t = r / Math.tan(k.th / 2);
    if (t > k.L[0] - 1e-9 || t > k.L[1] - 1e-9) fail(`Raio grande demais: o filete precisa de ${fmt(t)} mm em cada linha`);
    const T = k.u.map(u => add(k.P, mul(u, t))), C = add(k.P, mul(unit(add(k.u[0], k.u[1])), r / Math.sin(k.th / 2)));
    const ids = T.map(p => newPt(c, p)), ic = newPt(c, C), ccw = crs(sub(T[0], C), sub(T[1], C)) > 0;
    k.ls.forEach((l, i) => { if (l.a === k.pid) l.a = ids[i]; else l.b = ids[i]; }); c.orphan.add(k.pid);
    const arc = ARC(c, ic, ccw ? ids[0] : ids[1], ccw ? ids[1] : ids[0]);
    k.ls.forEach(l => addRel(c, 'tangent', [l.id, arc.id]));
    return [arc.id, ic, ...ids];
  },
  /** {pt | at, d, d2?}: chanfro entre duas linhas (d na 1ª linha encontrada, d2 na 2ª). */
  chamfer(c, a) {
    const d1 = lenOk(+a.d, 'A distância'), d2 = a.d2 != null ? lenOk(+a.d2, 'A distância 2') : d1, k = corner(c, a), ds = [d1, d2];
    if (ds.some((d, i) => d > k.L[i] - 1e-9)) fail('Distância de chanfro maior que a linha');
    const ids = k.u.map((u, i) => newPt(c, add(k.P, mul(u, ds[i]))));
    k.ls.forEach((l, i) => { if (l.a === k.pid) l.a = ids[i]; else l.b = ids[i]; }); c.orphan.add(k.pid);
    return [LINE(c, ids[0], ids[1]).id, ...ids];
  },
  /** {ids, mode='line'|'h'|'v'|'point', axis (id da linha, modo line), at=[x,y]|'origin'|'center' (h/v/point), copy=true, rel=true}.
   *  Pontos sobre o eixo (ou o centro) são reaproveitados. rel: cópias ganham `symmetric`; h/v criam antes a linha de construção do eixo. point nunca relaciona. */
  mirror(c, a) {
    const mode = a.mode || 'line', out = []; let axis = null, refl;
    if (mode === 'line') { const ax = ent(c, a.axis); if (!ax || ax.t !== 'line') fail('Escolha uma linha como eixo do espelho');
      const A = ptPos(c, ax.a), u = unit(sub(ptPos(c, ax.b), A)); if (!u[0] && !u[1]) fail('Eixo de comprimento zero'); refl = reflect(A, u); axis = ax.id; }
    else if (['h', 'v', 'point'].includes(mode)) refl = reflector({ h: 1, v: 2, point: 3 }[mode], anchor(c, a.at));
    else fail(`Modo de espelho desconhecido “${mode}”`);
    const ids = (a.ids || []).filter(id => id !== axis), copy = a.copy !== false, rel = a.rel !== false && mode !== 'point';
    if (!ids.length) fail('Selecione as entidades a espelhar');
    if (!copy) return xformEnts(c, ids, refl, { flip: mode !== 'point', detach: true });
    if (rel && mode !== 'line') { const b = boxOf(view(c.sk), ids), O = refl([0, 0]).map(x => x / 2), m = 10;   // O = um ponto do eixo
      const l = LINE(c, newPt(c, mode === 'h' ? [b.x0 - m, O[1]] : [O[0], b.y0 - m]), newPt(c, mode === 'h' ? [b.x1 + m, O[1]] : [O[0], b.y1 + m]), true);
      addRel(c, mode === 'h' ? 'horizontal' : 'vertical', [l.id]); axis = l.id; out.push(l.id, l.a, l.b);
      if (a.at == null || a.at === 'origin') { const o = ent(c, 'o0'); if (o && o.t === 'pt') addRel(c, 'pointOn', ['o0', l.id]); else addRel(c, 'fix', [l.a]); } }   // eixo preso à origem (o0 da interface)
    // ponto fixo, ou coincidente com o0 quando o eixo já passa por o0, já está no eixo: pointOn seria redundante
    const onO = c.sk.cons.some(k => k.t === 'pointOn' && k.e[0] === 'o0' && k.e[1] === axis), tied = id => onO && c.sk.cons.some(k => k.t === 'fix' && k.e.length === 1 && k.e[0] === id || k.t === 'coincident' && k.e.includes(id) && k.e.includes('o0'));
    const AX = axis && ent(c, axis), pin = rel ? id => { if (id !== AX.a && id !== AX.b && !tied(id)) addRel(c, 'pointOn', [id, axis]); } : null;
    return [...out, ...copyEnts(c, ids, refl, { flip: mode !== 'point', keep: p => dist(p, refl(p)) < 1e-7, sym: rel ? axis : null, pin })];
  },
  /** §9.2: {ids, n1 (ou n)=2, d1, ang1=0 | dir1 (id de linha), rev1, n2=1, d2, ang2=ang1+90 | dir2, rev2, mode='pitch'|'total', skip:[[i,j]], seedOnly, dim}.
   *  Sem n1/d1/ang1/dir1: {n, dx, dy} antigo. dim: linhas de construção do passo (equal + collinear) e cota `len` na 1ª de cada direção -> devolve `dims`. */
  lpattern(c, a) {
    const ids = a.ids || []; if (!ids.length) fail('Selecione as entidades do padrão');
    const legacy = a.n1 == null && a.d1 == null && a.ang1 == null && a.dir1 == null, n1 = nOk(+(a.n1 ?? a.n ?? 2)), n2 = nOk(+(a.n2 ?? 1)), V = view(c.sk);
    const dv = (id, ang) => { if (!id) return [Math.cos(ang * D2R), Math.sin(ang * D2R)]; const s = V.S(id); if (s.t !== 'line') fail('A direção do padrão precisa ser uma linha');
      const u = unit(sub(s.b, s.a)); return u[0] || u[1] ? u : fail('Linha de direção com comprimento zero'); };
    const st = (d, n) => { if (!(Math.abs(d) > 0 && Math.abs(d) <= MAX_LEN)) fail('O passo do padrão precisa ser diferente de zero (até 20000 mm)'); return a.mode === 'total' && n > 1 ? d / (n - 1) : d; };
    let u1, s1;
    if (legacy) { const d = [+a.dx || 0, +a.dy || 0]; if (!d[0] && !d[1]) fail('Informe o espaçamento do padrão'); u1 = unit(d); s1 = st(len(d), 1); }   // n = 1: o legado ignora mode (passo = |dx,dy|)
    else { u1 = dv(a.dir1, +a.ang1 || 0); s1 = n1 > 1 ? st(+a.d1, n1) : 0; }
    let u2 = a.dir2 ? dv(a.dir2) : a.ang2 != null ? dv(null, +a.ang2) : left(u1); const s2 = n2 > 1 ? st(+a.d2, n2) : 0;
    if (a.rev1) u1 = mul(u1, -1); if (a.rev2) u2 = mul(u2, -1);
    const v1 = mul(u1, s1), v2 = mul(u2, s2), G = grid(n1, v1, n2, v2, a.skip, !!a.seedOnly);
    if (c.sk.ents.length + G.length * ids.length > MAX_ENTS) fail(`O esboço passaria de ${MAX_ENTS} entidades`);
    const out = [], maps = new Map();
    for (const [i, j, d] of G) { const m = new Map(); out.push(...copyEnts(c, ids, p => add(p, d), { map: m })); maps.set(i + ',' + j, m); }
    if (a.dim) {   // cadeia de construção pelo 1º ponto da semente (p0); instância pulada ganha só o ponto de apoio
      const sp = [...new Set(ids.map(id => ent(c, id)).flatMap(e => e.t === 'pt' ? [e.id] : refs(e)))], p0 = sp[0], P0 = ptPos(c, p0), dims = [];
      let dn = Math.max(0, ...c.sk.dims.map(d => +(/^D(\d+)$/.exec(d.name || '') || [0, 0])[1]));
      const node = new Map([['0,0', p0]]), N = (i, j) => { const k = i + ',' + j; if (!node.has(k)) { const m = maps.get(k), id = m ? m.get(p0) : newPt(c, add(P0, add(mul(v1, i), mul(v2, j)))); node.set(k, id); out.push(id); } return node.get(k); };
      const first = [];
      for (const [n, v, key] of [[n1, v1, k => [k, 0]], [n2, v2, k => [0, k]]]) {
        if (n < 2) { first.push(null); continue; }
        const ls = []; for (let k = 1; k < n; k++) ls.push(LINE(c, N(...key(k - 1)), N(...key(k)), true).id);
        ls.slice(1).forEach(l => { addRel(c, 'equal', [ls[0], l]); addRel(c, 'collinear', [ls[0], l]); });
        const d = { id: c.nid('d'), name: 'D' + ++dn, t: 'len', e: [ls[0]], expr: String(+len(v).toFixed(6)), driven: false };
        c.sk.dims.push(d); c.fresh.add(d.id); dims.push(d.id); out.push(...ls); first.push(ls[0]);
      }
      // direção presa (a cota só dá o comprimento): linha de direção -> parallel; eixo -> horizontal/vertical; direção 2 a 90° da 1 -> perpendicular
      [[first[0], a.dir1, u1, null], [first[1], a.dir2, u2, first[0]]].forEach(([l, d, u, o]) => { if (!l) return;
        if (d) addRel(c, 'parallel', [d, l]); else if (Math.abs(u[1]) < 1e-12) addRel(c, 'horizontal', [l]); else if (Math.abs(u[0]) < 1e-12) addRel(c, 'vertical', [l]);
        else if (o && Math.abs(dot(u1, u2)) < 1e-12) addRel(c, 'perpendicular', [o, l]); });
      // colunas i > 0 (grade): p0 de (i, j) segue p0 de (i, j−1) pelo mesmo passo da direção 2
      const tie = (l, ref) => { addRel(c, 'equal', [ref, l]); addRel(c, 'parallel', [ref, l]); };
      if (first[1]) for (let i = 1; i < n1; i++) { const jm = Math.max(0, ...G.filter(g => g[0] === i).map(g => g[1]));
        for (let j = 1; j <= jm; j++) { const l = LINE(c, N(i, j - 1), N(i, j), true).id; tie(l, first[1]); out.push(l); } }
      // instância rígida: cada ponto da cópia fica a p0 da cópia como o ponto da semente fica a p0 da semente (equal + parallel)
      const seedL = new Map(), circ = ids.map(id => ent(c, id)).filter(e => e.t === 'circle');
      for (const [i, j] of G) { const m = maps.get(i + ',' + j), q0 = N(i, j);
        for (const q of sp.slice(1)) { const Q = ptPos(c, q);
          if (dist(Q, P0) < 1e-9) { addRel(c, 'coincident', [q0, m.get(q)]); continue; }
          if (!seedL.has(q)) { const l = LINE(c, p0, q, true).id; seedL.set(q, l); out.push(l); }
          const l = LINE(c, q0, m.get(q), true).id; tie(l, seedL.get(q)); out.push(l); }
        for (const e of circ) { const cp = c.sk.ents.find(x => x.t === 'circle' && x.c === m.get(e.c)); if (cp) addRel(c, 'equal', [e.id, cp.id]); } }
      if (c.sk.ents.length > MAX_ENTS) fail(`Cotar o padrão passaria de ${MAX_ENTS} entidades: use menos instâncias ou desligue a cota do passo`);
      c.extra = { dims };
    }
    return out;
  },
  /** {ids, n, cx, cy, ang=360} */
  cpattern(c, a) { const n = nOk(a.n), A = a.ang == null ? 360 : +a.ang, st = A >= 360 - 1e-9 ? 360 / n : n > 1 ? A / (n - 1) : 0, C = [+a.cx || 0, +a.cy || 0];
    if (c.sk.ents.length + (n - 1) * (a.ids || []).length > MAX_ENTS) fail(`O esboço passaria de ${MAX_ENTS} entidades`);
    const out = []; for (let k = 1; k < n; k++) out.push(...copyEnts(c, a.ids || [], rot(C, st * k))); return out; },
  /** {ids, dx, dy}: desliga das vizinhas não selecionadas (relações quebradas saem em dropped). */
  move(c, a) { return xformEnts(c, a.ids || [], p => [p[0] + (+a.dx || 0), p[1] + (+a.dy || 0)], { detach: true }); },
  copy(c, a) { return copyEnts(c, a.ids || [], p => [p[0] + (+a.dx || 0), p[1] + (+a.dy || 0)]); },
  /** {ids, cx, cy, ang (graus, anti-horário), copy?} */
  rotate(c, a) { const xf = rot([+a.cx || 0, +a.cy || 0], +a.ang || 0); return a.copy ? copyEnts(c, a.ids || [], xf) : xformEnts(c, a.ids || [], xf, { detach: true }); },
  /** {ids, cx, cy, k, copy?} */
  scale(c, a) { const k = +a.k; if (!(k > 0 && k <= 1000)) fail('Fator de escala inválido'); const C = [+a.cx || 0, +a.cy || 0], xf = p => add(C, mul(sub(p, C), k));
    return a.copy ? copyEnts(c, a.ids || [], xf, { k }) : xformEnts(c, a.ids || [], xf, { detach: true, k }); },
  /** {box:[x0,y0,x1,y1] | pts:[ids], dx, dy}: move só os pontos escolhidos; as entidades ligadas esticam. */
  stretch(c, a) {
    let ids = a.pts;
    if (!ids && a.box) { const [x0, y0, x1, y1] = a.box; ids = c.sk.ents.filter(e => e.t === 'pt' && e.x >= Math.min(x0, x1) && e.x <= Math.max(x0, x1) && e.y >= Math.min(y0, y1) && e.y <= Math.max(y0, y1)).map(e => e.id); }
    if (!ids || !ids.length) fail('Nenhum ponto dentro da janela');
    for (const id of ids) { const e = ent(c, id); if (!e || e.t !== 'pt') fail(`Ponto ${id} não existe`); e.x += +a.dx || 0; e.y += +a.dy || 0; }
    return [];
  },
  /** {rings, aux?}: contornos (ex.: peça antiga, DXF) viram linhas no esboço. {ids, aux?}: liga/desliga geometria de construção. */
  convert(c, a) {
    if (a.rings) return a.rings.flatMap(r => addRing(c, r, !!a.aux));
    const ids = a.ids || []; if (!ids.length) fail('Selecione entidades ou informe contornos');
    for (const id of ids) { const e = ent(c, id); if (!e || e.t === 'pt') fail(`Entidade ${id} não pode virar construção`); const on = a.aux == null ? !e.aux : !!a.aux; if (on) e.aux = true; else delete e.aux; }
    return [];
  },
  /** {id, at}: divide linha/arco no ponto (as duas partes compartilham o novo nó). */
  split(c, a) { return cut(c, a.id, a.at); },
  /** {id, at}: linha/arco = split; spline = novo ponto sobre a curva, no trecho mais perto de at. */
  insertNode(c, a) {
    const e = ent(c, a.id); if (!e || e.t !== 'spline') return cut(c, a.id, a.at);
    if (!a.at) fail('Informe o ponto (at)'); if (e.p.length >= MAX_SPL) fail(`A spline aceita até ${MAX_SPL} pontos`);
    let best = null; splineSegs(e.p.map(id => ptPos(c, id)), !!e.closed).forEach((s, k) => { const q = polyNear(s, a.at), d = dist(q, a.at); if (!best || d < best.d) best = { k, q, d }; });
    if (e.p.some(id => dist(ptPos(c, id), best.q) < TOL)) fail(best.d > TOL ? 'Clique sobre a curva' : 'O ponto coincide com um nó da spline');   // fora da curva aberta, o mais perto é a ponta
    const id = newPt(c, best.q); e.p = [...e.p.slice(0, best.k + 1), id, ...e.p.slice(best.k + 1)]; return [id];
  },
  /** {pt}: une as duas linhas (ou dois arcos de mesmo centro) que se encontram no nó; nó de spline sai da spline (mín. 2 pontos, 3 se fechada). */
  deleteNode(c, a) {
    const pid = a.pt, us = c.sk.ents.filter(e => refs(e).includes(pid)), sp = us.find(e => e.t === 'spline');
    if (sp) { if (us.length > 1) fail('O nó liga a spline a outra entidade: apague a ligação antes');
      if (sp.p.length <= (sp.closed ? 3 : 2)) fail(`A spline precisa de pelo menos ${sp.closed ? 3 : 2} pontos`);
      sp.p = sp.p.filter(x => x !== pid); c.orphan.add(pid); return []; }
    if (us.length === 2 && us.every(e => e.t === 'line')) { const [l1, l2] = us, o2 = l2.a === pid ? l2.b : l2.a, o1 = l1.a === pid ? l1.b : l1.a;
      if (o1 === o2) fail('As duas linhas ligam os mesmos pontos'); if (l1.a === pid) l1.a = o2; else l1.b = o2; remove(c, l2); c.orphan.add(pid); return []; }
    if (us.length === 2 && us.every(e => e.t === 'arc') && us[0].c === us[1].c && us[0].c !== pid) { if (!joinArcs(c, us[0], us[1], pid)) fail('Os arcos não são contínuos neste nó'); return []; }
    fail('O nó precisa unir exatamente duas linhas, ou dois arcos de mesmo centro');
  },
  /** {id, through:[x,y] | h (flecha, > 0 à esquerda de a→b)}: mantém o id; ganha ponto de centro. */
  lineToArc(c, a) {
    const e = ent(c, a.id); if (!e || e.t !== 'line') fail('Selecione uma linha');
    const A = ptPos(c, e.a), B = ptPos(c, e.b);
    let T = a.through; if (!T) { const h = +a.h; if (!h) fail('Informe um ponto do arco ou a flecha'); T = add(mid(A, B), mul(left(unit(sub(B, A))), h)); }
    const C = circum(A, T, B); if (!C) fail('Os três pontos estão alinhados');
    const ccw = crs(sub(T, A), sub(B, A)) > 0; e.t = 'arc'; e.c = newPt(c, C); if (!ccw) [e.a, e.b] = [e.b, e.a];
    return [e.c];
  },
  /** {id}: arco vira a corda; o centro sai se ninguém mais usa. */
  arcToLine(c, a) { const e = ent(c, a.id); if (!e || e.t !== 'arc') fail('Selecione um arco'); c.orphan.add(e.c); e.t = 'line'; delete e.c; return []; },
  /** {ids, tol=0,1}: cadeia aberta de linhas vira UM arco pelas mesmas pontas (centro por mínimos quadrados na mediatriz da corda).
   *  ≥ 3 segmentos; recusa se o desvio máximo dos nós passar de tol, se virar > 25° entre segmentos ou para lados diferentes. Vizinha (única) numa ponta que já faz ≤ 1° com o arco ganha tangência. */
  fitArc(c, a) {
    const tol = a.tol == null ? 0.1 : +a.tol; if (!(tol > 0 && tol <= 100)) fail('Tolerância inválida (0 a 100 mm)');
    if ((a.ids || []).some(id => (ent(c, id) || {}).t === 'spline')) fail(SPL);
    const ls = [...new Set(a.ids || [])].map(id => ent(c, id)).filter(e => e && e.t === 'line');
    if (ls.length < 3) fail('Selecione pelo menos três segmentos encadeados');
    const ch = chain(ls.map(e => ({ ka: e.a, kb: e.b })));
    if (!ch) fail('As linhas precisam formar uma cadeia contínua, sem ramificações');
    if (ch.closed) fail('A cadeia é fechada: desenhe um círculo');
    const ids = []; ch.seq.forEach(({ i, fwd }, k) => { const e = ls[i]; if (!k) ids.push(fwd ? e.a : e.b); ids.push(fwd ? e.b : e.a); });
    const { C, ccw } = arcFit(ids.map(id => ptPos(c, id)), tol);
    const ia = ids[0], ib = ids[ids.length - 1]; ls.forEach(e => remove(c, e));
    const ic = newPt(c, C), arc = ARC(c, ic, ccw ? ia : ib, ccw ? ib : ia), sin1 = Math.sin(D2R);
    for (const pid of [ia, ib]) {
      const nb = c.sk.ents.filter(e => e !== arc && (e.t === 'line' || e.t === 'arc') && (e.a === pid || e.b === pid)); if (nb.length !== 1) continue;
      const P0 = ptPos(c, pid), rd = unit(sub(P0, C)), e = nb[0];
      const ok = e.t === 'line' ? Math.abs(dot(unit(sub(ptPos(c, e.a === pid ? e.b : e.a), P0)), rd)) < sin1 : Math.abs(crs(rd, unit(sub(P0, ptPos(c, e.c))))) < sin1;
      if (ok) addRel(c, 'tangent', [e.id, arc.id]);
    }
    return [arc.id, ic];
  },
  /** §9.4 {ids?, mode='exact'|'max' (sem mode: 'max' se vier tol), tol=0,1}. Escopo: seleção, ou todas as linhas/arcos que não são construção.
   *  exact: funde pontos coincidentes (≤ 1e-6 mm, o que tem restrição/cota fica), tira linhas de comprimento zero, nós colineares e junta
   *  arcos vizinhos de mesmo centro e raio. max: Douglas-Peucker com tol e, na cadeia aberta de 3+ linhas que não vira uma reta, um arco (fitArc).
   *  Nunca remove: pontas, nós com 3+ entidades, cantos (> 20°), nós/linhas com restrição, cota ou recurso. Cada cadeia é conferida
   *  por Hausdorff (antes × depois) e fica como era se passar do limite. Devolve info {before, after, dev} (pontos e maior desvio, mm). */
  reduceNodes(c, a) {
    const mode = a.mode || (a.tol != null ? 'max' : 'exact'); if (mode !== 'exact' && mode !== 'max') fail(`Modo desconhecido “${mode}”`);
    const tol = mode === 'exact' ? 1e-6 : a.tol == null ? 0.1 : +a.tol; if (!(tol > 0 && tol <= 100)) fail('Tolerância inválida (0 a 100 mm)');
    const pick = a.ids && a.ids.length ? new Set(a.ids) : null; if (pick && [...pick].some(id => (ent(c, id) || {}).t === 'spline')) fail(SPL);
    const scope = t => c.sk.ents.filter(e => e.t === t && (pick ? pick.has(e.id) : !e.aux));
    if (!scope('line').length && !scope('arc').length) fail('Selecione as linhas a simplificar');
    const used = new Set([...c.sk.cons, ...c.sk.dims].flatMap(k => k.e || []).concat(c.sk.feats.flatMap(f => f.ref || [])));
    const info = { before: c.sk.ents.filter(e => e.t === 'pt').length, after: 0, dev: 0 }; c.extra = { info };
    const D = d => { info.dev = Math.max(info.dev, d); };
    { // pontos coincidentes das entidades do escopo viram um só (varredura por x)
      const pts = [...new Set([...scope('line'), ...scope('arc')].flatMap(refs))].map(id => ent(c, id)).filter(Boolean).sort((p, q) => p.x - q.x), gone = new Map();
      for (let i = 0; i < pts.length; i++) { if (gone.has(pts[i].id)) continue; const cl = [pts[i]];
        for (let j = i + 1; j < pts.length && pts[j].x - pts[i].x <= 1e-6; j++) if (!gone.has(pts[j].id) && Math.hypot(pts[j].x - pts[i].x, pts[j].y - pts[i].y) <= 1e-6) cl.push(pts[j]);
        const k = cl.find(p => used.has(p.id)) || cl[0];
        for (const q of cl) if (q !== k && !used.has(q.id)) gone.set(q.id, k.id); }
      if (gone.size) { // conferência: entidade que mudaria de forma (arco minúsculo que viraria volta inteira, linha com relação que zeraria) não funde
        const V0 = view(c.sk), tmp = c.sk.ents.map(e => { if (!refs(e).some(x => gone.has(x))) return null; const n = { ...e }; reref(n, x => gone.get(x) || x); return n; }), V1 = view({ ents: c.sk.ents.map((e, i) => tmp[i] || e) });
        c.sk.ents.forEach((e, i) => { const n = tmp[i]; if (!n || n.t === 'line' && n.a === n.b && !used.has(n.id)) return;
          let d; try { d = shapeDev(V0.S(e.id), V1.S(n.id)); } catch { d = Infinity; } if (d > 1e-6) refs(e).forEach(x => gone.delete(x)); });
        for (const [q, k] of gone) { const a = ent(c, q), b = ent(c, k); D(Math.hypot(a.x - b.x, a.y - b.y)); } }
      if (gone.size) { for (const e of c.sk.ents) reref(e, x => gone.get(x) || x); c.sk.ents = c.sk.ents.filter(e => !gone.has(e.id)); }
    }
    for (const e of scope('line')) if (e.a === e.b && !used.has(e.id)) remove(c, e);
    const deg = new Map(), degs = () => { deg.clear(); for (const e of c.sk.ents) for (const x of refs(e)) deg.set(x, (deg.get(x) || 0) + 1); };
    { // arcos contínuos de mesmo centro e raio (anti-horários: x.b = y.a)
      degs(); const arcs = scope('arc'), byA = new Map(arcs.map(y => [y.a, y])), dead = new Set();
      for (const x of arcs) while (!dead.has(x) && x.t === 'arc') { const p = x.b, y = byA.get(p);
        if (!y || y === x || dead.has(y) || y.c !== x.c || deg.get(p) !== 2 || used.has(p) || used.has(x.id) || used.has(y.id)) break;
        const C = ptPos(c, x.c), r = dist(C, ptPos(c, x.a)), d = Math.max(Math.abs(dist(C, ptPos(c, p)) - r), Math.abs(dist(C, ptPos(c, y.b)) - r));
        if (d > 1e-6) break;
        const V = view(c.sk), sx = V.S(x.id), sy = V.S(y.id), A = ptPos(c, x.a), B = ptPos(c, y.b), a0 = angOf(A, C);   // varredura somada ≤ 360° e conferência antes × depois
        const M = { t: 'arc', c: C, r, a0, sw: n2pi(angOf(B, C) - a0) || TAU, pa: A, pb: B }, h = Math.max(...[...polyOf(sx), ...polyOf(sy)].map(v => curveD(v, M)), ...polyOf(M).map(v => Math.min(curveD(v, sx), curveD(v, sy))));
        if (sx.sw + sy.sw > TAU + 1e-9 || h > 1e-6) break; D(Math.max(d, h)); joinArcs(c, x, y, p); dead.add(y); }
    }
    degs();
    const L = scope('line'), at = new Map(); for (const e of L) for (const k of [e.a, e.b]) (at.get(k) || at.set(k, []).get(k)).push(e);
    const oth = (e, p) => e.a === p ? e.b : e.a, nxt = (e, p) => at.get(p).find(f => f !== e), cosA = Math.cos(20 * D2R);
    const free = p => { const l = at.get(p); if (!l || l.length !== 2 || deg.get(p) !== 2 || used.has(p) || l.some(e => used.has(e.id)) || !l[0].aux !== !l[1].aux || !l[0].pq !== !l[1].pq) return false;   // cadeia não mistura construção, pique e contorno
      const P0 = ptPos(c, p); return dot(unit(sub(P0, ptPos(c, oth(l[0], p)))), unit(sub(ptPos(c, oth(l[1], p)), P0))) >= cosA; };
    const dp = (Q, i, j, keep) => { let m = -1, md = tol; for (let k = i + 1; k < j; k++) { const d = segPt(Q[k], Q[i], Q[j]); if (d > md) { md = d; m = k; } }
      if (m >= 0) { keep.add(m); dp(Q, i, m, keep); dp(Q, m, j, keep); } };
    const done = new Set(), out = [];
    for (const e0 of L) {
      if (done.has(e0)) continue;
      let e = e0, p = e0.a;
      while (free(p)) { e = nxt(e, p); p = oth(e, p); if (e === e0) break; }   // volta até um nó que fica (ou dá a volta: anel todo livre)
      const nodes = [p], lines = []; let cur = e, q = p;
      do { lines.push(cur); done.add(cur); q = oth(cur, q); nodes.push(q); if (!free(q)) break; cur = nxt(cur, q); } while (cur !== e);
      if (lines.length < 2) continue;
      const Q = nodes.map(id => ptPos(c, id)), last = Q.length - 1, keep = new Set([0, last]), closed = nodes[0] === nodes[last];
      if (closed) { let m = 1; for (let k = 2; k < last; k++) if (dist(Q[k], Q[0]) > dist(Q[m], Q[0])) m = k; keep.add(m); dp(Q, 0, m, keep); dp(Q, m, last, keep); if (keep.size < 4) continue; }
      else dp(Q, 0, last, keep);
      if (mode === 'max' && !closed && keep.size > 2 && lines.length >= 3) {   // reta única ganha do arco; senão tenta o arco
        let f = null; try { f = arcFit(Q, tol); } catch (x) { if (!(x instanceof GeoErr)) throw x; }
        const h = f ? haus(Q, arcPoly(f.C, Q[0], Q[last], f.ccw)) : Infinity;
        if (h <= tol) { D(h); lines.forEach(l => remove(c, l)); const ic = newPt(c, f.C), x = ARC(c, ic, f.ccw ? nodes[0] : nodes[last], f.ccw ? nodes[last] : nodes[0], lines[0].aux); out.push(x.id, ic); continue; }
      }
      if (keep.size === Q.length) continue;
      const K = [...keep].sort((x, y) => x - y), h = haus(Q, K.map(k => Q[k]));
      if (h > tol) continue; D(h);
      lines.forEach((l, i) => { const s = K.indexOf(i); if (s < 0 || s === K.length - 1) remove(c, l); else { l.a = nodes[i]; l.b = nodes[K[s + 1]]; } });
    }
    return out;
  },
  /** {id, tol=TOL}: spline vira linhas encadeadas (erro de corda ≤ tol); os pontos da spline ficam como nós (mantêm restrições e cotas). */
  splineToLines(c, a) {
    const e = ent(c, a.id); if (!e || e.t !== 'spline') fail('Selecione uma spline');
    const tol = a.tol == null ? TOL : +a.tol; if (!(tol >= 1e-3 && tol <= 100)) fail('Tolerância inválida (0,001 a 100 mm)');
    const n = e.p.length, out = [];
    splineSegs(e.p.map(id => ptPos(c, id)), !!e.closed, tol).forEach((s, k) => { let prev = e.p[k];
      for (let i = 1; i < s.length; i++) { const id = i === s.length - 1 ? e.p[(k + 1) % n] : newPt(c, s[i]); out.push(LINE(c, prev, id, e.aux).id); if (i < s.length - 1) out.push(id); prev = id; } });
    remove(c, e); return out;
  },
};
/** Cadeia de linhas/arcos ligados pelas pontas a partir de `id` (SolidWorks “Selecionar cadeia”). -> [ids].
 *  o.tangent: só atravessa nó com exatamente 2 entidades e mudança de direção ≤ o.ang (20°); entre duas linhas, também
 *  não entra numa linha mais de 4× maior que a maior já na cadeia (arredondado tessellado não escorre para as retas tangentes). */
export function chainOf(sketch, solved, id, o = {}) {
  const v = view(sketch, solved), es = (sketch.ents || []).filter(e => e.t === 'line' || e.t === 'arc' || e.t === 'spline'), e0 = es.find(e => e.id === id);
  if (!e0) return (sketch.ents || []).some(e => e.id === id) ? [id] : [];
  const at = new Map(); for (const e of es) for (const k of tips(e)) (at.get(k) || at.set(k, []).get(k)).push(e);
  const lim = Math.cos((o.ang ?? 20) * D2R), L = e => { const s = v.S(e.id); return s.t === 'line' ? dist(s.a, s.b) : 0; };
  const out = (e, p) => { const s = v.S(e.id); if (e.t === 'line') return unit(p === e.a ? sub(s.a, s.b) : sub(s.b, s.a));
    if (e.t === 'spline') { const r = s.pts, n = r.length; return unit(p === e.p[0] ? sub(r[0], r[1]) : sub(r[n - 1], r[n - 2])); }
    const tg = left(unit(sub(p === e.a ? s.pa : s.pb, s.c))); return p === e.a ? mul(tg, -1) : tg; };   // direção saindo da entidade pelo nó
  const seen = new Set([e0]), q = [e0]; let big = L(e0);
  while (q.length) { const e = q.pop();
    for (const p of tips(e)) { const nb = at.get(p); if (o.tangent && nb.length !== 2) continue;
      for (const f of nb) { if (seen.has(f)) continue;
        if (o.tangent && (-dot(out(e, p), out(f, p)) < lim || (e.t === 'line' && f.t === 'line' && L(f) > 4 * big))) continue;
        seen.add(f); q.push(f); if (f.t === 'line') big = Math.max(big, L(f)); } } }
  return [...seen].map(e => e.id);
}
/** Cada op: (sketch, args) -> {sketch, created:[ids], dropped:{cons,dims,feats}} ou {sketch: a própria entrada, err}.
 *  args.solved (opcional) grava antes as posições do solver. dropped = restrições/cotas removidas por perderem a referência
 *  ou por deixarem de valer na geometria nova; feats = recursos que apontam para entidade apagada (ficam, para o usuário corrigir). */
export const ops = Object.fromEntries(Object.entries(RAW).map(([k, fn]) => [k, (sketch, args = {}) => {
  try { const c = begin(sketch, args); return finish(c, fn(c, args) || []); }
  catch (e) { if (e instanceof GeoErr) return { sketch, err: e.message }; throw e; }
}]));

/* ---------- DXF de desenho (Fase 5) ---------- */
// Só para documentação/conferência: os arquivos de corte nunca usam isto. R12 ASCII (AC1009), mm.
// Geometria no ENTITIES: CONTORNO (LINE/ARC/CIRCLE reais; spline = POLYLINE tesselada), RECURSOS (furos CIRCLE, demais POLYLINE),
// REBAIXO_<prof>/FURO_<prof> (padrão PK_LAYER do app.js). Cotas (COTAS), construção (CONSTRUCAO) e
// restrições (RESTRICOES) ficam no bloco ANOTACAO + um INSERT: o parseDXF do app.js lê só a geometria.
const DXF_LAYERS = { CONTORNO: 7, CONSTRUCAO: 8, RECURSOS: 3, COTAS: 1, RESTRICOES: 4 };
const REL_TXT = { coincident: 'COINC', horizontal: 'H', vertical: 'V', parallel: '//', perpendicular: 'PERP', tangent: 'TAN', concentric: 'CONC',
  equal: '=', symmetric: 'SIM', midpoint: 'MEIO', collinear: 'COL', pointOn: 'SOBRE', fix: 'FIXO' };
/** opts: {dims:[{id,name,t,e,at,txt}], rels:bool, vals (como applyFeatures), h=3.5 altura do texto}. -> texto DXF.
 *  Valor da cota = txt (avaliado, se vier) ou o medido na geometria; prefixos R / Ø (%%c), ângulo com %%d. */
export function drawingDXF(sketch, solved, opts = {}) {
  const v = view(sketch, solved), H = +opts.h > 0 ? +opts.h : 3.5, AR = H * 0.8, ent = [], ann = [], lays = new Set(Object.keys(DXF_LAYERS));
  const n = x => { const r = Math.round(x * 1e6) / 1e6; return String(Object.is(r, -0) ? 0 : r); };
  const txt = s => String(s).replace(/[\x00-\x1f\x7f]/g, ' ').slice(0, 250);            // texto do usuário não quebra a estrutura de grupos
  const E = (out, type, lay, ...g) => { out.push('0', type, '8', lay); for (let i = 0; i < g.length; i += 2) out.push(String(g[i]), typeof g[i + 1] === 'number' ? n(g[i + 1]) : g[i + 1]); };
  const line = (out, lay, a, b) => E(out, 'LINE', lay, 10, a[0], 20, a[1], 30, 0, 11, b[0], 21, b[1], 31, 0);
  const arc = (out, lay, c, r, a0, a1) => E(out, 'ARC', lay, 10, c[0], 20, c[1], 30, 0, 40, r, 50, n2pi(a0) / D2R, 51, n2pi(a1) / D2R);
  const circle = (out, lay, c, r) => E(out, 'CIRCLE', lay, 10, c[0], 20, c[1], 30, 0, 40, r);
  const text = (out, lay, p, s, h = H, rotDeg = 0) => E(out, 'TEXT', lay, 10, p[0], 20, p[1], 30, 0, 40, h, 1, txt(s), 50, rotDeg, 72, '1', 73, '2', 11, p[0], 21, p[1], 31, 0);
  const poly = (out, lay, r, cl = true) => { E(out, 'POLYLINE', lay, 66, '1', 70, cl ? '1' : '0', 10, 0, 20, 0, 30, 0); for (const p of r) E(out, 'VERTEX', lay, 10, p[0], 20, p[1], 30, 0); out.push('0', 'SEQEND', '8', lay); };
  const ring = (out, lay, r) => r.circ ? circle(out, lay, r.circ.c, r.circ.r) : poly(out, lay, r);
  const arrow = (out, tip, toward) => { const u = unit(sub(toward, tip)), w = mul(left(u), AR / 6), b = add(tip, mul(u, AR)), p = [tip, add(b, w), sub(b, w)];
    E(out, 'SOLID', 'COTAS', 10, p[0][0], 20, p[0][1], 30, 0, 11, p[1][0], 21, p[1][1], 31, 0, 12, p[2][0], 22, p[2][1], 32, 0, 13, p[2][0], 23, p[2][1], 33, 0); };
  const entity = (out, lay, s) => s.t === 'line' ? line(out, lay, s.a, s.b) : s.t === 'circle' ? circle(out, lay, s.c, s.r) : s.t === 'arc' ? arc(out, lay, s.c, s.r, s.a0, s.a0 + s.sw)
    : s.t === 'spline' ? poly(out, lay, s.closed ? s.pts.slice(0, -1) : s.pts, s.closed) : null;   // R12 não tem SPLINE: vai tesselada

  const F = applyFeatures(sketch, solved, opts.vals || {}), prof = profIds(sketch);
  const reshaped = (sketch.feats || []).some(f => f.on !== false && ['fillet', 'chamfer', 'offset'].includes(f.t) && !F.errs.some(e => e.id === f.id));
  for (const e of sketch.ents || []) {
    if (!CURVE.has(e.t) || prof.has(e.id)) continue;
    const s = v.S(e.id);
    if (e.pq) { lays.add('PIQUE'); entity(ent, 'PIQUE', s); continue; }   // pique: geometria de verdade, camada própria (como no corte)
    entity(e.aux || reshaped ? ann : ent, e.aux || reshaped ? 'CONSTRUCAO' : 'CONTORNO', s);
  }
  for (const r of F.rings) { if (r.feat) ring(ent, 'RECURSOS', r); else if (reshaped) poly(ent, 'CONTORNO', r); }   // contorno com filete/chanfro/offset sai tessellado
  for (const p of F.pk) { const lay = (p.k === 'furo' ? 'FURO_' : 'REBAIXO_') + n(p.d); lays.add(lay); ring(ent, lay, p.r); }

  for (const d of opts.dims || []) {
    const S = (d.e || []).map(id => { try { return v.S(id); } catch { return null; } });
    if (!S.length || S.some(x => !x || x.t === 'spline')) continue;   // cota na spline (não nos pontos) não existe (§9.1)
    const m = relVal(v, d), val = m && Number.isFinite(m[0]) ? m[0] : null;
    const [a, b] = S, pre = d.t === 'radius' ? 'R' : d.t === 'diameter' ? '%%c' : '', suf = ['angle', 'arcangle'].includes(d.t) ? '%%d' : '';
    const label = d.txt != null ? String(d.txt) : val == null ? (d.name || '') : pre + fmt(val) + suf;
    const pos = s => s.t === 'pt' ? s.p : s.c;
    if (['radius', 'diameter'].includes(d.t) && a.c) {
      const at_ = d.at || add(a.c, [a.r * 1.5, a.r * 0.5]), u = unit(sub(at_, a.c)), K = add(a.c, mul(u, a.r)), out_ = dist(at_, a.c) > a.r ? at_ : K;
      if (d.t === 'radius') { line(ann, 'COTAS', a.c, out_); arrow(ann, K, a.c); }
      else { const K2 = sub(a.c, mul(u, a.r)); line(ann, 'COTAS', K2, out_); arrow(ann, K, a.c); arrow(ann, K2, a.c); }
      text(ann, 'COTAS', add(at_, mul(u, H)), label);
    } else if (d.t === 'angle' && a.t === 'line' && b && b.t === 'line') {
      const X = xLL(a.a, a.b, b.a, b.b)[0]; if (!X) { text(ann, 'COTAS', d.at || mid(a.a, a.b), label); continue; }
      const dirs = [a, b].map(L => { const q = mid(L.a, L.b); return dist(q, X) > 1e-9 ? angOf(q, X) : angOf(L.b, X); });
      const at_ = d.at || add(X, mul(unit(add([Math.cos(dirs[0]), Math.sin(dirs[0])], [Math.cos(dirs[1]), Math.sin(dirs[1])])), 20)), R0 = dist(at_, X) || 20;
      let [t0, t1] = dirs; if (n2pi(t1 - t0) > Math.PI) [t0, t1] = [t1, t0];
      arc(ann, 'COTAS', X, R0, t0, t1); text(ann, 'COTAS', add(X, mul(unit(sub(at_, X)), R0 + H)), label);
    } else if ((d.t === 'arclen' || d.t === 'arcangle') && a.t === 'arc') {
      arc(ann, 'COTAS', a.c, d.at ? dist(d.at, a.c) : a.r + 10, a.a0, a.a0 + a.sw); text(ann, 'COTAS', d.at || at(a, a.sw / 2), label);
    } else {   // lineares: dist, hdist, vdist, len, slotlen
      const foot = (L, p) => { const u = unit(sub(L.b, L.a)); return add(L.a, mul(u, dot(sub(p, L.a), u))); };
      let P_ = null, Q_ = null;
      if (S.length === 1 && a.t === 'line') [P_, Q_] = [a.a, a.b];
      else if (b && a.t === 'line' && b.t === 'line') [P_, Q_] = [a.a, foot(b, a.a)];
      else if (b && a.t === 'line') { Q_ = pos(b); P_ = foot(a, Q_); }
      else if (b && b.t === 'line') { P_ = pos(a); Q_ = foot(b, P_); }
      else if (b) [P_, Q_] = [pos(a), pos(b)];
      if (!P_ || !Q_) { if (d.at) text(ann, 'COTAS', d.at, label); continue; }
      let dir = d.t === 'hdist' ? [1, 0] : d.t === 'vdist' ? [0, 1] : unit(sub(Q_, P_)); if (!dir[0] && !dir[1]) dir = [1, 0];
      const nr = left(dir), off = d.at ? dot(sub(d.at, P_), nr) : 10, sg = Math.sign(off) || 1, ref = add(P_, mul(nr, off));
      const A1 = add(ref, mul(dir, dot(sub(P_, ref), dir))), B1 = add(ref, mul(dir, dot(sub(Q_, ref), dir)));
      for (const [G0, G1] of [[P_, A1], [Q_, B1]]) if (dist(G0, G1) > 1.5) { const k = unit(sub(G1, G0)); line(ann, 'COTAS', add(G0, mul(k, 1.5)), add(G1, mul(k, 2))); }
      line(ann, 'COTAS', A1, B1); if (dist(A1, B1) > 2 * AR) { arrow(ann, A1, B1); arrow(ann, B1, A1); }
      let rot = Math.atan2(dir[1], dir[0]) / D2R; if (rot > 90.001 || rot <= -90) rot += 180;
      text(ann, 'COTAS', add(mid(A1, B1), mul(nr, sg * H * 0.9)), label, H, ((rot % 360) + 360) % 360);
    }
  }
  if (opts.rels) for (const k of sketch.cons || []) {
    let s; try { s = v.S((k.e || [])[0]); } catch { continue; }      // referência ausente: sem rótulo
    const p = s.t === 'pt' ? s.p : s.t === 'line' ? mid(s.a, s.b) : s.t === 'arc' ? at(s, s.sw / 2) : s.t === 'spline' ? s.ctrl[0] : add(s.c, [s.r, 0]);
    text(ann, 'RESTRICOES', add(p, [H * 0.6, H * 0.6]), REL_TXT[k.t] || k.t, H * 0.7);
  }

  const o = ['0', 'SECTION', '2', 'HEADER', '9', '$ACADVER', '1', 'AC1009', '9', '$INSUNITS', '70', '4', '0', 'ENDSEC',
    '0', 'SECTION', '2', 'TABLES', '0', 'TABLE', '2', 'LTYPE', '70', '1', '0', 'LTYPE', '2', 'CONTINUOUS', '70', '0', '3', 'Solid line', '72', '65', '73', '0', '40', '0', '0', 'ENDTAB',
    '0', 'TABLE', '2', 'LAYER', '70', String(lays.size)];
  for (const l of lays) o.push('0', 'LAYER', '2', l, '70', '0', '62', String(DXF_LAYERS[l] || (l.startsWith('FURO') ? 6 : 5)), '6', 'CONTINUOUS');
  o.push('0', 'ENDTAB', '0', 'ENDSEC', '0', 'SECTION', '2', 'BLOCKS');
  if (ann.length) o.push('0', 'BLOCK', '8', '0', '2', 'ANOTACAO', '70', '0', '10', '0', '20', '0', '30', '0', '3', 'ANOTACAO', ...ann, '0', 'ENDBLK', '8', '0');
  o.push('0', 'ENDSEC', '0', 'SECTION', '2', 'ENTITIES', ...ent);
  if (ann.length) o.push('0', 'INSERT', '8', 'COTAS', '2', 'ANOTACAO', '10', '0', '20', '0', '30', '0');
  o.push('0', 'ENDSEC', '0', 'EOF');
  return o.join('\n') + '\n';
}
