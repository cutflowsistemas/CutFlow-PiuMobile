/* Tela do Inventário. Tudo numa função: os scripts dos módulos dividem o escopo global do app.js.
   O que vem do servidor só entra por textContent. */
(function(){
  if(document.getElementById('inventarioboard')) return;   // já montada
  const API = '/api/local/inventario', SVG = 'http://www.w3.org/2000/svg';
  const SITS = {uso: 'Em uso', parado: 'Parado', manut: 'Em manutenção', baixado: 'Baixado'};
  const MIME = {jpg: 'image/jpeg', png: 'image/png', pdf: 'application/pdf'};
  let doc = null, erro = '', fila = Promise.resolve(), aberto = null, desenhado = '';
  const fotos = new Map();   // aid -> data URL (o arquivo nunca muda depois de enviado)

  const el = (tag, props, ...filhos) => {
    const e = Object.assign(document.createElement(tag), props || {});
    e.append(...filhos.filter(f => f != null && f !== false));
    return e;
  };
  const attr = (e, attrs) => {for(const [k, v] of Object.entries(attrs)) e.setAttribute(k, v); return e};
  const svg = (tag, attrs) => attr(document.createElementNS(SVG, tag), attrs);
  const ic = nome => {const s = svg('svg', {class: 'ic', 'aria-hidden': 'true'}); s.append(svg('use', {href: '#' + nome})); return s};
  const botao = (texto, onclick, cls, icone) => el('button', {type: 'button', className: cls || '', onclick}, icone ? ic(icone) : null, texto);

  const brl = c => (c / 100).toLocaleString('pt-BR', {style: 'currency', currency: 'BRL'});
  const brlCurto = c => c >= 1e8 ? 'R$ ' + (c / 1e8).toLocaleString('pt-BR', {maximumFractionDigits: 2}) + ' mi' : brl(c);
  const br = d => d ? d.split('-').reverse().join('/') : '';
  const dois = n => String(n).padStart(2, '0');
  const hoje = () => {const d = new Date(); return d.getFullYear() + '-' + dois(d.getMonth() + 1) + '-' + dois(d.getDate())};
  /* "1.250,90", "1250,9" e "1250.90" -> centavos; null quando não dá para ter certeza do que a pessoa quis dizer */
  function centavos(texto){
    let s = String(texto).replace(/R\$|\s/g, '');
    if(/^\d{1,3}(\.\d{3})+(,\d{1,2})?$/.test(s)) s = s.replace(/\./g, '').replace(',', '.');
    else if(/^\d+(,\d{1,2})?$/.test(s)) s = s.replace(',', '.');
    else if(!/^\d+\.\d{1,2}$/.test(s)) return null;
    return Math.round(Number(s) * 100);
  }
  const nomeLocal = id => (doc.locais.find(l => l.id === id) || {}).nome || 'Local removido';
  const marcaModelo = it => [it.marca, it.modelo].filter(Boolean).join(' · ');
  const selo = s => el('span', {className: 'inventario-sit inventario-sit-' + s, textContent: SITS[s] || s});

  /* ---------- servidor ---------- */
  // um pedido por vez: resposta antiga não passa por cima de uma mais nova
  function pedir(caminho, corpo){
    const job = fila.then(() => api(API + caminho, corpo));
    fila = job.catch(() => {});
    return job;
  }
  function receber(d){doc = d; erro = ''; desenhar(); return d}
  const carregar = () => pedir('').then(receber).catch(e => {erro = e.message; desenhar()});
  async function mandar(caminho, corpo){
    try{return receber(await pedir('/' + caminho, corpo))}
    catch(e){if(e.status === 409 || e.status === 404) await carregar(); throw e}
  }
  async function agir(caminho, corpo, aviso){
    try{await mandar(caminho, corpo); toast(aviso, 'ok'); return true}
    catch(e){toast(e.message, 'bad'); return false}
  }

  /* ---------- diálogos ---------- */
  function dialogo(classe, titulo, corpo, rotulo){
    const h = el('h2', {textContent: titulo}), aviso = el('span', {className: 'inventario-erro'});
    aviso.setAttribute('role', 'alert');
    const enviar = el('button', {type: 'submit', className: 'pri', textContent: rotulo});
    const d = el('dialog', {className: 'inventario-dlg ' + classe});
    const x = attr(botao('', () => d.close(), 'ghost icon', 'i-x'), {'aria-label': 'Fechar'});
    const form = el('form', {noValidate: true},
      el('header', {}, h, x),
      el('div', {className: 'inventario-corpo'}, ...corpo),
      el('footer', {}, aviso, botao('Cancelar', () => d.close()), enviar));
    d.append(form);
    return {d, form, h, aviso, enviar};
  }
  const campo = (rotulo, controle, cls) => el('label', {className: 'f ' + (cls || '')}, el('span', {textContent: rotulo}), controle);
  const entrada = (name, props) => el('input', {name, autocomplete: 'off', ...props});
  const opcoes = (sel, primeira, lista) => {
    const antes = sel.value;
    sel.replaceChildren(el('option', {value: '', textContent: primeira}), ...lista.map(([v, t]) => el('option', {value: v, textContent: t})));
    sel.value = lista.some(([v]) => v === antes) ? antes : '';
  };
  // trava o botão enquanto envia: dois cliques não viram dois cadastros
  async function enviando(dlg, fn){
    if(dlg.enviar.disabled) return;
    dlg.enviar.disabled = true; dlg.aviso.textContent = '';
    try{await fn()}catch(e){dlg.aviso.textContent = e.message}
    finally{dlg.enviar.disabled = false}
  }

  /* ---------- cadastro ---------- */
  const F = {
    cod: entrada('cod', {maxLength: 20}), nome: entrada('nome', {maxLength: 120, placeholder: 'Ex.: Serra esquadrejadeira'}),
    cat: el('select', {name: 'cat'}), marca: entrada('marca', {maxLength: 60}), modelo: entrada('modelo', {maxLength: 60}),
    serie: entrada('serie', {maxLength: 60}),
    desc: el('textarea', {name: 'desc', maxLength: 1000, placeholder: 'Características, acessórios que vieram junto, observações'}),
    local: el('select', {name: 'local'}), pos: entrada('pos', {maxLength: 60, placeholder: 'Ex.: Bancada 3'}),
    resp: entrada('resp', {maxLength: 60, placeholder: 'Quem cuida do item'}),
    cond: el('select', {name: 'cond'}, el('option', {value: 'novo', textContent: 'Novo'}), el('option', {value: 'usado', textContent: 'Usado'})),
    data: entrada('data', {type: 'date'}), valor: entrada('valor', {inputMode: 'decimal', placeholder: '0,00'}),
    forn: entrada('forn', {maxLength: 80}), nf: entrada('nf', {maxLength: 20}), gar: entrada('gar', {type: 'date'}),
    sit: el('select', {name: 'sit'}, ...['uso', 'parado', 'manut'].map(s => el('option', {value: s, textContent: SITS[s]}))),
  };
  const novasFotos = entrada('fotos', {type: 'file', multiple: true, accept: 'image/jpeg,image/png'});
  const novosDocs = entrada('docs', {type: 'file', multiple: true, accept: 'application/pdf,image/jpeg,image/png'});
  const grupo = (titulo, ...campos) => el('fieldset', {}, el('legend', {textContent: titulo}), el('div', {className: 'inventario-g3'}, ...campos));
  const dlgItem = dialogo('inventario-form', 'Cadastrar item', [
    grupo('Identificação', campo('Código *', F.cod), campo('Nome *', F.nome, 'inventario-span2'), campo('Categoria *', F.cat),
      campo('Marca', F.marca), campo('Modelo', F.modelo), campo('Nº de série', F.serie), campo('Descrição', F.desc, 'inventario-span2')),
    grupo('Onde fica', campo('Local *', F.local), campo('Posição no local', F.pos), campo('Responsável', F.resp)),
    grupo('Compra', campo('Comprado *', F.cond), campo('Data da compra', F.data), campo('Valor pago na época (R$) *', F.valor),
      campo('Fornecedor', F.forn), campo('Nota fiscal nº', F.nf), campo('Garantia até', F.gar)),
    grupo('Situação', campo('Situação', F.sit)),
    grupo('Fotos e documentos', campo('Fotos (até 5, JPG ou PNG)', novasFotos, 'inventario-span2'),
      campo('Nota fiscal, manual, laudo (PDF ou imagem)', novosDocs, 'inventario-span2')),
  ], 'Salvar item');
  let editando = null;   // {id, rev} do item aberto no formulário
  function abrirForm(it){
    if(!doc) return;
    editando = it ? {id: it.id, rev: doc.rev} : null;
    dlgItem.form.reset();
    opcoes(F.cat, 'Escolha…', doc.categorias.map(c => [c, c]));
    opcoes(F.local, 'Escolha…', doc.locais.map(l => [l.id, l.nome]));
    for(const [k, c] of Object.entries(F)) c.value = it ? (it[k] ?? '') : '';
    if(!it){F.cod.value = doc.proximo; F.cond.value = 'novo'; F.sit.value = 'uso'}
    else F.valor.value = (it.valor / 100).toLocaleString('pt-BR', {minimumFractionDigits: 2});
    F.sit.disabled = !!it && it.sit === 'baixado';
    dlgItem.h.textContent = it ? 'Editar ' + it.cod : 'Cadastrar item';
    dlgItem.enviar.textContent = it ? 'Salvar alterações' : 'Salvar item';
    dlgItem.aviso.textContent = '';
    dlgItem.d.showModal();
    F.nome.focus();
  }
  dlgItem.form.onsubmit = ev => {
    ev.preventDefault();
    const valor = centavos(F.valor.value);
    const falta = [['cod', 'Código'], ['nome', 'Nome'], ['cat', 'Categoria'], ['local', 'Local']].filter(([k]) => !F[k].value.trim());
    if(valor === null) falta.push(['valor', 'Valor pago (ex.: 1.250,90)']);
    for(const c of Object.values(F)) c.removeAttribute('aria-invalid');
    if(falta.length){
      for(const [k] of falta) F[k].setAttribute('aria-invalid', 'true');
      dlgItem.aviso.textContent = 'Preencha: ' + falta.map(f => f[1]).join(', ') + '.';
      F[falta[0][0]].focus();
      return;
    }
    const item = {};
    for(const [k, c] of Object.entries(F)) item[k] = c.value.trim();
    item.valor = valor;
    if(F.sit.disabled) delete item.sit;
    const corpo = {item};
    if(editando){corpo.rev = editando.rev; item.id = editando.id}
    const arquivos = [...[...novasFotos.files || []].map(f => ['foto', f]), ...[...novosDocs.files || []].map(f => ['doc', f])];
    enviando(dlgItem, async () => {
      const d = await mandar('salvar', corpo);
      dlgItem.d.close();
      toast(corpo.rev === undefined ? 'Item cadastrado' : 'Alterações salvas', 'ok');
      abrirFicha(d.id);
      for(const [classe, arquivo] of arquivos) await anexar(d.id, classe, arquivo);
    });
  };

  /* ---------- mover ---------- */
  const M = {local: el('select', {name: 'local'}), pos: entrada('pos', {maxLength: 60}), resp: entrada('resp', {maxLength: 60}),
    motivo: entrada('motivo', {maxLength: 120, placeholder: 'Ex.: reorganização da linha'})};
  const mDe = el('p', {className: 'inventario-de'});
  const dlgMover = dialogo('inventario-mover', 'Mover de local',
    [mDe, campo('Para *', M.local), campo('Posição no novo local', M.pos), campo('Responsável', M.resp), campo('Motivo', M.motivo)], 'Mover');
  let movendo = null;
  function abrirMover(it){
    movendo = {id: it.id, rev: doc.rev};
    dlgMover.form.reset(); dlgMover.aviso.textContent = '';
    opcoes(M.local, 'Escolha…', doc.locais.map(l => [l.id, l.nome]));
    M.local.value = ''; M.pos.value = ''; M.resp.value = it.resp || ''; M.motivo.value = '';
    mDe.textContent = 'Está em ' + nomeLocal(it.local) + (it.pos ? ', ' + it.pos : '');
    dlgMover.d.showModal(); M.local.focus();
  }
  dlgMover.form.onsubmit = ev => {
    ev.preventDefault();
    if(!M.local.value){dlgMover.aviso.textContent = 'Escolha o local.'; M.local.focus(); return}
    enviando(dlgMover, async () => {
      await mandar('mover', {rev: movendo.rev, id: movendo.id, local: M.local.value, pos: M.pos.value.trim(), resp: M.resp.value.trim(), motivo: M.motivo.value.trim()});
      dlgMover.d.close(); toast('Movido', 'ok');
    });
  };

  /* ---------- uma pergunta de texto (motivo da baixa, nome do local) ---------- */
  const resposta = entrada('resposta', {});
  const rotuloResposta = el('span');
  const dlgPergunta = dialogo('inventario-pergunta', '', [el('label', {className: 'f'}, rotuloResposta, resposta)], 'Salvar');
  let aoResponder = null;
  function perguntar(titulo, rotulo, botaoTexto, valor, max, fn){
    dlgPergunta.h.textContent = titulo; rotuloResposta.textContent = rotulo; dlgPergunta.enviar.textContent = botaoTexto;
    resposta.value = valor; resposta.maxLength = max; dlgPergunta.aviso.textContent = ''; aoResponder = fn;
    dlgPergunta.d.showModal(); resposta.focus();
  }
  dlgPergunta.form.onsubmit = ev => {
    ev.preventDefault();
    const v = resposta.value.trim();
    if(!v){dlgPergunta.aviso.textContent = 'Preencha o campo.'; resposta.focus(); return}
    enviando(dlgPergunta, async () => {await aoResponder(v); dlgPergunta.d.close(); toast('Salvo', 'ok')});
  };

  /* ---------- anexos ---------- */
  const lerArquivo = blob => new Promise((res, rej) => {
    const r = new FileReader();
    r.onload = () => res(String(r.result).split(',')[1] || '');
    r.onerror = () => rej(new Error('Não foi possível ler o arquivo.'));
    r.readAsDataURL(blob);
  });
  // foto de celular passa fácil de 5 MB: reduz para 1600 px antes de enviar; se o navegador não souber, vai a original
  async function reduzir(arquivo){
    try{
      if(!/^image\//.test(arquivo.type) || arquivo.size < 1024 * 1024) return arquivo;
      const img = await createImageBitmap(arquivo), k = Math.min(1, 1600 / Math.max(img.width, img.height));
      const tela = el('canvas', {width: Math.round(img.width * k), height: Math.round(img.height * k)});
      tela.getContext('2d').drawImage(img, 0, 0, tela.width, tela.height);
      const menor = await new Promise(r => tela.toBlob(r, 'image/jpeg', .85));
      return menor && menor.size < arquivo.size ? menor : arquivo;
    }catch(e){return arquivo}
  }
  async function anexar(id, classe, arquivo){
    try{
      const dados = await lerArquivo(classe === 'foto' ? await reduzir(arquivo) : arquivo);
      await mandar('anexo/enviar', {id, classe, nome: arquivo.name.slice(-120), dados});
    }catch(e){toast(arquivo.name + ': ' + e.message, 'bad')}
  }
  async function baixarAnexo(a){
    try{
      const r = await pedir('/anexo/' + a.id);
      const bytes = Uint8Array.from(atob(r.dados), c => c.charCodeAt(0));
      salvarArquivo(new Blob([bytes], {type: MIME[r.tipo]}), a.nome);
    }catch(e){toast(e.message, 'bad')}
  }
  function salvarArquivo(blob, nome){
    const url = URL.createObjectURL(blob);
    el('a', {href: url, download: nome}).click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  function mostrarFoto(img, a){
    if(fotos.has(a.id)){img.src = fotos.get(a.id); return}
    pedir('/anexo/' + a.id).then(r => {
      const url = 'data:' + MIME[r.tipo] + ';base64,' + r.dados;
      fotos.set(a.id, url); img.src = url;
    }).catch(() => {img.alt = 'Foto não encontrada'});
  }
  const grande = el('img', {alt: ''});
  const dlgFoto = el('dialog', {className: 'inventario-dlg inventario-zoom'}, botao('Fechar', () => dlgFoto.close()), grande);

  async function apagarAnexo(it, a){
    const rev = doc.rev;
    if(await ask('Apagar o arquivo “' + a.nome + '”?', 'Apagar', true)) await agir('anexo/apagar', {rev, id: it.id, aid: a.id}, 'Arquivo apagado');
  }
  function seletor(it, classe, rotulo){
    const input = el('input', {type: 'file', multiple: true, accept: classe === 'foto' ? 'image/jpeg,image/png' : 'application/pdf,image/jpeg,image/png'});
    input.dataset.classe = classe;
    input.onchange = async () => {for(const f of [...input.files]) await anexar(it.id, classe, f); input.value = ''};
    return el('label', {className: 'inventario-arquivo'}, el('span', {textContent: rotulo}), input);
  }

  /* ---------- etiquetas e planilha ---------- */
  function etiqueta(it){
    const m = InventarioQR(it.cod), desenho = svg('svg', {viewBox: '-2 -2 29 29', 'aria-hidden': 'true', 'shape-rendering': 'crispEdges'});
    m.forEach((linha, y) => linha.forEach((v, x) => {if(v) desenho.append(svg('rect', {x, y, width: 1, height: 1}))}));
    return el('div', {className: 'inventario-etq'}, desenho,
      el('div', {}, el('small', {textContent: 'Patrimônio Piu Mobile'}), el('b', {textContent: it.cod}), el('span', {textContent: it.nome})));
  }
  function limparImpressao(){
    const velho = document.getElementById('inventarioprint');
    if(velho) velho.remove();
    document.body.classList.remove('inventario-imprimindo');
  }
  function imprimir(lista){
    limparImpressao();
    if(!lista.length) return toast('Nenhum item para imprimir', 'bad');
    document.body.append(el('div', {id: 'inventarioprint'}, ...lista.map(etiqueta)));
    document.body.classList.add('inventario-imprimindo');
    window.print();
  }
  window.addEventListener('afterprint', limparImpressao);
  // texto começando com = + - @ viraria fórmula ao abrir a planilha
  const celula = v => {const s = String(v ?? ''); return '"' + (/^[=+\-@\t\r]/.test(s) ? "'" + s : s).replace(/"/g, '""') + '"'};
  function exportar(){
    if(!doc) return;
    const cab = ['Código', 'Nome', 'Categoria', 'Marca', 'Modelo', 'Nº de série', 'Local', 'Posição', 'Responsável', 'Situação', 'Comprado',
      'Data da compra', 'Valor pago', 'Fornecedor', 'Nota fiscal', 'Garantia até', 'Descrição'];
    const linhas = filtrados().map(i => [i.cod, i.nome, i.cat, i.marca, i.modelo, i.serie, nomeLocal(i.local), i.pos, i.resp, SITS[i.sit],
      i.cond === 'novo' ? 'Novo' : 'Usado', br(i.data), (i.valor / 100).toFixed(2).replace('.', ','), i.forn, i.nf, br(i.gar), i.desc]);
    // o BOM faz o Excel ler os acentos
    salvarArquivo(new Blob(['\uFEFF' + [cab, ...linhas].map(l => l.map(celula).join(';')).join('\r\n') + '\r\n'], {type: 'text/csv;charset=utf-8'}), 'inventario.csv');
  }

  /* ---------- lista ---------- */
  const FL = {
    busca: entrada('busca', {type: 'search', placeholder: 'Nome, modelo, código ou nº de série'}),
    local: el('select', {name: 'local'}), categoria: el('select', {name: 'categoria'}), situacao: el('select', {name: 'situacao'}),
    min: entrada('min', {inputMode: 'decimal', placeholder: 'de'}), max: entrada('max', {inputMode: 'decimal', placeholder: 'até'}),
  };
  attr(FL.min, {'aria-label': 'Valor pago mínimo'}); attr(FL.max, {'aria-label': 'Valor pago máximo'});
  for(const c of Object.values(FL)) c.addEventListener('input', () => desenharLista());
  const kpis = el('div', {className: 'inventario-kpis'});
  const cont = el('p', {className: 'inventario-cont'}); cont.setAttribute('role', 'status');
  const lista = el('div', {className: 'inventario-lista'});
  const locais = el('div', {className: 'inventario-locais', hidden: true});

  function faixa(c){
    const v = c.value.trim() ? centavos(c.value) : null;
    if(c.value.trim() && v === null) c.setAttribute('aria-invalid', 'true'); else c.removeAttribute('aria-invalid');
    return v;
  }
  function filtrados(){
    const q = FL.busca.value.trim().toLowerCase(), min = faixa(FL.min), max = faixa(FL.max);
    return doc.itens.filter(i => (!q || [i.cod, i.nome, i.marca, i.modelo, i.serie].join(' ').toLowerCase().includes(q))
      && (!FL.local.value || i.local === FL.local.value) && (!FL.categoria.value || i.cat === FL.categoria.value)
      && (!FL.situacao.value || i.sit === FL.situacao.value) && (min === null || i.valor >= min) && (max === null || i.valor <= max));
  }
  const limpar = () => {for(const c of Object.values(FL)) c.value = ''; desenharLista()};
  const aviso = (icone, titulo, texto, acao) => el('div', {className: 'inventario-vazio'}, ic(icone), el('b', {textContent: titulo}), texto && el('span', {textContent: texto}), acao);

  function desenharKpis(){
    if(!doc || !doc.itens.length) return kpis.replaceChildren();
    const ativos = doc.itens.filter(i => i.sit !== 'baixado');
    const k = (rotulo, valor, nota, cls) => el('div', {className: 'inventario-kpi ' + (cls || '')}, el('small', {textContent: rotulo}), el('b', {textContent: valor}), el('span', {textContent: nota}));
    kpis.replaceChildren(
      k('Itens ativos', String(ativos.length), (doc.itens.length - ativos.length) + ' baixado(s) fora da conta'),
      k('Valor pago', brlCurto(ativos.reduce((a, i) => a + i.valor, 0)), 'soma do preço de compra'),
      k('Em manutenção', String(ativos.filter(i => i.sit === 'manut').length), 'fora de uso agora', 'inventario-warn'),
      k('Parados', String(ativos.filter(i => i.sit === 'parado').length), 'sem uso, sem conserto', 'inventario-bad'));
  }
  function desenharLista(){
    cont.textContent = '';
    if(!doc) return lista.replaceChildren(erro
      ? aviso('i-inventario', 'Não foi possível carregar o inventário', erro, botao('Tentar de novo', carregar))
      : aviso('i-inventario', 'Carregando…'));
    if(!doc.itens.length) return lista.replaceChildren(aviso('i-inventario', 'Nenhum item cadastrado ainda',
      'Comece pelas máquinas principais. Cada item ganha um código para a etiqueta.', botao('Cadastrar o primeiro item', () => abrirForm(), 'pri', 'i-plus')));
    const vistos = filtrados();
    cont.textContent = vistos.length + ' de ' + doc.itens.length + ' itens · ' + brl(vistos.reduce((a, i) => a + i.valor, 0)) + ' em valor de compra';
    if(!vistos.length) return lista.replaceChildren(aviso('i-inventario', 'Nada encontrado com esses filtros'));
    const th = (t, cls) => attr(el('th', {textContent: t, className: cls || ''}), {scope: 'col'});
    const corpo = el('tbody', {}, ...vistos.map(i => {
      const tr = el('tr', {tabIndex: 0, className: i.id === aberto ? 'inventario-atual' : ''},
        el('td', {}, el('span', {className: 'inventario-cod', textContent: i.cod})),
        el('td', {className: 'inventario-nome'}, el('b', {textContent: i.nome}), el('small', {textContent: marcaModelo(i)})),
        el('td', {textContent: i.cat}),
        el('td', {className: 'inventario-nome'}, el('span', {textContent: nomeLocal(i.local)}), el('small', {textContent: i.pos})),
        el('td', {}, selo(i.sit)),
        el('td', {className: 'inventario-num'}, el('b', {textContent: brl(i.valor)}), el('span', {className: 'inventario-cond', textContent: i.cond})));
      tr.dataset.id = i.id;
      tr.onclick = () => abrirFicha(i.id);
      tr.onkeydown = e => {if(e.key === 'Enter' || e.key === ' '){e.preventDefault(); abrirFicha(i.id)}};
      return tr;
    }));
    const cartoes = el('div', {className: 'inventario-cards'}, ...vistos.map(i => el('button', {type: 'button', className: 'inventario-card', onclick: () => abrirFicha(i.id)},
      el('span', {className: 'inventario-nome'}, el('b', {textContent: i.nome}), el('small', {textContent: marcaModelo(i)})),
      el('b', {textContent: brl(i.valor)}),
      el('span', {className: 'inventario-meta'}, el('span', {className: 'inventario-cod', textContent: i.cod}), el('span', {textContent: nomeLocal(i.local)}), selo(i.sit)))));
    lista.replaceChildren(el('div', {className: 'inventario-tab'},
      el('table', {}, el('thead', {}, el('tr', {}, th('Código'), th('Item'), th('Categoria'), th('Local'), th('Situação'), th('Valor pago', 'inventario-num'))), corpo), cartoes));
  }

  /* ---------- locais ---------- */
  const salvarLocal = (titulo, local) => perguntar(titulo, 'Nome do local', 'Salvar', local ? local.nome : '', 40, (() => {
    const rev = doc.rev;   // a revisão que a pessoa estava vendo ao abrir
    return nome => mandar('local/salvar', local ? {rev, local: {id: local.id, nome}} : {local: {nome}});
  })());
  function desenharLocais(){
    if(!doc) return locais.replaceChildren();
    locais.replaceChildren(...doc.locais.map(l => {
      const todos = doc.itens.filter(i => i.local === l.id), ativos = todos.filter(i => i.sit !== 'baixado');
      const barra = el('div', {className: 'inventario-barra'});
      const resumo = Object.entries(SITS).map(([s, rotulo]) => {
        const n = todos.filter(i => i.sit === s).length;
        if(n) barra.append(el('i', {className: 'inventario-sit-' + s, style: 'flex:' + n}));
        return n ? n + ' ' + rotulo.toLowerCase() : '';
      }).filter(Boolean).join(' · ');
      const numero = (rotulo, valor) => el('div', {}, el('small', {textContent: rotulo}), el('b', {textContent: valor}));
      return el('article', {className: 'inventario-local'},
        el('h3', {textContent: l.nome}),
        el('div', {className: 'inventario-numeros'}, numero('Itens', String(ativos.length)), numero('Valor pago', brlCurto(ativos.reduce((a, i) => a + i.valor, 0)))),
        barra,
        el('p', {textContent: resumo || 'Nenhum item neste local.'}),
        el('div', {className: 'inventario-btns'},
          botao('Ver itens', () => {for(const c of Object.values(FL)) c.value = ''; FL.local.value = l.id; trocarAba(false); desenharLista()}),
          botao('Renomear', () => salvarLocal('Renomear local', l), 'ghost'),
          doc.pode_apagar && !todos.length && botao('Apagar', async () => {
            const rev = doc.rev;
            if(await ask('Apagar o local “' + l.nome + '”?', 'Apagar', true)) await agir('local/apagar', {rev, id: l.id}, 'Local apagado');
          }, 'ghost')));
    }), el('article', {className: 'inventario-local inventario-mais'}, botao('Novo local', () => salvarLocal('Novo local'), '', 'i-plus')));
  }

  /* ---------- ficha ---------- */
  const scrim = el('div', {className: 'inventario-scrim', hidden: true, onclick: () => fecharFicha()});
  const ficha = attr(el('aside', {className: 'inventario-ficha', hidden: true}), {role: 'dialog', 'aria-label': 'Ficha do item'});
  function abrirFicha(id){aberto = id; desenhado = ''; desenhar(); const x = ficha.querySelector('header button'); if(x) x.focus()}
  function fecharFicha(){
    const id = aberto;
    aberto = null; desenhar();
    const volta = [...lista.querySelectorAll('tr[data-id]')].find(tr => tr.dataset.id === id);
    if(volta) volta.focus();
  }
  function desenharFicha(){
    const it = doc && aberto && doc.itens.find(i => i.id === aberto);
    ficha.hidden = scrim.hidden = !it;
    if(!it){aberto = null; desenhado = ''; return}
    const agora = JSON.stringify([it, doc.locais, doc.pode_apagar]);
    if(agora === desenhado) return;   // nada mudou neste item: não mexe no que está na frente da pessoa
    desenhado = agora;
    const dado = (rotulo, valor, cls) => el('div', {className: cls || ''}, el('dt', {textContent: rotulo}), el('dd', {textContent: valor || '—'}));
    const bloco = (titulo, ...filhos) => el('section', {className: 'inventario-bloco'}, el('h3', {textContent: titulo}), ...filhos);
    const baixado = it.sit === 'baixado', manut = it.sit === 'manut';
    const garantia = it.gar ? br(it.gar) + (it.gar < hoje() ? ' (vencida)' : ' (vale)') : '';
    ficha.replaceChildren(
      el('header', {},
        el('div', {},
          el('div', {className: 'inventario-linha'}, el('span', {className: 'inventario-cod', textContent: it.cod}), selo(it.sit), el('span', {className: 'inventario-cond', textContent: it.cond})),
          el('h2', {textContent: it.nome}),
          el('span', {className: 'inventario-cont', textContent: it.cat + ' · ' + nomeLocal(it.local) + (it.pos ? ', ' + it.pos : '')})),
        attr(botao('', fecharFicha, 'ghost icon', 'i-x'), {'aria-label': 'Fechar ficha'})),
      el('div', {className: 'inventario-acoes'},
        botao('Editar', () => abrirForm(it)),
        !baixado && botao('Mover de local', () => abrirMover(it)),
        !baixado && botao(manut ? 'Voltou da manutenção' : 'Enviar para manutenção', () => agir('manutencao', {rev: doc.rev, id: it.id, em: !manut}, 'Salvo')),
        !baixado && doc.pode_apagar && botao('Dar baixa', () => {
          const rev = doc.rev;
          perguntar('Dar baixa em ' + it.cod, 'Motivo da baixa', 'Dar baixa', '', 120, motivo => mandar('baixa', {rev, id: it.id, motivo}));
        }, 'danger'),
        baixado && doc.pode_apagar && botao('Reativar', () => agir('reativar', {rev: doc.rev, id: it.id}, 'Item reativado')),
        doc.pode_apagar && botao('Excluir', async () => {
          const rev = doc.rev;
          if(await ask('Excluir de vez o item ' + it.cod + ' (' + it.nome + '), com fotos, documentos e histórico? Para só tirar de uso, prefira Dar baixa.', 'Excluir', true))
            await agir('excluir', {rev, id: it.id}, 'Item excluído');
        }, 'danger')),
      el('div', {className: 'inventario-corpo'},
        bloco('Fotos',
          el('div', {className: 'inventario-fotos'}, ...it.fotos.map(a => {
            const img = el('img', {alt: a.nome});
            mostrarFoto(img, a);
            return el('figure', {},
              el('button', {type: 'button', title: 'Ampliar ' + a.nome, onclick: () => {grande.src = img.src; grande.alt = a.nome; dlgFoto.showModal()}}, img),
              doc.pode_apagar && botao('Apagar foto', () => apagarAnexo(it, a), 'ghost'));
          })),
          it.fotos.length < 5 && seletor(it, 'foto', 'Adicionar foto')),
        bloco('Identificação', el('dl', {className: 'inventario-dados'}, dado('Marca', it.marca), dado('Modelo', it.modelo), dado('Nº de série', it.serie), dado('Categoria', it.cat), dado('Descrição', it.desc, 'inventario-full'))),
        bloco('Onde fica', el('dl', {className: 'inventario-dados'}, dado('Local', nomeLocal(it.local)), dado('Posição', it.pos), dado('Responsável', it.resp))),
        bloco('Compra', el('dl', {className: 'inventario-dados'}, dado('Valor pago na época', brl(it.valor)), dado('Comprado', it.cond === 'novo' ? 'Novo' : 'Usado'), dado('Data da compra', br(it.data)), dado('Fornecedor', it.forn), dado('Nota fiscal', it.nf), dado('Garantia até', garantia))),
        bloco('Documentos',
          ...it.docs.map(a => el('div', {className: 'inventario-anexo'}, el('span', {textContent: a.nome}), botao('Baixar', () => baixarAnexo(a), 'ghost'),
            doc.pode_apagar && botao('Apagar', () => apagarAnexo(it, a), 'ghost'))),
          it.docs.length < 5 && seletor(it, 'doc', 'Adicionar documento')),
        bloco('Etiqueta', etiqueta(it), el('div', {}, botao('Imprimir etiqueta', () => imprimir([it])))),
        bloco('Histórico', el('ol', {className: 'inventario-hist'}, ...[...it.hist || []].reverse().map(h => el('li', {}, el('div', {},
          el('b', {textContent: h.texto}),
          el('small', {textContent: [h.detalhe, new Date(h.t * 1000).toLocaleDateString('pt-BR'), h.por].filter(Boolean).join(' · ')}))))))));
  }

  /* ---------- montagem ---------- */
  function desenhar(){
    if(doc){
      opcoes(FL.local, 'Todos os locais', doc.locais.map(l => [l.id, l.nome]));
      opcoes(FL.categoria, 'Todas as categorias', doc.categorias.map(c => [c, c]));
    }
    desenharKpis(); desenharLista(); desenharLocais(); desenharFicha();
  }
  opcoes(FL.situacao, 'Todas as situações', Object.entries(SITS));
  const abaItens = el('button', {type: 'button', textContent: 'Itens', onclick: () => trocarAba(false)});
  const abaLocais = el('button', {type: 'button', textContent: 'Locais da fábrica', onclick: () => trocarAba(true)});
  const painel = el('div', {className: 'inventario-painel'}, kpis,
    el('div', {className: 'inventario-filtros'},
      campo('Buscar', FL.busca, 'inventario-busca'), campo('Local', FL.local), campo('Categoria', FL.categoria), campo('Situação', FL.situacao),
      el('div', {className: 'f inventario-valor'}, el('span', {textContent: 'Valor pago (R$)'}), el('div', {className: 'inventario-faixa'}, FL.min, FL.max)),
      botao('Limpar filtros', limpar, 'ghost')),
    cont, lista);
  function trocarAba(mostrarLocais){
    painel.hidden = mostrarLocais; locais.hidden = !mostrarLocais;
    abaItens.setAttribute('aria-pressed', !mostrarLocais); abaLocais.setAttribute('aria-pressed', mostrarLocais);
  }
  trocarAba(false);

  const main = document.querySelector('main');
  const naTela = () => main.dataset.view === 'inventario';
  const simbolo = (id, ...formas) => {const s = svg('symbol', {id, viewBox: '0 0 24 24'}); s.append(...formas); return s};
  const defs = document.querySelector('svg symbol').parentNode;
  defs.append(simbolo('i-inventario',
    svg('path', {d: 'M3 9.5V5a2 2 0 0 1 2-2h4.5l11 11a2 2 0 0 1 0 2.8l-3.7 3.7a2 2 0 0 1-2.8 0Z'}),
    svg('circle', {cx: 7.5, cy: 7.5, r: 1.6})));
  for(const [id, d] of [['i-x', 'M6 6l12 12M18 6 6 18'], ['i-plus', 'M12 5v14M5 12h14']])
    if(!document.getElementById(id)) defs.append(simbolo(id, svg('path', {d})));

  const nav = el('button', {type: 'button', className: 'nav'}, ic('i-inventario'), el('span', {textContent: 'Inventário'}));
  nav.dataset.view = nav.dataset.local = 'inventario';
  nav.dataset.tip = 'Inventário';
  nav.setAttribute('aria-label', 'Inventário');
  document.querySelector('.nav[data-view="presets"]').before(nav);

  const secao = el('section', {className: 'board modulo-tela', id: 'inventarioboard'},
    el('div', {className: 'inventario'},
      el('div', {className: 'inventario-topo'},
        el('div', {}, el('h2', {textContent: 'Inventário'}), el('p', {textContent: 'Aparelhos e máquinas da fábrica: o que é, onde está e quanto custou.'})),
        el('div', {className: 'inventario-btns'},
          botao('Exportar planilha', exportar), botao('Imprimir etiquetas', () => {if(doc) imprimir(filtrados())}),
          botao('Cadastrar item', () => abrirForm(), 'pri', 'i-plus'))),
      el('div', {className: 'inventario-abas'}, abaItens, abaLocais),
      painel, locais),
    scrim, ficha, dlgItem.d, dlgMover.d, dlgPergunta.d, dlgFoto);
  secao.setAttribute('aria-label', 'Inventário');
  document.getElementById('planboard').before(secao);
  document.addEventListener('keydown', e => {
    if(e.key === 'Escape' && aberto && naTela() && !secao.querySelector('dialog[open]') && !document.querySelector('.modal:not([hidden])')) fecharFicha();
  });

  window.NestLocal.views.inventario = {
    open: () => {desenhar(); return carregar()},
    rev: () => doc ? doc.rev : null,
    refresh: () => naTela() ? carregar() : undefined,   // o presence chama quando o rev do arquivo muda
  };
  desenhar();
  if(naTela()) carregar();
})();
