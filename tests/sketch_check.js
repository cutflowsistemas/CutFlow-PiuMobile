// Geometria do Editor de Peças (editor/sketch.js). Rodar: node tests/sketch_check.js
const assert = require('assert'), fs = require('fs');
(async () => {
const G = await import('../editor/sketch.js');
const { TOL, newSketch, fromRings, tessellate, applyFeatures, checkContour, props, measure, ops, snapCandidates, infer, geoHash, shape, ringArea } = G;
const near = (a, b, e, m) => assert.ok(Math.abs(a - b) <= e, `${m || ''}: ${a} != ${b} (±${e})`);
const ok = r => { assert.ok(!r.err, r.err); return r; };
const J = JSON.stringify, frozen = [];
const run = (name, sk, args) => { const before = J(sk), r = ops[name](sk, args); assert.strictEqual(J(sk), before, `${name} mutou a entrada`); frozen.push(name); return r; };
const ent = (sk, id) => sk.ents.find(e => e.id === id);
const A = r => props(r.rings).A;

// Retângulo 600 × 460 com canto superior direito arredondado (r 40), no formato do contrato.
const pt = (id, x, y) => ({ id, t: 'pt', x, y });
const base = () => ({ v: 1, name: 'Esboço1', ents: [
  pt('p1', 0, 0), pt('p2', 600, 0), pt('p3', 600, 420), pt('p4', 560, 460), pt('p5', 560, 420), pt('p6', 0, 460),
  { id: 'l1', t: 'line', a: 'p1', b: 'p2' }, { id: 'l2', t: 'line', a: 'p2', b: 'p3' }, { id: 'a1', t: 'arc', c: 'p5', a: 'p3', b: 'p4' },
  { id: 'l3', t: 'line', a: 'p4', b: 'p6' }, { id: 'l4', t: 'line', a: 'p6', b: 'p1' }, { id: 'l9', t: 'line', a: 'p1', b: 'p4', aux: true }],
  cons: [{ id: 'k1', t: 'horizontal', e: ['l1'] }, { id: 'k2', t: 'fix', e: ['p1'] }, { id: 'k3', t: 'tangent', e: ['l2', 'a1'] }],
  dims: [{ id: 'd1', name: 'D1', t: 'hdist', e: ['p1', 'p2'], expr: 'L', driven: false }, { id: 'd2', name: 'D2', t: 'len', e: ['l2'], expr: '420', driven: false },
    { id: 'd3', name: 'D3', t: 'radius', e: ['a1'], expr: '40', driven: false }],
  feats: [], groups: [] });
const AREA0 = 600 * 460 - (1600 - Math.PI * 1600 / 4), AT0 = props(tessellate(base()).rings).A;   // exata × tessellada

// ---- tessellation: área, erro de corda, orientação
{ const t = tessellate(base()); assert.strictEqual(t.rings.length, 1); assert.deepStrictEqual(t.errs, []); assert.ok(ringArea(t.rings[0]) > 0, 'externo anti-horário');
  near(A(t), AREA0, AREA0 * 1e-4, 'área com arco');
  let worst = 0; const r = t.rings[0]; for (let i = 0; i < r.length; i++) { const p = r[i], q = r[(i + 1) % r.length], m = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2], d = Math.hypot(m[0] - 560, m[1] - 420);
    if (Math.hypot(p[0] - 560, p[1] - 420) > 39.999 && Math.hypot(q[0] - 560, q[1] - 420) > 39.999) worst = Math.max(worst, 40 - d); }
  assert.ok(worst > 0 && worst <= TOL, `erro de corda ${worst}`);
  // solver manda: posição resolvida vence a gravada
  const t2 = tessellate(base(), { ents: [{ id: 'p2', x: 610, y: 0 }] }); near(A(t2), A(t) + 420 * 10 / 2, 1e-6, 'posição do solver');
}
for (const r of [2.5, 20, 300, 5000]) { const sk = ok(ops.draw(newSketch(), { shape: 'circle', pts: [[0, 0], [r, 0]] })).sketch, t = tessellate(sk);
  near(A(t), Math.PI * r * r, Math.PI * r * r * 1e-3, `círculo r ${r}`); }

// ---- checkContour
{ const sq = [[0, 0], [100, 0], [100, 100], [0, 100]], hole = (x, y, s = 10) => [[x, y], [x, y + s], [x + s, y + s], [x + s, y]];
  assert.ok(checkContour([sq, hole(20, 20)]).ok);
  assert.ok(!checkContour([[[0, 0], [100, 100], [100, 0], [0, 100]]]).ok, 'gravata borboleta');
  assert.match(checkContour([sq, hole(200, 20)]).errs[0].msg, /fora/);
  assert.match(checkContour([sq, hole(95, 20)]).errs[0].msg, /cruza/);
  assert.match(checkContour([sq, hole(20, 20), hole(25, 25)]).errs[0].msg, /furos/i);
  assert.match(checkContour([sq, hole(10, 10, 50), hole(20, 20)]).errs[0].msg, /dentro de outro/);
  assert.ok(!checkContour([[[0, 0], [100, 0], [50, 0], [50, 50]]]).ok, 'aresta voltando sobre si');
  assert.ok(!checkContour([]).ok);
  // contorno aberto: tessellate não inventa anel e aponta a extremidade solta
  const sk = base(); sk.ents = sk.ents.filter(e => e.id !== 'l4'); const t = tessellate(sk);
  assert.strictEqual(t.rings.length, 0); assert.ok(t.errs.some(e => /solta/.test(e.msg))); assert.ok(t.open.includes('l1'));
  // autointerseção vinda do esboço é recusada
  const bow = newSketch(); bow.ents = [pt('p1', 0, 0), pt('p2', 100, 100), pt('p3', 100, 0), pt('p4', 0, 100), ...['p1p2', 'p2p3', 'p3p4', 'p4p1'].map((s, i) => ({ id: 'l' + i, t: 'line', a: s.slice(0, 2), b: s.slice(2) }))];
  assert.ok(!checkContour(tessellate(bow).rings).ok);
}

// ---- peça real (POLT CERTA 7, dados do encaixe): fromRings -> tessellate preserva área e furos
const REAL = {"A":34272.495,"w":420.376,"h":127.482,"rings":[[[217.36,77.424],[217.36,127.43],[223.26,127.482],[235.641,127.013],[248.208,126.189],[260.746,125.018],[273.245,123.501],[285.695,121.638],[298.085,119.432],[310.406,116.885],[314.998,115.801],[330.076,112.441],[319.34,63.607],[333.905,60.36],[344.641,109.194],[420.376,87.89],[383.259,0],[358.998,9.459],[310.342,22.684],[260.554,30.679],[234.656,32.055],[221.684,32.366],[210.187,32.261],[198.691,32.366],[185.757,32.056],[159.842,30.679],[110.053,22.684],[61.392,9.458],[37.118,0],[0,87.89],[75.919,109.183],[86.645,60.399],[101.178,63.555],[90.567,112.416],[97.817,114.018],[109.969,116.885],[122.29,119.432],[134.68,121.638],[147.13,123.501],[159.629,125.018],[172.167,126.189],[184.734,127.013],[197.11,127.481],[202.36,127.434],[202.36,77.298]],[[52.621,81.824],[53.021,80.857],[53.656,80.026],[54.485,79.389],[55.45,78.988],[56.485,78.852],[57.52,78.988],[58.485,79.389],[59.313,80.026],[59.949,80.857],[60.349,81.824],[60.485,82.861],[60.349,83.899],[59.949,84.866],[59.313,85.697],[58.485,86.334],[57.52,86.734],[56.485,86.871],[55.45,86.734],[54.485,86.334],[53.656,85.697],[53.021,84.866],[52.621,83.899],[52.485,82.861]],[[362.505,77.714],[363.333,78.351],[363.969,79.181],[364.369,80.148],[364.505,81.186],[364.369,82.224],[363.969,83.191],[363.333,84.021],[362.505,84.658],[361.54,85.059],[360.505,85.196],[359.47,85.059],[358.505,84.658],[357.677,84.021],[357.041,83.191],[356.641,82.224],[356.505,81.186],[356.641,80.148],[357.041,79.181],[357.677,78.351],[358.505,77.714],[359.47,77.313],[360.505,77.176],[361.54,77.313]]]};  // data/product_prmv9k00bcv5xi8.json parts[6], 3 casas
{ const rings = REAL.rings, sk = fromRings(rings), t = tessellate(sk), P0 = props(rings);
  assert.strictEqual(t.rings.length, rings.length, 'mesmo número de anéis'); assert.deepStrictEqual(t.errs, []);
  near(P0.A, REAL.A, 0.5, 'props = makeParts (fixture com 3 casas)'); near(props(t.rings).A, P0.A, 1e-6, 'área da peça real');
  near(props(t.rings).w, REAL.w, 1e-9); near(props(t.rings).h, REAL.h, 1e-9); assert.ok(checkContour(t.rings).ok, J(checkContour(t.rings).errs));
  console.log(`  peça real: ${rings.length} anéis, ${sk.ents.length} entidades, A ${props(t.rings).A.toFixed(1)} mm²`);
}
{ // pk volta como recurso pocket/blind
  const sq = [[0, 0], [300, 0], [300, 200], [0, 200]], pk = [{ r: [[50, 50], [150, 50], [150, 100], [50, 100]], d: 5, k: 'rebaixo' }, { r: [[200, 50], [210, 50], [210, 60], [200, 60]], d: 12, k: 'furo' }];
  const sk = fromRings([sq], pk), t = tessellate(sk);
  assert.strictEqual(t.rings.length, 1, 'perfil do rebaixo não vira recorte');
  assert.deepStrictEqual(t.pk.map(x => [x.k, x.d, Math.round(Math.abs(ringArea(x.r)))]), [['rebaixo', 5, 5000], ['furo', 12, 100]]);
  assert.deepStrictEqual(sk.feats.map(f => f.t), ['pocket', 'blind']);
}

// ---- geoHash
{ const r = tessellate(base()); const h = geoHash(r.rings, r.pk);
  assert.match(h, /^[0-9a-f]{32}$/); assert.strictEqual(geoHash(JSON.parse(J(r.rings)), []), h);
  assert.strictEqual(geoHash(r.rings.map(x => x.map(p => [p[0] + 1e-5, p[1]])), []), h, 'ruído abaixo de 0,001 mm');
  assert.notStrictEqual(geoHash(r.rings.map(x => x.map(p => [p[0] + 0.01, p[1]])), []), h);
  assert.notStrictEqual(geoHash(r.rings, [{ r: [[1, 1], [2, 1], [2, 2]], d: 5, k: 'rebaixo' }]), h);
}

// ---- recursos
const F = (sk, feats, vals) => { const s = structuredClone(sk); s.feats = feats; return applyFeatures(s, null, vals); };
const hole = d => Math.PI * d * d / 4;
{ const sk = base();
  const row = { id: 'f1', name: 'Furação em linha1', t: 'holeRow', on: true, p: { n: 'nFuros', pitch: '32', x: '37', y: '37', d: '5', depth: '12' }, ref: ['l1'] };
  let r = F(sk, [row], { f1: { n: 17 }, th: 18 }); assert.ok(r.ok, J(r.errs)); assert.strictEqual(r.pk.length, 17); assert.ok(r.pk.every(x => x.k === 'furo' && x.d === 12));
  near(Math.abs(ringArea(r.pk[16].r)), hole(5), hole(5) * 1e-3, 'Ø5'); near(r.pk[16].r.reduce((s, p) => s + p[0], 0) / r.pk[16].r.length, 37 + 16 * 32, 1e-6);
  r = F(sk, [row]); assert.ok(!r.ok && /nFuros/.test(r.errs[0].msg), 'expressão sem valor -> erro claro');
  r = F(sk, [{ ...row, p: { ...row.p, depth: '' } }], { f1: { n: 17 } }); assert.ok(r.ok); assert.strictEqual(r.rings.length, 18); near(A(r), A(tessellate(sk)) - 17 * hole(5), 17 * hole(5) * 1e-3);
  r = F(sk, [row], { f1: { n: 19 } }); assert.ok(!r.ok); assert.strictEqual(r.errs[0].msg, 'Furação em linha1: furo cego 19 (X 613 · Y 37) sai da peça');
  r = F(sk, [row], { f1: { n: 2, pitch: 4 } }); assert.match(r.errs[0].msg, /sobrepostos/);
  r = F(sk, [row], { f1: { n: 2.5 } }); assert.match(r.errs[0].msg, /inteira/);
  r = F(sk, [{ ...row, on: false }]); assert.ok(r.ok && !r.pk.length, 'suprimido não entra');
  r = F(sk, [row], { f1: { n: 3, depth: 18 }, th: 18 }); assert.strictEqual(r.rings.length, 4, 'profundidade ≥ espessura = passante');
  // rasgo (mockup: L/2 × esp+folga, área (l−w)·w + πw²/4)
  r = F(sk, [{ id: 'f2', name: 'Rasgo1', t: 'slot', p: { x: 300, y: 230, len: 300, w: 20 } }]); assert.ok(r.ok, J(r.errs));
  near(AREA0 - A(r), 280 * 20 + hole(20), (280 * 20 + hole(20)) * 1e-3, 'área do rasgo');
  assert.match(F(sk, [{ id: 'f2', name: 'Rasgo1', t: 'slot', p: { x: 300, y: 230, len: 20, w: 30 } }]).errs[0].msg, /menor que o comprimento/);
  assert.match(F(sk, [{ id: 'f2', name: 'Rasgo1', t: 'slot', p: { x: 300, y: 455, len: 100, w: 20 } }]).errs[0].msg, /sai da peça/);
  // furo, furação circular, furo cego, padrões, espelho
  r = F(sk, [{ id: 'f3', t: 'hole', p: { x: 100, y: 100, d: 8 } }, { id: 'f4', t: 'holeCirc', p: { n: 6, cx: 300, cy: 230, R: 50, d: 10 } },
    { id: 'f5', t: 'blind', p: { x: 500, y: 100, d: 35, depth: 13 } }, { id: 'f6', t: 'lpattern', p: { n: 3, dx: 40, dy: 0 }, ref: ['f3'] },
    { id: 'f7', t: 'cpattern', p: { n: 2, cx: 300, cy: 230 }, ref: ['f5'] }, { id: 'l10', t: 'line' }], { th: 18 });
  assert.ok(!r.ok && r.errs.length === 1 && /desconhecido/.test(r.errs[0].msg), 'tipo desconhecido vira erro, o resto passa');
  assert.strictEqual(r.rings.length, 1 + 1 + 6 + 2); assert.strictEqual(r.pk.length, 2); near(r.pk[1].r[0][0] + r.pk[0].r[0][0], 600, 1e-6, 'giro de 180° em torno do centro');
  const ax = structuredClone(sk); ax.ents.push(pt('p20', 300, 0), pt('p21', 300, 460), { id: 'l20', t: 'line', a: 'p20', b: 'p21', aux: true });
  r = F(ax, [{ id: 'f3', t: 'hole', p: { x: 100, y: 100, d: 8 } }, { id: 'f8', t: 'mirror', ref: ['l20', 'f3'] }]); assert.ok(r.ok, J(r.errs));
  assert.strictEqual(r.rings.length, 3); assert.ok(ringArea(r.rings[2]) < 0, 'furo espelhado continua horário');
  assert.match(F(sk, [{ id: 'f6', t: 'lpattern', p: { n: 3, dx: 40 }, ref: ['f3'] }]).errs[0].msg, /não existe|vem depois/);
  assert.match(F(sk, [{ id: 'f3', t: 'hole', p: { x: 100, y: 100, d: 8 } }, { id: 'f6', t: 'lpattern', p: { n: 2, dx: 5 }, ref: ['f3'] }]).errs[0].msg, /outro furo/);
  // rebaixo por perfil (entidades do perfil saem do contorno de corte)
  const pc = structuredClone(sk); pc.ents.push(pt('q1', 100, 300), pt('q2', 200, 300), pt('q3', 200, 350), pt('q4', 100, 350),
    { id: 'm1', t: 'line', a: 'q1', b: 'q2' }, { id: 'm2', t: 'line', a: 'q2', b: 'q3' }, { id: 'm3', t: 'line', a: 'q3', b: 'q4' }, { id: 'm4', t: 'line', a: 'q4', b: 'q1' });
  r = F(pc, [{ id: 'f9', name: 'Rebaixo1', t: 'pocket', p: { depth: 'prof' }, ref: ['m1', 'm2', 'm3', 'm4'] }], { f9: { depth: 6 }, th: 18 });
  assert.ok(r.ok, J(r.errs)); assert.strictEqual(r.rings.length, 1); assert.deepStrictEqual([r.pk[0].k, r.pk[0].d, Math.abs(ringArea(r.pk[0].r))], ['rebaixo', 6, 5000]);
  assert.match(F(pc, [{ id: 'f9', name: 'Rebaixo1', t: 'pocket', p: { depth: 18 }, ref: ['m1', 'm2', 'm3', 'm4'] }], { th: 18 }).errs[0].msg, /atravessa/);
  assert.match(F(pc, [{ id: 'f9', t: 'pocket', p: { depth: 5 }, ref: ['m1', 'm2', 'm3'] }]).errs.find(e => e.id === 'f9').msg, /fechado/);
  // arredondar / chanfrar / offset do contorno
  const sq = ok(ops.draw(newSketch(), { shape: 'rect', pts: [[0, 0], [400, 300]] })).sketch;
  r = F(sq, [{ id: 'f1', t: 'fillet', p: { r: 20 } }]); assert.ok(r.ok, J(r.errs)); near(A(r), 120000 - 4 * (400 - Math.PI * 100), 4, 'filete em todos os cantos');
  r = F(sq, [{ id: 'f1', t: 'fillet', p: { r: 20 }, ref: ['p1'] }]); near(A(r), 120000 - (400 - Math.PI * 100), 1, 'filete em um canto');
  assert.match(F(sq, [{ id: 'f1', t: 'fillet', p: { r: 200 } }]).errs[0].msg, /grande demais/);
  r = F(sq, [{ id: 'f1', t: 'chamfer', p: { d: 10, d2: 20 }, ref: ['p3'] }]); near(A(r), 120000 - 100, 1e-6, 'chanfro 10 × 20');
  r = F(sq, [{ id: 'f1', t: 'offset', p: { d: 5 } }]); near(A(r), 410 * 310, 1e-6, 'offset +5');
  r = F(sq, [{ id: 'f1', t: 'offset', p: { d: -200 } }]); assert.ok(!r.ok, 'offset que colapsa é recusado');
  r = F(sq, [{ id: 'f1', t: 'offset', p: { d: -160 } }]); assert.match(r.errs[0].msg, /desaparecer/, 'retângulo invertido (sem cruzar) é recusado');
  const vn = fromRings([[[0, 0], [100, 0], [100, 100], [60, 100], [50, 10], [40, 100], [0, 100]]]);   // entalhe em V de 12,7°: por dentro vale a esquadria
  r = F(vn, [{ id: 'f1', t: 'offset', p: { d: 3 } }]); assert.ok(r.ok, J(r.errs)); assert.strictEqual(r.rings[0].length, 7, 'canto côncavo agudo sem chanfro falso');
}

// ---- operações
{ // desenho: cada forma do mockup fecha contorno válido
  for (const [shape, pts, area] of [['rect', [[0, 0], [100, 50]], 5000], ['rectc', [[0, 0], [50, 25]], 5000], ['rect3', [[0, 0], [100, 0], [30, 50]], 5000],
    ['para', [[0, 0], [100, 0], [130, 50]], 5000], ['circle3', [[10, 0], [0, 10], [-10, 0]], 100 * Math.PI], ['slot', [[0, 0], [100, 0], [100, 10]], 100 * 20 + 100 * Math.PI],
    ['slotc', [[50, 0], [100, 0], [100, 10]], 100 * 20 + 100 * Math.PI], ['slotarc', [[100, 0], [-100, 0], [0, 100], [0, 110]], Math.PI * 100 * 20 + 100 * Math.PI]]) {
    const r = run('draw', newSketch(), { shape, pts }); ok(r); const t = tessellate(r.sketch);
    assert.ok(checkContour(t.rings).ok && t.rings.length === 1, shape + ' ' + J(t.errs)); near(A(t), area, area * 1e-3, shape);
  }
  let r = ok(ops.draw(newSketch(), { shape: 'line', pts: [[0, 0], [100, 0]] }));
  r = ok(run('draw', r.sketch, { shape: 'arct', tan: 'l1', pts: ['p2', [100, 100]] })); const ar = shape(r.sketch, null, r.created[0]);
  near(ar.r, 50, 1e-9, 'arco tangente'); assert.ok(r.sketch.cons.some(k => k.t === 'tangent'));
  { // arco tangente partindo do fim de um arco (anti-horário gravado) e do início (sentido inverso)
    const q = ok(ops.draw(newSketch(), { kind: 'arc', pts: [[0, 0], [10, 0], [0, 10]] })).sketch;          // a1: centro p1, de (10,0) a (0,10)
    let w = ok(run('draw', q, { kind: 'arct', tan: 'a1', pts: ['p3', [-10, 20]] })), x = shape(w.sketch, null, w.created[0]);
    assert.ok(w.sketch.cons.some(k => k.t === 'tangent' && k.e[0] === 'a1' && k.e[1] === w.created[0]));
    // direção de saída do arco novo no ponto de partida: anti-horário de a para b
    const out = (sk, id, pid) => { const e = ent(sk, id), C = shape(sk, null, e.c).p, p = shape(sk, null, pid).p, r = [p[0] - C[0], p[1] - C[1]], l = Math.hypot(...r), sg = e.a === pid ? 1 : -1; return [-r[1] / l * sg, r[0] / l * sg]; };
    near(x.c[0], 0, 1e-9, 'centro na reta do raio em (0,10)'); near(dist2(x.c, [0, 10]), x.r, 1e-9);
    let o = out(w.sketch, w.created[0], 'p3'); near(o[0], -1, 1e-9, 'fim do arco: segue para -X'); near(o[1], 0, 1e-9);
    w = ok(run('draw', q, { kind: 'arct', tan: 'a1', pts: ['p2', [20, -10]] })); o = out(w.sketch, w.created[0], 'p2');
    near(o[0], 0, 1e-9); near(o[1], -1, 1e-9, 'início do arco: sai para -Y (inverso do anti-horário)');
  }
  { const w = ok(run('draw', newSketch(), { kind: 'linemid', pts: [[50, 20], [80, 60]] })), l = shape(w.sketch, null, w.created[0]);
    assert.deepStrictEqual(l.a, [20, -20]); assert.deepStrictEqual(l.b, [80, 60]); const k = w.sketch.cons.find(k => k.t === 'midpoint');
    assert.ok(k && k.e[1] === w.created[0] && J(shape(w.sketch, null, k.e[0]).p) === J([50, 20]), 'relação midpoint'); }
  r = ok(run('draw', newSketch(), { shape: 'arc3', pts: [[10, 0], [-10, 0], [0, -10]] })); near(shape(r.sketch, null, r.created[0]).sw, Math.PI, 1e-9);
  assert.ok(ops.draw(newSketch(), { shape: 'arc3', pts: [[0, 0], [1, 0], [2, 0]] }).err);
}
{ // aparar
  const sk = base(); sk.ents.push(pt('p30', 300, -50), pt('p31', 300, 100), { id: 'l30', t: 'line', a: 'p30', b: 'p31' });
  let r = ok(run('trim', sk, { id: 'l30', at: [300, -20] })); assert.deepStrictEqual(shape(r.sketch, null, 'l30').a, [300, 0]); assert.ok(r.sketch.cons.some(k => k.t === 'pointOn' && k.e[1] === 'l1'));
  r = ok(run('trim', sk, { id: 'l1', at: [450, 0] })); assert.deepStrictEqual([shape(r.sketch, null, 'l1').b], [[300, 0]]);
  assert.ok(!r.dropped.dims.includes('d1'), 'hdist p1–p2 continua valendo'); assert.ok(ent(r.sketch, 'p2'), 'p2 ainda usado por l2');
  r = ok(run('trim', sk, { id: 'l1', at: [100, 0] })); assert.ok(!r.dropped.cons.includes('k2') && !r.dropped.cons.includes('k1'));
  const sk2 = structuredClone(sk); sk2.ents.push(pt('p32', 0, 50), pt('p33', 600, 50), { id: 'l31', t: 'line', a: 'p32', b: 'p33' });
  r = ok(run('trim', sk2, { id: 'l31', at: [100, 50] })); assert.strictEqual(r.sketch.ents.filter(e => e.t === 'line').length, sk2.ents.filter(e => e.t === 'line').length + 1, 'trecho do meio vira duas linhas');
  assert.ok(r.sketch.cons.some(k => k.t === 'collinear'));
  r = ok(run('trim', base(), { id: 'l9', at: [10, 10] })); assert.ok(!ent(r.sketch, 'l9'), 'sem interseção: apaga');
  const ci = ok(ops.draw(sk, { shape: 'circle', pts: [[300, 0], [300, 30]] })).sketch, cid = ci.ents[ci.ents.length - 1].id;
  r = ok(run('trim', ci, { id: cid, at: [285, -26] })); assert.strictEqual(ent(r.sketch, cid).t, 'arc'); near(shape(r.sketch, null, cid).sw, 1.5 * Math.PI, 1e-9, 'círculo aparado vira arco (corte em 4 pontos)');
  // aparar o arco do canto
  r = ok(run('trim', sk2, { id: 'l2', at: [600, 10] })); assert.deepStrictEqual(shape(r.sketch, null, 'l2').a, [600, 50]); assert.ok(r.dropped.dims.includes('d2'), 'cota de comprimento deixou de valer');
}
{ // aparar inteligente: o traço remove cada trecho cruzado
  const sk = base(); sk.ents.push(pt('p30', 300, -50), pt('p31', 300, 100), { id: 'l30', t: 'line', a: 'p30', b: 'p31' }, pt('p40', 100, 200), pt('p41', 150, 250), { id: 'l40', t: 'line', a: 'p40', b: 'p41' });
  let r = ok(run('smartTrim', sk, { path: [[290, -20], [310, -20]] })); assert.deepStrictEqual(shape(r.sketch, null, 'l30').a, [300, 0], 'ponta solta some');
  assert.ok(Array.isArray(r.created) && r.dropped && r.sketch.cons.some(k => k.t === 'pointOn' && k.e[1] === 'l1'));
  r = ok(run('smartTrim', sk, { path: [[290, -20], [310, -20], [450, -10], [450, 10], [100, 240], [150, 200]] }));
  assert.deepStrictEqual(shape(r.sketch, null, 'l30').a, [300, 0]); assert.deepStrictEqual(shape(r.sketch, null, 'l1').b, [300, 0], 'trecho de l1 até a próxima interseção');
  assert.ok(!ent(r.sketch, 'l40'), 'linha sem interseção cruzada some inteira'); assert.ok(!r.dropped.dims.includes('d1'), 'hdist p1–p2 segue valendo');
  assert.match(ops.smartTrim(sk, { path: [[1000, 1000], [1100, 1000]] }).err, /não cruza/);
  assert.ok(ops.smartTrim(sk, { path: [[0, 0]] }).err);
}
{ // aparar inteligente em círculo, arco e sobre nó existente
  const sk = base(); sk.ents.push(pt('pc', 300, 0), { id: 'cc', t: 'circle', c: 'pc', r: 30 });
  let r = ok(run('smartTrim', sk, { path: [[300, -20], [300, -40]] })), s = shape(r.sketch, null, 'cc');
  assert.strictEqual(ent(r.sketch, 'cc').t, 'arc', 'círculo cortado vira arco'); assert.deepStrictEqual(s.c, [300, 0]); near(s.r, 30, 1e-9); near(s.sw, Math.PI, 1e-9);
  near(s.pa[0], 330, 1e-9); near(s.pa[1], 0, 1e-9);
  const ak = base(); ak.ents.push(pt('pd', 620, 480), { id: 'ld', t: 'line', a: 'p5', b: 'pd' });
  r = ok(run('smartTrim', ak, { path: [[590, 430], [610, 440]] })); s = shape(r.sketch, null, 'a1');
  assert.strictEqual(ent(r.sketch, 'a1').c, 'p5', 'mesmo centro'); near(s.r, 40, 1e-9); near(s.sw, Math.PI / 4, 1e-9, 'sobra 45°–90°');
  near(Math.atan2(s.pa[1] - 420, s.pa[0] - 560), Math.PI / 4, 1e-9, 'anti-horário de a (45°) para b (90°)'); assert.strictEqual(ent(r.sketch, 'a1').b, 'p4');
  const nk = base(); nk.ents.push(pt('p30', 300, -50), pt('p31', 300, 100), { id: 'l30', t: 'line', a: 'p30', b: 'p31' });
  assert.match(ops.smartTrim(nk, { path: [[290, -10], [310, 10]] }).err, /não cruza/, 'passar só sobre o nó não apara');
  const path = [[290, -10], [310, 10], [310, -20], [290, -20]], rev = { ...nk, ents: nk.ents.slice().reverse() };
  const r1 = ok(run('smartTrim', nk, { path })), r2 = ok(run('smartTrim', rev, { path }));
  for (const R of [r1, r2]) { assert.deepStrictEqual(shape(R.sketch, null, 'l1').b, [300, 0]); assert.deepStrictEqual(shape(R.sketch, null, 'l30').a, [300, 0]); }
  const geo_ = R => R.sketch.ents.filter(e => e.t !== 'pt').map(e => { const q = shape(R.sketch, null, e.id); return e.id + J(q.a || q.pa) + J(q.b || q.pb); }).sort();
  assert.deepStrictEqual(geo_(r1), geo_(r2), 'independe da ordem das entidades');
}
{ // estender
  const sk = base(); sk.ents = sk.ents.filter(e => e.id !== 'l9'); sk.ents.push(pt('p30', 300, 100), pt('p31', 300, 200), { id: 'l30', t: 'line', a: 'p30', b: 'p31' });
  let r = ok(run('extend', sk, { id: 'l30', at: [300, 190] })); assert.deepStrictEqual(shape(r.sketch, null, 'l30').b, [300, 460]);
  r = ok(run('extend', sk, { id: 'l30', at: [300, 110] })); assert.deepStrictEqual(shape(r.sketch, null, 'l30').a, [300, 0]);
  assert.ok(ops.extend(base(), { id: 'l1', end: 'b' }).err, 'nada no caminho');
}
{ // offset de entidades
  const sq = ok(ops.draw(newSketch(), { shape: 'rect', pts: [[0, 0], [100, 50]] })).sketch, ids = sq.ents.filter(e => e.t === 'line').map(e => e.id);
  let r = ok(run('offset', sq, { ids, d: 10 })); let t = tessellate(r.sketch); assert.strictEqual(t.rings.length, 2); near(Math.abs(ringArea(t.rings[0])), 120 * 70, 1e-6, 'offset para fora');
  r = ok(run('offset', sq, { ids, d: 10, side: [50, 25] })); t = tessellate(r.sketch); near(Math.abs(ringArea(t.rings[1])), 80 * 30, 1e-6, 'offset para dentro (lado)');
  const b = base(); r = ok(run('offset', b, { ids: ['l1', 'l2', 'a1', 'l3', 'l4'], d: 5 })); t = tessellate(r.sketch);
  near(Math.abs(ringArea(t.rings[0])), 610 * 470 - (45 * 45 - Math.PI * 45 * 45 / 4), 5, 'offset com arco concêntrico');
  assert.ok(r.sketch.ents.some(e => e.t === 'arc' && e.c === 'p5' && e.id !== 'a1'), 'arco novo concêntrico (mesmo centro)');
  assert.ok(ops.offset(b, { ids: ['a1'], d: 50 }).err, 'raio negativo recusado');
  // distância exata: linhas a d da original, arco com r ± d e o mesmo centro
  for (const d of [5, -5]) { r = ok(ops.offset(b, { ids: ['l1', 'l2', 'a1', 'l3', 'l4'], d })); const S = r.created.filter(id => !/^p/.test(id)).map(id => shape(r.sketch, null, id));
    near(S[0].a[1], -d, 1e-9, 'l1 a d'); near(S[1].a[0], 600 + d, 1e-9, 'l2 a d'); assert.deepStrictEqual(S[2].c, [560, 420]); near(S[2].r, 40 + d, 1e-9, 'arco r±d'); near(S[4].a[0], -d, 1e-9, 'l4 a d'); }
  r = ok(ops.offset(b, { ids: ['l1', 'l2'], d: 7 })); near(shape(r.sketch, null, r.created.find(id => /^l/.test(id))).a[1], 7, 1e-9, 'cadeia aberta à esquerda');
  assert.match(ops.offset(sq, { ids, d: -30 }).err, /grande demais/, 'retângulo que inverteria é recusado');
  assert.match(ops.offset(b, { ids: ['l1', 'l2'], d: 700 }).err, /grande demais/, 'cadeia aberta que inverteria é recusada');
  const c = ok(ops.draw(newSketch(), { shape: 'circle', pts: [[0, 0], [10, 0]] })).sketch; r = ok(run('offset', c, { ids: ['c1'], d: 3 })); assert.strictEqual(r.sketch.ents.find(e => e.id === r.created[0]).r, 13);
}
{ // filete e chanfro de esboço
  const sq = ok(ops.draw(newSketch(), { shape: 'rect', pts: [[0, 0], [100, 50]] })).sketch; sq.dims = [{ id: 'd1', t: 'len', e: ['l1'], expr: '100', driven: false }, { id: 'd2', t: 'len', e: ['l3'], expr: '100', driven: false }];
  let r = ok(run('fillet', sq, { pt: 'p2', r: 10 })); let t = tessellate(r.sketch); near(A(t), 5000 - (100 - Math.PI * 25), 0.1, 'filete (polígono inscrito)');
  assert.ok(!ent(r.sketch, 'p2'), 'canto apagado'); assert.strictEqual(r.sketch.cons.filter(k => k.t === 'tangent').length, 2);
  assert.deepStrictEqual(r.dropped.dims, ['d1'], 'só a cota da linha encurtada sai'); assert.ok(ent(r.sketch, 'l1') && ent(r.sketch, 'l2'), 'ids mantidos');
  assert.match(ops.fillet(sq, { pt: 'p2', r: 60 }).err, /grande demais/);
  r = ok(run('chamfer', sq, { at: [1, 1], d: 10 })); t = tessellate(r.sketch); near(A(t), 5000 - 50, 1e-6, 'chanfro');
  assert.ok(ops.chamfer(sq, { pt: 'p1', d: 60 }).err);
}
{ // espelho, padrões, mover/copiar/girar/escalar/esticar
  const sk = base(); sk.ents.push(pt('p20', 0, -10), pt('p21', 0, 500), { id: 'ax', t: 'line', a: 'p20', b: 'p21', aux: true });
  let r = ok(run('mirror', sk, { ids: ['l1', 'l2', 'a1', 'l3', 'l4'], axis: 'ax' })); const t = tessellate(r.sketch);
  assert.strictEqual(t.rings.length, 0, 'l4 sobre o eixo vira nó de 3 linhas'); assert.ok(r.sketch.cons.some(k => k.t === 'symmetric'));
  r = ok(run('mirror', sk, { ids: ['l1', 'l2', 'a1', 'l3'], axis: 'ax' }));
  const t2 = tessellate({ ...r.sketch, ents: r.sketch.ents.filter(e => e.id !== 'l4') }); assert.strictEqual(t2.rings.length, 1); near(A(t2), 2 * AT0, 1e-6, 'espelho fecha o contorno duplo');
  r = ok(run('lpattern', sk, { ids: ['l9'], n: 4, dx: 10, dy: 0 })); assert.strictEqual(r.sketch.ents.filter(e => e.t === 'line' && e.aux).length, 5);
  r = ok(run('cpattern', sk, { ids: ['a1'], n: 4, cx: 300, cy: 230 })); assert.strictEqual(r.sketch.ents.filter(e => e.t === 'arc').length, 4);
  assert.ok(ops.lpattern(sk, { ids: ['l1'], n: 501, dx: 1 }).err);
  r = ok(run('move', sk, { ids: ['l9'], dx: 10, dy: 5 })); assert.deepStrictEqual(shape(r.sketch, null, 'p1').p, [0, 0], 'vizinho não arrasta'); assert.deepStrictEqual(shape(r.sketch, null, 'l9').a, [10, 5]);
  r = ok(run('move', sk, { ids: ['l1', 'l2', 'a1', 'l3', 'l4', 'l9'], dx: 10, dy: 0 })); assert.ok(r.dropped.cons.includes('k2'), 'fixo quebrado'); assert.ok(!r.dropped.dims.length, 'cotas internas intactas');
  r = ok(run('copy', sk, { ids: ['l1'], dx: 0, dy: 10 })); assert.strictEqual(r.created.length, 3);
  r = ok(run('rotate', sk, { ids: ['l1', 'l2', 'a1', 'l3', 'l4'], cx: 0, cy: 0, ang: 30 })); assert.ok(r.dropped.cons.includes('k1'), 'horizontal deixou de valer'); assert.ok(r.sketch.cons.some(k => k.id === 'k3'), 'tangente continua');
  near(A(tessellate(r.sketch)), AT0, 1e-6, 'giro preserva área');
  r = ok(run('scale', sk, { ids: ['l1', 'l2', 'a1', 'l3', 'l4'], cx: 0, cy: 0, k: 2 })); near(A(tessellate(r.sketch)), 4 * AT0, 1); assert.deepStrictEqual(r.dropped.dims.sort(), ['d1', 'd2', 'd3']);
  r = ok(run('stretch', sk, { box: [550, -1, 700, 500], dx: 100, dy: 0 })); near(A(tessellate(r.sketch)), AT0 + 46000, 1e-6, 'esticar'); assert.ok(r.dropped.dims.includes('d1') && !r.dropped.dims.includes('d3'));
  assert.ok(ops.stretch(sk, { box: [1000, 1000, 1100, 1100], dx: 1 }).err);
}
{ // converter, dividir, nós, linha <-> arco
  let r = ok(run('convert', newSketch(), { rings: [[[0, 0], [10, 0], [20, 0], [20, 10], [0, 10]]] })); assert.strictEqual(r.sketch.ents.filter(e => e.t === 'line').length, 4, 'colinear some');
  r = ok(run('convert', base(), { ids: ['l9'] })); assert.ok(!ent(r.sketch, 'l9').aux, 'construção alterna');
  const sk = base();
  r = ok(run('split', sk, { id: 'l1', at: [200, 3] })); assert.strictEqual(r.sketch.ents.filter(e => e.t === 'line').length, 6); near(A(tessellate(r.sketch)), AT0, 1e-6);
  const nid = r.created[0]; const r2 = ok(run('deleteNode', r.sketch, { pt: nid })); assert.ok(!ent(r2.sketch, nid)); assert.deepStrictEqual(shape(r2.sketch, null, 'l1').b, [600, 0]);
  r = ok(run('insertNode', sk, { id: 'a1', at: [590, 450] })); assert.strictEqual(r.sketch.ents.filter(e => e.t === 'arc').length, 2); near(A(tessellate(r.sketch)), AT0, 0.5);
  const r3 = ok(run('deleteNode', r.sketch, { pt: r.created[0] })); assert.strictEqual(r3.sketch.ents.filter(e => e.t === 'arc').length, 1);
  assert.ok(ops.split(sk, { id: 'l1', at: [0, 0] }).err, 'na extremidade');
  assert.match(ops.deleteNode(sk, { pt: 'p1' }).err, /exatamente duas/, 'p1 une três entidades');
  r = ok(run('lineToArc', sk, { id: 'l4', h: 50 })); assert.strictEqual(ent(r.sketch, 'l4').t, 'arc'); near(A(tessellate(r.sketch)), AT0 - segArea(230, 50), 20, 'linha vira arco (flecha à esquerda de p6→p1 = para dentro)');
  const r4 = ok(run('arcToLine', r.sketch, { id: 'l4' })); assert.strictEqual(ent(r4.sketch, 'l4').t, 'line'); near(A(tessellate(r4.sketch)), AT0, 1e-6);
  r = ok(run('arcToLine', sk, { id: 'a1' })); assert.ok(r.dropped.dims.includes('d3') && r.dropped.cons.includes('k3'), 'raio e tangente saem'); assert.ok(!ent(r.sketch, 'p5'), 'centro some');
}
function dist2(p, q) { return Math.hypot(p[0] - q[0], p[1] - q[1]); }
function segArea(half, h) { const R = (half * half + h * h) / (2 * h), th = 2 * Math.asin(half / R); return R * R / 2 * (th - Math.sin(th)); }

// ---- solved é usado pelas ops
{ const r = ok(ops.move(base(), { ids: ['l9'], dx: 0, dy: 0, solved: { ents: [{ id: 'p4', x: 561, y: 460 }] } })); assert.strictEqual(ent(r.sketch, 'p4').x, 561); }

// ---- snaps, inferência, medida
{ const sk = base();
  const s = snapCandidates(sk, null, [301, 2], { r: 10, grid: 10 }); assert.deepStrictEqual([s[0].kind, s[0].x, s[0].y], ['mid', 300, 0]); assert.strictEqual(s[s.length - 1].kind, 'grid');
  assert.strictEqual(snapCandidates(sk, null, [598, 3])[0].kind, 'end');
  assert.ok(snapCandidates(sk, null, [560, 421]).some(c => c.kind === 'center' && c.id === 'a1'));
  assert.ok(snapCandidates(sk, null, [575, 455], { kinds: ['tan'], r: 10, from: [700, 420] }).some(c => c.kind === 'tan'));
  const sk2 = structuredClone(sk); sk2.ents.push(pt('p30', 300, -50), pt('p31', 300, 100), { id: 'l30', t: 'line', a: 'p30', b: 'p31' });
  assert.ok(snapCandidates(sk2, null, [302, 1]).some(c => c.kind === 'int' && c.x === 300 && c.y === 0));
  let inf = infer(sk, null, [100, 100], [200, 101]); assert.ok(inf.some(x => x.t === 'horizontal' && x.p[1] === 100)); assert.ok(!inf.some(x => x.t === 'parallel'));
  inf = infer(sk, null, [100, 100], [599, 2]); assert.ok(inf.some(x => x.t === 'coincident' && x.id === 'p2' && x.end === 'b'));
  inf = infer(sk, null, [600, 420], [601, 520]); assert.ok(inf.some(x => x.t === 'vertical'));
  inf = infer(sk, null, [560, 460], [400, 462]); assert.ok(inf.some(x => x.t === 'tangent' && x.id === 'a1'));
  inf = infer(sk, null, [100, 100], [300, 2]); assert.ok(inf.some(x => x.t === 'pointOn' && x.id === 'l1' && x.p[1] === 0));
  inf = infer(sk, null, [50, 50], [150, 126.6]); assert.ok(inf.some(x => x.t === 'parallel' && x.id === 'l9'));
  inf = infer(sk, null, [200, 200], [210, 100]); assert.ok(!inf.some(x => x.t === 'pointOn'));
  const m = measure(shape(sk, null, 'l1'), shape(sk, null, 'l3')); near(m.ang, 0, 1e-9); near(m.dl, 460, 1e-9);
  near(measure([0, 0], [3, 4]).d, 5, 1e-12); near(measure(shape(sk, null, 'a1'), [700, 420]).d, 100, 1e-9);
  near(measure(shape(sk, null, 'l1')).len, 600, 0); near(measure(shape(sk, null, 'a1')).len, 20 * Math.PI, 1e-9);
  near(measure(shape(sk, null, 'l9'), shape(sk, null, 'l1')).d, 0, 0);
  const P = props(tessellate(sk).rings); near(P.w, 600, 1e-9); near(P.h, 460, 1e-9); near(P.perim, 600 + 420 + 560 + 460 + 20 * Math.PI, 0.05); assert.strictEqual(P.holes, 0);
}

// ---- ids estáveis e determinísticos
{ const a = ops.copy(base(), { ids: ['l1'], dx: 0, dy: 5 }), b = ops.copy(base(), { ids: ['l1'], dx: 0, dy: 5 });
  assert.deepStrictEqual(a.created, b.created); assert.deepStrictEqual(a.created, ['p7', 'p8', 'l10']);
  assert.ok(a.created.every(id => !base().ents.some(e => e.id === id)), 'ids novos não colidem');
  assert.ok(base().ents.every(e => a.sketch.ents.some(x => x.id === e.id)), 'ids existentes preservados');
}
// ---- DXF de desenho: reparse próprio + parseDXF/makeParts do app.js (só geometria)
{ const sk = base(); sk.ents.push(pt('h1', 100, 300), { id: 'c1', t: 'circle', c: 'h1', r: 10 },
    pt('q1', 300, 300), pt('q2', 400, 300), pt('q3', 400, 350), pt('q4', 300, 350),
    { id: 'm1', t: 'line', a: 'q1', b: 'q2' }, { id: 'm2', t: 'line', a: 'q2', b: 'q3' }, { id: 'm3', t: 'line', a: 'q3', b: 'q4' }, { id: 'm4', t: 'line', a: 'q4', b: 'q1' });
  sk.feats = [{ id: 'f1', name: 'Furação em linha1', t: 'holeRow', p: { n: 'nF', pitch: 32, x: 37, y: 37, d: 5 }, ref: ['l1'] },
    { id: 'f2', t: 'slot', p: { x: 300, y: 150, len: 100, w: 20 } }, { id: 'f3', t: 'pocket', p: { depth: 6 }, ref: ['m1', 'm2', 'm3', 'm4'] },
    { id: 'f4', t: 'blind', p: { x: 500, y: 100, d: 35, depth: 12 } }];
  const dims = [{ id: 'd1', name: 'D1', t: 'hdist', e: ['p1', 'p2'], at: [300, -40] }, { id: 'd3', t: 'radius', e: ['a1'], at: [620, 480] },
    { id: 'd4', t: 'diameter', e: ['c1'] }, { id: 'd5', t: 'angle', e: ['l1', 'l4'], at: [30, 30] }, { id: 'd6', t: 'len', e: ['l2'], txt: 'P - r' },
    { id: 'd7', t: 'vdist', e: ['p1', 'p6'], at: [-40, 230] }, { id: 'd8', t: 'dist', e: ['h1', 'p1'] }];
  const before = J(sk), dxf = G.drawingDXF(sk, null, { dims, rels: true, vals: { f1: { n: 3 }, th: 18 } });
  assert.strictEqual(J(sk), before, 'drawingDXF mutou a entrada');
  const L = dxf.split('\n'), ents = []; let sec = null, blk = false, cur = null;
  for (let i = 0; i + 1 < L.length; i += 2) { const c = +L[i], v = L[i + 1];
    if (c === 0) { if (v === 'SECTION') { sec = L[i + 3]; continue; } if (v === 'BLOCK') { blk = true; cur = null; continue; } if (v === 'ENDBLK') { blk = false; cur = null; continue; }
      cur = (sec === 'ENTITIES' || (sec === 'BLOCKS' && blk)) && !['ENDSEC', 'EOF', 'SEQEND', 'VERTEX'].includes(v) ? { t: v, blk, g: {} } : null; if (cur) ents.push(cur); continue; }
    if (cur && !(c in cur.g)) cur.g[c] = v; }
  const cnt = {}; for (const e of ents) { const k = e.g[8] + ':' + e.t; cnt[k] = (cnt[k] || 0) + 1; }
  assert.deepStrictEqual(cnt, { 'CONTORNO:LINE': 4, 'CONTORNO:ARC': 1, 'CONTORNO:CIRCLE': 1, 'RECURSOS:CIRCLE': 3, 'RECURSOS:POLYLINE': 1,
    'REBAIXO_6:POLYLINE': 1, 'FURO_12:CIRCLE': 1, 'CONSTRUCAO:LINE': 1, 'COTAS:LINE': cnt['COTAS:LINE'], 'COTAS:SOLID': cnt['COTAS:SOLID'], 'COTAS:ARC': 1,
    'COTAS:TEXT': 7, 'RESTRICOES:TEXT': 3, 'COTAS:INSERT': 1 }, J(cnt));
  assert.ok(cnt['COTAS:LINE'] >= 10 && cnt['COTAS:SOLID'] >= 8, 'linhas de cota e setas');
  assert.ok(ents.filter(e => e.blk).every(e => ['COTAS', 'CONSTRUCAO', 'RESTRICOES'].includes(e.g[8])) && ents.filter(e => !e.blk).every(e => !['CONSTRUCAO', 'RESTRICOES'].includes(e.g[8])));
  const arc = ents.find(e => e.t === 'ARC' && e.g[8] === 'CONTORNO'); assert.deepStrictEqual([arc.g[10], arc.g[20], arc.g[40], arc.g[50], arc.g[51]], ['560', '420', '40', '0', '90']);
  assert.deepStrictEqual(ents.filter(e => e.g[8] === 'RECURSOS' && e.t === 'CIRCLE').map(e => [e.g[10], e.g[20], e.g[40]]), [['37', '37', '2.5'], ['69', '37', '2.5'], ['101', '37', '2.5']]);
  assert.deepStrictEqual(ents.filter(e => e.g[8] === 'COTAS' && e.t === 'TEXT').map(e => e.g[1]), ['600', 'R40', '%%c20', '90%%d', 'P - r', '460', '316,23']);
  assert.ok(/\n\$ACADVER\n1\nAC1009\n/.test(dxf) && /\n\$INSUNITS\n70\n4\n/.test(dxf));
  const inj = G.drawingDXF(sk, null, { dims: [{ id: 'x', t: 'len', e: ['l1'], txt: 'a\n0\nLINE' }] }); assert.ok(inj.includes('\na 0 LINE\n'), 'texto não injeta grupos');
  // parseDXF do app.js: só a geometria vira peça (cotas/construção ficam no bloco)
  const app = fs.readFileSync(__dirname + '/../app.js', 'utf8'), src = app.slice(app.indexOf('const area='), app.indexOf('function addParts'));
  const { parseDXF, chain, makeParts } = new Function(src + '\nreturn {parseDXF, chain, makeParts};')();
  const pr = parseDXF(dxf, 'auto'), ch = chain(pr.segs, 0.01), parts = makeParts([...ch.loops, ...pr.closed], 'x');
  assert.strictEqual(pr.unitKnown, true); assert.strictEqual(pr.skipped, 0); assert.deepStrictEqual(pr.geo, { INSERT: 1 }); assert.strictEqual(ch.open, 0);
  assert.deepStrictEqual(Object.keys(pr.lay).sort(), ['CONTORNO', 'FURO_12', 'REBAIXO_6', 'RECURSOS']);
  assert.strictEqual(parts.length, 1); assert.strictEqual(parts[0].holes, 5); assert.deepStrictEqual(parts[0].pk.map(x => [x.k, x.d]), [['rebaixo', 6], ['furo', 12]]);
  const F = applyFeatures(sk, null, { f1: { n: 3 }, th: 18 }); near(parts[0].A, A(F), 2, 'área lida = área do editor (arcos do app em 5°)');
  // contorno com filete sai tessellado em CONTORNO e o esboço original vai para a construção
  const fz = structuredClone(sk); fz.feats.push({ id: 'f5', t: 'fillet', p: { r: 5 }, ref: ['p1'] });
  const d2 = G.drawingDXF(fz, null, { vals: { f1: { n: 3 }, th: 18 } }), p2 = parseDXF(d2, 'auto'), m2 = makeParts([...chain(p2.segs, 0.01).loops, ...p2.closed], 'x');
  assert.strictEqual(m2.length, 1); assert.strictEqual(m2[0].holes, 5); near(m2[0].A, A(applyFeatures(fz, null, { f1: { n: 3 }, th: 18 })), 1e-3, 'contorno com filete (coordenadas a 1e-6)');
  console.log('  DXF de desenho: ' + Object.entries(cnt).map(([k, v]) => k + ' ' + v).join(', '));
}
{ // ajuste de arco, cadeia, reduzir nós
  const ring = [[0, 0], [200, 0], [200, 60]]; for (let k = 1; k < 12; k++) { const t = k / 12 * Math.PI / 2; ring.push([160 + 40 * Math.cos(t), 60 + 40 * Math.sin(t)]); } ring.push([160, 100], [0, 100]);
  const sk = fromRings([ring]), L = sk.ents.filter(e => e.t === 'line').map(e => e.id), arcL = L.slice(2, 14);
  sk.dims = [{ id: 'd1', t: 'len', e: [L[0]], expr: '200', driven: false }]; sk.cons = [{ id: 'k1', t: 'horizontal', e: [L[0]] }];
  assert.deepStrictEqual(G.chainOf(sk, null, L[7], { tangent: true }).sort(), arcL.slice().sort(), 'cadeia tangente para nos cantos e não escorre para as retas');
  assert.strictEqual(G.chainOf(sk, null, L[7]).length, L.length, 'cadeia inteira');
  let r = ok(run('fitArc', sk, { ids: arcL })), arc = r.sketch.ents.find(e => e.t === 'arc'), s = shape(r.sketch, null, arc.id);
  near(s.c[0], 160, 0.05, 'centro x'); near(s.c[1], 60, 0.05, 'centro y'); near(s.r, 40, 0.05, 'raio'); near(s.sw, Math.PI / 2, 1e-6, 'varredura 90°');
  assert.strictEqual(r.sketch.ents.filter(e => e.t === 'line').length, 4, '12 segmentos viram 1 arco');
  assert.strictEqual(r.sketch.cons.filter(k => k.t === 'tangent').length, 2, 'tangente às duas vizinhas');
  assert.ok(r.sketch.dims.some(d => d.id === 'd1') && r.sketch.cons.some(k => k.id === 'k1'), 'cota e relação que continuam valendo ficam');
  const noisy = fromRings([ring.map((p, i) => i === 8 ? [p[0] + 0.3, p[1] + 0.3] : p)]);
  assert.match(ops.fitArc(noisy, { ids: arcL }).err, /passa da tolerância de 0,1/, 'desvio acima da tolerância recusado'); ok(ops.fitArc(noisy, { ids: arcL, tol: 0.5 }));
  assert.match(ops.fitArc(sk, { ids: [arcL[0], arcL[1], arcL[3]] }).err, /cadeia contínua/, 'segmentos soltos recusados');
  assert.match(ops.fitArc(sk, { ids: [L[0], L[1]] }).err, /três segmentos/, 'canto reto de 2 linhas não vira arco');
  assert.match(ops.fitArc(sk, { ids: L.slice(0, 3) }).err, /Canto de 90°/, 'canto vivo dentro da cadeia não vira arco');
  { const r6 = [[0, 0], [600, 0], [600, 400]]; for (let k = 1; k < 12; k++) { const t = k / 12 * Math.PI / 2; r6.push([540 + 60 * Math.cos(t), 400 + 60 * Math.sin(t)]); } r6.push([540, 460], [0, 460]);
    const s6 = fromRings([r6]), a6 = ok(ops.fitArc(s6, { ids: s6.ents.filter(e => e.t === 'line').slice(2, 14).map(e => e.id) })), sh = shape(a6.sketch, null, a6.created[0]);
    near(sh.r, 60, 0.05, 'R60 em 12 segmentos (flecha 0,128 > tol) converte com tol padrão'); near(sh.c[0], 540, 0.05); near(sh.c[1], 400, 0.05); }
  const circ = []; for (let k = 0; k < 360; k++) { const t = k / 360 * 2 * Math.PI; circ.push([50 * Math.cos(t), 50 * Math.sin(t)]); }
  const dense = fromRings([circ]); dense.cons = [{ id: 'k1', t: 'fix', e: ['p100'] }];
  r = ok(run('reduceNodes', dense, { tol: 0.1 })); const np = r.sketch.ents.filter(e => e.t === 'pt').length;
  assert.ok(np < 80 && np > 40, `360 nós -> ${np}`); assert.ok(r.sketch.ents.some(e => e.id === 'p100'), 'nó com restrição fica');
  near(Math.abs(ringArea(tessellate(r.sketch).rings[0])), Math.PI * 2500, 30, 'forma preservada');
  r = ok(ops.reduceNodes(sk, { tol: 0.1 })); assert.strictEqual(r.sketch.ents.length, sk.ents.length, 'arredondado com flecha > tol fica');
  r = ok(ops.reduceNodes(sk, { ids: arcL, tol: 2 })); assert.ok(r.sketch.ents.some(e => e.t === 'pt' && e.x === 200 && e.y === 60) && r.sketch.ents.filter(e => e.t === 'line').length < 16, 'pontas da seleção ficam');
  console.log(`  ajuste de arco r ${s.r.toFixed(4)}; reduzir nós 360 -> ${np}`);
}
const missing = Object.keys(ops).filter(k => !frozen.includes(k)); assert.deepStrictEqual(missing, [], 'toda op testada');
console.log(`sketch_check ok (${Object.keys(ops).length} ops, entrada nunca mutada)`);
})().catch(e => { console.error(e); process.exit(1); });
