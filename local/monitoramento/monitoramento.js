/* Tela do Monitoramento. Pede ao servidor só as amostras que ainda não tem (um pedido por vez, 3 s de limite) e
   atualiza os mesmos elementos no lugar. O que vem do servidor só entra por textContent. */
(function(){
  if(document.getElementById('monitoramentoboard')) return;

  const API = '/api/local/monitoramento', SVG = 'http://www.w3.org/2000/svg';
  const MAXIMO = 900, JANELA_MS = 900000, LIMITE_MS = 3000, ATRASO_MS = 3000, BURACO_MS = 2500;
  const L = 600, A = 200, ANEL = 389.6, GB = 1073741824, MB = 1048576;
  const main = document.querySelector('main');
  const aberta = () => main.dataset.view === 'monitoramento';
  const visivel = () => document.visibilityState !== 'hidden';
  const parado = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

  // estado da tela
  const S = {vida: null, seq: 0, am: [], estado: null, agora: 0, recebido: 0, ultimaOk: 0, inicio: 0,
    pausado: false, bloqueado: false, falha: false, aviso: '', periodo: '15min', hist: null, histEm: 0, alertasVistos: null};
  const PERIODOS = [['15min', '15 min', 'janela de 15 minutos'], ['1h', '1 h', 'última hora'], ['24h', '24 h', 'últimas 24 horas'], ['7d', '7 dias', 'últimos 7 dias']];
  const nomePeriodo = () => PERIODOS.find(x => x[0] === S.periodo)[2];

  /* ---------- pequenos construtores ---------- */
  const el = (tag, classe, texto) => {const e = document.createElement(tag); if(classe) e.className = classe; if(texto != null) e.textContent = texto; return e};
  const junta = (pai, ...filhos) => {pai.append(...filhos); return pai};
  const svg = (tag, attrs) => {const e = document.createElementNS(SVG, tag); for(const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); return e};
  const poe = (e, texto) => {if(e.textContent !== texto) e.textContent = texto};
  const dica = (e, texto) => {if(texto) e.title = texto; else e.removeAttribute('title')};

  /* ---------- formatos ---------- */
  const num = (v, casas) => v == null ? '—' : v.toLocaleString('pt-BR', {minimumFractionDigits: casas || 0, maximumFractionDigits: casas || 0});
  const pct = v => v == null ? '—' : num(v) + '%';
  const gb = v => v == null ? '—' : num(v / GB, v < 100 * GB ? 1 : 0);
  const tamanho = v => v == null ? '—' : v >= GB ? gb(v) + ' GB' : v >= MB ? num(v / MB, v < 10 * MB ? 1 : 0) + ' MB' : v > 0 && v < 1024 ? plural(v, 'byte', 'bytes') : num(v / 1024) + ' KB';
  const mbps = v => v == null ? null : v * 8 / 1e6;
  const mbpsTxt = v => v == null ? '—' : num(v, v < 10 ? 2 : 1);
  const hora = t => new Date(t).toLocaleTimeString('pt-BR');
  function duracao(s){
    if(s == null) return '—';
    const d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60);
    return d ? d + ' d ' + h + ' h ' + m + ' min' : h ? h + ' h ' + m + ' min' : m ? m + ' min' : s + ' s';
  }
  const periodo = ms => ms < 90000 ? Math.max(1, Math.round(ms / 1000)) + ' s' : Math.round(ms / 60000) + ' min';
  const msTxt = v => v > 120000 ? 'mais de 120 s' : v >= 1000 ? num(v / 1000, 1) + ' s' : num(Math.ceil(v)) + ' ms';
  const horaCurta = t => new Date(t).toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'});
  const diaMes = t => new Date(t).toLocaleDateString('pt-BR', {day: '2-digit', month: '2-digit'});
  const quando = t => (new Date(t).toDateString() === new Date(S.agora).toDateString() ? '' : diaMes(t) + ' ') + horaCurta(t);
  const plural = (n, um, varios) => n + ' ' + (n === 1 ? um : varios);

  const PAPEIS = {maquina: 'Computador principal', completo: 'Usuários da rede', operador: 'Chão de fábrica'};
  const PAPEL = {maquina: 'computador principal', completo: 'usuário da rede', operador: 'chão de fábrica'};
  const MODULOS = {producao: 'Produção', demandas: 'Demandas', custos: 'Custos', indicadores: 'Indicadores', fiscal: 'Fiscal'};
  const ETAPAS = [['motor', 'motor/ (Rust)'], ['store', 'store.py · JSON'], ['eps', 'eps.py · conferência'], ['dwg', 'tools/dwgconv'], ['backup', 'backup.py · .cfbak']];
  const DIAS = ['seg', 'ter', 'qua', 'qui', 'sex', 'sáb', 'dom'];
  const LIMITE_API = 300, LIMITE_PERDA = 2;
  const ROTA_LONGA = /^\/api\/(dwg|cdr|eps|dxf-dwg|nest\/start|login|backup)(\/|$)/;

  /* ---------- montagem (uma vez) ---------- */
  const icone = svg('symbol', {id: 'i-monitoramento', viewBox: '9 9 30 30', 'stroke-width': '2.3'});
  icone.append(svg('circle', {cx: 35, cy: 17, r: 3.2, fill: 'var(--ac)', stroke: 'none'}),
    svg('path', {d: 'M10 27h6l3.5-8 5.5 14 3.5-9 2.5 3H38M12 37h24'}));
  document.querySelector('svg symbol').parentNode.append(icone);

  const r = {};   // elementos que mudam
  const bloco = (classe, ...filhos) => junta(el('section', 'monitoramento-bloco ' + classe), ...filhos);
  const rotulo = texto => el('span', 'monitoramento-rotulo', texto);
  const cabecalho = (titulo, sub, ...extra) => junta(el('div', 'monitoramento-cab'),
    junta(el('div'), el('h3', null, titulo), sub), ...extra);

  function montarTopo(){
    r.ponto = el('span', 'monitoramento-ponto');
    r.selo = el('span', 'monitoramento-selo', 'Conectando…');
    r.relogio = el('span', 'monitoramento-relogio');
    const periodos = el('div', 'monitoramento-periodos');
    periodos.setAttribute('role', 'group');
    periodos.setAttribute('aria-label', 'Período');
    r.periodos = PERIODOS.map(([id, nome], i) => {
      const b = el('button', null, nome);
      b.type = 'button';
      b.setAttribute('aria-pressed', i === 0);
      b.addEventListener('click', () => escolherPeriodo(id));
      periodos.append(b);
      return b;
    });
    r.botaoAlertas = el('button', 'monitoramento-alertas-botao');
    r.botaoAlertas.type = 'button';
    r.contaAlertas = el('b', null, '0');
    r.botaoAlertas.append('Alertas ', r.contaAlertas);
    r.botaoAlertas.addEventListener('click', () => r.alertas.caixa.scrollIntoView({block: 'start'}));
    const exportar = el('button', 'monitoramento-exportar pri', 'Exportar relatório');
    exportar.type = 'button';
    exportar.addEventListener('click', exportarCsv);
    r.pausa = el('button', 'monitoramento-pausa', 'Pausar');
    r.pausa.type = 'button';
    r.pausa.addEventListener('click', alternarPausa);
    return junta(el('header', 'monitoramento-topo'), el('h2', null, 'Monitoramento'),
      junta(el('span', 'monitoramento-status'), r.ponto, r.selo, r.relogio), periodos, r.botaoAlertas, r.pausa, exportar);
  }

  function montarSaude(){
    const anel = svg('svg', {viewBox: '0 0 148 148', class: 'monitoramento-anel', role: 'img'});
    r.arco = svg('circle', {cx: 74, cy: 74, r: 62, class: 'monitoramento-arco', 'stroke-dasharray': ANEL, 'stroke-dashoffset': ANEL, transform: 'rotate(-90 74 74)'});
    anel.append(svg('circle', {cx: 74, cy: 74, r: 62, class: 'monitoramento-trilho'}), r.arco, svg('circle', {cx: 74, cy: 74, r: 50, class: 'monitoramento-giro'}));
    r.anel = anel;
    r.nota = el('span', 'monitoramento-nota', '—');
    const mostrador = junta(el('div', 'monitoramento-mostrador'), anel,
      junta(el('div', 'monitoramento-centro'), r.nota, rotulo('de 100')));
    r.titulo = el('h3', 'monitoramento-titulo');
    r.texto = el('p', 'monitoramento-texto');
    r.avaliado = el('p', 'monitoramento-avaliado');
    r.pecas = el('div', 'monitoramento-pecas');
    r.maquina = el('dl', 'monitoramento-maquina');
    r.campos = {};
    for(const [id, nome] of [['nome', 'Máquina'], ['endereco', 'Endereço na rede'], ['pc', 'Computador ligado há'],
      ['servidor', 'Servidor ligado há'], ['processador', 'Processador'], ['python', 'Versão'], ['backup', 'Último backup']]){
      const dd = el('dd', null, '—');
      r.campos[id] = dd;
      r.maquina.append(junta(el('div'), el('dt', null, nome), dd));
    }
    return bloco('monitoramento-saude', mostrador,
      junta(el('div', 'monitoramento-resumo'), el('span', 'monitoramento-rotulo monitoramento-destaque', 'Saúde do servidor'), r.titulo, r.texto, r.pecas, r.avaliado),
      r.maquina);
  }

  function montarCartoes(){
    const grade = el('div', 'monitoramento-cartoes');
    r.cartoes = {};
    for(const [id, nome] of [['cpu', 'Processador'], ['memoria', 'Memória'], ['disco', 'Armazenamento'], ['rede', 'Rede'], ['usuarios', 'Usuários ativos']]){
      const c = {caixa: el('article', 'monitoramento-bloco monitoramento-cartao'), selo: el('span', 'monitoramento-selinho'),
        valor: el('span', 'monitoramento-valor', '—'), unidade: el('span', 'monitoramento-unidade'), sub: el('span', 'monitoramento-sub')};
      c.caixa.dataset.cartao = id;
      const g = svg('svg', {viewBox: '0 0 120 36', preserveAspectRatio: 'none', class: 'monitoramento-mini', 'aria-hidden': 'true'});
      c.area = svg('path', {class: 'monitoramento-mini-area'});
      c.linha = svg('path', {class: 'monitoramento-mini-linha'});
      g.append(c.area, c.linha);
      junta(c.caixa, junta(el('div', 'monitoramento-cartao-cab'), rotulo(nome), c.selo),
        junta(el('div', 'monitoramento-cartao-num'), c.valor, c.unidade), g, c.sub);
      r.cartoes[id] = c;
      grade.append(c.caixa);
    }
    return grade;
  }

  function montarGrafico(){
    r.legCpu = el('span', 'monitoramento-leg monitoramento-leg-cpu');
    r.legRam = el('span', 'monitoramento-leg monitoramento-leg-ram');
    const caixa = el('div', 'monitoramento-grafico');
    const g = svg('svg', {viewBox: '0 0 ' + L + ' ' + A, preserveAspectRatio: 'none', role: 'img'});
    r.desenho = g;
    for(const f of [0.25, 0.5, 0.75]) g.append(svg('line', {x1: 0, x2: L, y1: f * A, y2: f * A, class: 'monitoramento-grade'}));
    r.limite = svg('line', {x1: 0, x2: L, y1: y(85), y2: y(85), class: 'monitoramento-limite'});
    g.append(r.limite);
    r.limiteNome = el('span', 'monitoramento-limite-nome');
    r.desliza = svg('g', {class: 'monitoramento-desliza'});
    r.areaCpu = svg('path', {class: 'monitoramento-area-cpu'});
    r.linhaRam = svg('path', {class: 'monitoramento-linha-ram'});
    r.linhaCpu = svg('path', {class: 'monitoramento-linha-cpu'});
    r.mira = svg('line', {y1: 0, y2: A, class: 'monitoramento-mira'});
    r.desliza.append(r.areaCpu, r.linhaRam, r.linhaCpu, r.mira);
    g.append(r.desliza);
    r.balao = el('div', 'monitoramento-balao');
    r.balao.hidden = true;
    r.mira.style.display = 'none';
    caixa.append(g, r.limiteNome, r.balao);
    caixa.addEventListener('pointermove', apontar);
    caixa.addEventListener('pointerleave', () => {r.balao.hidden = true; r.mira.style.display = 'none'});
    const numeros = el('div', 'monitoramento-numeros');
    for(const [id, nome, explica] of [['pico', 'Pico CPU'], ['media', 'Média CPU'], ['io', 'Discos lê · grava', 'Leitura e gravação por segundo, somando todos os discos desta máquina.'],
      ['swap', 'Swap', 'Uso do arquivo de paginação.']]){
      r[id] = el('span', 'monitoramento-' + id, '—');
      const caixaNumero = junta(el('div'), rotulo(nome), r[id]);
      dica(caixaNumero, explica);
      numeros.append(caixaNumero);
    }
    r.consumoSub = el('span', 'monitoramento-sub', 'Processador e memória · janela de 15 minutos');
    return bloco('monitoramento-consumo', cabecalho('Consumo em tempo real', r.consumoSub,
      junta(el('div', 'monitoramento-legenda'), r.legCpu, r.legRam)), caixa, numeros);
  }

  function montarNucleos(){
    r.mediaNucleos = el('span', 'monitoramento-sub');
    r.motorSelo = el('span', 'monitoramento-selinho');
    r.nucleos = el('div', 'monitoramento-nucleos');
    r.motor = el('div', 'monitoramento-motor');
    r.fila = el('p', 'monitoramento-fila monitoramento-sub');
    return bloco('monitoramento-motorbloco', cabecalho('Núcleos e motor de encaixe', r.mediaNucleos, r.motorSelo), r.nucleos, r.motor, r.fila);
  }

  /* ---------- blocos dos pedidos ---------- */
  // cada um tem o conteúdo e, quando falta a fonte, o motivo no lugar dele
  function painel(classe, titulo, sub){
    const p = {motivo: el('p', 'monitoramento-indisponivel'), conteudo: el('div', 'monitoramento-conteudo'),
      sub: el('span', 'monitoramento-sub', sub)};
    p.caixa = bloco('monitoramento-painel ' + classe, cabecalho(titulo, p.sub), p.motivo, p.conteudo);
    return p;
  }
  function disponivel(p, dado, motivo){
    p.conteudo.hidden = dado == null;
    poe(p.motivo, dado == null ? motivo || 'Sem dados.' : '');
    return dado != null;
  }
  // deixa o pai com n filhos, criando só os que faltam
  function ajustar(pai, n, criar){
    while(pai.children.length > n) pai.lastChild.remove();
    while(pai.children.length < n) pai.append(criar(pai.children.length));
    return [...pai.children];
  }
  const vazio = texto => el('p', 'monitoramento-vazio monitoramento-sub', texto);
  const quadroNumero = (nome, classe) => {const v = el('span', 'monitoramento-grande ' + classe, '—'); return {caixa: junta(el('div', 'monitoramento-quadro'), rotulo(nome), v), v}};
  function tabela(classe, colunas){
    const t = el('table', classe), cab = el('tr'), corpo = el('tbody');
    for(const c of colunas){const th = el('th', null, c); th.scope = 'col'; cab.append(th)}
    junta(t, junta(el('thead'), cab), corpo);
    return {caixa: junta(el('div', 'monitoramento-rola'), t), corpo};
  }

  function montarCaminho(){
    const p = r.caminho = painel('monitoramento-caminho', 'Caminho da requisição',
      'Do aparelho até o arquivo gravado. A linha fica amarela onde demora e vermelha onde falha.');
    p.aparelhos = el('div', 'monitoramento-aparelhos');
    p.rede = el('span', 'monitoramento-liga-texto', 'rede: —');
    p.req = el('span', 'monitoramento-sub');
    p.telas = el('span', 'monitoramento-sub');
    const servidor = junta(el('div', 'monitoramento-no monitoramento-servidor'), rotulo('server.py'), el('b', null, 'API + segurança'), p.req, p.telas);
    p.etapas = {};
    const etapas = el('div', 'monitoramento-etapas');
    for(const [id, nome] of ETAPAS){
      const e = {tempo: el('span', 'monitoramento-liga-texto'), info: el('span', 'monitoramento-sub')};
      e.caixa = junta(el('div', 'monitoramento-etapa'), junta(el('div', 'monitoramento-liga'), e.tempo, el('i')),
        junta(el('div', 'monitoramento-no'), el('b', null, nome), e.info));
      e.caixa.dataset.etapa = id;
      p.etapas[id] = e;
      etapas.append(e.caixa);
    }
    p.conteudo.append(junta(el('div', 'monitoramento-rola'), junta(el('div', 'monitoramento-fluxo'), p.aparelhos,
      junta(el('div', 'monitoramento-liga'), p.rede, el('i')), servidor, etapas)));
    return p.caixa;
  }

  function desenharCaminho(e){
    const p = r.caminho, c = e.caminho;
    if(!disponivel(p, c, e.indisponivel.caminho)) return;
    dica(p.rede, e.indisponivel.rede_local);
    const grupos = c.grupos.length ? c.grupos : [null];
    ajustar(p.aparelhos, grupos.length, () => junta(el('div', 'monitoramento-no'), el('b'), el('span', 'monitoramento-sub'))).forEach((n, i) => {
      const g = grupos[i];
      n.dataset.grupo = g ? g.papel : '';
      n.dataset.nivel = !g ? 'neutro' : g.perda > LIMITE_PERDA ? 'atencao' : 'ok';
      poe(n.children[0], g ? PAPEIS[g.papel] : 'Nenhum aparelho agora');
      poe(n.children[1], g ? plural(g.telas, 'tela', 'telas') + ' · perda ' + (g.perda == null ? '—' : num(g.perda, 1) + '%') : 'sem batimentos');
    });
    poe(p.req, num(c.req_s, 1) + ' req/s · ' + c.simultaneos + ' ao mesmo tempo');
    poe(p.telas, 'telas abertas: ' + (e.sessoes ? e.sessoes.agora : '—'));
    const por = Object.fromEntries(c.etapas.map(x => [x.id, x]));
    const motor = e.motor, backup = e.maquina.backup;
    for(const [id] of ETAPAS){
      const alvo = p.etapas[id], x = por[id];
      let tempo, info, cor = 'ok';
      if(id === 'backup'){
        tempo = backup ? backup.estado : '—';
        info = textoBackup(backup);
        cor = !backup ? 'neutro' : {falhou: 'ruim', atrasado: 'atencao', desligado: 'neutro'}[backup.estado] || 'ok';
      }else{
        tempo = !x ? '—' : x.p95 != null ? 'p95 ' + msTxt(x.p95) : x.ultimo_ms != null ? 'último: ' + msTxt(x.ultimo_ms) : id === 'motor' ? 'sem encaixes' : 'sem pedidos';
        if(id === 'motor'){
          const ocupado = motor && motor.rodando.length;
          info = !motor ? '—' : ocupado ? 'encaixando · ' + motor.fila + ' na fila' : motor.disponivel === false ? 'não encontrado' : 'livre';
          cor = !motor ? 'neutro' : ocupado ? 'atencao' : motor.disponivel === false ? 'ruim' : 'ok';
        }else{
          info = x ? plural(x.n, 'pedido', 'pedidos') + ' em 15 min' : '—';
          // só a gravação tem limite de tempo; conversões são demoradas por natureza
          if(id === 'store' && x && x.p95 != null) cor = x.p95 > 2 * LIMITE_API ? 'ruim' : x.p95 > LIMITE_API ? 'atencao' : 'ok';
        }
      }
      poe(alvo.tempo, tempo);
      poe(alvo.info, info);
      alvo.caixa.dataset.nivel = cor;
    }
  }

  function montarRotas(){
    const p = r.rotas = painel('monitoramento-rotas', 'Rotas mais lentas',
      'Tempo de resposta p95 e chamadas por minuto nos últimos 15 minutos · erros na última hora');
    p.tabela = tabela('monitoramento-tabela', ['Rota', 'p95', '/min', 'Erros']);
    p.nada = vazio('Nenhum pedido à API nos últimos 15 minutos.');
    p.conteudo.append(p.tabela.caixa, p.nada);
    return p.caixa;
  }

  function desenharRotas(e){
    const p = r.rotas, historico = S.periodo !== '15min' && S.hist, rotas = historico ? S.hist.rotas : e.rotas;
    poe(p.sub, 'Tempo de resposta p95 e chamadas por minuto · ' + (historico ? nomePeriodo() : 'últimos 15 minutos · erros na última hora'));
    if(!disponivel(p, rotas, e.indisponivel.rotas)) return;
    p.tabela.caixa.hidden = !rotas.length;
    p.nada.hidden = !!rotas.length;
    ajustar(p.tabela.corpo, rotas.length, () => {
      const nome = junta(el('td', 'monitoramento-rotanome'), el('small'), ' ', el('span'));
      const barra = junta(el('td'), junta(el('div', 'monitoramento-barra'), junta(el('span', 'monitoramento-progresso'), el('i')), el('span')));
      return junta(el('tr', 'monitoramento-rota'), nome, barra, el('td', 'monitoramento-num'), el('td', 'monitoramento-num'));
    }).forEach((tr, i) => {
      const x = rotas[i], [nome, barra, minuto, erros] = tr.children, [trilho, valor] = barra.firstChild.children;
      poe(nome.children[0], x.metodo);
      poe(nome.children[1], x.rota);
      tr.dataset.nivel = x.p95 == null ? 'neutro' : ROTA_LONGA.test(x.rota) ? 'info' : x.p95 > 2 * LIMITE_API ? 'ruim' : x.p95 > LIMITE_API ? 'atencao' : 'ok';
      trilho.firstChild.style.transform = 'scaleX(' + (x.p95 == null ? 0 : Math.min(1, x.p95 / (2 * LIMITE_API))) + ')';
      poe(valor, x.p95 == null ? 'poucos dados' : msTxt(x.p95));
      dica(valor, x.p95 == null ? 'Menos de 20 pedidos no período (' + x.n + ').' : 'Até ' + msTxt(x.p95) + ', em ' + x.n + ' pedidos. Inclui o tempo de rede.');
      poe(minuto, num(x.por_min, 1));
      poe(erros, num(x.erros));
      erros.classList.toggle('monitoramento-com-erro', x.erros > 0);
    });
  }

  function montarCalor(){
    const p = r.calor = painel('monitoramento-calor', 'Onde trava mais · dia × hora', 'Tempo médio de resposta nos últimos 7 dias');
    const grade = el('div', 'monitoramento-mapa');
    p.celulas = DIAS.map(dia => {
      grade.append(el('span', 'monitoramento-dia', dia));
      return Array.from({length: 24}, () => {const c = el('span', 'monitoramento-celula'); grade.append(c); return c});
    });
    grade.append(el('span'));
    for(let h = 0; h < 24; h += 3) grade.append(el('span', 'monitoramento-horas', String(h).padStart(2, '0') + 'h'));
    const legenda = el('div', 'monitoramento-escala');
    for(const [f, nome] of [['1', 'até 50 ms'], ['2', 'até 100'], ['3', 'até 300'], ['4', 'até 500'], ['5', 'acima']]){
      const amostra = el('i', 'monitoramento-amostra');
      amostra.dataset.amostra = f;
      legenda.append(junta(el('span'), amostra, nome));
    }
    p.pior = el('span', 'monitoramento-pior monitoramento-nota-bloco');
    p.melhor = el('span', 'monitoramento-melhor monitoramento-nota-bloco');
    p.conteudo.append(legenda, junta(el('div', 'monitoramento-rola'), grade), junta(el('div', 'monitoramento-pontas'), p.pior, p.melhor));
    return p.caixa;
  }

  const faixaCalor = v => v == null ? '' : v <= 50 ? '1' : v <= 100 ? '2' : v <= LIMITE_API ? '3' : v <= 500 ? '4' : '5';

  function desenharCalor(e){
    const p = r.calor, c = e.calor;
    if(!disponivel(p, c, e.indisponivel.calor)) return;
    poe(p.sub, 'Tempo médio de resposta nos últimos 7 dias · medindo desde ' + diaMes(c.desde) + ' ' + horaCurta(c.desde));
    const por = Object.fromEntries(c.linhas.map(l => [l.dia, l.horas]));
    DIAS.forEach((dia, i) => p.celulas[i].forEach((celula, h) => {
      const v = por[dia] ? por[dia][h] : null;
      celula.dataset.faixa = faixaCalor(v);
      const texto = dia + ' ' + String(h).padStart(2, '0') + 'h · ' + (v == null ? 'sem dados' : msTxt(v));
      if(celula.title !== texto) celula.title = texto;
    }));
    const ponta = (nome, x) => nome + ': ' + (x ? x.dia + ' ' + String(x.hora).padStart(2, '0') + 'h–' + String((x.hora + 1) % 24).padStart(2, '0') + 'h · ' + msTxt(x.ms) : 'ainda sem dados');
    poe(p.pior, ponta('Pior horário', c.pior));
    const uma = c.pior && c.melhor && c.pior.dia === c.melhor.dia && c.pior.hora === c.melhor.hora;
    poe(p.melhor, uma ? 'Mais calmo: precisa de mais de uma hora medida' : ponta('Mais calmo', c.melhor));
  }

  function montarUsuarios(){
    const p = r.usuarios = painel('monitoramento-usuarios', 'Usuários conectados', 'Cada tela aberta conta 1. Ao longo de hoje, desde que o servidor ligou.');
    const agora = quadroNumero('Agora', 'monitoramento-agora'), pico = quadroNumero('Pico hoje', 'monitoramento-picohoje');
    p.agora = agora.v;
    p.pico = pico.v;
    const g = svg('svg', {viewBox: '0 0 600 110', preserveAspectRatio: 'none', class: 'monitoramento-curva', role: 'img'});
    p.curva = g;
    p.area = svg('path', {class: 'monitoramento-curva-area'});
    p.linha = svg('path', {class: 'monitoramento-curva-linha'});
    p.hoje = svg('line', {y1: 0, y2: 110, class: 'monitoramento-curva-agora'});
    g.append(p.area, p.linha, p.hoje);
    const eixo = junta(el('div', 'monitoramento-eixo'), ...['00h', '06h', '12h', '18h', '24h'].map(h => el('span', null, h)));
    p.papeis = {};
    const papeis = el('div', 'monitoramento-papeis');
    for(const [id, nome] of [...Object.entries(PAPEIS), ['ociosos', 'Ociosos']]){
      const q = quadroNumero(nome, 'monitoramento-papel');
      if(id === 'ociosos') q.caixa.title = 'Telas sem nenhuma ação há 10 minutos.';
      p.papeis[id] = q.v;
      papeis.append(q.caixa);
    }
    p.tabela = tabela('monitoramento-tabela', ['Sessão', 'Módulo', 'IP', 'Sinal', 'Latência']);
    p.nada = vazio('Nenhuma tela aberta agora.');
    p.conteudo.append(junta(el('div', 'monitoramento-dupla'), agora.caixa, pico.caixa), g, eixo, papeis,
      junta(el('div', 'monitoramento-sessoes'), p.tabela.caixa, p.nada));
    return p.caixa;
  }

  const SINAL = {ativo: () => 'ativo', sem_sinal: x => 'sem sinal há ' + duracao(x.sinal_s), ausente: x => 'ausente há ' + duracao(x.sinal_s)};

  function desenharUsuarios(e){
    const p = r.usuarios, s = e.sessoes;
    if(!disponivel(p, s, e.indisponivel.sessoes)) return;
    poe(p.agora, num(s.agora));
    poe(p.pico, num(s.pico_hoje));
    for(const [id, campo] of [['maquina', 'maquina'], ['completo', 'completo'], ['operador', 'chao'], ['ociosos', 'ociosos']]) poe(p.papeis[id], num(s[campo]));
    const teto = Math.max(1, s.pico_hoje), px = h => h / 24 * 600, py = n => 106 - 102 * n / teto;
    // um degrau por hora (a mais cheia dela); hora sem medição abre a linha
    const degraus = [];
    let anterior = null;
    for(const [h, n] of s.curva){
      if(anterior == null || h - anterior > 1) degraus.push([]);
      degraus[degraus.length - 1].push([px(h), py(n)], [px(h + 1), py(n)]);
      anterior = h;
    }
    p.linha.setAttribute('d', linha(degraus));
    p.area.setAttribute('d', area(degraus, 110));
    const agoraData = new Date(S.agora), x = px(agoraData.getHours() + agoraData.getMinutes() / 60);
    p.hoje.setAttribute('x1', x);
    p.hoje.setAttribute('x2', x);
    p.curva.setAttribute('aria-label', 'Telas abertas ao mesmo tempo por hora hoje. Pico: ' + s.pico_hoje + '.');
    p.tabela.caixa.hidden = !s.lista.length;
    p.nada.hidden = !!s.lista.length;
    ajustar(p.tabela.corpo, s.lista.length, () => junta(el('tr', 'monitoramento-sessao'),
      junta(el('td'), el('b'), el('small')), el('td'), el('td', 'monitoramento-mono'), junta(el('td'), el('span'), el('small')), el('td', 'monitoramento-num', '—'))
    ).forEach((tr, i) => {
      const t = s.lista[i], [quem, modulo, ip, sinal, latencia] = tr.children;
      poe(quem.children[0], t.aparelho);
      poe(quem.children[1], (PAPEL[t.papel] || t.papel) + ' · há ' + duracao(Math.max(0, Math.round((S.agora - t.desde) / 1000))) + (t.ocioso ? ' · ocioso' : ''));
      poe(modulo, t.modulo ? MODULOS[t.modulo] || t.modulo : '—');
      poe(ip, t.ip || '—');
      tr.dataset.nivel = t.estado === 'ausente' ? 'neutro' : t.estado === 'sem_sinal' || t.perda > LIMITE_PERDA ? 'atencao' : 'ok';
      poe(sinal.children[0], SINAL[t.estado](t));
      poe(sinal.children[1], t.perda == null ? '' : 'perda ' + num(t.perda, 1) + '%');
      dica(sinal, t.estado === 'sem_sinal' ? 'A rede caiu ou a aba está escondida: o servidor não distingue.' : '');
      dica(latencia, e.indisponivel.latencia);
    });
  }

  const TIPOS = {entrada: ['ENTRADA', 'ok'], erro: ['ERRO', 'ruim'], lento: ['LENTO', 'atencao'], motor: ['MOTOR', 'info'], backup: ['BACKUP', 'ok']};

  function montarRegistro(){
    const p = r.registro = painel('monitoramento-registro', 'Registro ao vivo', 'O que o servidor está fazendo agora');
    p.hoje = el('span', 'monitoramento-hoje monitoramento-sub');
    p.lista = el('div', 'monitoramento-lista');
    p.nada = vazio('Nada aconteceu desde que o servidor ligou.');
    p.itens = new Map();
    p.conteudo.append(p.hoje, p.lista, p.nada);
    return p.caixa;
  }

  function desenharRegistro(e){
    const p = r.registro, eventos = e.eventos;
    if(!disponivel(p, eventos, e.indisponivel.eventos)) return;
    poe(p.hoje, plural(e.eventos_hoje, 'evento', 'eventos') + ' hoje');
    p.nada.hidden = !!eventos.length;
    p.lista.hidden = !eventos.length;
    const vivos = new Set(eventos.map(x => S.vida + ':' + x.id));
    for(const [chave, item] of p.itens) if(!vivos.has(chave)){item.remove(); p.itens.delete(chave)}
    let seguinte = p.lista.firstChild;
    for(const x of eventos){   // o mais novo em cima; quem já está na lista não é recriado
      const chave = S.vida + ':' + x.id;
      let item = p.itens.get(chave);
      if(!item){
        const [tag, cor] = TIPOS[x.tipo] || [x.tipo, 'neutro'];
        item = junta(el('div', 'monitoramento-evento'), el('time', null, hora(x.t)), el('b', null, tag), el('span', null, x.texto));
        item.dataset.nivel = cor;
        p.itens.set(chave, item);
      }
      if(item === seguinte) seguinte = item.nextSibling;
      else p.lista.insertBefore(item, seguinte);
    }
  }

  const ACESSOS = {entrada: ['Entrada', 'ok'], errada: ['Senha errada', 'atencao'], bloqueada: ['Bloqueado', 'ruim']};

  function montarSeguranca(){
    const p = r.seguranca = painel('monitoramento-seguranca', 'Segurança e acessos', 'Quem entrou pela rede, quem errou a senha e o que foi bloqueado · hoje');
    const q = [quadroNumero('Entradas', 'monitoramento-entradas'), quadroNumero('Senha errada', 'monitoramento-erradas'), quadroNumero('Bloqueios', 'monitoramento-bloqueios')];
    p.numeros = q.map(x => x.v);
    p.lista = el('div', 'monitoramento-lista monitoramento-acessos');
    p.nada = vazio('Nenhuma entrada pela rede hoje.');
    p.rede = el('div', 'monitoramento-pontas');
    junta(p.rede, el('span', 'monitoramento-nota-bloco'), el('span', 'monitoramento-nota-bloco'));
    p.conteudo.append(junta(el('div', 'monitoramento-trio'), ...q.map(x => x.caixa)), p.lista, p.nada, p.rede);
    return p.caixa;
  }

  function desenharSeguranca(e){
    const p = r.seguranca, s = e.seguranca;
    if(!disponivel(p, s, e.indisponivel.seguranca)) return;
    [s.entradas, s.erradas, s.bloqueadas_hoje].forEach((v, i) => poe(p.numeros[i], num(v)));
    const linhas = (s.bloqueados || []).map(b => [quando(b.ate), b.ip + ' · bloqueado até ' + horaCurta(b.ate), 'ruim'])
      .concat(s.eventos.map(x => [quando(x.t), (ACESSOS[x.tipo] || [x.tipo])[0] + ' · ' + (x.ip || 'endereço desconhecido'), (ACESSOS[x.tipo] || [])[1] || 'neutro'])).slice(0, 8);
    p.nada.hidden = !!linhas.length;
    p.lista.hidden = !linhas.length;
    ajustar(p.lista, linhas.length, () => junta(el('div', 'monitoramento-acesso'), el('time'), el('span'))).forEach((n, i) => {
      poe(n.children[0], linhas[i][0]);
      poe(n.children[1], linhas[i][1]);
      n.dataset.nivel = linhas[i][2];
    });
    const rede = s.rede, [porta, dominio] = p.rede.children;
    poe(porta, !rede ? 'Estado da rede indisponível' : 'Acesso pela rede ' + (rede.on ? 'ligado' : 'desligado') + ' · porta ' + rede.porta);
    poe(dominio, !rede ? '' : rede.dominio ? 'Domínio próprio configurado' : 'Rede: sem domínio próprio');
  }

  function montarErros(){
    const p = r.erros = painel('monitoramento-erros', 'Erros do servidor', 'Últimas 24 h, agrupados, desde que o servidor ligou');
    p.caixa.classList.remove('monitoramento-bloco');
    p.lista = el('div', 'monitoramento-lista');
    p.nada = vazio('Nenhum erro nas últimas 24 h.');
    p.conteudo.append(p.lista, p.nada);
    return p.caixa;
  }

  function desenharErros(e){
    const p = r.erros, erros = e.erros;
    if(!disponivel(p, erros, e.indisponivel.erros)) return;
    p.nada.hidden = !!erros.length;
    p.lista.hidden = !erros.length;
    ajustar(p.lista, erros.length, () => junta(el('div', 'monitoramento-erro'), el('b'), el('span'), el('time'))).forEach((n, i) => {
      const x = erros[i];
      poe(n.children[0], x.vezes + '×');
      poe(n.children[1], x.metodo + ' ' + x.rota + ' ' + (x.status ? 'respondeu ' + x.status : 'perdeu a conexão'));
      poe(n.children[2], quando(x.ultimo));
      n.dataset.nivel = x.status ? 'ruim' : 'atencao';
    });
  }

  function desenharPedidos(e){
    desenharCaminho(e);
    desenharRotas(e);
    desenharCalor(e);
    desenharUsuarios(e);
    desenharRegistro(e);
    desenharSeguranca(e);
    desenharErros(e);
  }

  /* ---------- blocos do histórico, das regras e da máquina ---------- */
  const DIA_ESTADO = {no_ar: '100% no ar', sem_dados: 'sem dados', desligado: 'desligado de propósito', lento: 'lento', reinicio: 'reiniciado', queda: 'fora do ar'};
  const diaIso = t => t.slice(8, 10) + '/' + t.slice(5, 7);
  const INCIDENTE = {queda: 'ruim', lento: 'atencao', reinicio: 'info'};

  function montarDisponibilidade(){
    const p = r.disp = painel('monitoramento-disponibilidade', 'Disponibilidade · últimos 30 dias',
      'Cada barra é um dia. Verde: no ar · amarelo: lento · azul: reiniciado · vermelho: fora do ar · cinza: desligado ou sem dados.');
    const q = [quadroNumero('No ar', 'monitoramento-noar'), quadroNumero('Quedas', 'monitoramento-quedas'),
      quadroNumero('Reinícios', 'monitoramento-reinicios'), quadroNumero('Volta em média', 'monitoramento-volta')];
    p.numeros = q.map(x => x.v);
    p.dias = el('div', 'monitoramento-dias');
    p.eixo = junta(el('div', 'monitoramento-eixo'), el('span'), el('span'), el('span', null, 'hoje'));
    p.incidentes = el('div', 'monitoramento-pontas');
    p.conteudo.append(junta(el('div', 'monitoramento-quatro'), ...q.map(x => x.caixa)), p.dias, p.eixo, p.incidentes);
    return p.caixa;
  }

  function desenharDisponibilidade(e){
    const p = r.disp, d = e.disponibilidade;
    if(!disponivel(p, d, e.indisponivel.disponibilidade)) return;
    poe(p.numeros[0], d.pct == null ? '—' : num(d.pct, d.pct === 100 ? 0 : 2).replace(/,(\d)0$/, ',$1') + '%');
    poe(p.numeros[1], d.quedas + (d.quedas ? ' · ' + duracao(d.quedas_s) : ''));
    poe(p.numeros[2], num(d.reinicios));
    poe(p.numeros[3], duracao(d.media_volta_s));
    ajustar(p.dias, d.dias.length, () => el('span', 'monitoramento-diaa')).forEach((n, i) => {
      const x = d.dias[i];
      n.dataset.estado = x.estado;
      const texto = diaIso(x.data) + ' · ' + (x.eventos.join(' · ') || DIA_ESTADO[x.estado] || x.estado);
      if(n.title !== texto) n.title = texto;
    });
    p.dias.setAttribute('aria-label', 'Estado de cada um dos últimos ' + d.dias.length + ' dias.');
    if(d.dias.length){poe(p.eixo.children[0], diaIso(d.dias[0].data)); poe(p.eixo.children[1], diaIso(d.dias[Math.floor(d.dias.length / 2)].data))}
    ajustar(p.incidentes, d.incidentes.length, () => junta(el('span', 'monitoramento-nota-bloco monitoramento-incidente'), el('b'), el('span'))).forEach((n, i) => {
      const x = d.incidentes[i];
      n.dataset.nivel = INCIDENTE[x.tipo] || 'neutro';
      poe(n.children[0], diaIso(x.data) + ' ');
      poe(n.children[1], (DIA_ESTADO[x.tipo] || x.tipo) + ' ' + duracao(x.duracao_s) + ' · ' + x.texto);
    });
  }

  function montarGargalos(){
    const p = r.gargalos = painel('monitoramento-gargalos', 'Gargalos encontrados', 'O que está deixando o sistema lento, em ordem de impacto');
    p.conta = el('span', 'monitoramento-selinho monitoramento-contagem');
    p.lista = el('div', 'monitoramento-pilha');
    p.nada = vazio('Nenhum gargalo agora.');
    p.conteudo.append(p.conta, p.lista, p.nada);
    return p.caixa;
  }

  function desenharGargalos(e){
    const p = r.gargalos, g = e.gargalos;
    if(!disponivel(p, g, e.indisponivel.gargalos)) return;
    p.conta.hidden = !g.length;
    poe(p.conta, g.length + (g.length === 1 ? ' pede ação' : ' pedem ação'));
    p.conta.dataset.nivel = 'ruim';
    p.nada.hidden = !!g.length;
    p.lista.hidden = !g.length;
    ajustar(p.lista, g.length, () => junta(el('article', 'monitoramento-gargalo'), junta(el('div', 'monitoramento-cab'), el('b'), el('span', 'monitoramento-medida')),
      el('p', 'monitoramento-sub'), junta(el('div', 'monitoramento-progresso'), el('i')), el('p', 'monitoramento-sugestao'))).forEach((n, i) => {
      const x = g[i], [cab, texto, barra, sugestao] = n.children;
      n.dataset.nivel = x.nivel;
      poe(cab.children[0], x.titulo);
      poe(cab.children[1], x.medida);
      poe(texto, x.texto);
      barra.firstChild.style.transform = 'scaleX(' + x.impacto / 100 + ')';
      barra.title = 'Impacto: ' + x.impacto + ' de 100';
      poe(sugestao, x.sugestao);
    });
  }

  /* ---------- alertas ---------- */
  const guardado = chave => {try{return localStorage.getItem(chave)}catch(e){return null}};
  const guardar = (chave, v) => {try{localStorage.setItem(chave, v)}catch(e){}};
  let comSom = guardado('monitoramento-som') === '1', audio = null;

  function tocar(){
    const Contexto = window.AudioContext || window.webkitAudioContext;
    if(!Contexto) return;
    try{
      audio = audio || new Contexto();
      audio.resume();
      const o = audio.createOscillator(), v = audio.createGain();
      o.frequency.value = 880;
      v.gain.setValueAtTime(0.2, audio.currentTime);
      v.gain.exponentialRampToValueAtTime(0.001, audio.currentTime + 0.35);
      o.connect(v);
      v.connect(audio.destination);
      o.start();
      o.stop(audio.currentTime + 0.36);
    }catch(e){}
  }

  const silencioAte = () => Number(guardado('monitoramento-silencio')) || 0;
  function rotuloSilencio(){
    const ate = silencioAte(), calado = ate > Date.now(), b = r.alertas.silenciar;
    b.hidden = !comSom;
    b.setAttribute('aria-pressed', calado);
    poe(b, calado ? 'Silêncio até ' + horaCurta(ate) + ' · cancelar' : 'Silenciar por 1 h');
  }

  function montarAlertas(){
    const p = r.alertas = painel('monitoramento-alertas', 'Alertas e limites', 'O que está disparado agora e quando avisar. Os avisos só aparecem com esta tela aberta.');
    p.som = el('button', 'monitoramento-som');
    p.som.type = 'button';
    const rotuloSom = () => {poe(p.som, comSom ? 'Som ligado neste aparelho' : 'Ativar som neste aparelho'); p.som.setAttribute('aria-pressed', comSom)};
    p.som.addEventListener('click', () => {
      comSom = !comSom;
      guardar('monitoramento-som', comSom ? '1' : '0');
      rotuloSom();
      if(comSom){try{const C = window.AudioContext || window.webkitAudioContext; audio = audio || (C && new C()); if(audio) audio.resume()}catch(e){}}
      rotuloSilencio();
    });
    rotuloSom();
    p.silenciar = el('button', 'monitoramento-silenciar');
    p.silenciar.type = 'button';
    p.silenciar.addEventListener('click', () => {
      if(silencioAte() > Date.now()){try{localStorage.removeItem('monitoramento-silencio')}catch(e){}}
      else guardar('monitoramento-silencio', Date.now() + 3600000);
      rotuloSilencio();
    });
    rotuloSilencio();
    p.explicaSom = el('p', 'monitoramento-sub', 'Som e silêncio valem só neste aparelho. O aviso de backup avisa mesmo em silêncio.');
    p.aviso = el('p', 'monitoramento-nota-bloco monitoramento-aviso-regras');
    p.lista = el('div', 'monitoramento-pilha');
    p.nada = vazio('Nenhum alerta ativo.');
    p.regras = el('div', 'monitoramento-regras');
    p.historico = el('div', 'monitoramento-lista monitoramento-passados');
    p.anuncio = el('div', 'monitoramento-anuncio');
    p.anuncio.setAttribute('aria-live', 'polite');
    p.conteudo.append(junta(el('div', 'monitoramento-botoes'), p.som, p.silenciar), p.explicaSom, p.aviso, p.lista, p.nada, rotulo('Regras de aviso'), p.regras, p.historico);
    p.caixa.append(p.anuncio);
    return p.caixa;
  }

  // grava uma mudança e redesenha com a resposta; recusada, a tela volta ao que o servidor diz
  async function mandar(rota, corpo){
    try{
      const vista = await api(API + rota, corpo);
      if(S.estado) S.estado.alertas = vista;
    }catch(erro){
      toast(erro.message, 'bad');
    }
    if(S.estado) desenharAlertas(S.estado, true);
  }

  function novaRegra(i){
    const nome = el('span'), meta = el('small', 'monitoramento-sub');
    const campo = (classe, titulo) => {const c = el('input', classe); c.type = 'number'; c.setAttribute('aria-label', titulo); return c};
    const limite = campo('monitoramento-limite-campo', 'Limite'), duracaoCampo = campo('monitoramento-duracao-campo', 'Duração em segundos');
    duracaoCampo.min = 10;
    duracaoCampo.max = 3600;
    const chave = el('button', 'monitoramento-chave');
    chave.type = 'button';
    chave.append(el('i'));
    const atual = () => S.estado.alertas.regras[i];
    chave.addEventListener('click', () => mandar('/regra', {rev: S.estado.alertas.rev, id: atual().id, ligada: !atual().ligada}));
    const mudou = () => {
      if(limite.value === '' || duracaoCampo.value === '') return;
      mandar('/regra', {rev: S.estado.alertas.rev, id: atual().id, ligada: atual().ligada, limite: Number(limite.value), duracao_s: Number(duracaoCampo.value)});
    };
    limite.addEventListener('change', mudou);
    duracaoCampo.addEventListener('change', mudou);
    const campos = junta(el('div', 'monitoramento-campos'), junta(el('label'), 'limite ', limite), junta(el('label'), 'por (s) ', duracaoCampo));
    return junta(el('div', 'monitoramento-regra'), junta(el('div'), nome, meta, campos), chave);
  }

  function desenharAlertas(e, forcar){
    const p = r.alertas, a = e.alertas;
    const ativos = a ? a.ativos : [];
    const pendentes = ativos.filter(x => !x.reconhecido);
    poe(r.contaAlertas, String(pendentes.length));
    r.botaoAlertas.dataset.nivel = !pendentes.length ? 'ok' : pendentes.some(x => x.nivel === 'ruim') ? 'ruim' : 'atencao';
    anunciar(a);
    rotuloSilencio();
    if(!disponivel(p, a, e.indisponivel.alertas)) return;
    poe(p.aviso, a.aviso);
    p.nada.hidden = !!ativos.length;
    p.lista.hidden = !ativos.length;
    ajustar(p.lista, ativos.length, () => {
      const botao = el('button');
      botao.type = 'button';
      botao.addEventListener('click', () => mandar('/alerta/reconhecer', {rev: S.estado.alertas.rev, id: botao.dataset.id}));
      return junta(el('div', 'monitoramento-alerta'), junta(el('div'), el('b'), el('small', 'monitoramento-sub')), botao);
    }).forEach((n, i) => {
      const x = ativos[i], [texto, botao] = n.children;
      n.dataset.nivel = x.reconhecido ? 'neutro' : x.nivel;
      poe(texto.children[0], x.titulo);
      poe(texto.children[1], quando(x.desde) + ' · ' + x.texto + (x.sem_leitura ? ' · sem leitura agora' : ''));
      botao.dataset.id = x.id;
      botao.disabled = x.reconhecido;
      poe(botao, x.reconhecido ? 'Reconhecido' : 'Reconhecer');
    });
    ajustar(p.regras, a.regras.length, novaRegra).forEach((n, i) => {
      const x = a.regras[i], [texto, chave] = n.children, [nome, meta, campos] = texto.children;
      const [limite, dur] = campos.querySelectorAll('input');
      poe(nome, x.nome);
      poe(meta, x.ligada ? 'aviso na tela' + (x.som ? ' · som' : '') : 'desligada');
      chave.setAttribute('aria-pressed', x.ligada);
      chave.setAttribute('aria-label', 'Ligar ou desligar: ' + x.nome);
      campos.hidden = x.limite == null;
      if(x.limite != null){
        limite.min = x.min;
        limite.max = x.max;
        // não apaga o que a pessoa está digitando
        if(forcar || document.activeElement !== limite) limite.value = x.limite;
        if(forcar || document.activeElement !== dur) dur.value = x.duracao_s;
      }
    });
    p.historico.hidden = !a.historico.length;
    ajustar(p.historico, a.historico.length, () => junta(el('div', 'monitoramento-acesso'), el('time'), el('span'))).forEach((n, i) => {
      const x = a.historico[i];
      poe(n.children[0], quando(x.ate));
      poe(n.children[1], x.titulo + ' · ' + x.motivo + ' · durou ' + duracao(Math.max(0, Math.round((x.ate - x.de) / 1000))));
    });
  }

  // alerta que apareceu com a tela aberta: anuncia e, se a regra tem som e o aparelho permite, toca
  function anunciar(a){
    if(!a) return;
    if(S.alertasVistos == null){S.alertasVistos = new Set(a.ativos.map(x => x.id)); return}
    const novos = a.ativos.filter(x => !S.alertasVistos.has(x.id));
    if(!novos.length) return;
    for(const x of novos) S.alertasVistos.add(x.id);
    poe(r.alertas.anuncio, 'Alerta: ' + novos.map(x => x.titulo).join(', '));
    const calado = silencioAte() > Date.now();
    if(comSom && novos.some(x => (!calado || x.regra === 'backup') && (a.regras.find(g => g.id === x.regra) || {}).som)) tocar();
  }

  /* ---------- tráfego, processos, hardware, capacidade, integridade ---------- */
  const DISCOS = {sistema: 'Sistema', dados: 'Dados', backup: 'Backup'};

  function montarTrafego(){
    const p = r.trafego = painel('monitoramento-trafego', 'Tráfego e disco', 'Rede de entrada e saída e espaço dos discos');
    p.legenda = el('span', 'monitoramento-sub');
    p.disco = el('span', 'monitoramento-sub');
    dica(p.disco, 'Leitura, gravação e fila de pedidos somando todos os discos desta máquina, agora.');
    const g = svg('svg', {viewBox: '0 0 600 120', preserveAspectRatio: 'none', class: 'monitoramento-curva', role: 'img'});
    p.desenho = g;
    p.entra = svg('path', {class: 'monitoramento-rede-in'});
    p.sai = svg('path', {class: 'monitoramento-rede-out'});
    g.append(p.entra, p.sai);
    p.discos = el('div', 'monitoramento-discos');
    p.conteudo.append(p.legenda, g, p.disco, p.discos);
    return p.caixa;
  }

  function desenharTrafego(a, e){
    const p = r.trafego, historico = S.periodo !== '15min' && S.hist, g = serieDoGrafico(a);
    const entra = historico ? x => x.rede_in ? x.rede_in[0] : null : x => x.rede ? x.rede.in : null;
    const sai = historico ? x => x.rede_out ? x.rede_out[0] : null : x => x.rede ? x.rede.out : null;
    const teto = Math.max(1, ...g.am.map(x => Math.max(entra(x) || 0, sai(x) || 0)));
    const py = v => 114 - 108 * v / teto;
    p.entra.setAttribute('d', linha(trechos(g.am, entra, g.px, py, g.buraco)));
    p.sai.setAttribute('d', linha(trechos(g.am, sai, g.px, py, g.buraco)));
    const rede = a && a.rede;
    poe(p.legenda, '↓ ' + mbpsTxt(rede ? mbps(rede.in) : null) + ' Mbps (linha cheia) · ↑ ' + mbpsTxt(rede ? mbps(rede.out) : null)
      + ' Mbps (tracejada) · escala até ' + mbpsTxt(mbps(teto)) + ' Mbps · ' + nomePeriodo());
    p.desenho.setAttribute('aria-label', 'Tráfego de rede, ' + nomePeriodo() + '.');
    const disco = a && a.disco;
    poe(p.disco, 'Todos os discos agora: ' + (!disco || disco.le == null ? 'sem leitura' : 'lê ' + num(disco.le / MB, 1) + ' · grava '
      + num(disco.grava / MB, 1) + ' MB/s · fila ' + (disco.fila == null ? '—' : num(disco.fila, 1))));
    ajustar(p.discos, e.espaco.length, () => junta(el('div', 'monitoramento-quadro'), junta(el('div', 'monitoramento-cartao-cab'), rotulo(''), el('span', 'monitoramento-selinho')),
      junta(el('div', 'monitoramento-progresso'), el('i')), el('span', 'monitoramento-sub'))).forEach((n, i) => {
      const d = e.espaco[i], usado = d.total - d.livre, u = d.total ? 100 * usado / d.total : null, [cab, barra, info] = n.children;
      n.dataset.nivel = nivel(u, 80, 90);
      poe(cab.children[0], (DISCOS[d.id] || d.id) + ' · ' + d.nome);
      poe(cab.children[1], pct(u));
      barra.firstChild.style.transform = 'scaleX(' + (u || 0) / 100 + ')';
      poe(info, num(usado / GB) + ' de ' + num(d.total / GB) + ' GB');
    });
  }

  function montarProcessos(){
    const p = r.processos = painel('monitoramento-processos', 'Processos na máquina', 'Quem está usando processador e memória agora');
    p.tabela = tabela('monitoramento-tabela', ['Processo', 'CPU', 'Memória', 'Threads', 'Tendência']);
    p.conteudo.append(p.tabela.caixa);
    return p.caixa;
  }

  function desenharProcessos(e){
    const p = r.processos, lista = e.processos;
    if(!disponivel(p, lista, e.indisponivel.processos)) return;
    ajustar(p.tabela.corpo, lista.length, () => junta(el('tr', 'monitoramento-processo'), junta(el('td'), el('b'), el('small')),
      junta(el('td'), junta(el('div', 'monitoramento-barra'), junta(el('span', 'monitoramento-progresso'), el('i')), el('span'))),
      el('td', 'monitoramento-num'), el('td', 'monitoramento-num'), el('td', 'monitoramento-mono'))).forEach((tr, i) => {
      const x = lista[i], [nome, cpu, memoria, fios, tendencia] = tr.children, [trilho, valor] = cpu.firstChild.children;
      poe(nome.children[0], x.nome);
      poe(nome.children[1], x.exe);
      tr.dataset.nivel = x.cpu == null ? 'neutro' : x.cpu >= 80 ? 'ruim' : x.cpu >= 50 ? 'atencao' : 'info';
      trilho.firstChild.style.transform = 'scaleX(' + Math.min(1, (x.cpu || 0) / 100) + ')';
      poe(valor, x.cpu == null ? '—' : num(x.cpu, 1) + '%');
      poe(memoria, x.memoria ? tamanho(x.memoria) : '—');
      poe(fios, x.threads ? num(x.threads) : '—');
      poe(tendencia, x.tendencia);
    });
  }

  const ESTADO_DISCO = {Healthy: ['saudável', 'ok'], Warning: ['com aviso', 'atencao'], Unhealthy: ['com problema', 'ruim']};

  function montarHardware(){
    const p = r.hardware = painel('monitoramento-hardware', 'Hardware e energia', 'Saúde dos discos e energia, como o sistema informa');
    p.discos = el('div', 'monitoramento-discos');
    p.energia = junta(el('div', 'monitoramento-quadro'), rotulo('Energia e nobreak'), el('span', 'monitoramento-grande'), el('span', 'monitoramento-sub'));
    p.temperatura = el('span', 'monitoramento-sub', 'Temperatura do processador, da placa e ventoinhas: indisponíveis.');
    p.conteudo.append(p.discos, p.energia, p.temperatura);
    return p.caixa;
  }

  function desenharHardware(e){
    const p = r.hardware, h = e.hardware;
    if(!disponivel(p, h, e.indisponivel.hardware)) return;
    dica(p.temperatura, e.indisponivel.temperatura_cpu);
    ajustar(p.discos, h.discos.length, () => junta(el('div', 'monitoramento-quadro monitoramento-disco'), rotulo(''), el('span', 'monitoramento-grande'), el('span', 'monitoramento-sub'))).forEach((n, i) => {
      const d = h.discos[i], [estado, cor] = ESTADO_DISCO[d.estado] || ['sem informação', 'neutro'], [nome, grande, info] = n.children;
      n.dataset.nivel = cor;
      poe(nome, d.nome + (d.tipo ? ' · ' + d.tipo : ''));
      poe(grande, estado);
      const partes = [d.tamanho ? gb(d.tamanho) + ' GB' : null, d.temperatura == null ? '— °C' : d.temperatura + ' °C',
        d.horas == null ? '— h ligado' : num(d.horas) + ' h ligado', d.desgaste == null ? null : 'desgaste ' + d.desgaste + '%',
        d.erros == null ? null : plural(d.erros, 'erro de leitura', 'erros de leitura')].filter(Boolean);
      poe(info, partes.join(' · '));
      dica(info, d.temperatura == null || d.horas == null ? e.indisponivel.disco_detalhe : '');
    });
    const en = h.energia, [, grande, info] = p.energia.children;
    p.energia.dataset.nivel = !en || en.na_tomada == null ? 'neutro' : en.na_tomada ? 'ok' : 'atencao';
    poe(grande, !en || en.na_tomada == null ? 'sem informação' : en.na_tomada ? 'na tomada' : 'na bateria');
    poe(info, !en ? '' : !en.nobreak ? 'Nobreak não detectado.' : 'Bateria ' + (en.bateria_pct == null ? '—' : en.bateria_pct + '%')
      + ' · autonomia ' + (en.autonomia_min == null ? '—' : en.autonomia_min + ' min'));
    dica(info, en && !en.nobreak ? 'Um nobreak que o Windows não mostra como bateria também aparece assim.' : '');
  }

  function montarCapacidade(){
    const p = r.capacidade = painel('monitoramento-capacidade', 'Capacidade e previsão', 'Quanto ainda cabe e qual limite chega primeiro, pelo que foi medido');
    p.lista = el('div', 'monitoramento-pilha');
    p.resumo = el('p', 'monitoramento-nota-bloco monitoramento-resumo-capacidade');
    p.conteudo.append(p.lista, p.resumo);
    return p.caixa;
  }

  function desenharCapacidade(e){
    const p = r.capacidade, c = e.capacidade;
    if(!disponivel(p, c, e.indisponivel.capacidade)) return;
    ajustar(p.lista, c.itens.length, () => junta(el('div', 'monitoramento-cap'), junta(el('div', 'monitoramento-cab'), el('b'), el('span', 'monitoramento-medida')),
      junta(el('div', 'monitoramento-progresso monitoramento-marcado'), el('i'), el('s')), el('span', 'monitoramento-sub'))).forEach((n, i) => {
      const x = c.itens[i], [cab, barra, texto] = n.children;
      n.dataset.nivel = x.pct == null ? 'neutro' : nivel(x.pct, 80, 90);
      poe(cab.children[0], x.nome);
      poe(cab.children[1], x.valor);
      barra.hidden = x.pct == null;
      barra.children[0].style.transform = 'scaleX(' + (x.pct || 0) / 100 + ')';
      barra.children[1].hidden = x.marca == null;
      barra.children[1].style.left = (x.marca || 0) + '%';
      poe(texto, x.texto);
    });
    poe(p.resumo, c.resumo);
  }

  function montarIntegridade(){
    const p = r.integridade = painel('monitoramento-integridade', 'Integridade dos dados', 'Se os arquivos estão inteiros e como estão as cópias');
    p.caixa.classList.remove('monitoramento-bloco');
    p.lista = el('div', 'monitoramento-lista');
    p.conteudo.append(p.lista);
    return p.caixa;
  }

  function desenharIntegridade(e){
    const p = r.integridade, i = e.integridade;
    if(!disponivel(p, i, e.indisponivel.integridade)) return;
    const s = i.store, b = i.backup;
    const linhas = [
      !s ? ['store.json ainda não existe', '', 'neutro'] : [s.valido === false ? 'store.json com problema' : s.valido ? 'store.json inteiro' : 'store.json ainda não conferido',
        tamanho(s.bytes) + ' · gravado ' + quando(s.gravado) + ' · ' + (s.bak ? 'com cópia .bak' : 'sem cópia .bak'), s.valido === false ? 'ruim' : s.bak ? 'ok' : 'atencao'],
      ['Pasta de dados', plural(i.dados.arquivos, 'arquivo', 'arquivos') + ' · ' + tamanho(i.dados.bytes) + ' (sem as cópias diárias)', 'ok'],
      ['Backup', !b ? 'sem leitura' : textoBackup(b) + ' · ' + plural(b.copias, 'cópia', 'cópias'), !b ? 'neutro' : {ok: 'ok', falhou: 'ruim', atrasado: 'atencao'}[b.estado] || 'neutro'],
      ['Restauração: nunca registrado', e.indisponivel.restauracao || '', 'neutro'],
      ['Registro do servidor', i.logs.arquivos + ' de ' + i.logs.limite + ' arquivos · ' + tamanho(i.logs.bytes) + ' · o mais velho sai sozinho', 'ok']];
    if(i.linhas_ruins) linhas.push(['Histórico do monitoramento', plural(i.linhas_ruins, 'linha ilegível foi pulada', 'linhas ilegíveis foram puladas'), 'atencao']);
    ajustar(p.lista, linhas.length, () => junta(el('div', 'monitoramento-conferencia'), el('i'), junta(el('div'), el('span'), el('small', 'monitoramento-sub')))).forEach((n, k) => {
      const [titulo, meta, cor] = linhas[k], texto = n.children[1];
      n.dataset.nivel = cor;
      poe(texto.children[0], titulo);
      poe(texto.children[1], meta);
    });
  }

  /* ---------- períodos e relatório ---------- */
  let pedidoHist = 0;
  async function escolherPeriodo(id){
    const meu = ++pedidoHist;
    let h = null;
    S.histEm = performance.now();   // antes de pedir: uma falha não vira um pedido por segundo
    if(id !== '15min'){
      try{h = await api(API + '/historico/' + id)}catch(erro){if(meu === pedidoHist) toast(erro.message, 'bad'); return}
    }
    if(meu !== pedidoHist) return;   // outro período foi escolhido enquanto este chegava
    S.hist = h;
    S.periodo = id;
    r.balao.hidden = true;
    r.mira.style.display = 'none';
    r.periodos.forEach((b, i) => b.setAttribute('aria-pressed', PERIODOS[i][0] === id));
    sujo = true;
    pedirQuadro();
  }
  // o período gravado muda de minuto em minuto
  function atualizarPeriodo(){
    if(S.periodo !== '15min' && performance.now() - S.histEm > 60000) escolherPeriodo(S.periodo);
  }

  function celulaCsv(v){
    let t = String(v == null ? '' : v);
    if(/^[=+\-@\t\r]/.test(t)) t = "'" + t;   // planilha não pode executar o texto como fórmula
    return /[";\n\r]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t;
  }
  function exportarCsv(){
    const e = S.estado;
    if(!e){toast('Ainda não há dados para exportar.', 'bad'); return}
    const linhas = [['Seção', 'Item', 'Valor']], poeLinha = (a, b, c) => linhas.push([a, b, c]);
    poeLinha('Saúde', 'Nota', e.saude.nota);
    poeLinha('Saúde', 'Resumo', e.saude.titulo + ' ' + e.saude.texto);
    for(const [id, dd] of Object.entries(r.campos)) poeLinha('Máquina', id, dd.textContent);
    for(const [id, c] of Object.entries(r.cartoes)) poeLinha('Agora', id, (c.valor.textContent + ' ' + c.unidade.textContent).trim());
    for(const x of (S.hist ? S.hist.rotas : e.rotas) || []) poeLinha('Rotas (' + nomePeriodo() + ')', x.metodo + ' ' + x.rota,
      (x.p95 == null ? 'poucos dados' : 'p95 ' + msTxt(x.p95)) + ' · ' + x.n + ' pedidos · ' + x.erros + ' erros');
    for(const x of (e.sessoes && e.sessoes.lista) || []) { poeLinha('Sessões', x.ip, x.aparelho + ' · ' + (PAPEL[x.papel] || x.papel)); poeLinha('Sessões', 'módulo', x.modulo) }
    for(const x of (e.alertas && e.alertas.ativos) || []) poeLinha('Alertas', x.titulo, x.texto);
    for(const x of e.gargalos || []) poeLinha('Gargalos', x.titulo, x.medida);
    for(const x of e.erros || []) poeLinha('Erros', x.metodo + ' ' + x.rota + ' ' + x.status, x.vezes);
    if(e.disponibilidade) poeLinha('Disponibilidade', 'No ar (%)', e.disponibilidade.pct);
    const texto = '﻿' + linhas.map(l => l.map(celulaCsv).join(';')).join('\r\n');
    const url = URL.createObjectURL(new Blob([texto], {type: 'text/csv;charset=utf-8'}));
    const a = el('a'), d = new Date(S.agora), dois = n => String(n).padStart(2, '0');
    a.href = url;
    a.download = 'monitoramento-' + d.getFullYear() + '-' + dois(d.getMonth() + 1) + '-' + dois(d.getDate()) + '-' + dois(d.getHours()) + dois(d.getMinutes()) + '.csv';
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  r.aviso = el('p', 'monitoramento-aviso');
  r.aviso.setAttribute('role', 'status');
  const duas = (...filhos) => junta(el('div', 'monitoramento-duas'), ...filhos);
  r.corpo = junta(el('div', 'monitoramento-corpo'), montarSaude(), montarCartoes(), montarDisponibilidade(),
    duas(montarGrafico(), montarNucleos()),
    montarCaminho(),
    duas(montarRotas(), montarCalor()),
    duas(montarUsuarios(), montarGargalos()),
    duas(montarTrafego(), montarRegistro()),
    duas(montarAlertas(), montarSeguranca()),
    duas(montarProcessos(), montarHardware()),
    duas(montarCapacidade(), bloco('monitoramento-integridadebloco', montarIntegridade(), montarErros())));
  r.corpo.hidden = true;
  const secao = junta(el('section', 'board modulo-tela'), junta(el('div', 'monitoramento'), montarTopo(), r.aviso, r.corpo));
  secao.id = 'monitoramentoboard';
  secao.setAttribute('aria-label', 'Monitoramento');
  const plano = document.getElementById('planboard');
  if(plano) plano.before(secao); else main.append(secao);

  /* ---------- desenho ---------- */
  function y(v){return 4 + (A - 8) * (1 - Math.min(100, Math.max(0, v)) / 100)}

  // trechos seguidos de pontos [x, y]; valor ausente ou salto no tempo abre a linha
  function trechos(amostras, valor, px, py, buraco){
    const out = [];
    let atual = null, antes = 0;
    for(const a of amostras){
      const v = valor(a);
      if(v == null){atual = null; continue}
      if(!atual || a.t - antes > (buraco || BURACO_MS)) out.push(atual = []);
      atual.push([px(a), py(v)]);
      antes = a.t;
    }
    return out;
  }
  const ponto = p => p[0].toFixed(1) + ' ' + p[1].toFixed(1);
  const linha = ts => ts.map(t => 'M' + t.map(ponto).join('L') + (t.length === 1 ? 'h0.1' : '')).join('');
  const area = (ts, base) => ts.map(t => 'M' + ponto([t[0][0], base]) + 'L' + t.map(ponto).join('L') + 'L' + ponto([t[t.length - 1][0], base]) + 'Z').join('');

  const usoMem = a => a.mem && a.mem.total ? 100 * a.mem.usada / a.mem.total : null;
  const xTempo = ultimo => a => L - (ultimo - a.t) / JANELA_MS * L;

  function mini(c, valor, maximo){
    const am = S.am.slice(-60);
    const ultimo = am.length ? am[am.length - 1].t : 0;
    const teto = maximo || Math.max(1e-9, ...am.map(a => valor(a) || 0));
    const ts = trechos(am, valor, a => 120 - (ultimo - a.t) / 60000 * 120, v => 3 + 30 * (1 - Math.min(v, teto) / teto));
    c.linha.setAttribute('d', linha(ts));
    c.area.setAttribute('d', area(ts, 36));
  }

  const nivel = (v, atencao, ruim) => v == null ? 'neutro' : v >= ruim ? 'ruim' : v >= atencao ? 'atencao' : 'ok';
  const NOME_NIVEL = {ok: 'normal', atencao: 'alto', ruim: 'crítico', neutro: '—'};

  function cartao(id, {valor, unidade, selo, cor, sub, motivo}){
    const c = r.cartoes[id];
    poe(c.valor, valor);
    poe(c.unidade, unidade || '');
    poe(c.selo, selo || NOME_NIVEL[cor]);
    poe(c.sub, sub || '');
    c.caixa.dataset.nivel = cor;
    dica(c.caixa, motivo);
  }

  function desenharCartoes(a, e){
    const falta = e.indisponivel, cpu = a ? a.cpu : null;
    cartao('cpu', {valor: cpu == null ? '—' : num(cpu), unidade: cpu == null ? '' : '%', cor: nivel(cpu, 70, 90),
      sub: e.maquina.threads + ' threads · temperatura —', motivo: cpu == null ? falta.cpu || 'Aguardando a próxima leitura.' : falta.temperatura_cpu});
    mini(r.cartoes.cpu, x => x.cpu, 100);

    const mem = a && a.mem, um = mem ? usoMem(a) : null;
    cartao('memoria', {valor: mem ? gb(mem.usada) : '—', unidade: mem ? 'de ' + gb(mem.total) + ' GB' : '', cor: nivel(um, 75, 90),
      selo: um == null ? '—' : pct(um), sub: mem ? 'livre ' + gb(mem.total - mem.usada) + ' GB' : '', motivo: mem ? '' : falta.memoria});
    mini(r.cartoes.memoria, usoMem, 100);

    const d = e.espaco.find(x => x.id === 'sistema'), usado = d ? d.total - d.livre : null, ud = d && d.total ? 100 * usado / d.total : null;
    cartao('disco', {valor: d ? num(usado / GB) : '—', unidade: d ? 'de ' + num(d.total / GB) + ' GB em ' + d.nome : '', cor: nivel(ud, 80, 90),
      selo: ud == null ? '—' : pct(ud), sub: e.pastas ? 'dados ' + tamanho(e.pastas.dados_bytes) + ' · backups ' + tamanho(e.pastas.backups_bytes) : '',
      motivo: d ? '' : 'Sem leitura do espaço em disco.'});

    const rede = a && a.rede, entra = rede ? mbps(rede.in) : null, sai = rede ? mbps(rede.out) : null;
    const placas = e.placas.map(p => (p.mbps ? (p.mbps >= 1000 ? num(p.mbps / 1000, p.mbps % 1000 ? 1 : 0) + ' Gbps' : p.mbps + ' Mbps') : 'ligada')
      + ({cabo: ' no cabo', wifi: ' no Wi-Fi'}[p.tipo] || '')).join(' · ');
    cartao('rede', {valor: mbpsTxt(entra), unidade: rede ? 'Mbps ↓' : '', cor: rede ? 'info' : 'neutro', selo: rede ? mbpsTxt(sai) + ' ↑' : '—',
      sub: placas || 'sem placa de rede ativa', motivo: rede ? '' : falta.rede || 'Aguardando a próxima leitura.'});
    mini(r.cartoes.rede, x => x.rede ? x.rede.in : null);

    const telas = a ? a.telas : null, s = e.sessoes;
    cartao('usuarios', {valor: telas == null ? '—' : num(telas), unidade: telas == null ? '' : 'agora', cor: telas == null ? 'neutro' : 'info',
      selo: telas == null ? '—' : s ? 'pico ' + s.pico_hoje : 'telas',
      sub: telas == null ? 'contagem ainda não disponível' : s ? 'principal ' + s.maquina + ' · rede ' + s.completo + ' · chão ' + s.chao : 'cada tela aberta conta 1',
      motivo: telas == null ? falta.telas : 'Cada tela aberta conta 1.'});
    mini(r.cartoes.usuarios, x => x.telas);
  }

  function desenharSaude(e){
    const s = e.saude, m = e.maquina, nota = s.nota;
    poe(r.nota, nota == null ? '—' : String(nota));
    r.anel.setAttribute('aria-label', nota == null ? 'Saúde do servidor sem nota' : 'Saúde do servidor ' + nota + ' de 100');
    r.arco.setAttribute('stroke-dashoffset', (ANEL * (1 - (nota || 0) / 100)).toFixed(1));
    r.anel.dataset.nivel = nota == null ? 'neutro' : nota >= 85 ? 'ok' : nota >= 70 ? 'atencao' : 'ruim';
    poe(r.titulo, s.titulo);
    poe(r.texto, s.texto);
    poe(r.avaliado, 'Avaliado: ' + s.avaliado + ' de 100 pontos.' + (s.fora.length ? ' Fora da conta: ' + s.fora.map(f => f.nome).join(', ') + '.' : ''));
    dica(r.avaliado, s.fora.map(f => f.nome + ': ' + f.motivo).join('\n'));
    while(r.pecas.children.length < e.pecas.length) r.pecas.append(junta(el('span', 'monitoramento-peca'), el('i'), el('b'), el('span')));
    e.pecas.forEach((p, i) => {
      const c = r.pecas.children[i];
      c.dataset.nivel = p.nivel;
      poe(c.children[1], p.nome);
      poe(c.children[2], p.valor);
    });
    poe(r.campos.nome, m.nome);
    poe(r.campos.endereco, m.endereco ? m.endereco + (m.so_local ? ' · só neste computador' : '') : '—');
    poe(r.campos.pc, duracao(m.ligado_pc_s));
    poe(r.campos.servidor, duracao(m.ligado_servidor_s));
    poe(r.campos.processador, m.threads + ' threads · — °C');
    dica(r.campos.processador, e.indisponivel.temperatura_cpu);
    poe(r.campos.python, 'Python ' + m.python);
    dica(r.campos.python, e.indisponivel.versao);
    poe(r.campos.backup, textoBackup(m.backup));
    r.campos.backup.dataset.nivel = !m.backup ? 'neutro' : ({ok: 'ok', falhou: 'ruim', atrasado: 'atencao'}[m.backup.estado] || 'neutro');
  }

  function textoBackup(b){
    if(!b) return '—';
    if(!b.data) return b.estado === 'desligado' ? 'automático desligado · nenhuma cópia' : 'nenhuma cópia';
    const d = new Date(b.data), hoje = new Date(S.agora);
    const dia = d.toDateString() === hoje.toDateString() ? 'hoje' : d.toLocaleDateString('pt-BR', {day: '2-digit', month: '2-digit'});
    const extra = {falhou: ' · a última tentativa falhou', atrasado: ' · atrasado', desligado: ' · automático desligado'}[b.estado] || '';
    return dia + ' ' + d.toLocaleTimeString('pt-BR', {hour: '2-digit', minute: '2-digit'}) + ' · ' + tamanho(b.bytes) + extra;
  }

  // pontos do gráfico: as amostras ao vivo ou, em outro período, as médias gravadas
  function serieDoGrafico(a){
    if(S.periodo === '15min' || !S.hist){
      const ultimo = a ? a.t : 0;
      return {am: S.am, px: xTempo(ultimo), buraco: BURACO_MS, cpu: x => x.cpu, mem: usoMem};
    }
    const h = S.hist;
    return {am: h.pontos, px: x => (x.t - h.de) / (h.ate - h.de) * L, buraco: 1500 * h.passo_s,
      cpu: x => x.cpu ? x.cpu[0] : null, mem: x => x.mem ? x.mem[0] : null};
  }

  // a linha pontilhada é o limite da regra do processador; sem regra, não há o que marcar
  function desenharLimite(alertas){
    const regra = alertas && alertas.regras.find(x => x.id === 'cpu'), limite = regra ? regra.limite : null;
    r.limite.style.display = limite == null ? 'none' : '';
    r.limiteNome.hidden = limite == null;
    if(limite == null) return;
    r.limite.setAttribute('y1', y(limite));
    r.limite.setAttribute('y2', y(limite));
    r.limiteNome.style.top = 'calc(' + y(limite) / A * 100 + '% - 14px)';
    poe(r.limiteNome, 'limite do processador ' + num(limite) + '%');
  }

  function desenharGrafico(a){
    const g = serieDoGrafico(a), vivo = g.am === S.am;
    const cpu = trechos(g.am, g.cpu, g.px, y, g.buraco), ram = trechos(g.am, g.mem, g.px, y, g.buraco);
    r.linhaCpu.setAttribute('d', linha(cpu));
    r.areaCpu.setAttribute('d', area(cpu, A));
    r.linhaRam.setAttribute('d', linha(ram));
    const agoraCpu = 'CPU ' + pct(a ? a.cpu : null), agoraRam = 'RAM ' + pct(a ? usoMem(a) : null);
    poe(r.legCpu, agoraCpu);
    poe(r.legRam, agoraRam);
    poe(r.consumoSub, 'Processador e memória · ' + nomePeriodo());
    r.desenho.setAttribute('aria-label', 'Gráfico de processador e memória, ' + nomePeriodo() + '. Agora: ' + agoraCpu + ', ' + agoraRam + '.');
    let pico = null, media = null, coberto = nomePeriodo();
    if(vivo){
      let soma = 0, n = 0;
      for(const x of S.am) if(x.cpu != null){pico = pico == null || x.cpu > pico ? x.cpu : pico; soma += x.cpu; n++}
      media = n ? soma / n : null;
      coberto = S.am.length ? 'nas leituras dos últimos ' + periodo(S.am[S.am.length - 1].t - S.am[0].t + 1000) : '';
    }else{
      pico = S.hist.nucleo.pico;
      media = S.hist.nucleo.media;
    }
    poe(r.pico, pct(pico));
    poe(r.media, pct(media));
    dica(r.pico, coberto);
    dica(r.media, coberto);
    const disco = a && a.disco;
    poe(r.io, disco && disco.le != null ? num(disco.le / MB, 1) + ' · ' + num(disco.grava / MB, 1) + ' MB/s' : '—');
    const swap = a && a.swap;
    poe(r.swap, swap ? gb(swap.usada) + ' de ' + gb(swap.total) + ' GB' : '—');
  }

  function desenharNucleos(a, e){
    const lista = (a && a.nucleos) || [];
    while(r.nucleos.children.length > lista.length) r.nucleos.lastChild.remove();
    while(r.nucleos.children.length < lista.length){
      const c = junta(el('div', 'monitoramento-nucleo'), junta(el('span', 'monitoramento-trilha'), el('i')), el('small', null, String(r.nucleos.children.length + 1)));
      r.nucleos.append(c);
    }
    lista.forEach((v, i) => {
      const c = r.nucleos.children[i];
      c.querySelector('i').style.transform = 'scaleY(' + (v == null ? 0 : Math.max(0.02, v / 100)) + ')';
      c.dataset.nivel = v == null ? 'neutro' : v >= 90 ? 'ruim' : v >= 70 ? 'alto' : 'baixo';
      c.title = 'Thread ' + (i + 1) + ': ' + pct(v);
    });
    const validos = lista.filter(v => v != null);
    poe(r.mediaNucleos, 'O motor Rust usa vários núcleos. Média agora: ' + pct(validos.length ? validos.reduce((s, v) => s + v, 0) / validos.length : null));
    desenharMotor(e.motor, e.indisponivel);
  }

  function desenharMotor(m, falta){
    const rodando = m ? m.rodando : [];
    const selo = !m ? '—' : rodando.length ? 'encaixando' : m.disponivel === false ? 'motor não encontrado' : 'livre';
    poe(r.motorSelo, selo);
    r.motorSelo.dataset.nivel = !m ? 'neutro' : rodando.length ? 'info' : m.disponivel === false ? 'ruim' : 'ok';
    const vazio = !m ? falta.motor : 'Nenhum encaixe rodando agora.';
    while(r.motor.children.length > Math.max(1, rodando.length)) r.motor.lastChild.remove();
    while(r.motor.children.length < Math.max(1, rodando.length))
      r.motor.append(junta(el('div', 'monitoramento-tarefa'), el('div', 'monitoramento-grupos'), junta(el('div', 'monitoramento-progresso'), el('i')), el('span', 'monitoramento-sub')));
    [...r.motor.children].forEach((c, i) => {
      const t = rodando[i], [grupos, barra, tempo] = c.children;
      barra.hidden = !t;
      if(!t){poe(grupos, vazio); poe(tempo, ''); return}
      const textos = t.grupos.map(g => g.nome + ' · ' + g.pecas + ' peças · ' + num(g.largura) + ' × ' + num(g.altura) + ' mm · '
        + (g.chapas == null ? 'sem prévia ainda' : g.chapas + (g.chapas === 1 ? ' chapa' : ' chapas') + ' até agora'));
      while(grupos.children.length > textos.length) grupos.lastChild.remove();
      while(grupos.children.length < textos.length){if(!grupos.children.length) grupos.textContent = ''; grupos.append(el('span'))}
      textos.forEach((x, j) => poe(grupos.children[j], x));
      barra.firstChild.style.transform = 'scaleX(' + Math.min(1, t.segundos / t.limite_s) + ')';
      poe(tempo, 'Tempo usado: ' + duracao(Math.round(t.segundos)) + ' de ' + duracao(Math.round(t.limite_s)) + (t.parando ? ' · parando' : ''));
    });
    poe(r.fila, !m ? '' : 'Fila do motor: ' + rodando.length + ' rodando de ' + m.max_rodando + ' · ' + m.fila + ' na fila de ' + m.max_fila + '.'
      + (rodando.length ? ' Durante o encaixe as outras telas podem ficar mais lentas.' : ''));
  }

  function desenhar(){
    const e = S.estado;
    if(!e) return;
    r.corpo.hidden = false;
    const a = S.am[S.am.length - 1] || null;
    desenharSaude(e);
    desenharCartoes(a, e);
    desenharGrafico(a);
    desenharNucleos(a, e);
    desenharPedidos(e);
    desenharLimite(e.alertas);
    desenharDisponibilidade(e);
    desenharGargalos(e);
    desenharTrafego(a, e);
    desenharAlertas(e);
    desenharProcessos(e);
    desenharHardware(e);
    desenharCapacidade(e);
    desenharIntegridade(e);
    poe(r.relogio, a ? hora(a.t) : '');
  }

  function apontar(ev){
    const am = S.am;
    if(!am.length || S.periodo !== '15min') return;
    const caixa = r.desenho.getBoundingClientRect();
    if(!caixa.width) return;
    const ultimo = am[am.length - 1].t, x = (ev.clientX - caixa.left) / caixa.width;
    const alvo = ultimo - (1 - x) * JANELA_MS;
    const a = am.reduce((m, c) => Math.abs(c.t - alvo) < Math.abs(m.t - alvo) ? c : m);
    const px = xTempo(ultimo)(a);
    r.mira.setAttribute('x1', px);
    r.mira.setAttribute('x2', px);
    r.mira.style.display = '';
    poe(r.balao, hora(a.t) + ' · CPU ' + pct(a.cpu) + ' · RAM ' + pct(usoMem(a)));
    r.balao.style.left = Math.min(70, Math.max(0, px / L * 100 - 15)) + '%';
    r.balao.hidden = false;
  }

  /* ---------- selo: a idade real do que está na tela ---------- */
  function selo(){
    const ultima = S.am[S.am.length - 1];
    let texto, cor;
    if(S.pausado){texto = 'Pausado'; cor = 'neutro'}
    else if(S.bloqueado){texto = 'Parado'; cor = 'neutro'}
    else if(S.falha){texto = 'Sem conexão há ' + Math.round((performance.now() - (S.ultimaOk || S.inicio)) / 1000) + ' s'; cor = 'ruim'}
    else if(!ultima){texto = S.estado ? 'Coletando…' : 'Conectando…'; cor = 'neutro'}
    else{
      // idade no relógio do servidor + tempo local desde a resposta: relógio errado no aparelho não engana
      const idade = S.agora - ultima.t + (performance.now() - S.recebido);
      if(idade > ATRASO_MS){texto = 'Atrasado · ' + Math.floor(idade / 1000) + ' s'; cor = 'atencao'}
      else{texto = 'Ao vivo · a cada 1 s'; cor = 'ok'}
    }
    poe(r.selo, texto);
    r.ponto.dataset.nivel = cor;
    secao.classList.toggle('monitoramento-parado', S.falha && !S.pausado);
  }

  /* ---------- quadros: desenha quando chega dado e desliza a linha entre uma amostra e outra ---------- */
  let quadro = 0, sujo = false;
  function pedirQuadro(){if(!quadro) quadro = requestAnimationFrame(passoQuadro)}
  function passoQuadro(){
    quadro = 0;
    if(sujo){sujo = false; desenhar(); selo()}
    const desde = performance.now() - S.recebido;
    const desliza = !parado() && aberta() && visivel() && !S.pausado && !S.falha && S.periodo === '15min' && S.am.length && desde < 1500;
    r.desliza.setAttribute('transform', 'translate(' + (desliza ? (-Math.min(1000, desde) / JANELA_MS * L).toFixed(3) : 0) + ' 0)');
    if(desliza) pedirQuadro();
  }

  /* ---------- pedidos ---------- */
  let relogio = null, ritmo = null, controle = null, erros = 0;
  const ativa = () => aberta() && visivel() && !S.pausado && !S.bloqueado;
  function agendar(ms){clearTimeout(relogio); relogio = setTimeout(pedir, ms)}
  function soltar(){
    clearTimeout(relogio);
    const c = controle;
    controle = null;
    if(c) c.abort();
  }
  function bater(){
    if(!aberta()){clearInterval(ritmo); ritmo = null; soltar(); return}
    selo();
    atualizarPeriodo();
  }

  async function pedir(){
    if(controle || !ativa()) return;   // um pedido por vez
    const c = controle = new AbortController(), limite = setTimeout(() => c.abort(), LIMITE_MS), desde = S.seq;
    let resposta = null, corpo = null;
    try{
      resposta = await fetch(API + '/ao-vivo/' + desde, {signal: c.signal, cache: 'no-store'});
      corpo = resposta.ok ? await resposta.json() : await resposta.text();
    }catch(e){resposta = null}
    clearTimeout(limite);
    if(controle !== c) return;   // solto por pausa ou aba escondida: esta resposta não vale
    controle = null;
    if(!resposta || !resposta.ok){
      const codigo = resposta ? resposta.status : 0;
      S.bloqueado = codigo === 401 || codigo === 403;
      S.falha = !S.bloqueado;
      avisar(codigo ? corpo : '');
      selo();
      if(!S.bloqueado && ativa()) agendar(Math.min(5000, 1000 * ++erros));
      return;
    }
    erros = 0;
    avisar('');
    S.falha = false;
    S.ultimaOk = performance.now();
    if(S.vida !== corpo.vida){   // o servidor reiniciou: o número que eu tinha não vale mais
      S.vida = corpo.vida;
      S.am = [];
      S.seq = 0;
      if(desde){if(ativa()) agendar(0); return}
    }
    for(const a of corpo.amostras) if(a.s > S.seq) S.am.push(a);
    if(S.am.length > MAXIMO) S.am.splice(0, S.am.length - MAXIMO);
    S.seq = corpo.seq;
    S.estado = corpo.estado;
    S.agora = corpo.agora;
    S.recebido = performance.now();
    sujo = true;
    pedirQuadro();
    if(ativa()) agendar(Math.max(250, corpo.prox_ms));
  }

  function avisar(texto){poe(r.aviso, String(texto || '').slice(0, 300))}

  function alternarPausa(){
    S.pausado = !S.pausado;
    poe(r.pausa, S.pausado ? 'Retomar' : 'Pausar');
    r.pausa.setAttribute('aria-pressed', S.pausado);
    if(S.pausado) soltar();
    else{S.falha = false; agendar(0)}
    selo();
  }

  function abrir(){
    S.bloqueado = false;
    S.inicio = performance.now();
    if(!ritmo) ritmo = setInterval(bater, 1000);
    agendar(0);   // o showView só marca a tela como aberta depois de chamar open()
  }

  document.addEventListener('visibilitychange', () => {
    if(!visivel()) soltar();
    else if(aberta()){S.falha = false; agendar(0)}
  });
  new MutationObserver(() => {if(!aberta()) soltar()}).observe(main, {attributes: true, attributeFilter: ['data-view']});

  window.NestLocal.views.monitoramento = {open: abrir, rev: () => null, refresh: () => undefined};

  // o botão do menu só para quem o servidor deixa ver (quem barra de verdade é ele)
  api('/api/eu').then(eu => {
    if(!(eu.papel === 'maquina' || (eu.papel === 'completo' && eu.admin === true))) return;
    const botao = el('button', 'nav'), ic = svg('svg', {class: 'ic', 'aria-hidden': 'true'});
    botao.type = 'button';
    botao.dataset.view = botao.dataset.local = 'monitoramento';
    botao.dataset.tip = 'Monitoramento';
    botao.setAttribute('aria-label', 'Monitoramento');
    ic.append(svg('use', {href: '#i-monitoramento'}));
    botao.append(ic, el('span', null, 'Monitoramento'));
    document.querySelector('.nav[data-view="presets"]').before(botao);
  }).catch(() => {});

  if(aberta()) abrir();
})();
