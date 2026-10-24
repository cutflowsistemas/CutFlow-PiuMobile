/* Tela de custos. Só textContent: nome de material, produto, cliente e etapa nunca viram HTML. */
const CU = {doc: null, plan: '', res: null, chain: Promise.resolve(), tab: 'pedido', q: '', filtro: null, focus: null, novoKey: ''};
const CU_TABS = [['pedido', 'Custo do pedido', 'i-cost'], ['precos', 'Preços e taxas', 'i-edit'], ['como', 'Como é calculado', 'i-plan']];
const CU_ORIGEM = {real: 'Real', tp: 'Estimado', sem_tempo: 'Sem tempo'};
const CU_CORES = ['var(--ok)', 'var(--alt)', 'var(--warn)', '#f472b6', '#2dd4bf', '#a78bfa', '#fb923c', '#94a3b8'];
const SVG_NS = 'http://www.w3.org/2000/svg';

const cuBR = (n, d = 2) => n == null || !isFinite(n) ? '—' : Number(n).toLocaleString('pt-BR', {minimumFractionDigits: d, maximumFractionDigits: d});
const cuMoney = n => n == null || !isFinite(n) ? '—' : 'R$ ' + cuBR(n);
const cuPct = (v, d = 0) => cuBR(v * 100, d) + '%';
// Busca sem acento e sem caixa: "aco" acha "AÇO".
const cuFold = s => String(s || '').normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase();
const cuCortado = p => p.status === 'cortado' || p.status === 'entregue';
function cuDur(h){
  const s = Math.round((h || 0) * 3600);
  if(s < 60) return s + ' s';
  const m = Math.floor(s / 60);
  if(m < 10) return m + ' min' + (s % 60 ? ' ' + (s % 60) + ' s' : '');
  if(m < 60) return m + ' min';
  return Math.floor(m / 60) + ' h ' + String(m % 60).padStart(2, '0') + ' min';
}

function cuEl(tag, props, kids){
  const el = document.createElement(tag);
  for(const [k, v] of Object.entries(props || {})){
    if(k === 'text') el.textContent = v;
    else if(k === 'on') for(const [ev, fn] of Object.entries(v)) el.addEventListener(ev, fn);
    else if(k in el && k !== 'list') el[k] = v;
    else el.setAttribute(k, v);
  }
  for(const c of kids || []) if(c != null) el.appendChild(typeof c === 'string' ? document.createTextNode(c) : c);
  return el;
}
const cuIc = id => {
  const s = document.createElementNS(SVG_NS, 'svg'), u = document.createElementNS(SVG_NS, 'use');
  s.setAttribute('class', 'ic');
  s.setAttribute('aria-hidden', 'true');
  u.setAttribute('href', '#' + id);
  s.appendChild(u);
  return s;
};
const cuSec = (title, kids, cls) => cuEl('section', {className: 'sec cu-box' + (cls ? ' ' + cls : '')}, [cuEl('h2', {className: 'cu-h', text: title}), ...kids]);
const cuOrig = o => cuEl('span', {className: 'st cu-o-' + (CU_ORIGEM[o] ? o : 'sem_tempo'), text: CU_ORIGEM[o] || String(o || '')});

function cuTable(head, rows, cls){
  return cuEl('div', {className: 'cu-scroll'}, [cuEl('table', {className: 'cu-table ' + (cls || '')}, [
    cuEl('thead', {}, [cuEl('tr', {}, head.map(h => cuEl('th', {scope: 'col', text: h})))]),
    cuEl('tbody', {}, rows.map(r => cuEl('tr', {}, r.map(c => c instanceof Node ? cuEl('td', {}, [c]) : cuEl('td', {text: c == null ? '' : String(c)})))))
  ])]);
}

function cuFetch(){
  const job = CU.chain.then(async () => {
    const doc = await api('/api/local/custos');
    const newer = !CU.doc || doc.rev > CU.doc.rev;
    if(!CU.doc || doc.rev >= CU.doc.rev) CU.doc = doc;
    return newer;
  });
  CU.chain = job.catch(() => {});
  return job;
}

async function cuPlan(){
  CU.res = null;
  if(!CU.plan) return;
  try{CU.res = await api('/api/local/custos/plano/' + encodeURIComponent(CU.plan))}
  catch(e){CU.res = {erro: e.message}}
}

// Gravações em fila: blur num campo e Enter no seguinte não saem com a mesma rev.
async function cuSend(path, body){
  const job = CU.chain.then(async () => {
    try{
      CU.doc = await api('/api/local/custos/' + path, {rev: CU.doc.rev, ...body});
      toast('Salvo', 'ok');
    }catch(e){
      toast(e.status === 409 ? 'Alterado em outro aparelho. Recarregado.' : e.message, 'bad');
      try{const doc = await api('/api/local/custos'); if(doc.rev >= CU.doc.rev) CU.doc = doc}catch(_){}
    }
  });
  CU.chain = job.catch(() => {});
  await job;
  await cuPlan();
  cuRender();
}

function cuNum(input){
  const v = Number(String(input.value).replace(',', '.'));
  return input.value.trim() === '' || !isFinite(v) || v < 0 ? null : v;
}

// Salva ao sair do campo ou no Enter, uma vez por valor.
function cuCommit(input, fn){
  input.dataset.last = input.value;
  const go = () => {if(input.value === input.dataset.last) return; input.dataset.last = input.value; fn()};
  input.addEventListener('change', go);
  input.addEventListener('keydown', e => {if(e.key === 'Enter'){e.preventDefault(); go()}});
}

function cuChips(label, opts, cur, pick){
  const box = cuEl('div', {className: 'cu-chips', role: 'group', 'aria-label': label});
  for(const [v, t] of opts){
    box.appendChild(cuEl('button', {type: 'button', className: 'cu-chip', 'aria-pressed': String(v === cur), text: t, on: {click: ev => {
      for(const b of box.children) b.setAttribute('aria-pressed', String(b === ev.currentTarget));
      pick(v);
    }}}));
  }
  return box;
}

function cuMoneyIn(props, suffix){
  const input = cuEl('input', {type: 'number', min: '0', step: '0.01', inputMode: 'decimal', placeholder: '0,00', ...props});
  return [cuEl('label', {className: 'cu-money'}, [cuEl('span', {text: 'R$'}), input, suffix ? cuEl('span', {text: suffix}) : null]), input];
}

function cuGoto(f, key){
  CU.tab = 'precos';
  CU.focus = f;
  if(key != null && !CU.doc.keys.includes(key)){CU.novoKey = key; CU.focus = 'novo:valor'}
  cuRender();
}

// ---------- aba 2: preços e taxas ----------
function cuPrecos(){
  const d = CU.doc, by = Object.fromEntries(d.precos.map(p => [p.key, p]));
  const MODOS = [['chapa', 'por chapa'], ['m2', 'por m²']];
  const rows = d.keys.map(key => {
    const p = by[key];
    let modo = p ? p.modo : 'chapa';
    const [box, val] = cuMoneyIn({value: p ? String(p.valor) : '', 'aria-label': 'Preço de ' + key, 'data-f': 'preco:' + key});
    const save = () => {
      const v = cuNum(val);
      if(v == null){
        if(!p && val.value.trim() === '') return;
        toast('Preço inválido.', 'bad');
        val.value = val.dataset.last = p ? String(p.valor) : '';
        return;
      }
      cuSend('upsert', {entity: 'precos', row: {...(p ? {id: p.id} : {}), key, modo, valor: v}});
    };
    cuCommit(val, save);
    const chips = cuChips('Cobrança de ' + key, MODOS, modo, m => {if(m === modo) return; modo = m; if(p) save()});
    const name = cuEl('div', {className: 'cu-key'}, [cuEl('b', {text: key}), p ? null : cuEl('span', {className: 'tag pend', text: 'sem preço'})]);
    const del = p ? cuEl('button', {type: 'button', className: 'cu-icon', 'aria-label': 'Excluir preço de ' + key, title: 'Excluir preço',
      on: {click: async () => {if(await ask('Excluir o preço de ' + key + '?', 'Excluir', true)) cuSend('delete', {entity: 'precos', id: p.id})}}}, [cuIc('i-trash')])
      : cuEl('span', {className: 'cu-icon-sp'});
    return cuEl('div', {className: 'cu-row' + (p ? '' : ' cu-row-sem')}, [name, chips, box, del]);
  });
  // Material que ainda não aparece em nenhum encaixe.
  let novoModo = 'chapa';
  const key = cuEl('input', {type: 'text', maxLength: 120, placeholder: 'Material · espessura', value: CU.novoKey, 'aria-label': 'Material e espessura', 'data-f': 'novo:key'});
  const [vbox, val] = cuMoneyIn({'aria-label': 'Preço do novo material', 'data-f': 'novo:valor'});
  const add = () => {
    const v = cuNum(val);
    if(!key.value.trim()) return toast('Informe o material.', 'bad');
    if(v == null) return toast('Preço inválido.', 'bad');
    CU.novoKey = '';
    cuSend('upsert', {entity: 'precos', row: {key: key.value.trim(), modo: novoModo, valor: v}});
  };
  key.addEventListener('input', () => {CU.novoKey = key.value});
  val.addEventListener('keydown', e => {if(e.key === 'Enter'){e.preventDefault(); add()}});
  rows.push(cuEl('div', {className: 'cu-row cu-row-new'}, [key, cuChips('Cobrança do novo material', MODOS, 'chapa', m => {novoModo = m}), vbox,
    cuEl('button', {type: 'button', className: 'pri', on: {click: add}}, [cuIc('i-plus'), 'Adicionar'])]));
  return cuSec('Preço da chapa', [
    cuEl('p', {className: 'cu-hint', text: 'Os materiais dos encaixes já aparecem aqui. Preço por chapa inteira ou por m² da chapa.'}),
    d.keys.length ? null : cuEl('p', {className: 'cu-hint', text: 'Nenhum material encaixado ainda.'}),
    cuEl('div', {className: 'cu-rows'}, rows)]);
}

const cuEtapas = d => [...d.etapas, ...d.horas.filter(h => !d.etapas.some(e => e.id === h.id)).map(h => ({id: h.id, nome: h.id}))];

function cuHoras(){
  const d = CU.doc, taxa = Object.fromEntries(d.horas.map(h => [h.id, h]));
  const rows = cuEtapas(d).map(e => {
    const [box, val] = cuMoneyIn({value: taxa[e.id] ? String(taxa[e.id].valor) : '', 'aria-label': 'Custo-hora de ' + e.nome, 'data-f': 'hora:' + e.id}, '/ h');
    cuCommit(val, () => {
      const v = cuNum(val);
      if(v == null){
        if(!taxa[e.id] && val.value.trim() === '') return;
        toast('Custo-hora inválido.', 'bad');
        val.value = val.dataset.last = taxa[e.id] ? String(taxa[e.id].valor) : '';
        return;
      }
      cuSend('upsert', {entity: 'horas', row: {id: e.id, valor: v}});
    });
    return cuEl('div', {className: 'cu-row'}, [cuEl('div', {className: 'cu-key'}, [cuEl('b', {text: e.nome}),
      taxa[e.id] ? null : cuEl('span', {className: 'tag pend', text: 'sem custo-hora'})]), box]);
  });
  return cuSec('Custo-hora por etapa', [
    cuEl('p', {className: 'cu-hint', text: 'Mão de obra mais máquina, um valor por hora. Vale para o tempo apontado e para o estimado.'}),
    cuEl('div', {className: 'cu-rows'}, rows)]);
}

function cuSobra(){
  const pct = String(CU.doc.config.refugoPct || 0);
  const range = cuEl('input', {type: 'range', min: '0', max: '100', step: '1', value: pct, 'aria-label': 'Sobra que volta ao estoque, em %'});
  const num = cuEl('input', {type: 'number', min: '0', max: '100', step: '1', value: pct, 'aria-label': 'Sobra que volta ao estoque, em %', 'data-f': 'refugo'});
  const save = v => cuSend('upsert', {entity: 'config', row: {refugoPct: v}});
  range.addEventListener('input', () => {num.value = range.value});
  range.addEventListener('change', () => {num.dataset.last = num.value; save(Number(range.value))});
  cuCommit(num, () => {
    const v = cuNum(num);
    if(v == null || v > 100){toast('Percentual inválido.', 'bad'); num.value = num.dataset.last = range.value; return}
    range.value = String(v);
    save(v);
  });
  return cuSec('Sobra que volta ao estoque', [
    cuEl('div', {className: 'cu-sobra'}, [range, cuEl('label', {className: 'cu-money'}, [num, cuEl('span', {text: '%'})])]),
    cuEl('p', {className: 'cu-hint', text: 'Parte da sobra de cada chapa que volta ao estoque e sai do custo do pedido. Com 0%, a chapa inteira entra no custo.'})]);
}

// ---------- aba 1: custo do pedido ----------
function cuCsv(){
  const r = CU.res;
  if(!r || !r.produtos) return;
  // Célula que começa com = + - @ abriria fórmula na planilha.
  const cell = v => {let s = v == null ? '' : String(v); if(/^[=+\-@\t\r]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'};
  const n = v => v == null || !isFinite(v) ? '' : String(Math.round(v * 10000) / 10000).replace('.', ',');
  const L = [['Produto', 'Qtd', 'Área m²', 'Material', ...r.etapas.map(e => e.nome + ' h'), ...r.etapas.map(e => e.nome + ' R$'), 'Total', 'Unitário'].map(cell).join(';')];
  for(const p of r.produtos) L.push([cell(p.nome), n(p.qtd), n(p.area_m2), n(p.material), ...r.etapas.map(e => n(p.etapas[e.id].horas)), ...r.etapas.map(e => n(p.etapas[e.id].custo)), n(p.total), n(p.unitario)].join(';'));
  L.push('');
  L.push(['Chapa', 'Material', 'Área m²', 'Usado m²', 'Peças', 'Material R$', 'Corte mm', 'Contornos'].map(cell).join(';'));
  for(const c of r.chapas) L.push([cell(c.nn), cell(c.key), n(c.area_m2), n(c.usado_m2), n(c.pecas), n(c.material), n(c.corte_mm), n(c.contornos)].join(';'));
  const blob = new Blob(['﻿' + L.join('\r\n')], {type: 'text/csv;charset=utf-8'});
  const a = cuEl('a', {href: URL.createObjectURL(blob), download: 'custos-' + (r.plan.nome || r.plan.id).replace(/[^\w.-]+/g, '_').slice(0, 60) + '.csv'});
  document.body.appendChild(a);
  a.click();
  setTimeout(() => {URL.revokeObjectURL(a.href); a.remove()}, 0);
}

const cuPlanTxt = p => p.nome + (p.op ? ' · OP ' + p.op : '') + (p.cliente ? ' · ' + p.cliente : '') + (p.encaixado ? '' : ' (sem encaixe)');

// Opções do select pela busca e pelo chip; o planejamento escolhido fica sempre na lista.
function cuOptions(sel){
  const q = cuFold(CU.q).trim();
  const list = CU.doc.planos.filter(p => p.id === CU.plan || ((CU.filtro !== 'cortados' || cuCortado(p)) &&
    (!q || cuFold([p.nome, p.op, p.cliente, ...(p.produtos || [])].join(' ')).includes(q))));
  const vazio = !list.some(p => p.id !== CU.plan);
  sel.replaceChildren(cuEl('option', {value: '', text: vazio && (q || CU.filtro === 'cortados') ? 'Nenhum planejamento encontrado' : 'Escolha um planejamento'}),
    ...list.map(p => cuEl('option', {value: p.id, text: cuPlanTxt(p)})));
  sel.value = CU.plan;
}

function cuBarra(){
  const d = CU.doc;
  if(CU.filtro == null) CU.filtro = d.planos.some(cuCortado) ? 'cortados' : 'todos';
  const sel = cuEl('select', {'aria-label': 'Planejamento', on: {change: async () => {CU.plan = sel.value; CU.tab = 'pedido'; await cuPlan(); cuRender()}}});
  cuOptions(sel);
  const busca = cuEl('input', {type: 'search', value: CU.q, placeholder: 'Buscar nome, OP, cliente ou produto', 'aria-label': 'Buscar planejamento', 'data-f': 'busca',
    on: {input: () => {CU.q = busca.value; cuOptions(sel)}}});
  return cuEl('div', {className: 'cu-bar'}, [
    busca,
    cuChips('Quais planejamentos', [['cortados', 'Cortados'], ['todos', 'Todos']], CU.filtro, v => {CU.filtro = v; cuOptions(sel)}),
    sel,
    cuEl('button', {type: 'button', disabled: !(CU.res && CU.res.produtos), on: {click: cuCsv}}, [cuIc('i-export'), 'CSV'])]);
}

function cuAvisos(r){
  const out = [];
  const card = (txt, label, fn) => cuEl('div', {className: 'cu-warn', role: 'status'}, [cuEl('span', {text: txt}),
    label ? cuEl('button', {type: 'button', className: 'cu-warn-b', text: label, on: {click: fn}}) : null]);
  for(const k of [...new Set(r.chapas.filter(c => c.preco == null).map(c => c.key))])
    out.push(card('Falta preço para ' + k, 'Cadastrar preço', () => cuGoto('preco:' + k, k)));
  for(const e of r.etapas.filter(e => e.origem !== 'sem_tempo' && e.taxa == null))
    out.push(card('Falta custo-hora para a etapa ' + e.nome, 'Cadastrar custo-hora', () => cuGoto('hora:' + e.id)));
  // Os dois casos acima já viraram cartão com ação; os outros avisos saem como texto.
  for(const a of r.avisos) if(!/^Sem (preço para|custo-hora para a etapa) /.test(a)) out.push(card(a));
  if(!r.producao) out.push(card('Sem o módulo Produção: as etapas ficam sem tempo.'));
  return out.length ? cuEl('div', {className: 'cu-warns'}, out) : null;
}

function cuResumo(r){
  const t = r.totais, ch = r.chapas;
  let mat = ch.length + (ch.length === 1 ? ' chapa' : ' chapas');
  const sem = ch.filter(c => c.preco == null).length;
  if(sem) mat += ' · ' + sem + ' sem preço';
  else if(ch.length && ch.every(c => c.modo === 'chapa' && c.preco === ch[0].preco)) mat += ' × ' + cuMoney(ch[0].preco);
  else if(ch.length) mat += ' · ' + cuBR(ch.reduce((a, c) => a + c.area_m2, 0), 2) + ' m²';
  const real = r.etapas.filter(e => e.origem === 'real').reduce((a, e) => a + e.horas, 0);
  const tp = r.etapas.some(e => e.origem === 'tp');
  const mo = real ? cuDur(real) + ' apontados' + (tp ? ' + estimado' : '') : tp ? 'estimado' : 'sem tempo';
  const prods = r.produtos.filter(p => p.qtd > 0);
  const one = prods.length === 1 ? prods[0] : null;
  const card = (k, v, sub, cls) => cuEl('div', {className: 'cu-sum' + (cls ? ' ' + cls : '')}, [cuEl('span', {text: k}), cuEl('b', {text: v}), cuEl('small', {text: sub})]);
  return cuEl('div', {className: 'cu-sums'}, [
    card('Material', cuMoney(t.material), mat),
    card('Mão de obra e máquina', cuMoney(t.tempo), mo),
    card('Total do pedido', cuMoney(t.total), t.chapas + ' chapas · ' + cuBR(t.corte_mm / 1000, 1) + ' m de corte', 'cu-sum-ac'),
    card('Custo por unidade', one ? cuMoney(one.unitario) : '—', one ? one.qtd + ' × ' + one.nome : prods.length ? 'veja por produto' : 'sem quantidade')]);
}

function cuComposicao(r){
  const parts = [['Material', r.totais.material || 0], ...r.etapas.filter(e => e.custo > 0).map(e => [e.nome, e.custo])].filter(p => p[1] > 0);
  const tot = parts.reduce((a, p) => a + p[1], 0);
  if(!(tot > 0)) return cuSec('Composição do custo', [cuEl('p', {className: 'cu-hint', text: 'Sem custo calculado ainda: cadastre preços e custo-hora.'})]);
  const bar = cuEl('div', {className: 'cu-stack', role: 'img', 'aria-label': parts.map(p => p[0] + ' ' + cuPct(p[1] / tot)).join(', ')});
  const leg = cuEl('ul', {className: 'cu-leg'});
  parts.forEach(([nome, v], i) => {
    const seg = cuEl('span');
    seg.style.width = (v / tot * 100) + '%';
    seg.style.background = i ? CU_CORES[(i - 1) % CU_CORES.length] : 'var(--ac)';
    bar.appendChild(seg);
    const sw = cuEl('i');
    sw.style.background = seg.style.background;
    leg.appendChild(cuEl('li', {}, [sw, cuEl('span', {text: nome}), cuEl('b', {text: cuPct(v / tot)}), cuEl('span', {className: 'cu-mu', text: cuMoney(v)})]));
  });
  return cuSec('Composição do custo', [bar, leg]);
}

function cuPorProduto(r){
  const cards = r.produtos.map(p => cuEl('div', {className: 'cu-prod'}, [
    cuEl('div', {className: 'cu-prod-t'}, [cuEl('b', {text: p.nome}),
      cuEl('span', {className: 'cu-mu', text: p.qtd + ' un · ' + cuBR(p.area_m2, 3) + ' m² de peças'})]),
    cuEl('div', {className: 'cu-prod-v'}, [cuEl('b', {text: cuMoney(p.unitario)}), cuEl('span', {className: 'cu-mu', text: p.unitario == null ? 'total ' + cuMoney(p.total) : 'por unidade · total ' + cuMoney(p.total)})])]));
  return cuSec('Por produto', [cuEl('div', {className: 'cu-prods'}, cards),
    cuEl('p', {className: 'cu-hint', text: 'Material dividido pela área das peças de cada produto.'})]);
}

function cuPorEtapa(r){
  const rows = r.etapas.map(e => [e.nome, e.origem === 'sem_tempo' ? '—' : cuDur(e.horas), cuOrig(e.origem),
    e.custo == null ? cuEl('span', {className: 'cu-mu', text: e.origem === 'sem_tempo' ? '—' : 'sem custo-hora'}) : cuMoney(e.custo)]);
  const leg = cuEl('ul', {className: 'cu-oleg'}, [['real', 'apontado no tablet'], ['tp', 'cronoanálise'], ['sem_tempo', 'não entra no custo']]
    .map(([o, t]) => cuEl('li', {}, [cuOrig(o), cuEl('span', {text: t})])));
  return cuSec('Por etapa', [cuTable(['Etapa', 'Tempo', 'Origem', 'Custo'], rows, 'cu-etapas'), leg]);
}

function cuPorChapa(r){
  const t = r.totais;
  const rows = r.chapas.map(c => {
    const a = c.aproveitamento;
    const bar = cuEl('span', {className: 'cu-mini ' + (a == null ? '' : a >= .75 ? 'cu-good' : a >= .55 ? 'cu-mid' : 'cu-low')}, [cuEl('i')]);
    bar.firstChild.style.width = a == null ? '0' : Math.min(100, a * 100) + '%';
    return [c.nn, c.key, cuEl('span', {className: 'cu-aprov'}, [bar, cuEl('span', {text: a == null ? '—' : cuPct(a, 1)})]),
      String(c.pecas), cuBR(c.corte_mm / 1000, 2) + ' m', c.material == null ? cuEl('span', {className: 'tag pend', text: 'sem preço'}) : cuMoney(c.material)];
  });
  return cuEl('details', {className: 'sec cu-box cu-chapas'}, [
    cuEl('summary', {}, [cuEl('span', {className: 'cu-h', text: 'Por chapa'}),
      cuEl('span', {className: 'cu-mu', text: t.chapas + (t.chapas === 1 ? ' chapa' : ' chapas') + ' · corte total ' + cuBR(t.corte_mm / 1000, 1) + ' m · ' + t.contornos + ' contornos'})]),
    cuTable(['Chapa', 'Material', 'Aproveitamento', 'Peças', 'Corte', 'Material R$'], rows)]);
}

function cuPedido(){
  const kids = [cuBarra()], r = CU.res;
  if(!CU.plan) kids.push(cuEl('p', {className: 'cu-empty', text: CU.doc.planos.length ? 'Escolha um planejamento para ver o custo.' : 'Nenhum planejamento ainda.'}));
  else if(r && r.erro) kids.push(cuEl('div', {className: 'cu-warn', text: r.erro}));
  else if(r && r.produtos){
    kids.push(cuAvisos(r), cuResumo(r), cuComposicao(r),
      cuEl('div', {className: 'cu-cols'}, [cuPorProduto(r), cuPorEtapa(r)]), cuPorChapa(r));
  }
  return cuEl('div', {className: 'cu-page'}, kids);
}

// ---------- aba 3: como é calculado (estático) ----------
function cuComo(){
  const f = (t, x) => cuEl('div', {className: 'cu-f'}, [cuEl('b', {text: t}), cuEl('code', {text: x})]);
  const ex = [['Material', '2 chapas × R$ 100,00', 'R$ 200,00'], ['Corte (Ana, apontado)', '50 min × R$ 60,00/h', 'R$ 50,00'],
    ['Montagem (Beto, estimado)', '2 × 125 s = 250 s × R$ 36,00/h', 'R$ 2,50']];
  return cuEl('div', {className: 'cu-page'}, [
    cuSec('As três contas', [
      f('Material', 'preço da chapa (inteira ou m² × preço) − sobra que volta ao estoque'),
      f('Tempo', 'horas da etapa × custo-hora da etapa'),
      f('Unitário', '(material + tempo do produto) ÷ quantidade'),
      cuEl('p', {className: 'cu-hint', text: 'Numa chapa com vários produtos, o material é dividido pela área das peças de cada um.'})]),
    cuSec('De onde vem o tempo', [cuTable(['Origem', 'Quando', 'Conta'], [
      [cuOrig('real'), 'Alguém apontou a tarefa no tablet', 'soma de iniciar até pausar ou concluir'],
      [cuOrig('tp'), 'Não houve apontamento, mas há cronoanálise', 'tempo padrão × quantidade'],
      [cuOrig('sem_tempo'), 'Nenhum dos dois', 'a etapa não entra no custo']])]),
    cuSec('Exemplo', [
      cuEl('p', {className: 'cu-hint', text: 'Pedido de 2 unidades. Ana corta as 2 chapas e aponta 50 min no tablet. A montagem do Beto não foi apontada; a cronoanálise diz 125 s por unidade.'}),
      cuTable(['Parte', 'Conta', 'Custo'], [...ex, [cuEl('b', {text: 'Total do pedido'}), '', cuEl('b', {text: 'R$ 252,50'})],
        ['Custo por unidade', 'R$ 252,50 ÷ 2', 'R$ 126,25']], 'cu-ex')])]);
}

function cuRender(){
  const host = document.getElementById('custosRoot');
  if(!host || !CU.doc) return;
  const d = CU.doc, a = document.activeElement;
  const keep = CU.focus || (a && host.contains(a) && a.dataset ? a.dataset.f : null);
  CU.focus = null;
  const comTaxa = d.etapas.filter(e => d.horas.some(h => h.id === e.id)).length;
  const kpi = (label, v) => cuEl('span', {className: 'kpi'}, [cuEl('b', {text: v}), ' ' + label]);
  const tabs = cuEl('div', {className: 'cu-tabs', role: 'tablist', 'aria-label': 'Seções de custos'}, CU_TABS.map(([k, label, ic]) =>
    cuEl('button', {type: 'button', role: 'tab', className: 'tab', 'aria-selected': String(CU.tab === k), on: {click: () => {CU.tab = k; cuRender()}}}, [cuIc(ic), label])));
  const body = CU.tab === 'precos' ? cuEl('div', {className: 'cu-page'}, [cuPrecos(), cuEl('div', {className: 'cu-cols'}, [cuHoras(), cuSobra()])])
    : CU.tab === 'como' ? cuComo() : cuPedido();
  host.replaceChildren(cuEl('div', {className: 'cu'}, [
    cuEl('header', {className: 'cu-head'}, [cuEl('span', {className: 'cu-logo'}, [cuIc('i-cost')]), cuEl('h1', {className: 'cu-title', text: 'Custos'}),
      cuEl('div', {className: 'cu-kpis'}, [kpi('Preços cadastrados', String(d.precos.length)), kpi('Etapas com custo-hora', comTaxa + '/' + d.etapas.length)])]),
    tabs, body]));
  // O select da tela 1 fica sempre no DOM (escondido nas outras abas): o roteiro de capturas usa ele.
  if(CU.tab !== 'pedido'){const s = cuBarra().querySelector('select'); s.hidden = true; host.firstChild.appendChild(s)}
  const el = keep && host.querySelector('[data-f="' + CSS.escape(keep) + '"]');
  if(el){el.focus(); el.scrollIntoView({block: 'nearest'})}
}

const cuVisible = () => document.querySelector('main') && document.querySelector('main').dataset.view === 'custos';

const CU_LIVE = {
  async open(){
    try{await cuFetch(); await cuPlan()}catch(e){toast(e.message, 'bad')}
    cuRender();
  },
  rev: () => CU.doc ? CU.doc.rev : null,
  refresh: async () => {
    if(!CU.doc || !cuVisible()) return;
    const host = document.getElementById('custosRoot'), el = document.activeElement;
    if(host && host.contains(el) && /^(INPUT|SELECT)$/.test(el.tagName)) return;   // não pisa no campo em uso
    if(await cuFetch()){await cuPlan(); cuRender()}
  },
};

// Botão e tela vêm daqui: o index.html do núcleo não sabe que custos existe.
(function cuMount(){
  const svg = document.querySelector('svg symbol') && document.querySelector('svg symbol').parentNode;
  if(svg && !document.getElementById('i-cost')){
    const sym = document.createElementNS('http://www.w3.org/2000/svg', 'symbol');
    sym.id = 'i-cost';
    sym.setAttribute('viewBox', '9 9 30 30');
    sym.setAttribute('stroke-width', '2.3');
    sym.innerHTML = '<circle cx="24" cy="24" r="10"/><path d="M27 20h-4.5a2.5 2.5 0 0 0 0 5h3a2.5 2.5 0 0 1 0 5H21M24 17v3M24 30v3"/>';
    svg.appendChild(sym);
  }
  const presets = document.querySelector('.nav[data-view="presets"]');
  if(presets && !document.querySelector('.nav[data-view="custos"]')){
    const b = document.createElement('button');
    b.type = 'button';
    b.className = 'nav';
    b.dataset.view = 'custos';
    b.dataset.local = 'custos';
    b.dataset.tip = 'Custos';
    b.setAttribute('aria-label', 'Custos');
    b.innerHTML = '<svg class="ic" aria-hidden="true"><use href="#i-cost"/></svg><span>Custos</span>';
    presets.parentNode.insertBefore(b, presets);
  }
  const main = document.querySelector('main');
  if(main && !document.getElementById('cuboard')){
    const sec = document.createElement('section');
    sec.className = 'board';
    sec.id = 'cuboard';
    sec.setAttribute('aria-label', 'Custos');
    const root = document.createElement('div');
    root.id = 'custosRoot';
    sec.appendChild(root);
    const plan = document.getElementById('planboard');
    (plan ? plan.parentNode : main).insertBefore(sec, plan);
  }
  window.NestLocal.views.custos = CU_LIVE;
  if(main && main.dataset.view === 'custos') CU_LIVE.open();
})();
