/* Tela do Inventário. Tudo numa função: os scripts dos módulos dividem o escopo global do app.js.
   O que vem do servidor só entra por textContent. */
(function(){
  if(document.getElementById('inventarioboard')) return;   // já montada
  const API = '/api/local/inventario', SVG = 'http://www.w3.org/2000/svg';
  const SITS = {novo: 'Novo', uso: 'Em uso', usado: 'Usado (em estoque)', aguarda: 'Aguardando manutenção', manut: 'Em manutenção',
    parado: 'Parado', venda: 'À venda', vendido: 'Vendido', lixo: 'Lixo / descarte', baixado: 'Baixado'};
  const CURTO = {novo: 'Novo', uso: 'Em uso', usado: 'Usado', aguarda: 'Aguard. manut.', manut: 'Manutenção', parado: 'Parado',
    venda: 'À venda', vendido: 'Vendido', lixo: 'Lixo', baixado: 'Baixado'};
  const LIVRES = ['novo', 'uso', 'usado', 'aguarda', 'manut', 'parado', 'lixo'];   // venda e baixa têm caminho próprio
  const DESTINOS = {estoque: 'Estoque do TI', aguarda: 'Aguardando manutenção', venda: 'Venda', lixo: 'Lixo / descarte'};
  const EXEMPLOS = {tela: 'Ex.: 24"', conexao: 'Ex.: HDMI, USB, RJ45', tecnologia: 'Ex.: Térmica, SSD NVMe', portas: 'Ex.: 24', potencia: 'Ex.: 1200 VA',
    cap: 'Ex.: 1 TB', comp: 'Ex.: 2 m', espec: 'Ex.: DDR4 8 GB 3200', so: 'Ex.: Windows 11 Pro', disco: 'Ex.: 128 GB', programas: 'Ex.: Office, Promob',
    host: 'Ex.: PCP-PC01', ip: '192.168.0.10', mac: 'AA:BB:CC:DD:EE:FF', remoto: 'Ex.: 123 456 789'};
  const MAXIMOS = {tela: 40, conexao: 60, tecnologia: 60, portas: 20, potencia: 40, cap: 40, comp: 40, espec: 80, imei: 20, so: 60, disco: 60,
    programas: 200, host: 63, ip: 45, mac: 17, remoto: 40};
  const AREAS = {
    geral: {aba: 'Itens', marca: 'Patrimônio', novo: 'Cadastrar item', titulo: 'Cadastrar item', um: 'itens', csv: 'inventario.csv',
      sub: 'Aparelhos e máquinas da fábrica: o que é, onde está e quanto custou.', cat: 'Categoria', busca: 'Nome, modelo, código ou nº de série',
      vazio: 'Nenhum item cadastrado ainda', ex: 'Ex.: Serra esquadrejadeira'},
    ti: {aba: 'TI', marca: 'TI', novo: 'Cadastrar TI', titulo: 'Cadastrar item de TI', um: 'cadastros', csv: 'inventario-ti.csv',
      sub: 'Tudo de TI: impressoras, monitores, HDs, peças avulsas, cabos e periféricos.', cat: 'Tipo', busca: 'Nome, tipo, usuário, IP ou série',
      vazio: 'Nada de TI cadastrado ainda', ex: 'Ex.: Cabo HDMI, SSD reserva'},
    pc: {aba: 'Computadores', marca: 'Computador', novo: 'Cadastrar computador', titulo: 'Cadastrar computador', um: 'computadores', csv: 'inventario-computadores.csv',
      sub: 'Computadores: peças, rede, com quem está e em que estado.', cat: 'Tipo', busca: 'Nome, usuário, IP, peça ou programa',
      vazio: 'Nenhum computador cadastrado', ex: 'Ex.: Computador do PCP'},
  };
  const TAMANHOS = {'100x30': [100, 30], '60x30': [60, 30], '50x25': [50, 25], '40x25': [40, 25], outro: null};
  const MIME = {jpg: 'image/jpeg', png: 'image/png', pdf: 'application/pdf'};
  let doc = null, erro = '', fila = Promise.resolve(), aberto = null, desenhado = '', area = 'geral';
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
  const areaDe = i => i.area || 'geral';
  const daArea = () => doc.itens.filter(i => areaDe(i) === area);
  const ativo = i => i.sit !== 'baixado' && i.sit !== 'vendido';
  const porId = id => doc.itens.find(i => i.id === id);
  const slotDe = id => doc.slots.find(s => s.id === id) || {nome: id};
  const instalada = (comp, slot) => doc.itens.find(i => i.pc === comp.id && i.slot === slot);
  const estoque = tipo => doc.itens.filter(i => areaDe(i) === 'ti' && i.cat === tipo && !i.pc && (i.sit === 'novo' || i.sit === 'usado'));
  const tipoTi = i => (areaDe(i) === 'ti' && doc.tipos_ti[i.cat]) || {campos: [], rede: false};
  // o resumo que identifica o aparelho: peças do computador ou os primeiros campos do tipo
  function detalhe(i){
    if(areaDe(i) === 'pc') return ['cpu', 'ram1', 'ram2', 'disco1', 'video'].map(s => instalada(i, s)).filter(Boolean).map(p => detalhe(p) || p.nome).join(' · ');
    return tipoTi(i).campos.slice(0, 3).map(k => i[k]).filter(Boolean).join(' · ');
  }
  const nomePeca = i => [i.cod, i.nome, detalhe(i)].filter(Boolean).join(' · ') + ((i.qtd || 1) > 1 ? ' (' + i.qtd + ' un.)' : '');
  const valorTexto = c => (c / 100).toLocaleString('pt-BR', {minimumFractionDigits: 2});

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
    cod: entrada('cod', {maxLength: 20}), nome: entrada('nome', {maxLength: 120}),
    cat: el('select', {name: 'cat'}), marca: entrada('marca', {maxLength: 60}), modelo: entrada('modelo', {maxLength: 60}),
    serie: entrada('serie', {maxLength: 60}), qtd: entrada('qtd', {maxLength: 4, inputMode: 'numeric'}),
    desc: el('textarea', {name: 'desc', maxLength: 1000, placeholder: 'Características, observações'}),
    sit: el('select', {name: 'sit'}),
    local: el('select', {name: 'local'}), pos: entrada('pos', {maxLength: 60, placeholder: 'Ex.: Bancada 3'}),
    resp: entrada('resp', {maxLength: 60}),
    cond: el('select', {name: 'cond'}, el('option', {value: 'novo', textContent: 'Novo'}), el('option', {value: 'usado', textContent: 'Usado'})),
    data: entrada('data', {type: 'date'}), valor: entrada('valor', {inputMode: 'decimal', placeholder: '0,00'}),
    forn: entrada('forn', {maxLength: 80}), nf: entrada('nf', {maxLength: 20}), gar: entrada('gar', {type: 'date'}),
  };
  let A = {}, S = {};   // campos próprios da área e peças do computador novo, montados a cada abertura
  const novasFotos = entrada('fotos', {type: 'file', multiple: true, accept: 'image/jpeg,image/png'});
  const novosDocs = entrada('docs', {type: 'file', multiple: true, accept: 'application/pdf,image/jpeg,image/png'});
  const grupo = (titulo, ...campos) => el('fieldset', {}, el('legend', {textContent: titulo}), el('div', {className: 'inventario-g3'}, ...campos));
  const rotulos = {cat: el('span'), resp: el('span'), valor: el('span')};
  const rotulado = (k, controle) => el('label', {className: 'f'}, rotulos[k], controle);
  const campoQtd = campo('Quantidade *', F.qtd);
  const notaPeca = el('p', {className: 'inventario-cont', textContent: 'Peça instalada: local, usuário e status são os do computador.'});
  const proprios = el('div', {className: 'inventario-proprios'});
  const dlgItem = dialogo('inventario-form', 'Cadastrar item', [
    notaPeca,
    grupo('Identificação', campo('Código *', F.cod), campo('Nome *', F.nome, 'inventario-span2'), rotulado('cat', F.cat),
      campo('Marca', F.marca), campo('Modelo', F.modelo), campo('Nº de série', F.serie), campoQtd, campo('Descrição', F.desc, 'inventario-span2')),
    grupo('Status', campo('Status', F.sit)),
    proprios,
    grupo('Onde fica', campo('Local *', F.local), campo('Posição no local', F.pos), rotulado('resp', F.resp)),
    grupo('Compra', campo('Comprado *', F.cond), campo('Data da compra', F.data), rotulado('valor', F.valor),
      campo('Fornecedor', F.forn), campo('Nota fiscal nº', F.nf), campo('Garantia até', F.gar)),
    grupo('Fotos e documentos', campo('Fotos (até 5, JPG ou PNG)', novasFotos, 'inventario-span2'),
      campo('Nota fiscal, manual, laudo (PDF ou imagem)', novosDocs, 'inventario-span2')),
  ], 'Salvar item');
  let editando = null;   // {id, rev, area, pendente} do formulário aberto

  const atributo = k => {
    A[k] = entrada(k, {maxLength: MAXIMOS[k], placeholder: EXEMPLOS[k] || ''});
    const c = campo(doc.rotulos[k], A[k], k === 'programas' ? 'inventario-span2' : '');
    c.dataset.campo = k;
    return c;
  };
  function montarProprios(areaForm, novo){
    A = {}; S = {};
    F.cat.onchange = null;
    if(areaForm === 'ti'){
      const todos = [...new Set(Object.values(doc.tipos_ti).flatMap(t => t.campos))];
      const detalhes = grupo('Detalhes', ...todos.map(atributo)), rede = grupo('Rede', ...['host', 'ip', 'mac'].map(atributo));
      proprios.replaceChildren(detalhes, rede);
      F.cat.onchange = () => {
        const t = doc.tipos_ti[F.cat.value];
        detalhes.hidden = !t; rede.hidden = !t || !t.rede;
        for(const c of detalhes.querySelectorAll('[data-campo]')) c.hidden = !t || !t.campos.includes(c.dataset.campo);
      };
    }else if(areaForm === 'pc'){
      const pecas = novo && grupo('Peças (do estoque do TI)', ...doc.slots.map(s => {
        const sel = el('select', {name: 'peca-' + s.id}), lista = estoque(s.tipo);
        opcoes(sel, lista.length ? 'Nenhuma' : 'Sem estoque no TI', lista.map(i => [i.id, nomePeca(i)]));
        S[s.id] = sel;
        return campo(s.nome, sel);
      }));
      proprios.replaceChildren(...[pecas, grupo('Sistema', ...['so', 'programas'].map(atributo)),
        grupo('Rede e acesso', ...['host', 'ip', 'mac', 'remoto'].map(atributo))].filter(Boolean));
    }else proprios.replaceChildren();
  }
  // pendente: {comp, slot} quando a peça nova já vai instalada num computador
  function abrirForm(it, pendente){
    if(!doc) return;
    const areaForm = it ? areaDe(it) : pendente ? 'ti' : area === 'locais' ? 'geral' : area;
    const info = AREAS[areaForm];
    editando = {id: it ? it.id : null, rev: doc.rev, area: areaForm, pendente};
    dlgItem.form.reset();
    montarProprios(areaForm, !it);
    opcoes(F.cat, 'Escolha…', (areaForm === 'ti' ? Object.keys(doc.tipos_ti) : areaForm === 'pc' ? doc.categorias_pc : doc.categorias).map(c => [c, c]));
    opcoes(F.local, 'Escolha…', doc.locais.map(l => [l.id, l.nome]));
    const situacoes = it && !LIVRES.includes(it.sit) ? [...LIVRES, it.sit] : LIVRES;
    F.sit.replaceChildren(...situacoes.map(s => el('option', {value: s, textContent: SITS[s]})));
    for(const [k, c] of Object.entries({...F, ...A})) c.value = it ? (it[k] ?? '') : '';
    if(!it){F.cod.value = doc.proximos[areaForm]; F.cond.value = 'novo'; F.sit.value = areaForm === 'geral' ? 'uso' : 'novo'; F.qtd.value = '1'}
    else{F.valor.value = valorTexto(it.valor); F.qtd.value = String(it.qtd || 1)}
    if(pendente){F.cat.value = slotDe(pendente.slot).tipo; F.local.value = pendente.comp.local}
    const presa = !!(it && it.pc);
    notaPeca.hidden = !presa;
    for(const k of ['sit', 'local', 'pos', 'resp', 'qtd', 'cat']) F[k].disabled = presa;
    if(it && it.sit === 'baixado') F.sit.disabled = true;
    campoQtd.hidden = areaForm === 'pc';
    rotulos.cat.textContent = info.cat + ' *';
    rotulos.resp.textContent = areaForm === 'geral' ? 'Responsável' : 'Usuário';
    rotulos.valor.textContent = areaForm === 'pc' ? 'Valor pago na época (R$) *' : 'Valor pago na época, total (R$) *';
    F.nome.placeholder = info.ex;
    if(F.cat.onchange) F.cat.onchange();
    dlgItem.h.textContent = it ? 'Editar ' + it.cod : info.titulo;
    dlgItem.enviar.textContent = it ? 'Salvar alterações' : 'Salvar item';
    dlgItem.aviso.textContent = '';
    dlgItem.d.showModal();
    F.nome.focus();
  }
  dlgItem.form.onsubmit = ev => {
    ev.preventDefault();
    const valor = centavos(F.valor.value), qtd = F.qtd.value.trim();
    const falta = [['cod', 'Código'], ['nome', 'Nome'], ['cat', AREAS[editando.area].cat], ['local', 'Local']].filter(([k]) => !F[k].value.trim());
    if(editando.area !== 'pc' && !/^[1-9]\d{0,3}$/.test(qtd)) falta.push(['qtd', 'Quantidade (de 1 a 9999)']);
    if(valor === null) falta.push(['valor', 'Valor pago (ex.: 1.250,90)']);
    for(const c of Object.values(F)) c.removeAttribute('aria-invalid');
    if(falta.length){
      for(const [k] of falta) F[k].setAttribute('aria-invalid', 'true');
      dlgItem.aviso.textContent = 'Preencha: ' + falta.map(f => f[1]).join(', ') + '.';
      F[falta[0][0]].focus();
      return;
    }
    const item = {area: editando.area};
    for(const [k, c] of Object.entries({...F, ...A})) item[k] = c.value.trim();
    item.valor = valor;
    item.qtd = editando.area === 'pc' ? 1 : Number(qtd);
    if(F.sit.disabled) delete item.sit;
    const corpo = {item};
    if(editando.id){corpo.rev = editando.rev; item.id = editando.id}
    const pecas = Object.fromEntries(Object.entries(S).filter(([, c]) => c.value).map(([k, c]) => [k, c.value]));
    if(Object.keys(pecas).length){corpo.rev = editando.rev; corpo.pecas = pecas}
    const {pendente} = editando;
    if(pendente){corpo.rev = editando.rev; corpo.instalar = {id: pendente.comp.id, slot: pendente.slot}}
    const arquivos = [...[...novasFotos.files || []].map(f => ['foto', f]), ...[...novosDocs.files || []].map(f => ['doc', f])];
    const eraNovo = !editando.id;
    enviando(dlgItem, async () => {
      const d = await mandar('salvar', corpo);
      dlgItem.d.close();
      toast(eraNovo ? 'Item cadastrado' : 'Alterações salvas', 'ok');
      abrirFicha(pendente ? pendente.comp.id : d.id);
      for(const [classe, arquivo] of arquivos) await anexar(d.id, classe, arquivo);
    });
  };

  /* ---------- separar unidades de um lote ---------- */
  const SP = {qtd: entrada('qtd', {inputMode: 'numeric', maxLength: 4}), sit: el('select', {name: 'sit'}),
    motivo: entrada('motivo', {maxLength: 120, placeholder: 'Ex.: queimou, rompido'})};
  const spDe = el('p', {className: 'inventario-de'});
  const dlgSeparar = dialogo('inventario-separar', 'Separar unidades', [spDe, campo('Quantas saem *', SP.qtd), campo('Status delas *', SP.sit),
    campo('Motivo / observação', SP.motivo),
    el('p', {className: 'inventario-cont', textContent: 'Elas ganham um cadastro e um código próprios. Para vender, escolha À venda no status do cadastro novo.'})], 'Separar');
  let separando = null;
  function abrirSeparar(it){
    separando = {id: it.id, rev: doc.rev, max: it.qtd - 1};
    dlgSeparar.form.reset(); dlgSeparar.aviso.textContent = '';
    opcoes(SP.sit, 'Escolha…', LIVRES.map(s => [s, SITS[s]]));
    SP.qtd.value = '1'; SP.sit.value = ''; SP.motivo.value = '';
    spDe.textContent = it.cod + ' · ' + it.nome + ' (' + it.qtd + ' unidades)';
    dlgSeparar.d.showModal(); SP.qtd.focus();
  }
  dlgSeparar.form.onsubmit = ev => {
    ev.preventDefault();
    const qtd = SP.qtd.value.trim(), {id, rev, max} = separando;
    if(!/^\d+$/.test(qtd) || Number(qtd) < 1 || Number(qtd) > max){dlgSeparar.aviso.textContent = 'Separe de 1 a ' + max + ' unidade(s).'; return}
    if(!SP.sit.value){dlgSeparar.aviso.textContent = 'Escolha o status das unidades separadas.'; return}
    enviando(dlgSeparar, async () => {
      const d = await mandar('separar', {rev, id, qtd: Number(qtd), sit: SP.sit.value, motivo: SP.motivo.value.trim()});
      dlgSeparar.d.close(); toast('Unidades separadas', 'ok'); abrirFicha(d.id);
    });
  };

  /* ---------- peças do computador e venda ---------- */
  const corpoPeca = el('div', {className: 'inventario-pilha'});
  const dlgPeca = dialogo('inventario-peca', '', [corpoPeca], 'Confirmar');
  let acao = null, P = {};
  // modo: instalar, trocar, retirar (peça do computador) ou venda (o próprio item)
  function abrirPeca(modo, alvo, slot, jaVendido){
    const sai = modo === 'trocar' || modo === 'retirar', entra = modo === 'trocar' || modo === 'instalar';
    const antiga = modo === 'venda' ? alvo : instalada(alvo, slot);
    acao = {modo, id: alvo.id, slot, rev: doc.rev};
    P = {};
    const com = (k, rotulo, controle) => {P[k] = controle; controle.name = k; return campo(rotulo, controle)};
    const lista = itens => {const sel = el('select'); opcoes(sel, 'Escolha…', itens); return sel};
    const blocos = [];
    if(antiga) blocos.push(el('p', {className: 'inventario-de', textContent: (modo === 'venda' ? '' : 'Sai do ' + alvo.cod + ': ') + antiga.cod + ' · ' + antiga.nome}));
    if(entra){
      blocos.push(com('nova', 'Peça que entra (estoque do TI) *', lista(estoque(slotDe(slot).tipo).map(i => [i.id, nomePeca(i)]))));
      if(modo === 'instalar') blocos.push(botao('Não está na lista: cadastrar peça no TI', () => {dlgPeca.d.close(); abrirForm(null, {comp: alvo, slot})}, 'ghost', 'i-plus'));
    }
    if(sai) blocos.push(com('destino', 'Destino da peça que sai *', lista(Object.entries(DESTINOS))));
    const venda = el('div', {className: 'inventario-g2'},
      com('valor', 'Valor de venda (R$) *', entrada('valor', {inputMode: 'decimal', placeholder: '0,00'})),
      com('vendida', 'Situação da venda', el('select', {}, el('option', {value: '', textContent: 'À venda'}), el('option', {value: '1', textContent: 'Já vendido'}))),
      com('comprador', 'Comprador', entrada('comprador', {maxLength: 60})), com('data', 'Data da venda', entrada('data', {type: 'date'})));
    blocos.push(venda);
    if(sai) blocos.push(com('motivo', 'Motivo / observação', entrada('motivo', {maxLength: 120, placeholder: 'Ex.: queimada, upgrade'})));
    const mostrar = () => {venda.hidden = !(modo === 'venda' || (P.destino && P.destino.value === 'venda'))};
    if(P.destino) P.destino.onchange = mostrar;
    mostrar();
    P.vendida.value = jaVendido ? '1' : '';
    if(modo === 'venda' && alvo.venda){P.valor.value = valorTexto(alvo.venda.valor); P.comprador.value = alvo.venda.comprador; P.data.value = alvo.venda.data}
    dlgPeca.h.textContent = modo === 'venda' ? 'Venda de ' + alvo.cod : {instalar: 'Instalar', trocar: 'Substituir', retirar: 'Retirar'}[modo] + ': ' + slotDe(slot).nome;
    corpoPeca.replaceChildren(...blocos);
    dlgPeca.aviso.textContent = '';
    dlgPeca.d.showModal();
  }
  dlgPeca.form.onsubmit = ev => {
    ev.preventDefault();
    const falta = texto => {dlgPeca.aviso.textContent = texto};
    if(P.nova && !P.nova.value) return falta('Escolha a peça que entra.');
    if(P.destino && !P.destino.value) return falta('Escolha o destino da peça.');
    const {modo, id, slot, rev} = acao;
    const vende = modo === 'venda' || (P.destino && P.destino.value === 'venda');
    const valor = vende ? centavos(P.valor.value) : null;
    if(vende && valor === null) return falta('Informe o valor de venda (ex.: 350,00).');
    const corpo = {rev, id};
    if(modo !== 'venda'){
      corpo.slot = slot;
      if(P.nova) corpo.nova = P.nova.value;
      if(P.destino){corpo.destino = P.destino.value; corpo.motivo = P.motivo.value.trim()}
    }
    if(vende) corpo.venda = {valor, vendida: !!P.vendida.value, comprador: P.comprador.value.trim(), data: P.data.value};
    enviando(dlgPeca, async () => {
      await mandar(modo === 'venda' ? 'venda' : 'peca', corpo);
      dlgPeca.d.close(); toast('Salvo', 'ok'); abrirFicha(id);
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
  // medidas em mm: é o que sai na impressora de etiquetas. Quanto menor a etiqueta, menos linhas.
  // o QR leva o link que abre o cadastro no celular (endereço do programa + #i=código); sem endereço, só o código
  const ENDERECO = /^https?:\/\/[^\s\/#?]+$/, MAX_QR = 42;
  const lembrarEndereco = v => {try{if(v !== undefined) window.localStorage.setItem('inventario-endereco2', v); return window.localStorage.getItem('inventario-endereco2')}catch(e){return null}};
  function sugerirEndereco(){
    const r = doc && doc.rede;   // o domínio próprio (internet) vale mais que o IP da rede: não muda e funciona fora da fábrica
    if(r && r.dominio) return r.dominio;
    return r && r.enderecos && r.enderecos.length ? 'http://' + r.enderecos[0] + ':' + r.porta : '';
  }
  const enderecoAtual = () => {const v = lembrarEndereco(); return v === null ? sugerirEndereco() : v};
  const textoQR = (it, base) => base ? base + '/#i=' + it.cod : it.cod;
  const cabe = texto => unescape(encodeURIComponent(texto)).length <= MAX_QR;
  function gerarQR(it){
    const base = enderecoAtual(), texto = textoQR(it, base);
    return InventarioQR(ENDERECO.test(base) && cabe(texto) ? texto : it.cod);
  }
  function etiqueta(it, w, h){
    const modo = w >= 90 ? 'g' : w >= 60 ? 'm' : w >= 50 ? 'p' : 'pp';
    const m = gerarQR(it), desenho = svg('svg', {viewBox: '-2 -2 33 33', 'aria-hidden': 'true', 'shape-rendering': 'crispEdges'});
    m.forEach((linha, y) => linha.forEach((v, x) => {if(v) desenho.append(svg('rect', {x, y, width: 1, height: 1}))}));
    const t = (cls, textContent) => el('div', {className: cls, textContent});
    const status = () => el('span', {className: 'inventario-etq-st', textContent: CURTO[it.sit] || it.sit});
    const topo = (...filhos) => el('div', {className: 'inventario-etq-topo'}, ...filhos);
    const modelo = marcaModelo(it), lote = (it.qtd || 1) > 1;
    const serie = lote ? 'Qtd. ' + it.qtd : it.serie ? 'S/N ' + it.serie : '';
    const quem = it.resp ? (areaDe(it) === 'geral' ? 'Resp.: ' : 'Usuário: ') + it.resp : '';
    const rede = it.host || it.ip ? ['Rede: ' + (it.host || '—'), it.ip].filter(Boolean).join(' · ') : detalhe(it);
    const codigo = t('inventario-etq-cod', it.cod), nome = t('inventario-etq-nome', it.nome);
    const linhas = modo === 'g' ? [topo(t('inventario-etq-marca', 'Piu Mobile · ' + AREAS[areaDe(it)].marca), status()), codigo, nome, t('', modelo),
        t('', [serie, nomeLocal(it.local), quem].filter(Boolean).join(' · ')), t('', rede)]
      : modo === 'm' ? [topo(codigo, status()), nome, t('', modelo), t('', serie || detalhe(it)), t('', [nomeLocal(it.local), it.resp].filter(Boolean).join(' · '))]
      : modo === 'p' ? [codigo, nome, t('', modelo), status()]
      : [codigo, t('', it.modelo || it.nome), status()];
    const e = el('div', {className: 'inventario-etq inventario-etq-' + modo}, desenho,
      el('div', {className: 'inventario-etq-tx'}, ...linhas.filter(l => l.textContent)));
    const qr = Math.min(h - 3, {g: 25, m: 22, p: 19, pp: 16}[modo]);
    for(const [k, v] of [['--w', w + 'mm'], ['--h', h + 'mm'], ['--qr', qr + 'mm'], ['--k', Math.min(1, h / (modo === 'g' || modo === 'm' ? 30 : 25))]])
      e.style.setProperty(k, v);
    return e;
  }
  function limparImpressao(){
    for(const id of ['inventarioprint', 'inventariopagina']){
      const velho = document.getElementById(id);
      if(velho) velho.remove();
    }
    document.body.classList.remove('inventario-imprimindo');
  }
  const E = {largura: entrada('largura', {inputMode: 'numeric', maxLength: 3}), altura: entrada('altura', {inputMode: 'numeric', maxLength: 2}),
    copias: entrada('copias', {inputMode: 'numeric', maxLength: 2})};
  const tamanhos = el('select', {name: 'tamanho'}, ...Object.keys(TAMANHOS).map(k => el('option', {value: k, textContent: k === 'outro' ? 'Outro tamanho' : k.replace('x', ' x ') + ' mm'})));
  E.endereco = entrada('endereco', {maxLength: 60, placeholder: 'http://192.168.0.10:8080', inputMode: 'url'});
  const caixaW = campo('Largura (30 a 100 mm)', E.largura), caixaH = campo('Altura (20 a 30 mm)', E.altura);
  const previa = el('div', {className: 'inventario-previa'}), contagem = el('p', {className: 'inventario-cont'});
  const avisoRede = el('p', {className: 'inventario-cont'});
  const dlgEtq = dialogo('inventario-etiquetas', 'Imprimir etiquetas', [
    el('div', {className: 'inventario-g3'}, campo('Tamanho', tamanhos), caixaW, caixaH, campo('Cópias de cada (até 20)', E.copias)),
    campo('Endereço do programa (o QR abre o cadastro no celular)', E.endereco), avisoRede,
    previa, contagem,
    el('p', {className: 'inventario-cont', textContent: 'Na impressão: escolha a impressora Argox, margens “Nenhuma” e escala 100%. O status impresso é o de agora; se mudar, reimprima.'}),
  ], 'Imprimir');
  let paraImprimir = [];
  const entre = (v, min, max, padrao) => /^\d+$/.test(v.trim()) ? Math.min(max, Math.max(min, Number(v))) : padrao;
  function medidas(){
    const [w, h] = TAMANHOS[tamanhos.value] || [entre(E.largura.value, 30, 100, 100), entre(E.altura.value, 20, 30, 30)];
    return {w, h, copias: entre(E.copias.value, 1, 20, 1)};
  }
  // problema com o endereço digitado ('' = tudo certo); vazio é válido: o QR leva só o código
  function problemaEndereco(){
    const base = E.endereco.value.trim();
    if(!base) return '';
    if(!ENDERECO.test(base)) return 'Endereço inválido: use o formato http://192.168.0.10:8080, sem barra no fim.';
    if(paraImprimir.some(i => !cabe(textoQR(i, base)))) return 'Endereço grande demais para o QR: use o IP em vez do nome.';
    return '';
  }
  function desenharPrevia(){
    const {w, h, copias} = medidas();
    const r = doc && doc.rede, base = E.endereco.value.trim(), erroEnd = problemaEndereco();
    avisoRede.textContent = erroEnd || (!base ? 'Sem endereço: o QR leva só o código (o celular mostra o texto, não abre o cadastro).'
      : r && !r.on && base !== r.dominio ? 'O “Acesso pela rede” está desligado: o celular não vai abrir o link (Sistema > Acesso pela rede).' : '');
    caixaW.hidden = caixaH.hidden = tamanhos.value !== 'outro';
    previa.replaceChildren(...paraImprimir.slice(0, 4).map(i => etiqueta(i, w, h)));
    contagem.textContent = paraImprimir.length * copias + ' etiqueta(s) de ' + w + ' x ' + h + ' mm' + (paraImprimir.length > 4 ? ' (a prévia mostra 4)' : '') + '.';
  }
  // só o que a pessoa digita fica lembrado (a sugestão não): assim o domínio ou o IP sugeridos acompanham a configuração
  E.endereco.addEventListener('input', () => lembrarEndereco(E.endereco.value.trim()));
  for(const c of Object.values(E)) c.addEventListener('input', desenharPrevia);
  tamanhos.addEventListener('change', desenharPrevia);
  // o último tamanho usado fica neste navegador; sem armazenamento, volta o maior
  const lembrar = v => {try{if(v) window.localStorage.setItem('inventario-etiqueta', v); return window.localStorage.getItem('inventario-etiqueta')}catch(e){return null}};
  function imprimir(lista){
    if(!lista.length) return toast('Nenhum item para imprimir', 'bad');
    paraImprimir = lista;
    const [tam, w, h] = String(lembrar() || '').split(':');
    tamanhos.value = Object.keys(TAMANHOS).includes(tam) ? tam : '100x30';
    E.largura.value = w || '80'; E.altura.value = h || '30'; E.copias.value = '1';
    E.endereco.value = enderecoAtual();
    dlgEtq.aviso.textContent = '';
    desenharPrevia();
    dlgEtq.d.showModal();
  }
  dlgEtq.form.onsubmit = ev => {
    ev.preventDefault();
    const erroEnd = problemaEndereco();
    if(erroEnd){dlgEtq.aviso.textContent = erroEnd; return}
    const {w, h, copias} = medidas();
    lembrar([tamanhos.value, w, h].join(':'));
    limparImpressao();
    dlgEtq.d.close();
    document.head.append(el('style', {id: 'inventariopagina', textContent: '@page{size:' + w + 'mm ' + h + 'mm;margin:0}'}));
    document.body.append(el('div', {id: 'inventarioprint'}, ...paraImprimir.flatMap(i => Array.from({length: copias}, () => etiqueta(i, w, h)))));
    document.body.classList.add('inventario-imprimindo');
    window.print();
  };
  window.addEventListener('afterprint', limparImpressao);
  // texto começando com = + - @ viraria fórmula ao abrir a planilha
  const celula = v => {const s = String(v ?? ''); return '"' + (/^[=+\-@\t\r]/.test(s) ? "'" + s : s).replace(/"/g, '""') + '"'};
  function exportar(){
    if(!doc) return;
    const colunas = area === 'ti' ? [...new Set([...Object.values(doc.tipos_ti).flatMap(t => t.campos), 'host', 'ip', 'mac'])]
      : area === 'pc' ? ['so', 'programas', 'host', 'ip', 'mac', 'remoto'] : [];
    const cab = ['Código', 'Nome', area === 'geral' ? 'Categoria' : 'Tipo', 'Marca', 'Modelo', 'Nº de série', 'Local', 'Posição',
      area === 'geral' ? 'Responsável' : 'Usuário', 'Status', 'Comprado', 'Data da compra', 'Valor pago', 'Fornecedor', 'Nota fiscal', 'Garantia até', 'Descrição',
      'Quantidade', 'Valor de venda', 'Comprador', ...(area === 'ti' ? ['Instalada em'] : []), ...(area === 'pc' ? doc.slots.map(s => s.nome) : []), ...colunas.map(k => doc.rotulos[k])];
    const reais = c => (c / 100).toFixed(2).replace('.', ',');
    const linhas = filtrados().map(i => [i.cod, i.nome, i.cat, i.marca, i.modelo, i.serie, nomeLocal(i.local), i.pos, i.resp, SITS[i.sit],
      i.cond === 'novo' ? 'Novo' : 'Usado', br(i.data), reais(i.valor), i.forn, i.nf, br(i.gar), i.desc,
      i.qtd || 1, i.venda ? reais(i.venda.valor) : '', i.venda ? i.venda.comprador : '',
      ...(area === 'ti' ? [i.pc ? (porId(i.pc) || {}).cod : ''] : []),
      ...(area === 'pc' ? doc.slots.map(s => {const p = instalada(i, s.id); return p ? p.cod + ' ' + p.nome : ''}) : []), ...colunas.map(k => i[k])]);
    // o BOM faz o Excel ler os acentos
    salvarArquivo(new Blob(['\uFEFF' + [cab, ...linhas].map(l => l.map(celula).join(';')).join('\r\n') + '\r\n'], {type: 'text/csv;charset=utf-8'}), AREAS[area].csv);
  }

  /* ---------- lista ---------- */
  const FL = {
    busca: entrada('busca', {type: 'search'}),
    local: el('select', {name: 'local'}), categoria: el('select', {name: 'categoria'}), situacao: el('select', {name: 'situacao'}),
    min: entrada('min', {inputMode: 'decimal', placeholder: 'de'}), max: entrada('max', {inputMode: 'decimal', placeholder: 'até'}),
  };
  attr(FL.min, {'aria-label': 'Valor pago mínimo'}); attr(FL.max, {'aria-label': 'Valor pago máximo'});
  for(const c of Object.values(FL)) c.addEventListener('input', () => desenharLista());
  // o leitor de etiquetas digita o código e dá Enter: abre a ficha, esteja o item na aba que estiver
  FL.busca.title = 'Digite ou leia o código da etiqueta e aperte Enter para abrir a ficha';
  FL.busca.addEventListener('keydown', e => {
    if(e.key !== 'Enter' || !doc) return;
    e.preventDefault();
    abrirPorCodigo(termo());
  });
  function abrirPorCodigo(cod){
    const q = String(cod).trim().toLowerCase(), it = doc && doc.itens.find(i => i.cod.toLowerCase() === q);
    if(!it) return false;
    for(const c of Object.values(FL)) c.value = '';
    trocarAba(areaDe(it));
    abrirFicha(it.id);
    return true;
  }
  // o QR da etiqueta abre o programa em #i=<código>: mostra a ficha, esteja o cadastro na aba que estiver
  const LINK = /^#i=([A-Za-z0-9._-]{1,20})$/;
  async function abrirDoLink(){
    const m = LINK.exec(window.location.hash);
    if(!m) return;
    window.history.replaceState(null, '', window.location.pathname + window.location.search);   // recarregar não reabre
    if(!naTela() && window.showView) window.showView('inventario');
    if(!naTela()) return;
    await carregar();
    if(!abrirPorCodigo(m[1])) toast('Cadastro ' + m[1] + ' não encontrado', 'bad');
  }
  window.addEventListener('hashchange', abrirDoLink);
  const kpis = el('div', {className: 'inventario-kpis'});
  const cont = el('p', {className: 'inventario-cont'}); cont.setAttribute('role', 'status');
  const lista = el('div', {className: 'inventario-lista'});
  const locais = el('div', {className: 'inventario-locais', hidden: true});

  function faixa(c){
    const v = c.value.trim() ? centavos(c.value) : null;
    if(c.value.trim() && v === null) c.setAttribute('aria-invalid', 'true'); else c.removeAttribute('aria-invalid');
    return v;
  }
  const termo = () => FL.busca.value.trim().toLowerCase();
  const acha = (i, q) => [i.cod, i.nome, i.marca, i.modelo, i.serie, i.host, i.ip, i.mac, i.programas,
    ...(areaDe(i) === 'geral' ? [] : [i.cat, i.resp, detalhe(i)])].join(' ').toLowerCase().includes(q);
  function filtrados(){
    const q = termo(), min = faixa(FL.min), max = faixa(FL.max);
    return daArea().filter(i => (!q || acha(i, q))
      && (!FL.local.value || i.local === FL.local.value) && (!FL.categoria.value || i.cat === FL.categoria.value)
      && (!FL.situacao.value || i.sit === FL.situacao.value) && (min === null || i.valor >= min) && (max === null || i.valor <= max));
  }
  const limpar = () => {for(const c of Object.values(FL)) c.value = ''; desenharLista()};
  const aviso = (icone, titulo, texto, acao) => el('div', {className: 'inventario-vazio'}, ic(icone), el('b', {textContent: titulo}), texto && el('span', {textContent: texto}), acao);

  function desenharKpis(){
    const todos = doc && area !== 'locais' ? daArea() : [];
    if(!todos.length) return kpis.replaceChildren();
    const ativos = todos.filter(ativo), fora = todos.length - ativos.length;
    const conta = (...s) => ativos.filter(i => s.includes(i.sit)).length;
    const unidades = ativos.reduce((a, i) => a + (i.qtd || 1), 0);
    const k = (rotulo, valor, nota, cls) => el('div', {className: 'inventario-kpi ' + (cls || '')}, el('small', {textContent: rotulo}), el('b', {textContent: valor}), el('span', {textContent: nota}));
    kpis.replaceChildren(
      k({geral: 'Itens ativos', ti: 'Cadastros de TI ativos', pc: 'Computadores ativos'}[area], String(ativos.length),
        (area === 'pc' ? '' : unidades + ' unidade(s) · ') + fora + ' baixado(s) ou vendido(s)'),
      k('Valor pago', brlCurto(ativos.reduce((a, i) => a + i.valor, 0)), 'soma do preço de compra'),
      k('Manutenção', String(conta('aguarda', 'manut')), conta('aguarda') + ' aguardando · ' + conta('manut') + ' em conserto', 'inventario-warn'),
      k('Lixo / descarte', String(conta('lixo')), conta('venda') + ' à venda', 'inventario-bad'));
  }
  function desenharLista(){
    cont.textContent = '';
    if(!doc) return lista.replaceChildren(erro
      ? aviso('i-inventario', 'Não foi possível carregar o inventário', erro, botao('Tentar de novo', carregar))
      : aviso('i-inventario', 'Carregando…'));
    if(area === 'locais') return lista.replaceChildren();
    const info = AREAS[area], todos = daArea(), q = termo();
    const outras = q && !todos.some(i => acha(i, q)) ? Object.keys(AREAS).map(a => [a, doc.itens.filter(i => areaDe(i) === a && acha(i, q)).length]).filter(([, n]) => n) : [];
    if(outras.length) return lista.replaceChildren(aviso('i-inventario', 'Nada nesta aba', 'O que você procura está em outra:',
      el('div', {className: 'inventario-btns'}, ...outras.map(([a, n]) => botao(AREAS[a].aba + ' (' + n + ')', () => {
        const buscado = FL.busca.value;
        trocarAba(a); FL.busca.value = buscado; desenharLista();
      })))));
    if(!todos.length) return lista.replaceChildren(aviso('i-inventario', info.vazio,
      'Cada cadastro ganha um código para a etiqueta.', botao(info.novo, () => abrirForm(), 'pri', 'i-plus')));
    const vistos = filtrados();
    cont.textContent = vistos.length + ' de ' + todos.length + ' ' + info.um + ' · ' + brl(vistos.reduce((a, i) => a + i.valor, 0)) + ' em valor de compra';
    if(!vistos.length) return lista.replaceChildren(aviso('i-inventario', 'Nada encontrado com esses filtros'));
    const th = (t, cls) => attr(el('th', {textContent: t, className: cls || ''}), {scope: 'col'});
    const duas = (a, b) => el('td', {className: 'inventario-nome'}, el('span', {textContent: a || '—'}), el('small', {textContent: b || ''}));
    const celulas = i => {
      const comp = i.pc && porId(i.pc);
      return [el('td', {}, el('span', {className: 'inventario-cod', textContent: i.cod})),
        el('td', {className: 'inventario-nome'}, el('b', {textContent: i.nome}), el('small', {textContent: marcaModelo(i)})),
        area !== 'pc' && el('td', {textContent: String(i.qtd || 1)}),
        el('td', {textContent: i.cat}),
        comp ? duas('Em ' + comp.cod, slotDe(i.slot).nome) : area === 'geral' ? duas(nomeLocal(i.local), i.pos) : duas(i.resp, nomeLocal(i.local)),
        area === 'geral' ? el('td', {textContent: i.resp || '—'}) : duas(detalhe(i), [i.host, i.ip].filter(Boolean).join(' · ')),
        el('td', {}, selo(i.sit)),
        el('td', {className: 'inventario-num'}, el('b', {textContent: brl(i.valor)}))];
    };
    const cab = {geral: ['Código', 'Item', 'Qtd.', 'Categoria', 'Local', 'Responsável', 'Status'], ti: ['Código', 'Item', 'Qtd.', 'Tipo', 'Usuário / local', 'Detalhes', 'Status'],
      pc: ['Código', 'Computador', 'Tipo', 'Usuário / local', 'Configuração', 'Status']}[area];
    const corpo = el('tbody', {}, ...vistos.map(i => {
      const tr = el('tr', {tabIndex: 0, className: i.id === aberto ? 'inventario-atual' : ''}, ...celulas(i).filter(Boolean));
      tr.dataset.id = i.id;
      tr.onclick = () => abrirFicha(i.id);
      tr.onkeydown = e => {if(e.key === 'Enter' || e.key === ' '){e.preventDefault(); abrirFicha(i.id)}};
      return tr;
    }));
    const cartoes = el('div', {className: 'inventario-cards'}, ...vistos.map(i => el('button', {type: 'button', className: 'inventario-card', onclick: () => abrirFicha(i.id)},
      el('span', {className: 'inventario-nome'}, el('b', {textContent: i.nome + ((i.qtd || 1) > 1 ? ' × ' + i.qtd : '')}), el('small', {textContent: marcaModelo(i)})),
      el('b', {textContent: brl(i.valor)}),
      el('span', {className: 'inventario-meta'}, el('span', {className: 'inventario-cod', textContent: i.cod}), el('span', {textContent: i.pc && porId(i.pc) ? 'Em ' + porId(i.pc).cod : nomeLocal(i.local)}), selo(i.sit)))));
    lista.replaceChildren(el('div', {className: 'inventario-tab'},
      el('table', {}, el('thead', {}, el('tr', {}, ...cab.map(t => th(t)), th('Valor pago', 'inventario-num'))), corpo), cartoes));
  }

  /* ---------- locais ---------- */
  const salvarLocal = (titulo, local) => perguntar(titulo, 'Nome do local', 'Salvar', local ? local.nome : '', 40, (() => {
    const rev = doc.rev;   // a revisão que a pessoa estava vendo ao abrir
    return nome => mandar('local/salvar', local ? {rev, local: {id: local.id, nome}} : {local: {nome}});
  })());
  function desenharLocais(){
    if(!doc) return locais.replaceChildren();
    locais.replaceChildren(...doc.locais.map(l => {
      const todos = doc.itens.filter(i => i.local === l.id), ativos = todos.filter(ativo);
      const barra = el('div', {className: 'inventario-barra'});
      const resumo = Object.entries(SITS).map(([s, rotulo]) => {
        const n = todos.filter(i => i.sit === s).length;
        if(n) barra.append(el('i', {className: 'inventario-sit-' + s, style: 'flex:' + n}));
        return n ? n + ' ' + rotulo.toLowerCase() : '';
      }).filter(Boolean).join(' · ');
      const numero = (rotulo, valor) => el('div', {}, el('small', {textContent: rotulo}), el('b', {textContent: valor}));
      return el('article', {className: 'inventario-local'},
        el('h3', {textContent: l.nome}),
        el('div', {className: 'inventario-numeros'}, ...[['Itens', 'geral'], ['TI', 'ti'], ['PCs', 'pc']].map(([r, a]) => numero(r, String(ativos.filter(i => areaDe(i) === a).length))),
          numero('Valor pago', brlCurto(ativos.reduce((a, i) => a + i.valor, 0)))),
        barra,
        el('p', {textContent: resumo || 'Nenhum item neste local.'}),
        el('div', {className: 'inventario-btns'},
          botao('Ver itens', () => {for(const c of Object.values(FL)) c.value = ''; trocarAba(['geral', 'ti', 'pc'].find(a => todos.some(i => areaDe(i) === a)) || 'geral'); FL.local.value = l.id; desenharLista()}),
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
    const agora = JSON.stringify([it, it.pc ? porId(it.pc) : doc.itens.filter(i => i.pc === it.id), doc.locais, doc.pode_apagar]);
    if(agora === desenhado) return;   // nada mudou neste item: não mexe no que está na frente da pessoa
    desenhado = agora;
    const dado = (rotulo, valor, cls) => el('div', {className: cls || ''}, el('dt', {textContent: rotulo}), el('dd', {textContent: valor || '—'}));
    const bloco = (titulo, ...filhos) => el('section', {className: 'inventario-bloco'}, el('h3', {textContent: titulo}), ...filhos);
    const baixado = it.sit === 'baixado', vendido = it.sit === 'vendido', comp = it.pc && porId(it.pc), tipo = areaDe(it);
    const dados = (...x) => el('dl', {className: 'inventario-dados'}, ...x.filter(Boolean));
    const atributos = ks => dados(...ks.map(k => dado(doc.rotulos[k], it[k])));
    const status = attr(el('select', {name: 'status', title: comp ? 'Peça instalada: retire do computador para mudar' : ''}), {'aria-label': 'Mudar status'});
    status.replaceChildren(...[...LIVRES, 'venda', 'vendido', ...(baixado ? ['baixado'] : [])].map(s => el('option', {value: s, textContent: SITS[s]})));
    status.value = it.sit;
    status.disabled = baixado || !!comp || (vendido && !doc.pode_apagar);
    status.onchange = () => {
      const quer = status.value;
      status.value = it.sit;
      if(quer === 'venda' || quer === 'vendido') return abrirPeca('venda', it, null, quer === 'vendido');
      agir('salvar', {rev: doc.rev, item: {...it, sit: quer}}, 'Status: ' + SITS[quer]);
    };
    const pecas = () => bloco('Peças (cadastradas no TI)',
      el('div', {className: 'inventario-pecas'}, ...doc.slots.map(s => {
        const p = instalada(it, s.id);
        const acoes = baixado || vendido ? [] : p
          ? [botao('Substituir', () => abrirPeca('trocar', it, s.id)), botao('Retirar', () => abrirPeca('retirar', it, s.id), 'ghost')]
          : [botao('Instalar', () => abrirPeca('instalar', it, s.id))];
        return el('div', {className: 'inventario-peca-linha'}, el('b', {textContent: s.nome}),
          p ? el('div', {}, el('span', {textContent: [p.nome, detalhe(p)].filter(Boolean).join(' · ')}), el('small', {textContent: p.cod + ' · ' + brl(p.valor)}))
            : el('small', {textContent: 'vazio'}),
          el('div', {className: 'inventario-btns'}, ...acoes));
      })),
      el('p', {className: 'inventario-cont', textContent: 'Máquina ' + brl(it.valor) + ' + peças ' + brl(doc.itens.filter(i => i.pc === it.id).reduce((a, i) => a + i.valor, 0))}));
    const garantia = it.gar ? br(it.gar) + (it.gar < hoje() ? ' (vencida)' : ' (vale)') : '';
    ficha.replaceChildren(
      el('header', {},
        el('div', {},
          el('div', {className: 'inventario-linha'}, el('span', {className: 'inventario-cod', textContent: it.cod}), selo(it.sit), el('span', {className: 'inventario-cond', textContent: it.cond})),
          el('h2', {textContent: it.nome}),
          el('span', {className: 'inventario-cont', textContent: it.cat + ' · ' + nomeLocal(it.local) + (it.pos ? ', ' + it.pos : '')})),
        attr(botao('', fecharFicha, 'ghost icon', 'i-x'), {'aria-label': 'Fechar ficha'})),
      el('div', {className: 'inventario-acoes'},
        status,
        botao('Editar', () => abrirForm(it)),
        !baixado && !vendido && !comp && botao('Mover de local', () => abrirMover(it)),
        botao('Etiqueta', () => imprimir([it])),
        !baixado && !vendido && !comp && it.qtd > 1 && botao('Separar', () => abrirSeparar(it)),
        !baixado && !vendido && !comp && doc.pode_apagar && botao('Dar baixa', () => {
          const rev = doc.rev;
          perguntar('Dar baixa em ' + it.cod, 'Motivo da baixa', 'Dar baixa', '', 120, motivo => mandar('baixa', {rev, id: it.id, motivo}));
        }, 'danger'),
        baixado && doc.pode_apagar && botao('Reativar', () => agir('reativar', {rev: doc.rev, id: it.id}, 'Item reativado')),
        !comp && doc.pode_apagar && botao('Excluir', async () => {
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
        bloco('Identificação', dados(dado('Marca', it.marca), dado('Modelo', it.modelo), dado('Nº de série', it.serie), dado(AREAS[tipo].cat, it.cat),
          tipo !== 'pc' && dado('Quantidade', String(it.qtd || 1)), dado('Descrição', it.desc, 'inventario-full'))),
        comp && bloco('Instalada em', dados(dado('Computador', comp.cod + ' · ' + comp.nome), dado('Posição', slotDe(it.slot).nome)),
          el('div', {}, botao('Retirar do computador', () => abrirPeca('retirar', comp, it.slot)))),
        it.venda && (it.sit === 'venda' || vendido) && bloco('Venda', dados(dado(vendido ? 'Valor vendido' : 'Valor pedido', brl(it.venda.valor)), dado('Comprador', it.venda.comprador), dado('Data da venda', br(it.venda.data))),
          it.sit === 'venda' && el('div', {}, botao('Marcar como vendido', () => abrirPeca('venda', it, null, true), 'pri'))),
        tipo === 'pc' && pecas(),
        tipo === 'pc' && bloco('Sistema', atributos(['so', 'programas'])),
        tipo === 'pc' && bloco('Rede e acesso', atributos(['host', 'ip', 'mac', 'remoto'])),
        tipo === 'ti' && bloco('Detalhes', atributos(tipoTi(it).campos)),
        tipoTi(it).rede && bloco('Rede', atributos(['host', 'ip', 'mac'])),
        bloco('Onde fica', dados(dado('Local', nomeLocal(it.local)), dado('Posição', it.pos), dado(tipo === 'geral' ? 'Responsável' : 'Usuário', it.resp))),
        bloco('Compra', el('dl', {className: 'inventario-dados'}, dado('Valor pago na época', brl(it.valor)), dado('Comprado', it.cond === 'novo' ? 'Novo' : 'Usado'), dado('Data da compra', br(it.data)), dado('Fornecedor', it.forn), dado('Nota fiscal', it.nf), dado('Garantia até', garantia))),
        bloco('Documentos',
          ...it.docs.map(a => el('div', {className: 'inventario-anexo'}, el('span', {textContent: a.nome}), botao('Baixar', () => baixarAnexo(a), 'ghost'),
            doc.pode_apagar && botao('Apagar', () => apagarAnexo(it, a), 'ghost'))),
          it.docs.length < 5 && seletor(it, 'doc', 'Adicionar documento')),
        bloco('Etiqueta (100 x 30 mm)', el('div', {className: 'inventario-rolar'}, etiqueta(it, 100, 30)), el('div', {}, botao('Imprimir etiqueta', () => imprimir([it])))),
        bloco('Histórico', el('ol', {className: 'inventario-hist'}, ...[...it.hist || []].reverse().map(h => el('li', {}, el('div', {},
          el('b', {textContent: h.texto}),
          el('small', {textContent: [h.detalhe, new Date(h.t * 1000).toLocaleDateString('pt-BR'), h.por].filter(Boolean).join(' · ')}))))))));
  }

  /* ---------- montagem ---------- */
  const sub = el('p'), novoBotao = el('button', {type: 'button', className: 'pri', onclick: () => abrirForm()});
  // no celular: Cadastrar em destaque e as outras duas ações atrás do botão ⋯ (no computador ficam todas à vista)
  const acoesTopo = el('div', {className: 'inventario-btns'},
    el('div', {className: 'inventario-menu'}, botao('Exportar planilha', () => exportar()), botao('Imprimir etiquetas', () => {if(doc) imprimir(filtrados())})), novoBotao,
    attr(botao('', () => {acoesTopo.classList.toggle('aberto'); maisTopo.setAttribute('aria-expanded', acoesTopo.classList.contains('aberto'))}, 'icon inventario-mais-btn', 'i-mais-pontos'), {'aria-label': 'Mais opções', 'aria-expanded': 'false'}));
  const maisTopo = acoesTopo.lastChild;
  // anima a entrada da lista só ao abrir a tela ou trocar de aba (a lista é redesenhada a cada atualização, e animar sempre piscaria)
  let animando = 0;
  const animar = () => {
    const quadro = document.getElementById('inventarioboard'); if(!quadro) return;
    quadro.classList.remove('inventario-anima'); void quadro.offsetWidth; quadro.classList.add('inventario-anima');
    clearTimeout(animando); animando = setTimeout(() => quadro.classList.remove('inventario-anima'), 900);
  };
  const rotuloCat = el('span');
  const contagemAba = {};
  const abas = Object.fromEntries([...Object.entries(AREAS).map(([a, i]) => [a, i.aba]), ['locais', 'Locais da fábrica']].map(([a, nome]) => {
    const b = el('button', {type: 'button', onclick: () => trocarAba(a)}, nome);
    if(a !== 'locais') b.append(contagemAba[a] = el('span', {className: 'inventario-n'}));
    b.dataset.aba = a;
    return [a, b];
  }));
  function desenhar(){
    const info = AREAS[area] || AREAS.geral;
    if(doc){
      opcoes(FL.local, 'Todos os locais', doc.locais.map(l => [l.id, l.nome]));
      const cats = area === 'ti' ? Object.keys(doc.tipos_ti) : area === 'pc' ? doc.categorias_pc : doc.categorias;
      opcoes(FL.categoria, area === 'ti' || area === 'pc' ? 'Todos os tipos' : 'Todas as categorias', cats.map(c => [c, c]));
      for(const [a, e] of Object.entries(contagemAba)) e.textContent = doc.itens.filter(i => areaDe(i) === a).length;
    }
    sub.textContent = info.sub;
    novoBotao.replaceChildren(ic('i-plus'), info.novo);
    rotuloCat.textContent = info.cat;
    FL.busca.placeholder = info.busca;
    desenharKpis(); desenharLista(); desenharLocais(); desenharFicha();
  }
  opcoes(FL.situacao, 'Todos os status', Object.entries(SITS));
  const filtros = el('div', {className: 'inventario-filtros'});
  const maisFiltros = attr(botao('', () => {filtros.classList.toggle('aberto'); maisFiltros.setAttribute('aria-expanded', filtros.classList.contains('aberto'))}, 'icon inventario-filtrar', 'i-filtro'), {'aria-label': 'Filtros', 'aria-expanded': 'false'});
  filtros.append(
    campo('Buscar', FL.busca, 'inventario-busca'), maisFiltros, campo('Local', FL.local), el('label', {className: 'f'}, rotuloCat, FL.categoria), campo('Status', FL.situacao),
    el('div', {className: 'f inventario-valor'}, el('span', {textContent: 'Valor pago (R$)'}), el('div', {className: 'inventario-faixa'}, FL.min, FL.max)),
    botao('Limpar filtros', limpar, 'ghost'));
  const painel = el('div', {className: 'inventario-painel'}, kpis, filtros, cont, lista);
  function trocarAba(nova){
    if(nova !== area) for(const c of Object.values(FL)) c.value = '';   // filtro de uma aba não vale na outra
    area = nova;
    animar();
    const emLocais = area === 'locais';
    painel.hidden = emLocais; locais.hidden = !emLocais; acoesTopo.hidden = emLocais;
    for(const [a, b] of Object.entries(abas)) b.setAttribute('aria-pressed', a === area);
    desenhar();
  }

  const main = document.querySelector('main');
  const naTela = () => main.dataset.view === 'inventario';
  const simbolo = (id, ...formas) => {const s = svg('symbol', {id, viewBox: '0 0 24 24'}); s.append(...formas); return s};
  const defs = document.querySelector('svg symbol').parentNode;
  defs.append(simbolo('i-inventario',
    svg('path', {d: 'M3 9.5V5a2 2 0 0 1 2-2h4.5l11 11a2 2 0 0 1 0 2.8l-3.7 3.7a2 2 0 0 1-2.8 0Z'}),
    svg('circle', {cx: 7.5, cy: 7.5, r: 1.6})));
  for(const [id, d] of [['i-x', 'M6 6l12 12M18 6 6 18'], ['i-plus', 'M12 5v14M5 12h14'], ['i-mais-pontos', 'M5 12a1.2 1.2 0 1 0 .01 0M12 12a1.2 1.2 0 1 0 .01 0M19 12a1.2 1.2 0 1 0 .01 0'], ['i-filtro', 'M3 5h18l-7 8v6l-4-2v-4z']])
    if(!document.getElementById(id)) defs.append(simbolo(id, svg('path', {d})));

  const nav = el('button', {type: 'button', className: 'nav'}, ic('i-inventario'), el('span', {textContent: 'Inventário'}));
  nav.dataset.view = nav.dataset.local = 'inventario';
  nav.dataset.tip = 'Inventário';
  nav.setAttribute('aria-label', 'Inventário');
  document.querySelector('.nav[data-view="presets"]').before(nav);

  const secao = el('section', {className: 'board modulo-tela', id: 'inventarioboard'},
    el('div', {className: 'inventario'},
      el('div', {className: 'inventario-topo'},
        el('div', {}, el('h2', {textContent: 'Inventário'}), sub),
        acoesTopo),
      el('div', {className: 'inventario-abas'}, ...Object.values(abas)),
      painel, locais),
    scrim, ficha, dlgItem.d, dlgMover.d, dlgPergunta.d, dlgPeca.d, dlgSeparar.d, dlgEtq.d, dlgFoto);
  secao.setAttribute('aria-label', 'Inventário');
  document.getElementById('planboard').before(secao);
  document.addEventListener('keydown', e => {
    if(e.key === 'Escape' && aberto && naTela() && !secao.querySelector('dialog[open]') && !document.querySelector('.modal:not([hidden])')) fecharFicha();
  });

  window.NestLocal.views.inventario = {
    open: () => {animar(); desenhar(); return carregar()},
    rev: () => doc ? doc.rev : null,
    refresh: () => naTela() ? carregar() : undefined,   // o presence chama quando o rev do arquivo muda
  };
  trocarAba('geral');
  if(window.location.hash.startsWith('#i=')) abrirDoLink();
  else if(naTela()) carregar();
})();
