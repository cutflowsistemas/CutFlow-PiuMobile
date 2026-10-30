/* Produção: chão de fábrica (tablet), OPs, cronoanálise e cadastros. Texto do usuário só por textContent. */
const PD = {doc: null, page: 'chao', op: null, codigo: '', digitos: '', escolhido: null, etapa: null, acting: null, entrando: false,
  viewer: null, vb: null, hl: null, legOpen: new Map(), opSel: null,
  gf: {q: '', cli: '', mat: '', sit: 'sem', prazo: 'todos'}, cf: {q: '', f: 'todas', ord: 'prazo'}, fechadas: new Set(), ch: {}, io: null, novoCod: {},
  crono: {produto: '', etapa: '', ciclos: [], marca: null, ritmo: 100, tol: 15, res: null}, cad: {}, at: 0, chain: Promise.resolve(), tick: null};
const PD_PAGES = [['chao', 'Chão de fábrica', 'i-factory'], ['ops', 'Ordens de produção', 'i-plan'], ['crono', 'Cronoanálise', 'i-pd-clock'], ['cad', 'Cadastros', 'i-sys']];
const PD_SIT = {fila: 'Na fila', andamento: 'Em andamento', pausada: 'Pausada', concluida: 'Concluída',
  aberta: 'Aberta', em_andamento: 'Em andamento'};
const SVGNS = 'http://www.w3.org/2000/svg';
// Aparelho do chão de fábrica (PIN do chão, app.js marca o <html>): só a página Chão de fábrica. O servidor recusa o resto.
const pdOper = () => document.documentElement.dataset.papel === 'operador';

// Monta elemento; filhos string viram nó de texto (nunca HTML).
function pe(tag, props, ...kids){
  const n = document.createElement(tag);
  for(const k in props || {}){
    const v = props[k];
    if(v == null || v === false) continue;
    if(k === 'on') for(const ev in v) n.addEventListener(ev, v[ev]);
    else if(k === 'class') n.className = v;
    else if(k === 'text') n.textContent = v;
    else n.setAttribute(k, v === true ? '' : v);
  }
  for(const c of kids.flat()) if(c != null && c !== false) n.append(c instanceof Node ? c : String(c));
  return n;
}
// Igual ao pe, para SVG (atributos por setAttribute, texto por textContent).
function ps(tag, attrs, text){
  const n = document.createElementNS(SVGNS, tag);
  for(const k in attrs || {}) if(attrs[k] != null) n.setAttribute(k, attrs[k]);
  if(text != null) n.textContent = text;
  return n;
}
const pdIc = id => {const s = ps('svg', {class: 'ic', 'aria-hidden': 'true'}); s.append(ps('use', {href: '#' + id})); return s};

const pdHost = () => document.getElementById('producaoRoot');
const pdVisible = () => {const h = pdHost(); return !!(h && h.offsetParent && document.visibilityState === 'visible')};
const pdName = (list, id) => ((PD.doc[list] || []).find(x => x.id === id) || {}).nome || '';
const pdTask = id => PD.doc.tarefas.find(x => x.id === id);
const pdOpOf = id => PD.doc.ops.find(o => o.id === id) || {};
const pdIni = s => {const w = String(s || '').trim().split(/\s+/).filter(Boolean); return ((w[0] || '?')[0] + (w.length > 1 ? w[w.length - 1][0] : '')).toUpperCase()};
const pdPrazo = s => String(s || '').replace(/^(\d{4})-(\d\d)-(\d\d)$/, '$3/$2');
const pdPct = v => (Math.round(v * 1000) / 10).toLocaleString('pt-BR') + '%';
const pdCor = c => /^#[0-9a-f]{3,8}$/i.test(c || '') ? c : '#94a3b8';
const pdSt = sit => pe('span', {class: 'st pd-st-' + (PD_SIT[sit] ? sit : 'x')}, PD_SIT[sit] || String(sit || ''));
function pdFmt(s){
  s = Math.max(0, Math.round(s || 0));
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60;
  return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0');
}
function pdHoje(d = new Date()){const p = n => String(n).padStart(2, '0'); return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate())}
const pdTp = t => {const x = PD.doc.tempos.find(r => r.origem === 'cronoanalise' && r.produto === t.produto && r.etapa === t.etapa); return x ? x.tp_s : null};
const pdEfCls = ef => ef >= .95 ? 'pd-good' : ef >= .8 ? 'pd-mid' : 'pd-low';

function pdFetch(){
  const job = PD.chain.then(async () => {
    const doc = await api('/api/local/producao');
    const newer = !PD.doc || doc.rev > PD.doc.rev;
    if(!PD.doc || doc.rev >= PD.doc.rev){PD.doc = doc; PD.at = Date.now()}
    return newer;
  });
  PD.chain = job.catch(() => {});
  return job;
}

// POST com a rev da tela; 409 traz o doc atual e redesenha.
function pdSend(path, body){
  const job = PD.chain.then(async () => {
    try{
      PD.doc = await api('/api/local/producao/' + path, Object.assign({}, body, {rev: PD.doc.rev}));
      PD.at = Date.now();
    }catch(e){
      if(e.status === 409){
        const doc = await api('/api/local/producao');
        if(doc.rev >= PD.doc.rev){PD.doc = doc; PD.at = Date.now()}
      }
      throw e;
    }
    return PD.doc;
  });
  PD.chain = job.catch(() => {});
  return job;
}

async function pdDo(path, body, ok){
  try{await pdSend(path, body); if(ok) toast(ok, 'ok'); return true}
  catch(e){toast(e.message, 'bad'); return false}
  finally{pdRender()}
}

// Encaixe da chapa de uma tarefa, em cache por tarefa enquanto o arquivo do encaixe (enc da OP) não muda.
function pdChapa(tid){
  if(!PD.ch[tid]){
    const c = PD.ch[tid] = {d: null, err: null, enc: pdOpOf((pdTask(tid) || {}).op).enc};
    c.p = api('/api/local/producao/chapa/' + encodeURIComponent(tid)).then(d => {c.d = d; return d}, e => {c.err = e; return null});
  }
  return PD.ch[tid].p;
}

// Some do cache a miniatura de tarefa que saiu da vista ou cuja OP foi reencaixada.
function pdChVelhas(){
  const tar = new Map(PD.doc.tarefas.map(t => [t.id, t])), ops = new Map(PD.doc.ops.map(o => [o.id, o]));
  for(const tid in PD.ch){
    const t = tar.get(tid);
    if(!t || (ops.get(t.op) || {}).enc !== PD.ch[tid].enc) delete PD.ch[tid];
  }
}

function pdRender(){
  const host = pdHost();
  if(!host || !PD.doc) return;
  pdChVelhas();
  if(PD.io) PD.io.disconnect();
  PD.io = null;
  const T = PD.doc.tarefas, hoje = pdHoje();
  const feitasHoje = new Set(PD.doc.eventos.filter(e => e.acao === 'concluir' && String(e.t || '').startsWith(hoje)).map(e => e.tarefa)).size;
  const kpi = (label, n, cls) => pe('span', {class: 'kpi' + (cls ? ' ' + cls : '')}, pe('b', {}, String(n)), ' ' + label);
  const head = pe('div', {class: 'pd-head'},
    pe('span', {class: 'pd-logo'}, pdIc('i-factory')), pe('h1', {class: 'pd-title'}, 'Produção'),
    pe('div', {class: 'pd-kpis'}, kpi('OPs abertas', PD.doc.ops.filter(o => o.situacao !== 'concluida').length),
      kpi('Na fila', T.filter(t => t.situacao === 'fila').length),
      kpi('Em andamento', T.filter(t => t.situacao === 'andamento').length, 'pd-kpi-ok'),
      kpi('Concluídas hoje', feitasHoje)));   // shortcut: o doc traz só os últimos 100 eventos; em dia cheio pode contar a menos
  if(pdOper()) PD.page = 'chao';
  const tabs = pdOper() ? null : pe('div', {class: 'pd-tabs', role: 'tablist', 'aria-label': 'Seções da produção'}, PD_PAGES.map(([k, label, ic]) =>
    pe('button', {type: 'button', role: 'tab', class: 'tab', 'aria-selected': String(PD.page === k),
      on: {click: () => {PD.page = k; PD.acting = null; PD.viewer = null; pdRender()}}}, pdIc(ic), label)));
  const body = {chao: pdChao, ops: pdOps, crono: pdCrono, cad: pdCad}[PD.page]();
  host.replaceChildren(pe('div', {class: 'pd'}, head, tabs, body));
  pdTick();
  pdThumbs(host);
}

// Cronômetros da tela: tempo do servidor + o que passou desde a leitura.
function pdTick(){
  clearInterval(PD.tick);
  PD.tick = setInterval(() => {
    if(!pdVisible()) return;
    const extra = (Date.now() - PD.at) / 1000;
    const els = document.querySelectorAll('#producaoRoot [data-tempo]');
    // ids em andamento uma vez por tick: sem varrer todas as tarefas para cada relógio
    const rodando = els.length ? new Set(PD.doc.tarefas.filter(x => x.situacao === 'andamento').map(x => x.id)) : null;
    els.forEach(el => {
      const t = (PD.doc.tempo || {})[el.dataset.tempo] || {s: 0, aberto: 0};
      const run = rodando.has(el.dataset.tempo);
      el.textContent = pdFmt(t.s + t.aberto + (run ? extra : 0));
    });
    const c = document.getElementById('pdCronoNow');
    if(c && PD.crono.marca) c.textContent = ((performance.now() - PD.crono.marca) / 1000).toFixed(1) + ' s';
  }, 500);
}

// ---------- desenho da chapa (SVG, mm, Y para cima: y vira h - y) ----------
const pdPath = (rings, h) => rings.map(r => 'M' + r.map(p => (+p[0] || 0) + ' ' + (h - (+p[1] || 0))).join('L') + 'Z').join('');
// H = PD.hl: {tipo: 'g', v: linha da legenda} ou {tipo: 'p', v: nome do produto}
const pdInGroup = (p, H, leg) => {
  if(H.tipo === 'p') return p.produto === H.v;
  const L = leg[H.v] || {};
  return Number.isInteger(p.g) ? p.g === H.v : pdCor(p.cor) === pdCor(L.cor) && (L.nome === p.nome || String(L.nome).endsWith(' · ' + p.nome));
};
const pdNorm = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();

// Número da peça: tamanho único (fração do maior lado da chapa) e posição no ponto mais interno do material.
const PD_FS = .032;
// distância assinada até a borda do material (anéis com regra par-ímpar: contorno e furos): positiva dentro, negativa fora
function pdDistMat(rings, x, y){
  let d2 = Infinity, dentro = false;
  for(const r of rings){
    for(let i = 0, j = r.length - 1; i < r.length; j = i++){
      const ax = +r[j][0] || 0, ay = +r[j][1] || 0, bx = +r[i][0] || 0, by = +r[i][1] || 0;
      if((ay > y) !== (by > y) && x < (bx - ax) * (y - ay) / (by - ay) + ax) dentro = !dentro;
      const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy;
      const t = l2 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / l2)) : 0;
      const ex = ax + t * dx - x, ey = ay + t * dy - y;
      d2 = Math.min(d2, ex * ex + ey * ey);
    }
  }
  return (dentro ? 1 : -1) * Math.sqrt(d2);
}
// ponto do material mais longe de qualquer borda (polylabel): fica dentro mesmo em peça em L/U ou com furo. Devolve {x, y, r} com y para cima.
function pdPolo(rings){
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for(const r of rings) for(const p of r){
    const x = +p[0] || 0, y = +p[1] || 0;
    x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y);
  }
  const w = x1 - x0, h = y1 - y0, lado = Math.min(w, h);
  if(!(lado > 0)) return {x: (x0 + x1) / 2 || 0, y: (y0 + y1) / 2 || 0, r: 0};
  const cel = (x, y, m) => {const d = pdDistMat(rings, x, y); return {x, y, m, d, max: d + m * Math.SQRT2}};
  const fila = [];
  for(let x = x0; x < x1; x += lado) for(let y = y0; y < y1; y += lado) fila.push(cel(x + lado / 2, y + lado / 2, lado / 2));
  let melhor = cel(x0 + w / 2, y0 + h / 2, 0);
  const prec = Math.max(lado / 200, .05);
  for(let n = 0; fila.length && n < 5000; n++){
    let k = 0;
    for(let i = 1; i < fila.length; i++) if(fila[i].max > fila[k].max) k = i;
    const c = fila.splice(k, 1)[0];
    if(c.d > melhor.d) melhor = c;
    if(c.max - melhor.d <= prec) continue;
    const m = c.m / 2;
    fila.push(cel(c.x - m, c.y - m, m), cel(c.x + m, c.y - m, m), cel(c.x - m, c.y + m, m), cel(c.x + m, c.y + m, m));
  }
  return {x: melhor.x, y: melhor.y, r: melhor.d};
}
const pdLabelAt = (rings, h) => {const p = pdPolo(rings); return {x: p.x, y: h - p.y, r: p.r}};

function pdSvg(d, thumb){
  const w = +d.w || 1, h = +d.h || 1, pad = Math.max(w, h) * .02;
  const svg = ps('svg', {class: 'pd-svg', viewBox: [-pad, -pad, w + 2 * pad, h + 2 * pad].join(' '), preserveAspectRatio: 'xMidYMid meet'});
  if(thumb) svg.setAttribute('aria-hidden', 'true');
  else{svg.setAttribute('role', 'img'); svg.setAttribute('aria-label', 'Encaixe da chapa ' + (d.nn || ''))}
  if(d.shape && Array.isArray(d.shape.outline)) svg.append(ps('path', {class: 'pd-sheet', 'fill-rule': 'evenodd', d: pdPath([d.shape.outline, ...(d.shape.holes || [])], h)}));
  else{
    svg.append(ps('rect', {class: 'pd-sheet', x: 0, y: 0, width: w, height: h}));
    const m = +d.mar || 0;
    if(m > 0 && 2 * m < Math.min(w, h)) svg.append(ps('rect', {class: 'pd-mar', x: m, y: m, width: w - 2 * m, height: h - 2 * m}));
  }
  const fs0 = Math.max(w, h);
  (d.pecas || []).forEach((p, i) => {
    const rings = (p.rings || []).filter(r => Array.isArray(r) && r.length > 2);
    if(!rings.length) return;
    const c = pdCor(p.cor);
    svg.append(ps('path', {class: 'pd-pc', 'data-i': i, 'fill-rule': 'evenodd', fill: c, 'fill-opacity': '.25', stroke: c, d: pdPath(rings, h)}));
    if(!thumb){
      const L = pdLabelAt(rings, h);
      svg.append(ps('text', {class: 'pd-n', x: L.x, y: L.y, 'font-size': fs0 * PD_FS}, String(p.n)));
    }
  });
  return svg;
}

// Miniaturas: carregam quando entram na tela.
function pdThumbs(host){
  const els = host.querySelectorAll('[data-th]');
  if(!els.length) return;
  const load = el => {
    const tid = el.dataset.th;
    pdChapa(tid).then(() => pdFill(tid));
  };
  if(!('IntersectionObserver' in window)){els.forEach(load); return}
  PD.io = new IntersectionObserver(ents => ents.forEach(en => {if(en.isIntersecting){PD.io.unobserve(en.target); load(en.target)}}), {rootMargin: '200px'});
  els.forEach(el => {const c = PD.ch[el.dataset.th]; if(c && (c.d || c.err)) pdFill(el.dataset.th); else PD.io.observe(el)});
}

function pdChapaTitle(t, d){
  const nn = String(t.chapa || '');
  return 'Chapa ' + nn + (d && d.seq ? ' de ' + String(d.seq.total).padStart(nn.length, '0') : '') + (t.key ? ' · ' + t.key : '');
}
const pdChapaMeta = d => d ? (d.total != null ? d.total : (d.pecas || []).length) + ' peças · aproveitamento ' + pdPct(+d.aproveitamento || 0) : '';

function pdFill(tid){
  const host = pdHost(), c = PD.ch[tid], t = pdTask(tid);
  if(!host || !c || !t) return;
  const q = a => host.querySelectorAll('[' + a + '="' + CSS.escape(tid) + '"]');
  q('data-th').forEach(el => el.replaceChildren(c.d ? pdSvg(c.d, true) : pdIc('i-nest')));
  if(!c.d) return;
  q('data-tt').forEach(el => {el.textContent = pdChapaTitle(t, c.d)});
  q('data-tm').forEach(el => {el.textContent = pdChapaMeta(c.d)});
}

// ---------- chão de fábrica ----------
function pdChao(){
  const ops = PD.doc.operadores.filter(o => o.ativo);
  if(!PD.op){
    if(PD.escolhido) return pdTeclado();
    if(!ops.length) return pe('p', {class: 'pd-empty'}, pdOper() ? 'Nenhum operador cadastrado. Cadastre no computador do escritório.' : 'Nenhum operador cadastrado. Cadastre em Cadastros.');
    return pe('section', {class: 'sec'}, pe('div', {class: 'sh'}, pdIc('i-lock'), pe('h2', {}, 'Quem é você?')),
      pe('div', {class: 'pd-grid'}, ops.map(o => pe('button', {type: 'button', class: 'pd-who', 'data-ini': pdIni(o.nome),
        on: {click: () => {PD.escolhido = o.id; PD.digitos = ''; pdRender()}}}, pe('span', {}, o.nome)))));
  }
  if(PD.viewer && PD.viewer.from === 'chao') return pdViewer();
  const etapas = PD.doc.etapas;
  if(!etapas.some(e => e.id === PD.etapa)) PD.etapa = etapas.length ? etapas[0].id : null;
  const aberta = t => t.situacao !== 'concluida';
  const daEtapa = PD.doc.tarefas.filter(t => t.etapa === PD.etapa);
  const G = pdGrupos(daEtapa.filter(aberta), daEtapa, pdHoje(), PD.cf.ord);
  const nome = pdName('operadores', PD.op);
  return pe('div', {class: 'pd-chao'},
    pe('div', {class: 'pd-opbar'}, pe('span', {class: 'pd-av', 'aria-hidden': 'true'}, pdIni(nome)), pe('b', {class: 'pd-opname'}, nome),
      pe('div', {class: 'pd-chips', role: 'group', 'aria-label': 'Etapa'}, etapas.map(e => {
        const n = PD.doc.tarefas.filter(t => t.etapa === e.id && aberta(t)).length;
        // a contagem vem do CSS (data-count) para o texto do botão continuar só o nome da etapa
        return pe('button', {type: 'button', class: 'pd-chip', 'data-count': String(n), 'aria-pressed': String(e.id === PD.etapa),
          'aria-label': e.nome + ', ' + n + ' na fila', on: {click: () => {PD.etapa = e.id; PD.acting = null; pdRender()}}}, e.nome);
      })),
      pe('button', {type: 'button', class: 'ghost pd-sair', on: {click: () => {PD.op = null; PD.codigo = ''; PD.escolhido = null; PD.acting = null; PD.viewer = null; pdRender()}}}, 'Sair')),
    G.length ? pdFilaOps(G) : pe('p', {class: 'pd-empty'}, 'Nada na fila desta etapa.'));
}

// Prioridade pelo prazo da OP (sem campo próprio): late, today, ok ou none.
function pdUrg(prazo, hoje){
  if(!prazo) return {k: 'none', label: 'Sem prazo'};
  if(prazo < hoje){
    const d = Math.max(1, Math.round((Date.parse(hoje) - Date.parse(prazo)) / 864e5));
    return {k: 'late', label: 'Atrasada ' + d + (d === 1 ? ' dia' : ' dias')};
  }
  return prazo === hoje ? {k: 'today', label: 'Vence hoje'} : {k: 'ok', label: 'Prazo ' + pdPrazo(prazo)};
}
const PD_URG = {late: 0, today: 1, ok: 2, none: 3};

// Fila da etapa em blocos por OP, para as chapas de OPs diferentes não se misturarem.
// abertas: tarefas da fila; todas: as da etapa, inclusive concluídas (progresso e tempo).
function pdGrupos(abertas, todas, hoje, ord){
  const rank = {andamento: 0, pausada: 1};
  const real = tid => {const tm = (PD.doc.tempo || {})[tid] || {}; return (tm.s || 0) + (tm.aberto || 0)};
  const por = new Map();
  abertas.forEach(t => {if(!por.has(t.op)) por.set(t.op, []); por.get(t.op).push(t)});
  const G = [...por].map(([id, ts]) => {
    const op = pdOpOf(id), daOp = todas.filter(t => t.op === id);
    ts.sort((a, b) => (rank[a.situacao] ?? 2) - (rank[b.situacao] ?? 2) || String(a.chapa || '').localeCompare(String(b.chapa || '')));
    return {id, op, ts, urg: pdUrg(op.prazo, hoje), vivo: ts.some(t => t.situacao !== 'fila'), rodando: ts.some(t => t.situacao === 'andamento'),
      tempo: daOp.reduce((a, t) => a + real(t.id), 0), prog: (daOp.length - ts.length) / daOp.length};
  });
  const prazo = (a, b) => (b.vivo - a.vivo) || PD_URG[a.urg.k] - PD_URG[b.urg.k]
    || ((a.op.prazo || '9') + (a.op.numero || '')).localeCompare((b.op.prazo || '9') + (b.op.numero || ''));
  return G.sort((a, b) => (ord === 'tempo' ? b.tempo - a.tempo : ord === 'prog' ? b.prog - a.prog : 0) || prazo(a, b));
}

function pdFilaOps(G){
  const C = PD.cf, lista = pe('div', {class: 'pd-grupos'});
  const passa = (g, f) => f === 'todas' || (f === 'run' ? g.rodando : g.urg.k === f);
  const grupo = g => {
    const n = g.ts.length, pct = Math.round(g.prog * 100);
    const sec = pe('section', {class: 'pd-opgrp pd-u-' + g.urg.k + (PD.fechadas.has(g.id) ? ' fechado' : '')});
    const bar = pe('span', {class: 'pd-prog-v'});
    bar.style.width = pct + '%';
    // recolher só troca a classe: não redesenha a tela nem perde a busca
    const h = pe('button', {type: 'button', class: 'pd-opgrp-h', 'aria-expanded': String(!PD.fechadas.has(g.id)), on: {click: () => {
      const f = !PD.fechadas.has(g.id);
      if(f) PD.fechadas.add(g.id); else PD.fechadas.delete(g.id);
      sec.classList.toggle('fechado', f); h.setAttribute('aria-expanded', String(!f));
    }}},
      pdIc('i-chev'),
      pe('span', {class: 'pd-opgrp-b'},
        pe('h3', {class: 'pd-opgrp-t'}, pe('span', {class: 'pd-opgrp-n'}, g.op.numero || 'OP'), g.op.plano ? ' · ' + g.op.plano : ''),
        pe('span', {class: 'pd-mu pd-opgrp-m'}, [g.op.cliente, n + ' na fila', pdFmt(g.tempo) + ' apontado', pct + '% concluído'].filter(Boolean).join(' · ')),
        pe('span', {class: 'pd-prog', role: 'progressbar', 'aria-label': 'Concluído na etapa', 'aria-valuemin': '0', 'aria-valuemax': '100', 'aria-valuenow': String(pct)}, bar)),
      g.rodando ? pe('span', {class: 'tag pd-gen'}, 'Em andamento') : g.vivo ? pe('span', {class: 'tag pd-pausa'}, 'Pausada') : null,
      pe('span', {class: 'tag pd-urg-' + g.urg.k}, g.urg.label));
    sec.append(h, pe('div', {class: 'pd-fila'}, g.ts.map(pdCard)));
    return sec;
  };
  const draw = () => {
    const q = pdNorm(C.q).trim();
    const out = G.filter(g => passa(g, C.f) && (!q || pdNorm([g.op.numero, g.op.plano, g.op.cliente].join(' ')).includes(q)));
    lista.replaceChildren(...(out.length ? out.map(grupo)
      : [pe('div', {class: 'pd-empty'}, pe('p', {}, 'Nenhuma OP com esses filtros.'),
        pe('button', {type: 'button', on: {click: () => {PD.cf = {q: '', f: 'todas', ord: C.ord}; pdRender()}}}, 'Limpar filtros'))]));
    const host = pdHost();
    if(host && host.contains(lista)){if(PD.io) PD.io.disconnect(); PD.io = null; pdThumbs(host)}   // miniaturas dos cartões novos
  };
  const busca = pe('input', {type: 'search', value: C.q, placeholder: 'Buscar OP, planejamento ou cliente', 'aria-label': 'Buscar OP',
    on: {input: e => {C.q = e.target.value; draw()}}});
  const ord = pe('select', {'aria-label': 'Ordenar', on: {change: e => {C.ord = e.target.value; pdRender()}}},
    [['prazo', 'Prioridade (prazo)'], ['tempo', 'Tempo apontado'], ['prog', 'Progresso']].map(([v, t]) => pe('option', {value: v, selected: v === C.ord}, t)));
  const todasFechadas = G.every(g => PD.fechadas.has(g.id));
  const tog = pe('button', {type: 'button', class: 'pd-tog', on: {click: () => {
    if(todasFechadas) PD.fechadas.clear(); else G.forEach(g => PD.fechadas.add(g.id));
    pdRender();
  }}}, todasFechadas ? 'Abrir todas' : 'Recolher todas');
  const chips = pe('div', {class: 'pd-fchips', role: 'group', 'aria-label': 'Filtrar OPs'},
    [['todas', 'Todas'], ['late', 'Atrasadas'], ['today', 'Vencem hoje'], ['run', 'Em andamento'], ['ok', 'No prazo']].map(([v, t]) =>
      pe('button', {type: 'button', class: 'pd-fchip' + (v === 'late' ? ' pd-fchip-bad' : ''), 'aria-pressed': String(C.f === v),
        on: {click: () => {C.f = v; pdRender()}}}, t + ' · ' + G.filter(g => passa(g, v)).length)));
  draw();
  return pe('div', {class: 'pd-chao-l'}, pe('div', {class: 'pd-cfil'}, pe('div', {class: 'pd-bar'}, busca, ord, tog), chips), lista);
}

function pdTeclado(){
  const entrar = async () => {
    if(PD.entrando || PD.digitos.length !== 4) return;
    PD.entrando = true;
    try{
      await api('/api/local/producao/entrar', {operador: PD.escolhido, codigo: PD.digitos});
      PD.op = PD.escolhido; PD.codigo = PD.digitos;
    }catch(e){toast(e.message, 'bad')}
    PD.entrando = false;
    PD.digitos = ''; PD.escolhido = PD.op ? null : PD.escolhido; pdRender();
  };
  const dig = d => {
    if(PD.entrando || PD.digitos.length >= 4) return;
    PD.digitos += d; pdRender();
    if(PD.digitos.length === 4) entrar();   // entra sozinho no 4º dígito; o Entrar fica para quem tocar
  };
  const nome = pdName('operadores', PD.escolhido), n = PD.digitos.length;
  const key = (label, fn, cls, aria) => pe('button', {type: 'button', class: 'pd-key' + (cls ? ' ' + cls : ''), 'aria-label': aria, on: {click: fn}}, label);
  return pe('section', {class: 'sec pd-pin'},
    pe('div', {class: 'pd-pin-h'}, pe('span', {class: 'pd-av pd-av-lg', 'aria-hidden': 'true'}, pdIni(nome)),
      pe('div', {}, pe('h2', {}, nome), pe('p', {class: 'pd-mu'}, 'Digite seu código'))),
    pe('div', {class: 'pd-dots', role: 'status', 'aria-label': n + ' de 4 dígitos'}, [0, 1, 2, 3].map(i => pe('span', {class: i < n ? 'on' : ''}))),
    pe('div', {class: 'pd-keys'}, ['1', '2', '3', '4', '5', '6', '7', '8', '9'].map(d => key(d, () => dig(d))),
      key('Voltar', () => {PD.escolhido = null; PD.digitos = ''; pdRender()}, 'pd-key-sm'),
      key('0', () => dig('0')),
      key('Apagar', () => {PD.digitos = PD.digitos.slice(0, -1); pdRender()}, 'pd-key-sm')),
    pe('button', {type: 'button', class: 'pri pd-go', disabled: n !== 4 || PD.entrando, on: {click: entrar}}, 'Entrar'));
}

// Botões de apontamento: os mesmos no cartão e no visualizador.
function pdActions(t, inViewer){
  if(!PD.op) return [];
  const ap = (acao, extra) => pdDo('apontar', Object.assign({tarefa: t.id, acao, operador: PD.op, codigo: PD.codigo}, extra || {}))
    .then(ok => {
      if(!ok) return;
      PD.acting = null;
      if(acao === 'iniciar' && t.chapa) pdOpenViewer(t.id, 'chao');   // ao iniciar o corte, o encaixe abre sozinho
      else{if(acao === 'concluir' && inViewer) PD.viewer = null; pdRender()}
    });
  const btn = (label, cls, fn) => pe('button', {type: 'button', class: 'pd-act ' + cls, on: {click: fn}}, label);
  const acting = PD.acting && PD.acting.tid === t.id ? PD.acting.acao : null;
  const conc = () => btn('Concluir', 'pd-ok', () => {PD.acting = {tid: t.id, acao: 'concluir'}; pdRender()});
  if(acting === 'pausar'){
    return [pe('b', {class: 'pd-ask'}, 'Motivo da pausa:'), ...(PD.doc.motivos || []).map(m => btn(m, 'pd-warn', () => ap('pausar', {motivo: m}))),
      btn('Cancelar', '', () => {PD.acting = null; pdRender()})];
  }
  if(acting === 'concluir'){
    const boas = pe('input', {type: 'number', min: '0', step: '1', inputmode: 'numeric', value: String(t.qtd), 'aria-label': 'Quantidade boa'});
    const ref = pe('input', {type: 'number', min: '0', step: '1', inputmode: 'numeric', value: '0', 'aria-label': 'Refugo'});
    return [pe('label', {class: 'pd-num'}, 'Boas ', boas), pe('label', {class: 'pd-num'}, 'Refugo ', ref),
      btn('Confirmar', 'pd-ok', () => ap('concluir', {boas: parseInt(boas.value, 10) || 0, refugo: parseInt(ref.value, 10) || 0})),
      btn('Cancelar', '', () => {PD.acting = null; pdRender()})];
  }
  if(t.situacao === 'fila') return [btn('Iniciar', 'pd-ok', () => ap('iniciar'))];
  if(t.situacao === 'andamento') return [btn('Pausar', 'pd-warn', () => {PD.acting = {tid: t.id, acao: 'pausar'}; pdRender()}), conc()];
  if(t.situacao === 'pausada') return [btn('Retomar', 'pd-ok', () => ap('retomar')), conc()];
  return [];
}

function pdOpenViewer(tid, from){
  const c = PD.ch[tid];
  if(c && c.err) delete PD.ch[tid];   // tenta de novo ao abrir
  if(!PD.viewer || PD.viewer.tid !== tid) PD.hl = null;
  PD.viewer = {tid, from};
  pdRender();
}

function pdCard(t){
  const c = PD.ch[t.id], d = c && c.d;
  const what = t.chapa ? pdChapaTitle(t, d) : ((PD.doc.produtos || {})[t.produto] || t.produto) + ' × ' + t.qtd;
  const ver = () => pdOpenViewer(t.id, 'chao');
  const thumb = t.chapa
    ? pe('button', {type: 'button', class: 'pd-th', 'data-th': t.id, 'aria-label': 'Ver encaixe da chapa ' + t.chapa, on: {click: ver}})
    : pe('span', {class: 'pd-th pd-th-ic', 'aria-hidden': 'true'}, pdIc('i-box'));
  // OP, planejamento, cliente e prazo ficam no cabeçalho do bloco da OP
  return pe('article', {class: 'pd-card ' + t.situacao},
    thumb,
    pe('div', {class: 'pd-card-b'},
      pe('div', {class: 'pd-card-h'}, pdSt(t.situacao)),
      pe('div', {class: 'pd-what', 'data-tt': t.chapa ? t.id : null}, what),
      pe('div', {class: 'pd-meta', 'data-tm': t.chapa ? t.id : null}, t.chapa ? pdChapaMeta(d) : pdName('etapas', t.etapa)),
      pe('div', {class: 'pd-card-f'},
        pe('div', {class: 'pd-actions'}, pdActions(t, false),
          t.chapa && !(PD.acting && PD.acting.tid === t.id) ? pe('button', {type: 'button', class: 'ghost pd-act pd-ver', on: {click: ver}}, pdIc('i-nest'), 'Ver encaixe') : null),
        pe('span', {class: 'pd-clock', 'data-tempo': t.id, 'aria-label': 'Tempo'}, ''))));
}

// ---------- visualizador do encaixe ----------
function pdViewer(){
  const v = PD.viewer, t = pdTask(v.tid);
  if(!t){PD.viewer = null; return PD.page === 'ops' ? pdOps() : pdChao()}
  const op = pdOpOf(t.op), c = PD.ch[t.id];
  if(!c) pdChapa(t.id).then(() => {if(PD.viewer && PD.viewer.tid === t.id) pdRender()});
  const d = c && c.d;
  const back = pe('button', {type: 'button', class: 'pd-icon pd-back', 'aria-label': 'Voltar à lista', on: {click: () => {PD.viewer = null; PD.acting = null; pdRender()}}}, pdIc('i-chev'));
  const seq = d && d.seq;
  const nav = (label, id, cls) => pe('button', {type: 'button', class: 'pd-nav ' + cls, disabled: !id || !pdTask(id),
    on: {click: () => {PD.acting = null; pdOpenViewer(id, v.from)}}}, label);
  const title = [op.numero, op.plano].filter(Boolean).map(s => s + ' · ').join('') + 'Chapa ' + (t.chapa || '') + (seq ? ' de ' + String(seq.total).padStart(String(t.chapa || '').length, '0') : '');
  const meta = d ? [t.key || d.key, (+d.w || 0) + ' × ' + (+d.h || 0) + ' mm', pdChapaMeta(d)].filter(Boolean).join(' · ') : (t.key || '');
  let main;
  if(d) main = pdStage(t, d);
  else if(c && c.err) main = pe('div', {class: 'pd-empty pd-vw-empty'}, pe('b', {}, 'Encaixe indisponível'), pe('span', {}, c.err.status === 404 || !c.err.status ? 'O encaixe desta chapa não foi encontrado.' : c.err.message));
  else main = pe('div', {class: 'pd-empty pd-vw-empty', role: 'status'}, 'Carregando o encaixe…');
  const acts = v.from === 'chao' ? pdActions(t, true) : [];
  return pe('section', {class: 'pd-vw', 'aria-label': 'Encaixe da chapa'},
    pe('div', {class: 'pd-vw-h'}, back,
      pe('div', {class: 'pd-vw-t'}, pe('h2', {}, title), pe('p', {class: 'pd-mu'}, meta)),
      pe('div', {class: 'pd-vw-nav'}, nav('‹ Anterior', seq && seq.anterior, 'pd-prev'), nav('Próxima ›', seq && seq.proxima, 'pd-next'))),
    main,
    pe('div', {class: 'pd-vw-f'}, pdSt(t.situacao), pe('span', {class: 'pd-clock', 'data-tempo': t.id, 'aria-label': 'Tempo'}, ''),
      pe('div', {class: 'pd-actions'}, acts)));
}

function pdStage(t, d){
  const svg = pdSvg(d, false), leg = d.legenda || [], pcs = d.pecas || [];
  const w = +d.w || 1, h = +d.h || 1, pad = Math.max(w, h) * .02;
  const full = {x: -pad, y: -pad, w: w + 2 * pad, h: h + 2 * pad};
  if(!PD.vb || PD.vb.tid !== t.id) PD.vb = Object.assign({tid: t.id}, full);
  const vb = PD.vb;
  const set = () => svg.setAttribute('viewBox', [vb.x, vb.y, vb.w, vb.h].join(' '));
  const at = (cx, cy) => {const m = svg.getScreenCTM(); return m ? new DOMPoint(cx, cy).matrixTransform(m.inverse()) : {x: vb.x + vb.w / 2, y: vb.y + vb.h / 2}};
  const zoom = (f, p) => {
    f = Math.min(full.w * 2, Math.max(full.w / 50, vb.w * f)) / vb.w;
    vb.x = p.x - (p.x - vb.x) * f; vb.y = p.y - (p.y - vb.y) * f; vb.w *= f; vb.h *= f; set();
  };
  const mid = () => ({x: vb.x + vb.w / 2, y: vb.y + vb.h / 2});
  set();
  svg.addEventListener('wheel', e => {e.preventDefault(); zoom(Math.exp(e.deltaY * .0015), at(e.clientX, e.clientY))}, {passive: false});
  const pts = new Map();
  let moved = 0;
  svg.addEventListener('pointerdown', e => {pts.set(e.pointerId, {x: e.clientX, y: e.clientY}); if(pts.size === 1) moved = 0; try{svg.setPointerCapture(e.pointerId)}catch(_){}});
  svg.addEventListener('pointermove', e => {
    const old = pts.get(e.pointerId);
    if(!old) return;
    const now = {x: e.clientX, y: e.clientY};
    moved += Math.abs(now.x - old.x) + Math.abs(now.y - old.y);
    if(pts.size === 1){
      const a = at(old.x, old.y), b = at(now.x, now.y);
      vb.x -= b.x - a.x; vb.y -= b.y - a.y; set();
    }else if(pts.size === 2){
      const other = [...pts.entries()].find(([k]) => k !== e.pointerId)[1];
      const d0 = Math.hypot(old.x - other.x, old.y - other.y), d1 = Math.hypot(now.x - other.x, now.y - other.y);
      if(d0 > 0 && d1 > 0) zoom(d0 / d1, at((now.x + other.x) / 2, (now.y + other.y) / 2));
    }
    pts.set(e.pointerId, now);
  });
  const up = e => pts.delete(e.pointerId);
  svg.addEventListener('pointerup', up);
  svg.addEventListener('pointercancel', up);
  const legEls = pdLegend(leg, (tipo, v) => hl(tipo, v));
  const apply = () => {
    const H = PD.hl;
    svg.classList.toggle('pd-hl', !!H);
    svg.querySelectorAll('.pd-pc').forEach(el => el.classList.toggle('pd-dim', !!H && !pdInGroup(pcs[+el.dataset.i], H, leg)));
    legEls.rows.forEach(([b, tipo, v]) => b.setAttribute('aria-pressed', String(!!H && H.tipo === tipo && H.v === v)));
  };
  const hl = (tipo, v) => {PD.hl = v == null || (PD.hl && PD.hl.tipo === tipo && PD.hl.v === v) ? null : {tipo, v}; apply()};
  svg.addEventListener('click', e => {
    if(moved > 8) return;   // arrasto não é toque
    const el = e.target.closest('.pd-pc');
    if(!el){if(PD.hl) hl('g', null); return}
    const p = pcs[+el.dataset.i], i = leg.findIndex((L, li) => pdInGroup(p, {tipo: 'g', v: li}, leg));
    hl('g', i < 0 ? null : i);
  });
  apply();
  const zb = (ic, label, fn, text) => pe('button', {type: 'button', class: 'pd-icon', 'aria-label': label, on: {click: fn}}, pdIc(ic), text || null);
  return pe('div', {class: 'pd-vw-m'},
    pe('div', {class: 'pd-stage', style: '--ar:' + ((+d.w || 3) / (+d.h || 2)).toFixed(3)}, svg),
    pe('aside', {class: 'pd-leg', 'aria-label': 'Legenda'},
      pe('div', {class: 'pd-zoom'}, zb('i-minus', 'Diminuir zoom', () => zoom(1.25, mid())), zb('i-plus', 'Aumentar zoom', () => zoom(.8, mid())),
        pe('button', {type: 'button', class: 'pd-fit', on: {click: () => {Object.assign(vb, full); set()}}}, pdIc('i-fit'), 'Ajustar')),
      pe('h3', {}, 'Peças da chapa · ' + (d.total != null ? d.total : pcs.length)), leg.length ? legEls.els : pe('p', {class: 'pd-mu'}, 'Sem peças.')));
}

// Legenda agrupada: linha do produto (recolhe e destaca o produto) e, recuadas, as peças (destaca a peça).
function pdLegend(leg, hl){
  const groups = new Map();
  leg.forEach((L, i) => {const k = String(L.produto || ''); if(!groups.has(k)) groups.set(k, []); groups.get(k).push(i)});
  const rows = [], els = [];
  [...groups].forEach(([prod, idx], j) => {
    if(!PD.legOpen.has(prod)) PD.legOpen.set(prod, groups.size <= 3 || j === 0);
    const open = PD.legOpen.get(prod), nome = prod || 'Sem produto', cor = pdCor(leg[idx[0]].cor);
    const parts = pe('div', {class: 'pd-leg-g', hidden: !open}, idx.map(i => {
      const L = leg[i], nums = Array.isArray(L.nums) ? L.nums : [];
      const b = pe('button', {type: 'button', class: 'pd-leg-r', on: {click: () => hl('g', i)}},
        pe('span', {class: 'pd-leg-n'}, L.peca || L.nome || 'Peça sem nome'),
        nums.length ? pe('span', {class: 'pd-leg-k'}, 'nº ' + nums.slice(0, 6).join(', ') + (nums.length > 6 ? '…' : '')) : null,
        pe('span', {class: 'pd-leg-q'}, '× ' + L.qtd));
      rows.push([b, 'g', i]);
      return b;
    }));
    const label = o => (o ? 'Recolher ' : 'Abrir ') + nome;
    const caret = pe('button', {type: 'button', class: 'pd-leg-t', 'aria-expanded': String(open), 'aria-label': label(open),
      on: {click: () => {
        const o = !PD.legOpen.get(prod);
        PD.legOpen.set(prod, o); parts.hidden = !o;
        caret.setAttribute('aria-expanded', String(o)); caret.setAttribute('aria-label', label(o)); caret.textContent = o ? '▾' : '▸';
      }}}, open ? '▾' : '▸');
    const pb = pe('button', {type: 'button', class: 'pd-leg-pb', on: {click: () => hl('p', prod)}},
      pe('span', {class: 'pd-sw', 'aria-hidden': 'true'}), pe('span', {class: 'pd-leg-n'}, nome),
      pe('span', {class: 'pd-leg-q'}, '× ' + idx.reduce((a, i) => a + (+leg[i].qtd || 0), 0)));
    rows.push([pb, 'p', prod]);
    const box = pe('div', {class: 'pd-leg-p'}, caret, pb);
    box.style.setProperty('--c', cor);
    parts.style.setProperty('--c', cor);
    els.push(box, parts);
  });
  return {rows, els};
}

// ---------- OPs ----------
function pdOps(){
  if(PD.viewer && PD.viewer.from === 'ops') return pdViewer();
  const ops = PD.doc.ops.slice().reverse();
  if(PD.opSel && !ops.some(o => o.id === PD.opSel)) PD.opSel = null;
  const real = t => {const tm = PD.doc.tempo[t.id] || {}; return (tm.s || 0) + (tm.aberto || 0)};
  const card = o => {
    const ts = PD.doc.tarefas.filter(t => t.op === o.id);
    const done = ts.filter(t => t.situacao === 'concluida');
    const prev = ts.reduce((a, t) => a + (pdTp(t) || 0) * (t.qtd || 1), 0);
    const efD = done.filter(t => pdTp(t) && real(t) > 0);
    const ef = efD.length ? efD.reduce((a, t) => a + pdTp(t) * (t.qtd || 1), 0) / efD.reduce((a, t) => a + real(t), 0) : null;
    const tail = (String(o.numero || '').match(/(\d{1,4})\D*$/) || [])[1] || pdIni(o.numero);
    const bar = pe('span', {class: 'pd-prog-v'});
    bar.style.width = (ts.length ? done.length / ts.length * 100 : 0) + '%';
    return pe('button', {type: 'button', class: 'pcard pd-opc' + (PD.opSel === o.id ? ' on' : ''), 'aria-pressed': String(PD.opSel === o.id),
      on: {click: () => {PD.opSel = PD.opSel === o.id ? null : o.id; pdRender()}}},
      pe('span', {class: 'pd-opc-h'}, pe('span', {class: 'pcard-mark', 'aria-hidden': 'true'}, tail),
        pe('span', {class: 'pcard-txt'}, pe('b', {}, o.numero + (o.plano ? ' · ' + o.plano : '')), pe('span', {}, (o.cliente || 'sem cliente') + ' · ' + (o.prazo ? 'prazo ' + pdPrazo(o.prazo) : 'sem prazo'))),
        pdSt(o.situacao)),
      pe('span', {class: 'pd-prog', role: 'progressbar', 'aria-label': 'Tarefas concluídas', 'aria-valuemin': '0', 'aria-valuemax': String(ts.length), 'aria-valuenow': String(done.length)}, bar),
      pe('span', {class: 'pcard-meta'}, pe('span', {}, done.length + '/' + ts.length + ' tarefa(s)'),
        pe('span', {}, 'Real ' + pdFmt(ts.reduce((a, t) => a + real(t), 0)) + (prev ? ' · previsto ' + pdFmt(prev) : '')),
        ef != null ? pe('span', {class: pdEfCls(ef)}, 'eficiência ' + Math.round(ef * 100) + '%') : null));
  };
  return pe('div', {class: 'pd-page'},
    pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-plan'), pe('h2', {}, 'Gerar OP')),
      pdGerar()),
    ops.length ? pe('div', {class: 'pd-opgrid'}, ops.map(card)) : pe('p', {class: 'pd-empty'}, 'Nenhuma OP ainda.'),
    PD.doc.arquivadas ? pe('p', {class: 'pd-mu pd-small'}, PD.doc.arquivadas + ' OP(s) concluída(s) arquivada(s): saem desta lista e seguem no Custos e nos Indicadores.') : null,
    PD.opSel ? pdOpDetail(pdOpOf(PD.opSel)) : null);
}

// Gerar OP: busca (sem acento) e filtros só na tela; o op/gerar é idempotente e cria só o que falta.
function pdGerar(){
  const G = PD.gf, P = PD.doc.planos || [], hoje = pdHoje();
  const dom = new Date(); dom.setDate(dom.getDate() + (7 - dom.getDay()) % 7);
  const fim = pdHoje(dom);   // esta semana: de hoje até domingo
  const atrasado = p => !!p.prazo && p.prazo < hoje && p.status !== 'entregue';
  const uniq = a => [...new Set(a.filter(Boolean))].sort((x, y) => x.localeCompare(y, 'pt-BR'));
  const clientes = uniq(P.map(p => p.cliente)), mats = uniq(P.flatMap(p => p.materiais || []));
  if(!clientes.includes(G.cli)) G.cli = '';
  if(!mats.includes(G.mat)) G.mat = '';
  const pick = (label, todos, list, k) => pe('select', {'aria-label': label, on: {change: e => {G[k] = e.target.value; pdRender()}}},
    pe('option', {value: ''}, todos), list.map(v => pe('option', {value: v, selected: v === G[k]}, v)));
  const chips = (label, k, opts) => pe('div', {class: 'pd-fchips', role: 'group', 'aria-label': label}, pe('span', {class: 'pd-mu pd-small'}, label),
    opts.map(([v, t]) => pe('button', {type: 'button', class: 'pd-fchip', 'aria-pressed': String(G[k] === v), on: {click: () => {G[k] = v; pdRender()}}}, t)));
  const cnt = pe('span', {class: 'cnt pd-gcnt', role: 'status'}), list = pe('div', {class: 'pd-glist'});
  const draw = () => {
    const q = pdNorm(G.q).trim();
    const out = P.filter(p => (G.sit === 'todos' || (G.sit === 'gerada') === !!p.gerada)
      && (!G.cli || p.cliente === G.cli) && (!G.mat || (p.materiais || []).includes(G.mat))
      && (G.prazo === 'todos' || (G.prazo === 'atrasados' ? atrasado(p) : !!p.prazo && p.prazo >= hoje && p.prazo <= fim))
      && (!q || pdNorm([p.nome, p.op, p.cliente, ...(p.produtos || [])].join(' ')).includes(q)))
      .sort((a, b) => (a.prazo || '9999').localeCompare(b.prazo || '9999') || String(a.nome).localeCompare(String(b.nome), 'pt-BR'));
    cnt.textContent = out.length + ' de ' + P.length;
    list.replaceChildren(...(out.length ? out.map(p => pe('article', {class: 'pd-gcard'},
      pe('div', {class: 'pd-gcard-b'},
        pe('div', {class: 'pd-gcard-h'}, pe('b', {}, p.nome || 'Sem nome'), p.op ? pe('span', {class: 'pd-mu'}, p.op) : null,
          pe('span', {class: 'tag pd-due' + (atrasado(p) ? ' pd-late' : '')}, p.prazo ? 'prazo ' + pdPrazo(p.prazo) : 'sem prazo'),
          p.gerada ? pe('span', {class: 'tag pd-gen'}, 'OP já gerada') : null),
        pe('div', {class: 'pd-mu pd-small'}, [p.cliente || 'sem cliente', p.chapas + ' chapa(s)', (p.materiais || []).join(', '), (p.produtos || []).join(', ')].filter(Boolean).join(' · '))),
      pe('button', {type: 'button', class: p.gerada ? '' : 'pri', on: {click: () => pdDo('op/gerar', {plan: p.id}, p.gerada ? 'OP atualizada.' : 'OP gerada.')}},
        p.gerada ? 'Atualizar OP' : 'Gerar OP')))
      : [pe('div', {class: 'pd-empty'}, pe('p', {}, 'Nenhum planejamento com esses filtros.'),
        pe('button', {type: 'button', on: {click: () => {PD.gf = {q: '', cli: '', mat: '', sit: 'todos', prazo: 'todos'}; pdRender()}}}, 'Limpar filtros'))]));
  };
  const busca = pe('input', {type: 'search', value: G.q, placeholder: 'Buscar por nome, OP, cliente ou produto', 'aria-label': 'Buscar planejamento',
    on: {input: e => {G.q = e.target.value; draw()}}});   // filtra enquanto digita, sem servidor e sem redesenhar a tela
  draw();
  return pe('div', {class: 'pd-gf'},
    pe('div', {class: 'pd-bar'}, busca, pick('Cliente', 'Todos os clientes', clientes, 'cli'), pick('Material', 'Todos os materiais', mats, 'mat')),
    pe('div', {class: 'pd-bar'}, chips('Situação', 'sit', [['sem', 'Sem OP'], ['gerada', 'OP já gerada'], ['todos', 'Todos']]),
      chips('Prazo', 'prazo', [['todos', 'Todos'], ['atrasados', 'Atrasados'], ['semana', 'Esta semana']]), cnt),
    list);
}

function pdOpDetail(o){
  const ts = PD.doc.tarefas.filter(t => t.op === o.id);
  const lastOp = tid => {for(let i = PD.doc.eventos.length - 1; i >= 0; i--) if(PD.doc.eventos[i].tarefa === tid) return pdName('operadores', PD.doc.eventos[i].operador); return ''};
  return pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-parts'), pe('h2', {}, o.numero || 'OP'), pe('span', {class: 'cnt'}, ts.length + ' tarefa(s)')),
    pe('div', {class: 'pd-tablewrap'}, pe('table', {class: 'pd-table'},
      pe('thead', {}, pe('tr', {}, ['Etapa', 'Item', 'Situação', 'Operador', 'Tempo', 'Boas', 'Refugo', 'Eficiência', ''].map(h => pe('th', {scope: 'col'}, h)))),
      pe('tbody', {}, ts.map(t => {
        const tm = PD.doc.tempo[t.id] || {};
        return pe('tr', {}, pe('td', {}, pdName('etapas', t.etapa) || t.etapa),
          pe('td', {}, t.chapa ? 'Chapa ' + t.chapa + ' · ' + (t.key || '') : (PD.doc.produtos[t.produto] || t.produto) + ' × ' + t.qtd),
          pe('td', {}, pdSt(t.situacao)), pe('td', {}, lastOp(t.id) || '—'),
          pe('td', {class: 'pd-mono', 'data-tempo': t.id}, pdFmt((tm.s || 0) + (tm.aberto || 0))),
          pe('td', {}, String(t.boas)), pe('td', {}, String(t.refugo)),
          pe('td', {class: tm.ef == null ? '' : pdEfCls(tm.ef)}, tm.ef == null ? '—' : Math.round(tm.ef * 100) + '%'),
          pe('td', {}, t.chapa ? pe('button', {type: 'button', class: 'ghost pd-icon', 'aria-label': 'Ver encaixe da chapa ' + t.chapa,
            on: {click: () => pdOpenViewer(t.id, 'ops')}}, pdIc('i-pd-eye')) : null));
      })))));
}

// ---------- cronoanálise ----------
function pdCrono(){
  const C = PD.crono;
  const prod = pe('select', {'aria-label': 'Produto', on: {change: e => {C.produto = e.target.value; C.res = null}}},
    pe('option', {value: ''}, 'Produto'), Object.entries(PD.doc.produtos).map(([id, n]) => pe('option', {value: id, selected: id === C.produto}, n || id)));
  const et = pe('select', {'aria-label': 'Etapa', on: {change: e => {C.etapa = e.target.value; C.res = null}}},
    pe('option', {value: ''}, 'Etapa'), PD.doc.etapas.map(e => pe('option', {value: e.id, selected: e.id === C.etapa}, e.nome)));
  const marcar = () => {
    const now = performance.now();
    if(C.marca != null) C.ciclos.push(Math.round((now - C.marca) / 10) / 100);
    C.marca = now; C.res = null; pdRender();
  };
  const ritmo = pe('input', {type: 'number', min: '10', max: '300', value: String(C.ritmo), 'aria-label': 'Ritmo %', on: {change: e => {C.ritmo = +e.target.value; C.res = null}}});
  const tol = pe('input', {type: 'number', min: '0', max: '200', value: String(C.tol), 'aria-label': 'Tolerância %', on: {change: e => {C.tol = +e.target.value; C.res = null}}});
  const args = () => ({ciclos_s: C.ciclos, ritmo: C.ritmo / 100, tol: C.tol / 100});
  const calcular = async () => {
    try{C.res = await api('/api/local/producao/crono/calcular', args())}catch(e){toast(e.message, 'bad')}
    pdRender();
  };
  const salvar = () => pdDo('tempo/salvar', Object.assign({produto: C.produto, etapa: C.etapa}, args()), 'Tempo salvo.');
  const r = C.res, n2 = v => (Math.round(v * 100) / 100).toLocaleString('pt-BR');
  const tile = (label, val, cls) => pe('div', {class: 'pd-tile' + (cls ? ' ' + cls : '')}, pe('span', {}, label), pe('b', {}, val));
  const big = (label, cls, fn) => pe('button', {type: 'button', class: 'pd-act ' + cls, on: {click: fn}}, label);
  return pe('div', {class: 'pd-page'},
    pe('div', {class: 'pd-cols'},
      pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-pd-clock'), pe('h2', {}, 'Cronômetro'), pe('span', {class: 'cnt'}, C.ciclos.length + ' ciclo(s)')),
        pe('div', {class: 'pd-bar pd-bar2'}, prod, et),
        pe('div', {id: 'pdCronoNow', class: 'pd-watch', role: 'timer', 'aria-label': 'Cronômetro'}, C.marca == null ? '0.0 s' : ''),
        pe('div', {class: 'pd-bar'}, big(C.marca == null ? 'Iniciar cronômetro' : 'Marcar ciclo', 'pd-ok', marcar),
          big('Parar', '', () => {C.marca = null; pdRender()}),
          big('Zerar', '', () => {C.ciclos = []; C.marca = null; C.res = null; pdRender()})),
        C.ciclos.length ? pe('ol', {class: 'pd-ciclos', 'aria-label': 'Ciclos'}, C.ciclos.map((c, i) => pe('li', {class: 'pd-cchip'}, pe('span', {class: 'pd-mu'}, (i + 1) + 'º'), ' ' + n2(c) + ' s',
          pe('button', {type: 'button', class: 'pd-x', 'aria-label': 'Remover ciclo ' + (i + 1), on: {click: () => {C.ciclos.splice(i, 1); C.res = null; pdRender()}}}, pdIc('i-x')))))
          : pe('p', {class: 'pd-mu'}, 'Toque em Iniciar cronômetro e depois em Marcar ciclo a cada peça.')),
      pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-fit'), pe('h2', {}, 'Resultado')),
        pe('div', {class: 'pd-bar pd-bar2'}, pe('label', {class: 'pd-num'}, 'Ritmo % ', ritmo), pe('label', {class: 'pd-num'}, 'Tolerância % ', tol)),
        pe('div', {class: 'pd-tiles'},
          tile('Média', r ? n2(r.media) + ' s' : '—'), tile('Desvio', r ? n2(r.desvio) + ' s' : '—'),
          tile('Ciclos rec.', r ? String(r.n) + (r.n > r.ciclos ? ' · faltam ' + (r.n - r.ciclos) : ' · suficiente') : '—'),
          tile('TN', r ? n2(r.tn) + ' s' : '—'), tile('Tempo padrão (TP)', r ? n2(r.tp) + ' s' : '—', 'pd-tile-tp')),
        pe('p', {class: 'pd-mu pd-small'}, 'Ciclos recomendados com 95% de confiança e erro de ±5%.'),
        pe('div', {class: 'pd-bar'},
          pe('button', {type: 'button', disabled: C.ciclos.length < 2, on: {click: calcular}}, 'Calcular'),
          pe('button', {type: 'button', class: 'pri', disabled: !(C.produto && C.etapa && C.ciclos.length >= 2), on: {click: salvar}}, 'Salvar tempo')))),
    pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-models'), pe('h2', {}, 'Tempos salvos'), pe('span', {class: 'cnt'}, String(PD.doc.tempos.length))),
      pe('div', {class: 'pd-tablewrap'}, pe('table', {class: 'pd-table'}, pe('thead', {}, pe('tr', {}, ['Produto', 'Etapa', 'TN', 'TP', 'Origem', 'Em'].map(h => pe('th', {scope: 'col'}, h)))),
        pe('tbody', {}, PD.doc.tempos.slice(-200).reverse().map(x => pe('tr', {},
          pe('td', {}, PD.doc.produtos[x.produto] || x.produto), pe('td', {}, pdName('etapas', x.etapa) || x.etapa),
          pe('td', {class: 'pd-mono'}, n2(x.tn_s) + ' s'), pe('td', {class: 'pd-mono'}, n2(x.tp_s) + ' s'),
          pe('td', {}, pe('span', {class: 'tag' + (x.origem === 'cronoanalise' ? ' on' : '')}, x.origem === 'cronoanalise' ? 'Cronoanálise' : 'Apontamento')),
          pe('td', {}, String(x.em || '').replace(/^(\d{4})-(\d\d)-(\d\d)T(\d\d:\d\d).*/, '$3/$2/$1 $4')))))))));
}

// ---------- cadastros ----------
function pdCad(){
  const etRow = e => {
    const nome = pe('input', {value: e ? e.nome : '', maxlength: '40', 'aria-label': 'Nome da etapa', placeholder: 'Nova etapa'});
    const ordem = pe('input', {type: 'number', min: '1', max: '99', value: String(e ? e.ordem : PD.doc.etapas.length + 1), 'aria-label': 'Ordem', class: 'pd-ordem'});
    const por = pe('select', {'aria-label': 'Tarefa por', class: 'pd-chipsel'}, [['chapa', 'por chapa'], ['produto', 'por produto']].map(([v, l]) =>
      pe('option', {value: v, selected: e ? e.por === v : v === 'produto'}, l)));
    const row = () => Object.assign(e ? {id: e.id} : {}, {nome: nome.value, ordem: parseInt(ordem.value, 10) || 1, por: por.value});
    return pe('div', {class: 'pd-row' + (e ? '' : ' pd-row-new')},
      pe('span', {class: 'pd-av', 'aria-hidden': 'true'}, e ? String(e.ordem) : pdIc('i-plus')), nome, ordem, por,
      pe('div', {class: 'pd-row-a'},
        pe('button', {type: 'button', class: e ? '' : 'pri', on: {click: () => pdDo('etapa/salvar', {row: row()}, 'Etapa salva.')}}, e ? 'Salvar' : 'Adicionar'),
        e ? pe('button', {type: 'button', class: 'danger', on: {click: async () => {if(await ask('Apagar a etapa ' + e.nome + '?', 'Apagar', true)) pdDo('etapa/apagar', {id: e.id})}}}, 'Apagar') : null));
  };
  const opRow = o => {
    const nome = pe('input', {value: o ? o.nome : '', maxlength: '60', 'aria-label': 'Nome do operador', placeholder: 'Novo operador'});
    const cod = pe('input', {type: 'password', inputmode: 'numeric', maxlength: '4', pattern: '[0-9]{4}', autocomplete: 'new-password', class: 'pd-cod',
      'aria-label': 'Código de 4 dígitos', placeholder: o ? 'novo código' : 'código 4 dígitos'});
    const txt = pe('span', {}, !o || o.ativo ? 'Ativo' : 'Inativo');
    const ativo = pe('input', {type: 'checkbox', checked: !o || o.ativo, 'aria-label': 'Ativo',
      on: {change: () => {txt.textContent = ativo.checked ? 'Ativo' : 'Inativo'; pill.classList.toggle('off', !ativo.checked)}}});
    const pill = pe('label', {class: 'pd-pill' + (!o || o.ativo ? '' : ' off')}, ativo, txt);
    const row = () => Object.assign(o ? {id: o.id} : {}, {nome: nome.value, ativo: ativo.checked}, cod.value ? {codigo: cod.value} : {});
    const showCod = !o || PD.novoCod[o.id];
    return pe('div', {class: 'pd-row' + (o ? '' : ' pd-row-new')},
      pe('span', {class: 'pd-av', 'aria-hidden': 'true'}, o ? pdIni(o.nome) : pdIc('i-plus')), nome,
      showCod ? cod : pe('button', {type: 'button', class: 'ghost', on: {click: () => {PD.novoCod[o.id] = true; pdRender()}}}, pdIc('i-lock'), 'Novo código'),
      pill,
      pe('div', {class: 'pd-row-a'},
        pe('button', {type: 'button', class: o ? '' : 'pri', on: {click: async () => {
          if(await pdDo('operador/salvar', {row: row()}, 'Operador salvo.') && o){delete PD.novoCod[o.id]; pdRender()}
        }}}, o ? 'Salvar' : 'Adicionar')));
  };
  return pe('div', {class: 'pd-cols'},
    pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-nest'), pe('h2', {}, 'Etapas'), pe('span', {class: 'cnt'}, String(PD.doc.etapas.length))),
      pe('div', {class: 'pd-rows'}, PD.doc.etapas.map(etRow), etRow(null))),
    pe('section', {class: 'sec pd-box'}, pe('div', {class: 'sh'}, pdIc('i-parts'), pe('h2', {}, 'Operadores'), pe('span', {class: 'cnt'}, String(PD.doc.operadores.length))),
      pe('div', {class: 'pd-rows'}, PD.doc.operadores.map(opRow), opRow(null))));
}

/* Registro no app.js (NestLocal): open() ao entrar; o presence chama refresh() quando local.producao != rev(). */
const PD_LIVE = {
  async open(){await pdFetch(); pdRender()},
  rev: () => PD.doc ? PD.doc.rev : null,
  refresh: async () => {
    if(!PD.doc || !pdVisible()) return;
    if(!await pdFetch()) return;
    const el = document.activeElement, host = pdHost();
    if(host.contains(el) && /^(INPUT|SELECT)$/.test(el.tagName)) return;   // não pisa no campo em uso; o próximo aviso redesenha
    pdRender();
  },
};

(function pdMount(){
  const svg = document.querySelector('svg symbol') && document.querySelector('svg symbol').parentNode;
  const sym = (id, vb, sw) => {
    const s = document.createElementNS(SVGNS, 'symbol');
    s.id = id;
    s.setAttribute('viewBox', vb);
    if(sw) s.setAttribute('stroke-width', sw);
    svg.appendChild(s);
    return s;
  };
  if(svg && !document.getElementById('i-factory')){
    sym('i-factory', '9 9 30 30', '2.3').innerHTML = '<path d="M12 35V21l7 4v-4l7 4v-4l7 4V13h3v22z"/><path d="M17 30h3M24 30h3"/>';   // constante, sem dado do usuário
    // os testes contam só duas atribuições de innerHTML: os ícones novos vão por createElementNS
    sym('i-pd-clock', '0 0 24 24').append(ps('circle', {cx: 12, cy: 13, r: 8}), ps('path', {d: 'M12 9v4l2.5 2.5M10 2h4'}));
    sym('i-pd-eye', '0 0 24 24').append(ps('path', {d: 'M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z'}), ps('circle', {cx: 12, cy: 12, r: 3}));
  }
  const presets = document.querySelector('.nav[data-view="presets"]');
  if(presets && !document.querySelector('.nav[data-view="producao"]')){
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'nav';
    b.dataset.view = 'producao';
    b.dataset.local = 'producao';
    b.dataset.tip = 'Produção';
    b.setAttribute('aria-label', 'Produção');
    b.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-factory"/></svg><span>Produção</span>';
    presets.parentNode.insertBefore(b, presets);
  }
  const main = document.querySelector('main');
  if(main && !document.getElementById('prdboard')){
    const sec = document.createElement('section');
    sec.className = 'board';
    sec.id = 'prdboard';
    sec.setAttribute('aria-label', 'Produção');
    sec.append(pe('div', {id: 'producaoRoot'}));
    const plan = document.getElementById('planboard');
    (plan ? plan.parentNode : main).insertBefore(sec, plan);
  }
  window.NestLocal.views.producao = PD_LIVE;
  if(main && main.dataset.view === 'producao') PD_LIVE.open();
})();
