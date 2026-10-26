/* Painel de indicadores: só lê GET /api/local/indicadores/painel/... e desenha.
   Nada de innerHTML com dado: textos entram por textContent e o SVG por createElementNS. */
const IND = {per: '7', de: '', ate: '', mat: '', cli: '', data: null, v: '', timer: null, busy: false, err: ''};
const IND_SVG = 'http://www.w3.org/2000/svg';
const IND_ST = [['planejado', 'Planejado'], ['encaixado', 'Encaixado'], ['em_corte', 'Em corte'], ['cortado', 'Cortado'], ['entregue', 'Entregue']];
const IND_STN = Object.fromEntries(IND_ST);

function indDay(d){return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0')}
function indRange(){
  if(IND.per === 'custom' && IND.de && IND.ate) return [IND.de, IND.ate];
  const n = {hoje: 0, '7': 6, '30': 29}[IND.per] ?? 6, t = new Date(), a = new Date(t);
  a.setDate(t.getDate() - n);
  return [indDay(a), indDay(t)];
}
function indUrl(){
  const [de, ate] = indRange(), seg = v => v ? encodeURIComponent(v) : '-';
  // v = versão do painel na tela: nada mudou, o servidor responde só {igual: true}
  return '/api/local/indicadores/painel/' + de + '/' + ate + (IND.mat || IND.cli || IND.v ? '/' + seg(IND.mat) + '/' + seg(IND.cli) : '') + (IND.v ? '/' + IND.v : '');
}

function indEl(tag, attrs, ...kids){
  const e = document.createElement(tag);
  for(const [k, v] of Object.entries(attrs || {})){
    if(k === 'text') e.textContent = v;
    else if(k.startsWith('on')) e.addEventListener(k.slice(2), v);
    else if(v != null && v !== false) e.setAttribute(k, v === true ? '' : v);
  }
  for(const c of kids) if(c != null) e.append(c);
  return e;
}
function indSvg(tag, attrs, text){
  const e = document.createElementNS(IND_SVG, tag);
  for(const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  if(text != null) e.textContent = text;
  return e;
}
const indNum = (v, d) => v == null ? '—' : Number(v).toLocaleString('pt-BR', {minimumFractionDigits: d || 0, maximumFractionDigits: d || 0});
const indPct = v => v == null ? '—' : indNum(v, 1) + '%';
function indDur(s){
  if(s == null) return '—';
  s = Math.round(+s || 0);
  const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60);
  return h ? h + 'h ' + String(m).padStart(2, '0') + 'min' : m ? m + 'min' : s + 's';
}
const indCut = (s, n) => (s = String(s || '')).length > n ? s.slice(0, n - 1) + '…' : s;

// Barras horizontais: rows [{label, value, text, pick}], max = escala.
function indBarsH(rows, empty){
  if(!rows.length) return indEl('p', {class: 'ind-empty', text: empty || 'Sem dados no período.'});
  const W = 640, RH = 28, LW = 200, VW = 120, max = Math.max(1e-9, ...rows.map(r => +r.value || 0));
  const svg = indSvg('svg', {viewBox: '0 0 ' + W + ' ' + rows.length * RH, class: 'ind-chart', role: 'img'});
  rows.forEach((r, i) => {
    const y = i * RH, w = Math.max(0, (+r.value || 0) / max * (W - LW - VW));
    const g = indSvg('g', {class: r.pick ? 'ind-pick' : ''});
    g.append(indSvg('title', {}, r.label + ': ' + r.text));
    g.append(indSvg('text', {x: LW - 8, y: y + RH / 2 + 4, 'text-anchor': 'end', class: 'ind-lab'}, indCut(r.label, 30)));
    g.append(indSvg('rect', {x: LW, y: y + 5, width: Math.max(w, 1), height: RH - 10, rx: 3, class: 'ind-bar' + (r.on ? ' on' : '')}));
    g.append(indSvg('text', {x: LW + w + 6, y: y + RH / 2 + 4, class: 'ind-val'}, r.text));
    if(r.pick){
      g.setAttribute('tabindex', '0');
      g.addEventListener('click', r.pick);
      g.addEventListener('keydown', e => {if(e.key === 'Enter' || e.key === ' '){e.preventDefault(); r.pick()}});
    }
    svg.append(g);
  });
  return svg;
}

// Chapas por dia: barras verticais; clicar num dia filtra o painel por ele.
function indBarsDays(days){
  const W = 640, H = 170, B = 22, n = Math.max(1, days.length), max = Math.max(1, ...days.map(d => d.chapas)), bw = (W - 30) / n;
  const svg = indSvg('svg', {viewBox: '0 0 ' + W + ' ' + H, class: 'ind-chart', role: 'img'});
  svg.append(indSvg('text', {x: 0, y: 12, class: 'ind-val'}, String(max)));
  svg.append(indSvg('line', {x1: 28, x2: W, y1: H - B, y2: H - B, class: 'ind-axis'}));
  const step = Math.ceil(n / 10);
  days.forEach((d, i) => {
    const h = d.chapas / max * (H - B - 18), x = 30 + i * bw;
    const g = indSvg('g', {class: 'ind-pick', tabindex: '0'});
    g.append(indSvg('title', {}, d.dia.split('-').reverse().join('/') + ': ' + d.chapas + ' chapa(s)'));
    g.append(indSvg('rect', {x: x, y: 18, width: bw, height: H - B - 18, class: 'ind-hit'}));
    g.append(indSvg('rect', {x: x + bw * 0.15, y: H - B - h, width: Math.max(1, bw * 0.7), height: Math.max(h, d.chapas ? 1 : 0), rx: 2, class: 'ind-bar'}));
    if(i % step === 0) g.append(indSvg('text', {x: x + bw / 2, y: H - 6, 'text-anchor': 'middle', class: 'ind-lab'}, d.dia.slice(8) + '/' + d.dia.slice(5, 7)));
    const pick = () => {IND.per = 'custom'; IND.de = IND.ate = d.dia; indLoad()};
    g.addEventListener('click', pick);
    g.addEventListener('keydown', e => {if(e.key === 'Enter'){e.preventDefault(); pick()}});
    svg.append(g);
  });
  return svg;
}

function indCard(label, value, kind, hint){
  return indEl('div', {class: 'ind-card' + (kind ? ' ' + kind : ''), title: hint || null},
    indEl('small', {text: label}), indEl('b', {text: value}));
}
function indPanel(title, ...kids){return indEl('section', {class: 'ind-panel'}, indEl('h3', {text: title}), ...kids)}
function indTable(head, rows, onRow){
  if(!rows.length) return indEl('p', {class: 'ind-empty', text: 'Nada para mostrar.'});
  const tb = indEl('tbody');
  rows.forEach((r, i) => {
    const tr = indEl('tr', onRow ? {class: 'ind-pick', tabindex: '0', onclick: () => onRow(i), onkeydown: e => {if(e.key === 'Enter') onRow(i)}} : {});
    r.forEach(c => tr.append(indEl('td', {text: c})));
    tb.append(tr);
  });
  return indEl('div', {class: 'ind-tw'}, indEl('table', {class: 'ind-table'}, indEl('thead', {}, indEl('tr', {}, ...head.map(h => indEl('th', {text: h})))), tb));
}

function indOpenPlan(id){
  if(typeof PL === 'object' && PL) PL.id = id;   // PL é do app.js: com o id, a tela abre direto no planejamento
  showView('planejamento');
}

function indFilters(d){
  const [de, ate] = indRange();
  const per = indEl('div', {class: 'ind-seg', role: 'group', 'aria-label': 'Período'});
  [['hoje', 'Hoje'], ['7', '7 dias'], ['30', '30 dias'], ['custom', 'Personalizado']].forEach(([k, t]) => {
    per.append(indEl('button', {type: 'button', class: IND.per === k ? 'on' : '', 'aria-pressed': String(IND.per === k), text: t,
      onclick: () => {if(k === 'custom'){IND.de = de; IND.ate = ate} IND.per = k; indLoad()}}));
  });
  const dates = indEl('span', {class: 'ind-dates'});
  if(IND.per === 'custom'){
    const a = indEl('input', {type: 'date', value: de, 'aria-label': 'De'}), b = indEl('input', {type: 'date', value: ate, 'aria-label': 'Até'});
    const go = () => {if(a.value && b.value){IND.de = a.value; IND.ate = b.value; indLoad()}};
    a.addEventListener('change', go);
    b.addEventListener('change', go);
    dates.append(a, b);
  }
  const sel = (label, cur, opts, set) => {
    const s = indEl('select', {'aria-label': label, onchange: e => {set(e.target.value); indLoad()}});
    s.append(indEl('option', {value: '', text: label + ': todos'}));
    const all = cur && !opts.includes(cur) ? [cur, ...opts] : opts;
    all.forEach(o => s.append(indEl('option', {value: o, text: o})));
    s.value = cur;
    return s;
  };
  const o = (d && d.opcoes) || {materiais: [], clientes: []};
  const bar = indEl('div', {class: 'ind-filters'}, per, dates,
    sel('Material', IND.mat, o.materiais, v => {IND.mat = v}),
    sel('Cliente', IND.cli, o.clientes, v => {IND.cli = v}));
  if(IND.mat || IND.cli || IND.per === 'custom')
    bar.append(indEl('button', {type: 'button', class: 'ghost', text: 'Limpar filtros', onclick: () => {IND.mat = IND.cli = ''; IND.per = '7'; indLoad()}}));
  bar.append(indEl('span', {class: 'ind-grow'}),
    indEl('button', {type: 'button', text: 'CSV', onclick: indCsv, disabled: !d}),
    indEl('button', {type: 'button', text: 'Imprimir', onclick: () => window.print()}));
  return bar;
}

function indRender(){
  const host = document.getElementById('indicadoresRoot');
  if(!host) return;
  const d = IND.data, out = indEl('div', {class: 'ind'});
  out.append(indEl('header', {class: 'ind-head'}, indEl('h2', {class: 'ind-title', text: 'Indicadores'}),
    indEl('span', {class: 'ind-live', text: IND.err ? 'Sem conexão: ' + IND.err : d ? 'Ao vivo · atualiza a cada 5 s' : 'Carregando…'})));
  out.append(indFilters(d));
  if(!d){host.replaceChildren(out); return}
  const c = d.cards;
  out.append(indEl('div', {class: 'ind-cards'},
    indCard('Planejamentos', indNum(c.total)),
    ...IND_ST.map(([k, t]) => indCard(t, indNum(c.status[k] || 0))),
    indCard('Atrasados', indNum(c.atrasados), c.atrasados ? 'bad' : '', 'Prazo vencido e não entregue'),
    indCard('Chapas cortadas', indNum(c.chapas)),
    indCard('Aproveitamento médio', indPct(c.aproveitamento), 'ok', 'Área das peças ÷ área das chapas cortadas'),
    indCard('Refugo', indNum(c.refugo_m2, 2) + ' m²', 'warn'),
    indCard('Exportações', indNum(c.exportacoes))));
  const grid = indEl('div', {class: 'ind-grid'});
  grid.append(indPanel('Chapas por dia', indBarsDays(d.dias)));
  grid.append(indPanel('Aproveitamento por material · espessura', indBarsH(d.por_material.map(r => ({
    label: r.key, value: r.aproveitamento || 0, text: indPct(r.aproveitamento) + ' · ' + r.chapas + ' ch', on: r.key === IND.mat,
    pick: () => {IND.mat = IND.mat === r.key ? '' : r.key; indLoad()}})))));
  grid.append(indPanel('Top produtos (peças cortadas)', indBarsH(d.produtos.map(r => ({label: r.nome, value: r.pecas, text: indNum(r.pecas) + ' pç · ' + indNum(r.area_m2, 2) + ' m²'})))));
  grid.append(indPanel('Funil planejado → entregue', indBarsH(d.funil.map(r => ({label: IND_STN[r.status] || r.status, value: r.n, text: indNum(r.n)})), 'Nenhum planejamento.')));
  const P = d.producao;
  if(P){
    grid.append(indPanel('Ao vivo: quem está fazendo o quê', indTable(['Operador', 'OP', 'Etapa', 'Chapa', 'Situação', 'Há'],
      P.ao_vivo.map(r => [r.operador || '—', r.op, r.etapa, r.chapa ? r.chapa + ' · ' + r.key : r.key, r.situacao === 'pausada' ? 'Pausada' + (r.motivo ? ' (' + r.motivo + ')' : '') : 'Em andamento', indDur(r.segundos)]))));
    const ef = rows => rows.map(r => ({label: r.nome, value: r.eficiencia || 0, text: indPct(r.eficiencia) + ' · ' + indDur(r.real_s)}));
    grid.append(indPanel('Eficiência por operador (TP ÷ real)', indBarsH(ef(P.eficiencia_operador), 'Nenhuma tarefa concluída com TP no período.')));
    grid.append(indPanel('Eficiência por etapa', indBarsH(ef(P.eficiencia_etapa), 'Nenhuma tarefa concluída com TP no período.')));
    grid.append(indPanel('Paradas por motivo (Pareto)', indBarsH(P.paradas.map(r => ({label: r.motivo, value: r.segundos, text: indDur(r.segundos) + ' · ' + r.vezes + 'x · ' + indPct(r.acumulado) + ' acum.'})), 'Nenhuma parada no período.')));
    grid.append(indPanel('Previsto (TP) × realizado por OP' + (P.lead_medio_s != null ? ' · lead time médio ' + indDur(P.lead_medio_s) : ''),
      indTable(['OP', 'Cliente', 'Situação', 'Previsto', 'Realizado', 'Lead time'],
        P.ops.map(r => [r.numero, r.cliente, ({aberta: 'Aberta', em_andamento: 'Em andamento', concluida: 'Concluída'})[r.situacao] || r.situacao, indDur(r.previsto_s) + (r.sem_tp ? ' (' + r.sem_tp + ' sem TP)' : ''), indDur(r.real_s), indDur(r.lead_s)]),
        i => {const pl = P.ops[i].plan; if(pl) indOpenPlan(pl)})));
  }
  out.append(grid);
  out.append(indPanel('Planejamentos', indTable(['Planejamento', 'Cliente', 'OP', 'Prazo', 'Status', 'Corte'],
    d.planos.map(r => [r.nome, r.cliente, r.op, r.prazo ? r.prazo.split('-').reverse().join('/') : '', (IND_STN[r.status] || r.status) + (r.atrasado ? ' · atrasado' : ''), r.chapas ? r.cortadas + '/' + r.chapas : '—']),
    i => indOpenPlan(d.planos[i].id))));
  host.replaceChildren(out);
}

function indCsv(){
  const d = IND.data;
  if(!d) return;
  // ' na frente de = + - @: a planilha não executa fórmula vinda de nome
  const q = v => {let s = v == null ? '' : String(v); if(/^[=+\-@\t\r]/.test(s)) s = "'" + s; return '"' + s.replace(/"/g, '""') + '"'};
  const L = [['Indicadores', d.periodo.de, d.periodo.ate, d.filtros.material, d.filtros.cliente], []];
  const c = d.cards;
  L.push(['Cartão', 'Valor'], ['Planejamentos', c.total], ...IND_ST.map(([k, t]) => [t, c.status[k] || 0]),
    ['Atrasados', c.atrasados], ['Chapas cortadas', c.chapas], ['Aproveitamento %', c.aproveitamento], ['Refugo m²', c.refugo_m2], ['Exportações', c.exportacoes], []);
  L.push(['Dia', 'Chapas'], ...d.dias.map(r => [r.dia, r.chapas]), []);
  L.push(['Material', 'Chapas', 'Aproveitamento %'], ...d.por_material.map(r => [r.key, r.chapas, r.aproveitamento]), []);
  L.push(['Produto', 'Peças', 'Área m²'], ...d.produtos.map(r => [r.nome, r.pecas, r.area_m2]), []);
  L.push(['Planejamento', 'Cliente', 'OP', 'Prazo', 'Status', 'Atrasado', 'Cortadas', 'Chapas'], ...d.planos.map(r => [r.nome, r.cliente, r.op, r.prazo, r.status, r.atrasado ? 'sim' : '', r.cortadas, r.chapas]));
  const P = d.producao;
  if(P){
    L.push([], ['Operador', 'Previsto s', 'Real s', 'Eficiência %'], ...P.eficiencia_operador.map(r => [r.nome, r.previsto_s, r.real_s, r.eficiencia]));
    L.push([], ['Etapa', 'Previsto s', 'Real s', 'Eficiência %'], ...P.eficiencia_etapa.map(r => [r.nome, r.previsto_s, r.real_s, r.eficiencia]));
    L.push([], ['Motivo', 'Segundos', 'Vezes', 'Acumulado %'], ...P.paradas.map(r => [r.motivo, r.segundos, r.vezes, r.acumulado]));
    L.push([], ['OP', 'Cliente', 'Situação', 'Previsto s', 'Real s', 'Lead s'], ...P.ops.map(r => [r.numero, r.cliente, r.situacao, r.previsto_s, r.real_s, r.lead_s]));
  }
  const blob = new Blob(['﻿' + L.map(r => r.map(q).join(';')).join('\r\n')], {type: 'text/csv;charset=utf-8'});
  const a = indEl('a', {href: URL.createObjectURL(blob), download: 'indicadores-' + d.periodo.de + '_' + d.periodo.ate + '.csv'});
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

async function indLoad(){
  if(IND.busy) return;
  IND.busy = true;
  let desenha = true;
  try{
    const d = await api(indUrl());
    desenha = !d.igual || !!IND.err;   // igual e sem erro na tela: não redesenha (a rolagem fica)
    if(!d.igual) IND.data = d;
    IND.v = d.v || '';
    IND.err = '';
  }catch(e){
    IND.err = e.message;
    IND.v = '';
    if(e.status === 400){IND.per = '7'; IND.mat = IND.cli = ''}
    toast(e.message, 'bad');
  }finally{
    IND.busy = false;
  }
  if(desenha && indOpen()) indRender();
}

const indOpen = () => document.querySelector('main') && document.querySelector('main').dataset.view === 'indicadores';
function indStop(){if(IND.timer){clearInterval(IND.timer); IND.timer = null}}
function indTick(){
  if(!indOpen()){indStop(); return}
  const host = document.getElementById('indicadoresRoot'), el = document.activeElement;
  if(host && host.contains(el) && /^(INPUT|SELECT)$/.test(el.tagName)) return;   // não redesenha sob o filtro em uso
  if(document.visibilityState === 'visible') indLoad();
}

/* Sem REV_FILE: rev() devolve null e o presence nunca chama refresh(); o relógio de 5 s é daqui. */
const IND_LIVE = {
  open(){
    indStop();
    IND.timer = setInterval(indTick, 5000);
    indRender();
    indLoad();
  },
  rev: () => null,
  refresh: () => indLoad(),
};

(function indMount(){
  const svg = document.querySelector('svg symbol') && document.querySelector('svg symbol').parentNode;
  if(svg && !document.getElementById('i-ind')){
    const sym = indSvg('symbol', {id: 'i-ind', viewBox: '9 9 30 30', 'stroke-width': '2.3'});
    sym.append(indSvg('path', {d: 'M14 33V15M14 33h20'}), indSvg('path', {d: 'M19 29v-6M24 29V18M29 29v-9'}));
    svg.appendChild(sym);
  }
  const presets = document.querySelector('.nav[data-view="presets"]');
  if(presets && !document.querySelector('.nav[data-view="indicadores"]')){
    const b = indEl('button', {type: 'button', class: 'nav', 'data-view': 'indicadores', 'data-local': 'indicadores', 'data-tip': 'Indicadores', 'aria-label': 'Indicadores'});
    const ic = indSvg('svg', {class: 'ic', 'aria-hidden': 'true'});
    ic.append(indSvg('use', {href: '#i-ind'}));
    b.append(ic, indEl('span', {text: 'Indicadores'}));
    presets.parentNode.insertBefore(b, presets);
  }
  const main = document.querySelector('main');
  if(main && !document.getElementById('iboard')){
    const sec = indEl('section', {class: 'board', id: 'iboard', 'aria-label': 'Indicadores'}, indEl('div', {id: 'indicadoresRoot'}));
    const plan = document.getElementById('planboard');
    (plan ? plan.parentNode : main).insertBefore(sec, plan);
  }
  if(main) new MutationObserver(() => {if(!indOpen()) indStop()}).observe(main, {attributes: true, attributeFilter: ['data-view']});
  document.addEventListener('visibilitychange', () => {if(document.visibilityState === 'visible' && IND.timer && indOpen()) indLoad()});
  window.NestLocal.views.indicadores = IND_LIVE;
  if(main && main.dataset.view === 'indicadores') IND_LIVE.open();
})();
