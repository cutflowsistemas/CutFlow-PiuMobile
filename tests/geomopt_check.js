// Otimizador de geometria, Modo 1 (editor/geomopt.js). Rodar: node tests/geomopt_check.js
const assert = require('assert');
(async () => {
const G = await import('../geomopt.js');
const { L, A, mode1, chainSegments, hausdorff, crossCount, validateRing, optimizePart, optimizeParts, ringToSegs, segsToRing, area, perimeter, DEFAULTS } = G;
const near = (a, b, e, m) => assert.ok(Math.abs(a - b) <= e, `${m || ''}: ${a} != ${b} (±${e})`);
const J = JSON.stringify;
const ring = (w, h, extra = 0) => {   // retângulo anti-horário com `extra` nós colineares em cada lado
  const c = [[0, 0], [w, 0], [w, h], [0, h]], out = [];
  for (let i = 0; i < 4; i++) { const p = c[i], q = c[(i + 1) % 4]; out.push(p); for (let k = 1; k <= extra; k++) out.push([p[0] + (q[0] - p[0]) * k / (extra + 1), p[1] + (q[1] - p[1]) * k / (extra + 1)]); }
  return out;
};
const circ = (cx, cy, r, n) => Array.from({ length: n }, (_, i) => [cx + r * Math.cos(2 * Math.PI * i / n), cy + r * Math.sin(2 * Math.PI * i / n)]);

// ---- colineares e duplicados
{
  const s = ringToSegs(ring(100, 50, 7)), before = J(s), o = mode1(s);
  assert.strictEqual(J(s), before, 'mode1 mutou a entrada');
  assert.strictEqual(o.length, 4, 'retângulo com nós colineares volta a 4 segmentos');
  near(area(o), 5000, 1e-9, 'área'); near(perimeter(o), 300, 1e-9, 'perímetro');
  assert.strictEqual(J(mode1(o)), J(o), 'idempotente');
  const dup = [[0, 0], [0, 0], [100, 0], [100, 0], [100, 0], [100, 50], [0, 50]];   // nós duplicados e segmentos de comprimento zero
  assert.strictEqual(mode1(ringToSegs(dup)).length, 4, 'duplicados somem');
  const z = mode1(ringToSegs([[0, 0], [100, 0], [100 + 1e-8, 1e-8], [100, 50], [0, 50]]));
  assert.strictEqual(z.length, 4, 'segmento de 1e-8 mm some');
  // emenda do fim com o começo: o nó inicial também é colinear
  assert.strictEqual(mode1(ringToSegs([[50, 0], [100, 0], [100, 50], [0, 50], [0, 0]])).length, 4, 'nó inicial colinear (emenda)');
  // canto vivo e volta atrás não são fundidos
  assert.strictEqual(mode1(ringToSegs([[0, 0], [100, 0], [100, 50], [0, 50]])).length, 4, 'cantos ficam');
  assert.strictEqual(mode1([L([0, 0], [10, 0]), L([10, 0], [5, 0]), L([5, 0], [5, 5])]).length, 3, 'volta atrás (dot<0) não funde');
  // nó fora da reta por mais que eps fica
  assert.strictEqual(mode1(ringToSegs([[0, 0], [50, 1e-5], [100, 0], [100, 50], [0, 50]])).length, 5, 'desvio de 1e-5 > eps fica');
  // nó travado fica
  const lk = mode1(ringToSegs(ring(100, 50, 1)), {}, p => p[0] === 50 && p[1] === 0);
  assert.strictEqual(lk.length, 5, 'nó travado não é removido');
  // eps acumulado: muitos nós em arco muito aberto não somam desvio além de eps
  const slow = ringToSegs([[0, 0], ...Array.from({ length: 50 }, (_, i) => [i + 1, (i + 1) * 4e-8 * (i % 2 ? 1 : 0.5)]), [51, 100], [0, 100]]);
  const so = mode1(slow); near(area(so), area(slow), 2e-3, 'área do contorno quase reto');
}

// ---- arcos fragmentados (mesmo centro, raio e sentido)
{
  const c = [10, 20], r = 30, p = a => [c[0] + r * Math.cos(a), c[1] + r * Math.sin(a)];
  const a1 = A(p(0), p(1), c, r, true), a2 = A(p(1), p(2), c, r, true), a3 = A(p(2), p(3), c, r, true);
  const m = mode1([a1, a2, a3, L(p(3), p(0))]);
  assert.strictEqual(m.length, 2, '3 arcos viram 1 + corda'); assert.strictEqual(m[0].t, 'A');
  near(m[0].sw, 3, 1e-12, 'varredura somada'); assert.ok(m[0].ccw);
  const cw = mode1([A(p(1), p(0), c, r, false), A(p(2), p(1), c, r, false)].reverse());
  assert.ok(cw.length <= 2);
  assert.strictEqual(mode1([a1, A(p(1), p(2), [11, 20], r, true), L(p(2), p(0))]).length, 3, 'centro diferente não funde');
  assert.strictEqual(mode1([a1, A(p(1), p(2), c, r + 1e-3, true), L(p(2), p(0))]).length, 3, 'raio diferente não funde');
  assert.strictEqual(mode1([a1, A(p(2), p(1), c, r, false), L(p(1), p(0))]).length, 3, 'sentido diferente não funde');
  const tau = Math.PI * 2, f1 = A(p(0), p(3), c, r, true), f2 = A(p(3), p(0), c, r, true);
  assert.strictEqual(mode1([f1, f2]).length, 2, 'duas metades de círculo não viram um arco de 360°');
  assert.strictEqual(mode1([a1, L(p(1), p(1.5))]).length, 2, 'arco e reta não fundem (tangência)');
  near(area(mode1([a1, a2, a3, L(p(3), p(0))])), area([a1, a2, a3, L(p(3), p(0))]), 1e-9, 'área do arco preservada');
}

// ---- juntar soltos e fechar contorno
{
  const sq = [L([0, 0], [10, 0]), L([10, 1e-8], [10, 10]), L([0, 10], [10, 10 + 1e-8]), L([0, 0 + 1e-8], [0, 10])];   // 2 invertidas, folgas de 1e-8
  const r = chainSegments(sq);
  assert.strictEqual(r.loops.length, 1, 'quatro linhas viram um contorno'); assert.strictEqual(r.open.length, 0);
  assert.strictEqual(r.loops[0].length, 4);
  r.loops[0].forEach((s, i, a) => assert.ok(Math.hypot(s.b[0] - a[(i + 1) % 4].a[0], s.b[1] - a[(i + 1) % 4].a[1]) < 1e-12, 'pontas encostadas'));
  const open = chainSegments([L([0, 0], [10, 0]), L([10, 0], [10, 10]), L([50, 50], [60, 60])]);
  assert.strictEqual(open.loops.length, 0); assert.strictEqual(open.open.length, 2, 'aberto e solto ficam abertos');
  assert.strictEqual(chainSegments([L([0, 0], [10, 0]), L([10, 0.01], [10, 10])]).open.length, 2, 'folga de 0,01 > eps não une');
  const arcs = chainSegments([A([10, 0], [0, 10], [0, 0], 10, true), A([0, -10], [10, 0], [0, 0], 10, true), A([-10, 0], [0, -10], [0, 0], 10, true), A([0, 10], [-10, 0], [0, 0], 10, true)]);
  assert.strictEqual(arcs.loops.length, 1, 'quatro quartos de arco fecham'); near(area(arcs.loops[0]), Math.PI * 100, 1e-9);
  const rv = chainSegments([A([10, 0], [0, 10], [0, 0], 10, true), A([-10, 0], [0, 10], [0, 0], 10, false)]);   // 2º invertido: vira ccw
  assert.strictEqual(rv.open.length, 1); assert.ok(rv.open[0].length === 2 && rv.open[0].every(s => s.ccw), 'arco invertido troca o sentido');
  assert.strictEqual(chainSegments([A([10, 0], [10, 0], [0, 0], 10, true)]).loops.length, 1, 'círculo inteiro é um laço');
  assert.strictEqual(chainSegments([]).loops.length, 0);
}

// ---- micro-linha de junção nunca é fundida nem apagada
{
  const s = [L([0, 0], [50, 0]), L([50, 0], [50 + 1e-9, 0], true), L([50 + 1e-9, 0], [100, 0]), L([100, 0], [100, 50]), L([100, 50], [0, 50])];
  const o = mode1(s);
  assert.ok(o.some(x => x.join), 'micro-linha de junção fica'); assert.strictEqual(o.length, 5);
  assert.strictEqual(mode1([L([0, 0], [50, 0]), L([50, 0], [100, 0]), L([100, 0], [100, 50], true), L([100, 50], [0, 50])]).filter(x => x.join).length, 1);
}

// ---- Hausdorff simétrico e analítico
{
  const sq = ringToSegs(ring(100, 50)), off = ringToSegs(ring(100, 50).map(p => [p[0], p[1] + 0.003]));
  const h = hausdorff(sq, off, 0.005); assert.ok(h.ok); near(h.dev, 0.003, 1e-9, 'deslocamento de 0,003');
  assert.ok(!hausdorff(sq, off, 0.002).ok, 'acima do limite');
  // assimetria: um lado tem um "dente" que o outro não tem
  const tooth = ringToSegs([[0, 0], [100, 0], [100, 50], [60, 50], [50, 52], [40, 50], [0, 50]]);
  assert.ok(!hausdorff(sq, tooth, 0.01).ok && !hausdorff(tooth, sq, 0.01).ok, 'dente detectado nos dois sentidos');
  near(hausdorff(sq, tooth, 5).dev, 2, 1e-9, 'dente de 2 mm');
  // arco contra corda: flecha exata
  const c = [0, 0], r = 10, a = A([r, 0], [0, r], c, r, true), chord = L([r, 0], [0, r]);
  near(hausdorff([a], [chord], 5).dev, r - r * Math.SQRT1_2, 1e-6, 'flecha do arco de 90°');
  assert.ok(hausdorff([a], [a], 1e-6).ok, 'arco contra ele mesmo');
}

// ---- validação: cada critério reprova o que deve
{
  const o = ringToSegs(ring(100, 50, 3)), good = mode1(o);
  assert.ok(validateRing(o, good).ok, 'redução sem perda passa');
  const bad = (opt, motivo, cfg) => { const v = validateRing(o, opt, cfg); assert.ok(!v.ok && v.reason.includes(motivo), `${motivo}: ${J(v)}`); };
  bad(ringToSegs(ring(90, 50)), 'caixa', {});
  bad(ringToSegs([[0, 0], [100, 0], [100, 50], [0, 50]]).slice(0, 2), 'degenerou');
  bad([...good.slice(0, 3), L([0, 50], [10, 60])], 'aberto');
  bad(ringToSegs(ring(100, 50)).reverse().map(s => L(s.b, s.a)), 'sentido');
  bad(ringToSegs([[0, 0], [100, 0], [100, 50], [0, 50], [50, 26]].slice(0, 4).map(p => [p[0], p[1]])).map((s, i) => i === 3 ? L(s.a, [0, 0.5]) : s), 'aberto');
  bad(ringToSegs([[0, 0], [100, 0], [100, 50], [50, 40], [0, 50]]), 'área');
  bad(ringToSegs([[0, 0], [50, 0.2], [100, 0], [100, 50], [0, 50]]), 'desvio', { tol: 0.19 });   // nó 0,2 mm para dentro: caixa, área e perímetro passam, só o Hausdorff reprova
}

// ---- peça: furos, cruzamento, reverter, idempotência
{
  const part = { rings: [ring(200, 100, 5), circ(100, 50, 20, 16).reverse()] };
  const r = optimizePart(part, DEFAULTS, null);
  assert.strictEqual(r.status, 'otimizada'); assert.strictEqual(r.rings[0].length, 4); assert.strictEqual(r.rings[1].length, 16, 'furo sem nó redundante fica');
  assert.strictEqual(r.after, 20); assert.ok(r.dev < 1e-6);
  const again = optimizePart({ rings: r.rings }, DEFAULTS, null);
  assert.strictEqual(again.status, 'igual', 'idempotente'); assert.strictEqual(J(again.rings), J(r.rings));
  assert.strictEqual(J(part.rings[0]), J(ring(200, 100, 5)), 'entrada intacta');
  // furo que cruza o externo: a contagem de cruzamentos não pode aumentar
  const x = [ringToSegs(ring(100, 100)), ringToSegs(circ(100, 50, 20, 16))];
  assert.ok(crossCount(x) > 0, 'cruzamento detectado'); assert.strictEqual(crossCount([ringToSegs(ring(100, 100)), ringToSegs(circ(50, 50, 20, 16))]), 0);
  assert.strictEqual(crossCount([ringToSegs([[0, 0], [10, 10], [10, 0], [0, 10]])]), 1, 'gravata borboleta (autointerseção)');
  assert.strictEqual(crossCount([[A([10, 0], [-10, 0], [0, 0], 10, true), A([-10, 0], [10, 0], [0, 0], 10, true)], ringToSegs(circ(0, 0, 3, 12))]), 0, 'arcos entram como retas finas');
  const fail = optimizePart({ rings: [ring(100, 50, 2)] }, { eps: 0.5, tolValidate: 1e-9 }, null);
  assert.strictEqual(fail.status, 'otimizada', 'colineares exatos passam mesmo com limite apertado');
  const zig = { rings: [[[0, 0], [50, 0.3], [100, 0], [100, 50], [0, 50]]] };
  const rv = optimizePart(zig, { eps: 0.5, tolValidate: 0.01 }, null);
  assert.strictEqual(rv.status, 'revertida'); assert.ok(/desvio|área|perímetro/.test(rv.reason), rv.reason); assert.strictEqual(rv.rings, zig.rings, 'reverte para o original');
  const tri = optimizePart({ rings: [[[0, 0], [50, 0], [100, 0]]] }, DEFAULTS, null);
  assert.strictEqual(tri.status, 'revertida', 'contorno que degenera volta ao original'); assert.ok(/degenerou/.test(tri.reason));
}

// ---- conjunto: vértices compartilhados, fallback em cluster, orçamento, relatório
{
  const a = { rings: [ring(100, 50, 3)], at: [0, 0] }, b = { rings: [ring(100, 50, 3)], at: [100, 0] };   // b encosta no lado direito de a
  const R = optimizeParts([a, b], {});
  assert.strictEqual(R.parts[0].rings[0].length, 7, 'só os 3 nós da aresta compartilhada ficam além dos 4 cantos: ' + J(R.parts[0].rings[0]));
  const shared = (rr, at0) => rr.map(p => `${p[0] + at0[0]},${p[1] + at0[1]}`);
  const ea = shared(R.parts[0].rings[0], [0, 0]).filter(k => k.startsWith('100,')), eb = shared(R.parts[1].rings[0], [100, 0]).filter(k => k.startsWith('100,'));
  assert.deepStrictEqual(ea.sort(), eb.sort(), 'a aresta compartilhada tem os mesmos nós dos dois lados');
  assert.strictEqual(R.report.reverted.length, 0); assert.strictEqual(R.report.changed, 2);
  assert.ok(R.report.pct > 0 && R.report.before > R.report.after && R.report.maxDev < 1e-6);
  assert.strictEqual(R.report.parts.length, 2); assert.strictEqual(R.report.parts[0].status, 'otimizada');
  assert.strictEqual(R.parts[0].at, a.at, 'campos extras da peça passam');
  // peça sozinha com nós colineares: reduz tudo
  assert.strictEqual(optimizeParts([{ rings: [ring(100, 50, 3)] }]).parts[0].rings[0].length, 4);
  // fallback em cluster: o vizinho trava os nós sobre a aresta da peça revertida
  const zigA = { rings: [[[0, 0], [50, 0.3], [100, 0], [100, 25], [100, 50], [0, 50]]], at: [0, 0] };
  const nb = { rings: [[[0, 0], [100, 0], [100, 50], [0, 50], [0, 40], [0, 25], [0, 10]]], at: [100, 0] };
  const C = optimizeParts([zigA, nb], { eps: 0.5, tolValidate: 0.01 });
  assert.strictEqual(C.report.parts[0].status, 'revertida'); assert.strictEqual(C.report.clusters.length, 1);
  assert.deepStrictEqual(C.report.clusters[0].vizinhas, [1]);
  assert.ok(C.parts[1].rings[0].some(p => p[0] === 0 && p[1] === 40), 'vizinha manteve os nós da aresta revertida');
  assert.strictEqual(J(C.parts[0].rings), J(zigA.rings));
  // orçamento total: nada otimizado, tudo original, e o motivo vai no relatório
  const T = optimizeParts([a, b], { totalMs: -1 });
  assert.strictEqual(T.report.reverted.length, 2); assert.ok(/orçamento/.test(T.report.reverted[0].reason)); assert.strictEqual(T.parts[0].rings, a.rings);
  // orçamento por peça (estoura dentro da validação)
  const big = { rings: [ring(1000, 1000, 3000)] };
  const P = optimizeParts([big], { partMs: -1 });
  assert.ok(P.report.reverted.length === 1 && /orçamento/.test(P.report.reverted[0].reason) && P.parts[0].rings === big.rings, 'orçamento por peça');
  assert.strictEqual(optimizeParts([]).report.pct, 0, 'sem peças');
}

// ---- desempenho: peça densa e conjunto
{
  const dense = { rings: [ring(300, 200, 400).concat([]), circ(150, 100, 30, 360).reverse()] };
  const t0 = Date.now(), r = optimizePart(dense, DEFAULTS, null), ms = Date.now() - t0;
  assert.strictEqual(r.rings[0].length, 4); assert.ok(ms < 500, `peça de 1960 nós em ${ms} ms`);
  const many = Array.from({ length: 200 }, (_, i) => ({ rings: [ring(100, 60, 80), circ(50, 30, 10, 90).reverse()], at: [(i % 20) * 120, Math.floor(i / 20) * 80] }));
  const t1 = Date.now(), R = optimizeParts(many, { totalMs: 60000 }), ms2 = Date.now() - t1;
  assert.strictEqual(R.report.reverted.length, 0); assert.ok(ms2 < 4000, `200 peças em ${ms2} ms`);
  console.log(`  1 peça densa ${ms} ms; 200 peças (${R.report.before} nós -> ${R.report.after}) ${ms2} ms`);
}
console.log('PASS geomopt Modo 1');
})().catch(e => { console.log('FAIL ' + (e.stack || e)); process.exit(1); });
