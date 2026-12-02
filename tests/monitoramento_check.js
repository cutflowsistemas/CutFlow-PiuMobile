const {JSDOM}=require('jsdom'),fs=require('fs'),path=require('path');
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/monitoramento_check.js
// A tela do Monitoramento sozinha, com o servidor fingido: cada pedido fica pendurado até o teste responder.
const REPO=path.resolve(__dirname,'..'),PASTA=path.join(REPO,'local','monitoramento');
const FONTE=fs.readFileSync(path.join(PASTA,'monitoramento.js'),'utf8');
const EXEMPLO=JSON.parse(fs.readFileSync(path.join(PASTA,'contrato.json'),'utf8')).ao_vivo;
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
const dorme=ms=>new Promise(r=>setTimeout(r,ms));
async function ate(f,ms=6000){for(let t0=Date.now();Date.now()-t0<ms;await dorme(25))try{if(f())return true}catch(e){}return false}
const copia=o=>JSON.parse(JSON.stringify(o));
const XSS='<img src=x onerror="window.invadiu=1">';

function resposta(seq,mudar={}){
  const r=copia(EXEMPLO),a=r.amostras[0];
  r.seq=seq;r.agora=1796122800000+seq*1000;r.prox_ms=250;
  r.amostras=[Object.assign(a,{s:seq,t:r.agora-100},mudar.amostra||{})];
  if(mudar.amostras)r.amostras=mudar.amostras;
  Object.assign(r,mudar.topo||{});Object.assign(r.estado,mudar.estado||{});
  return r;
}

function montar(eu={papel:'maquina',admin:true}){
  const dom=new JSDOM('<!doctype html><html><body><svg><defs><symbol id="i-box"></symbol></defs></svg>'
    +'<nav><button class="nav" data-view="presets">Presets</button></nav><main data-view="produtos"><section id="planboard"></section></main></body></html>',
    {runScripts:'outside-only',pretendToBeVisual:true,url:'http://127.0.0.1/'});
  const w=dom.window,pedidos=[];
  let visivel='visible';
  Object.defineProperty(w.document,'visibilityState',{get:()=>visivel,configurable:true});
  w.NestLocal={views:{}};
  const chamadas=[],avisos=[],sons=[],baixados=[];
  w.api=(u,corpo)=>{
    if(u==='/api/eu')return Promise.resolve(eu);
    return new Promise((res,rej)=>chamadas.push({url:u,corpo,responde:res,recusa(status,msg){rej(Object.assign(new w.Error(msg),{status}))}}));
  };
  w.toast=(m,tipo)=>avisos.push([m,tipo]);
  w.AudioContext=class{constructor(){this.currentTime=0;this.destination={}}resume(){return Promise.resolve()}
    createOscillator(){return{frequency:{value:0},connect(){},start(){sons.push(1)},stop(){}}}
    createGain(){return{gain:{setValueAtTime(){},exponentialRampToValueAtTime(){}},connect(){}}}};
  w.URL.createObjectURL=b=>{baixados.push(b);return'blob:teste'};
  w.URL.revokeObjectURL=()=>{};
  const nomes=[];
  w.HTMLAnchorElement.prototype.click=function(){nomes.push(this.download)};
  w.matchMedia=q=>({matches:false,media:q,addEventListener(){},removeEventListener(){}});
  w.fetch=(url,opt={})=>new Promise((res,rej)=>{
    const p={url,signal:opt.signal,aberto:true,
      responde(corpo,status=200){p.aberto=false;res({ok:status<400,status,json:async()=>corpo,text:async()=>typeof corpo==='string'?corpo:JSON.stringify(corpo)})},
      falha(){p.aberto=false;rej(new w.Error('rede caiu'))}};
    if(opt.signal)opt.signal.addEventListener('abort',()=>{p.aberto=false;p.abortado=true;rej(Object.assign(new w.Error('abortado'),{name:'AbortError'}))});
    pedidos.push(p);
  });
  w.eval(FONTE);
  const d=w.document,tela={w,d,pedidos,chamadas,avisos,sons,baixados,nomes,
    async chamada(n){await ate(()=>chamadas.length>=n);return chamadas[n-1]},
    $:s=>d.querySelector('#monitoramentoboard '+s),
    texto:s=>(tela.$(s)||{}).textContent||'',
    selo:()=>tela.texto('.monitoramento-selo'),
    abrir(){w.NestLocal.views.monitoramento.open();d.querySelector('main').dataset.view='monitoramento'},   // a mesma ordem do showView
    visibilidade(v){visivel=v;d.dispatchEvent(new w.Event('visibilitychange'))},
    async proximo(n){await ate(()=>pedidos.length>=n);return pedidos[n-1]},
    fim(){d.querySelector('main').dataset.view='produtos';w.close()}};
  return tela;
}

async function botao(){
  for(const[eu,aparece]of[[{papel:'maquina',admin:true},true],[{papel:'completo',admin:true},true],[{papel:'completo',admin:false},false],[{papel:'operador',admin:false},false]]){
    const t=montar(eu);await dorme(50);
    const b=t.d.querySelector('.nav[data-view="monitoramento"]');
    ok(!!b===aparece,'botão no menu para '+eu.papel+(eu.admin?' administrador':'')+': '+(aparece?'aparece':'não aparece'));
    if(aparece)ok(b.nextElementSibling.dataset.view==='presets'&&b.dataset.local==='monitoramento','botão antes de Presets, marcado como módulo local');
    ok(!!t.w.NestLocal.views.monitoramento&&t.w.NestLocal.views.monitoramento.rev()===null,'tela registrada sem rev');
    ok(!!t.d.querySelector('#monitoramentoboard.board.modulo-tela')&&!!t.d.getElementById('i-monitoramento'),'seção modulo-tela e símbolo do ícone');
    ok(t.pedidos.length===0,'nada é pedido antes de abrir a tela');
    t.fim();
  }
}

async function aoVivo(){
  const t=montar();t.abrir();
  const p1=await t.proximo(1);
  ok(p1.url==='/api/local/monitoramento/ao-vivo/0','primeiro pedido traz o buffer inteiro: '+p1.url);
  await dorme(700);
  ok(t.pedidos.length===1,'não empilha pedidos enquanto um está no ar');
  p1.responde(resposta(501,{estado:{maquina:Object.assign(copia(EXEMPLO.estado.maquina),{nome:XSS})}}));
  ok(await ate(()=>t.texto('.monitoramento-nota')==='92'),'nota na tela: '+t.texto('.monitoramento-nota'));
  ok(t.texto('.monitoramento-titulo')===EXEMPLO.estado.saude.titulo,'título da saúde');
  ok(t.texto('.monitoramento-maquina').includes(XSS)&&!t.$('img')&&!t.w.invadiu,'nome da máquina entra como texto, sem virar HTML');
  ok(t.texto('[data-cartao="cpu"] .monitoramento-valor')==='13','processador no cartão: '+t.texto('[data-cartao="cpu"] .monitoramento-valor'));
  ok(t.texto('[data-cartao="memoria"] .monitoramento-valor')==='7,6'&&t.texto('[data-cartao="memoria"] .monitoramento-unidade')==='de 15,8 GB','memória em GB como o Gerenciador de Tarefas: '+t.texto('[data-cartao="memoria"]'));
  ok(t.texto('[data-cartao="rede"] .monitoramento-valor')==='0,96','rede em Mbps: '+t.texto('[data-cartao="rede"] .monitoramento-valor'));
  ok(t.texto('[data-cartao="usuarios"] .monitoramento-valor')==='3','telas abertas quando houver contagem');
  ok(t.d.querySelectorAll('.monitoramento-nucleo').length===2,'uma barra por thread');
  ok(t.texto('[data-cartao="disco"] .monitoramento-sub')==='dados 2,0 GB · backups 668 MB','pastas em GB e MB: '+t.texto('[data-cartao="disco"] .monitoramento-sub'));
  ok(t.texto('.monitoramento-motor').includes('MDF · 18 mm')&&t.texto('.monitoramento-motor').includes('3 chapas'),'motor mostra o grupo e as chapas até agora');
  ok(t.texto('.monitoramento-fila').includes('1 rodando de 2')&&t.texto('.monitoramento-fila').includes('1 na fila de 6'),'fila com os limites reais: '+t.texto('.monitoramento-fila'));
  ok(t.selo().startsWith('Ao vivo'),'selo ao vivo: '+t.selo());
  const p2=await t.proximo(2);
  ok(p2&&p2.url.endsWith('/ao-vivo/501'),'pede só o que veio depois: '+(p2&&p2.url));

  // 3 s sem resposta: desiste, avisa e mantém os números
  p2.responde(resposta(501,{amostras:[],estado:{pastas:{dados_bytes:5120,backups_bytes:0}}}));
  ok(await ate(()=>t.texto('[data-cartao="disco"] .monitoramento-sub')==='dados 5 KB · backups 0 KB'),'pasta pequena em KB, não 0,0 MB: '+t.texto('[data-cartao="disco"] .monitoramento-sub'));
  const lento=await t.proximo(3);
  const antes=t.texto('[data-cartao="cpu"] .monitoramento-valor'),t0=Date.now();
  ok(await ate(()=>lento.abortado,5000),'desiste do pedido em 3 s');
  const levou=Date.now()-t0;
  ok(levou>2500&&levou<4000,'o limite é de 3 s ('+levou+' ms)');
  ok(await ate(()=>/^Sem conexão há \d+ s$/.test(t.selo()),2000),'selo de sem conexão: '+t.selo());
  ok(t.d.getElementById('monitoramentoboard').classList.contains('monitoramento-parado'),'números marcados como parados');
  ok(t.texto('[data-cartao="cpu"] .monitoramento-valor')===antes,'sem resposta os números não mudam');

  const p3=await t.proximo(4);
  p3.responde(resposta(502,{amostra:{cpu:null}}));
  ok(await ate(()=>t.texto('[data-cartao="cpu"] .monitoramento-valor')==='—'),'leitura ausente vira "—", nunca zero');
  ok(t.$('[data-cartao="cpu"]').title.length>10,'com o motivo no title');
  ok(!t.d.getElementById('monitoramentoboard').classList.contains('monitoramento-parado')&&t.selo().startsWith('Ao vivo'),'volta ao vivo');

  // servidor reiniciou: outra vida, começa do zero
  const p4=await t.proximo(5);
  p4.responde(resposta(3,{topo:{vida:'outravida0001'}}));
  const p5=await t.proximo(6);
  ok(p5&&p5.url.endsWith('/ao-vivo/0'),'vida nova: pede tudo de novo: '+(p5&&p5.url));
  const base=resposta(4).amostras[0];
  const serie=[0,1,2,8,9].map(i=>Object.assign(copia(base),{s:i+1,t:1796122800000+i*1000,cpu:10+i}));
  p5.responde(resposta(10,{topo:{vida:'outravida0001',agora:1796122809100},amostras:serie}));
  ok(await ate(()=>t.texto('[data-cartao="cpu"] .monitoramento-valor')==='19'),'buffer novo desenhado');
  const linha=t.$('.monitoramento-linha-cpu').getAttribute('d');
  ok((linha.match(/M/g)||[]).length===2,'falta de dado abre a linha do gráfico: '+linha);
  ok(t.texto('.monitoramento-pico')==='19%'&&t.texto('.monitoramento-media')==='14%','pico e média do que está na tela: '+t.texto('.monitoramento-pico')+' '+t.texto('.monitoramento-media'));

  // pausar
  const p6=await t.proximo(7);
  t.$('.monitoramento-pausa').click();
  ok(await ate(()=>t.selo()==='Pausado')&&t.$('.monitoramento-pausa').textContent==='Retomar','pausar: selo e botão');
  ok(p6.abortado===true,'pausar solta o pedido que estava no ar');
  const n=t.pedidos.length;await dorme(900);
  ok(t.pedidos.length===n&&t.selo()==='Pausado','pausado não pede nada');
  t.$('.monitoramento-pausa').click();
  const p7=await t.proximo(n+1);
  ok(p7&&p7.url.endsWith('/ao-vivo/10'),'retomar busca o que faltou: '+(p7&&p7.url));

  // aba escondida
  p7.responde(resposta(11,{topo:{vida:'outravida0001'}}));await dorme(30);
  t.visibilidade('hidden');
  const m=t.pedidos.length;await dorme(900);
  ok(t.pedidos.length===m,'aba escondida não pede');
  t.visibilidade('visible');
  const p8=await t.proximo(m+1);
  ok(p8&&p8.url.endsWith('/ao-vivo/11'),'ao voltar pede a partir da última amostra: '+(p8&&p8.url));

  // atraso medido: a última amostra tem 5 s no relógio do servidor
  const velha=resposta(12,{topo:{vida:'outravida0001'}});velha.amostras[0].t=velha.agora-5000;
  p8.responde(velha);
  ok(await ate(()=>/^Atrasado · [56] s$/.test(t.selo()),2000),'selo de atraso: '+t.selo());

  // saiu da tela: para de pedir
  const p9=await t.proximo(m+2);
  t.d.querySelector('main').dataset.view='produtos';
  p9.responde(resposta(13,{topo:{vida:'outravida0001'}}));
  const q=t.pedidos.length;await dorme(900);
  ok(t.pedidos.length===q,'fora da tela não pede');
  t.fim();
}

async function recusas(){
  const t=montar({papel:'completo',admin:false});t.abrir();
  (await t.proximo(1)).responde('Só o administrador vê o monitoramento.',403);
  ok(await ate(()=>t.texto('.monitoramento-aviso').includes('Só o administrador')),'403 mostra a mensagem');
  await dorme(900);
  ok(t.pedidos.length===1,'403 para de pedir');
  t.fim();

  const u=montar();u.abrir();
  (await u.proximo(1)).responde('O monitoramento ainda não começou a coletar.',503);
  ok(await ate(()=>u.texto('.monitoramento-aviso').includes('ainda não começou')),'503 mostra a mensagem');
  const p=await u.proximo(2);
  ok(!!p,'503 tenta de novo');
  p.responde(resposta(1));
  ok(await ate(()=>u.texto('.monitoramento-aviso')===''&&u.texto('.monitoramento-nota')==='92'),'com a resposta o aviso some');
  u.fim();
}

async function blocosDosPedidos(){
  const t=montar();t.abrir();
  const e=copia(EXEMPLO.estado);
  e.sessoes.lista[0].modulo=XSS;e.eventos[0].texto=XSS+' Encaixe iniciado';
  (await t.proximo(1)).responde(resposta(1,{estado:e}));
  ok(await ate(()=>t.$('.monitoramento-rota')),'blocos dos pedidos na tela');
  const linhas=s=>[...t.d.querySelectorAll('#monitoramentoboard '+s)];
  const caminho=t.texto('.monitoramento-caminho');
  for(const parte of['Chão de fábrica','1 tela','perda 3,1%','3,4 req/s','2 ao mesmo tempo','p95 412 ms','último: 2,8 s','sem pedidos'])
    ok(caminho.includes(parte),'caminho mostra "'+parte+'"');
  ok(t.$('[data-etapa="store"]').dataset.nivel==='atencao'&&t.$('[data-etapa="dwg"]').dataset.nivel==='ok','gravação acima do limite fica amarela; conversor não é julgado');
  ok(t.$('[data-grupo="operador"]').dataset.nivel==='atencao','grupo com perda acima de 2% fica amarelo');
  const rotas=linhas('.monitoramento-rota');
  ok(rotas.length===2&&rotas[0].textContent.includes('POST /api/store')&&rotas[0].textContent.includes('412 ms')&&rotas[0].textContent.includes('6,2'),'rota mais lenta primeiro: '+rotas[0].textContent);
  ok(rotas[0].dataset.nivel==='atencao'&&rotas[1].textContent.includes('poucos dados')&&rotas[1].dataset.nivel==='neutro','rota com poucos pedidos não ganha p95');
  const celulas=linhas('.monitoramento-celula');
  ok(celulas.length===168,'mapa com 7 dias × 24 horas: '+celulas.length);
  ok(celulas[24+7].title==='ter 07h · 540 ms'&&celulas[24+7].dataset.faixa==='5','hora pior: '+celulas[24+7].title+' faixa '+celulas[24+7].dataset.faixa);
  ok(celulas[24+8].dataset.faixa==='1'&&celulas[24+2].title==='ter 02h · sem dados'&&celulas[24+2].dataset.faixa==='','hora rápida e hora sem dados');
  ok(t.texto('.monitoramento-pior').includes('ter 07h–08h · 540 ms')&&t.texto('.monitoramento-melhor').includes('seg 18h–19h · 30 ms'),'pior e mais calmo');
  ok(t.texto('.monitoramento-agora')==='3'&&t.texto('.monitoramento-picohoje')==='5','usuários agora e pico');
  const curva=t.$('.monitoramento-curva-linha').getAttribute('d');   // 7 h com 2 telas, 8 h com 5: um degrau por hora
  ok(curva==='M175.0 65.2L200.0 65.2L200.0 4.0L225.0 4.0','curva em degraus, visível já com uma hora: '+curva);
  ok(t.texto('.monitoramento-papeis').replace(/\s+/g,'').includes('Chãodefábrica1')&&t.texto('.monitoramento-papeis').includes('Ociosos'),'contagem por papel: '+t.texto('.monitoramento-papeis'));
  const sess=linhas('.monitoramento-sessao');
  ok(sess.length===2&&sess[1].textContent.includes('tablet Android')&&sess[1].textContent.includes('192.0.2.52')&&sess[1].textContent.includes('Produção'),'sessões com aparelho, IP e módulo');
  ok(sess[1].textContent.includes('sem sinal há 34 s')&&sess[1].textContent.includes('perda 3,1%')&&sess[1].textContent.includes('ocioso')&&sess[1].textContent.includes('—'),'sinal, ociosidade e latência indisponível: '+sess[1].textContent);
  ok(sess[0].textContent.includes(XSS)&&!t.$('img'),'módulo malicioso entra como texto');
  ok(t.texto('[data-cartao="usuarios"] .monitoramento-selinho')==='pico 5'&&t.texto('[data-cartao="usuarios"] .monitoramento-sub').includes('chão 1'),'cartão de usuários com pico e papéis');
  const ev=linhas('.monitoramento-evento');
  ok(ev.length===1&&ev[0].textContent.includes('MOTOR')&&ev[0].textContent.includes(XSS)&&!t.$('img'),'registro ao vivo, texto escapado');
  ok(t.texto('.monitoramento-hoje')==='1 evento hoje','total do dia: '+t.texto('.monitoramento-hoje'));
  const seg=t.texto('.monitoramento-seguranca');
  for(const parte of['12','192.0.2.77','bloqueado até','Senha errada','porta 8080','sem domínio próprio'])ok(seg.includes(parte),'segurança mostra "'+parte+'"');
  const erros=linhas('.monitoramento-erro');
  ok(erros.length===1&&erros[0].textContent.includes('2×')&&erros[0].textContent.includes('POST /api/store respondeu 500'),'erros agrupados: '+(erros[0]||{}).textContent);

  // evento novo entra em cima e o antigo continua o mesmo elemento
  const antigo=ev[0],e2=copia(e);
  e2.eventos=[{id:2,t:1796122900000,tipo:'erro',texto:'GET /api/eu perdeu a conexão'},e.eventos[0]];e2.eventos_hoje=2;
  e2.erros=[];e2.sessoes.lista=[];
  (await t.proximo(2)).responde(resposta(2,{estado:e2}));
  ok(await ate(()=>linhas('.monitoramento-evento').length===2),'registro com dois eventos');
  ok(linhas('.monitoramento-evento')[1]===antigo&&linhas('.monitoramento-evento')[0].textContent.includes('ERRO'),'o evento novo entra em cima sem recriar o antigo');
  ok(t.texto('.monitoramento-erros').includes('Nenhum erro')&&t.texto('.monitoramento-sessoes').includes('Nenhuma tela'),'estados vazios');
  e2.calor.melhor=copia(e2.calor.pior);
  (await t.proximo(3)).responde(resposta(3,{estado:e2}));
  ok(await ate(()=>t.texto('.monitoramento-melhor')==='Mais calmo: precisa de mais de uma hora medida'),'com uma hora só, não repete a mesma como pior e mais calma: '+t.texto('.monitoramento-melhor'));
  const celula=celulas[0];

  // sem medidor: cada bloco diz por quê, sem números
  const e3=copia(e2),motivo='Os pedidos não estão sendo medidos.';
  for(const k of['sessoes','rotas','caminho','erros','seguranca','eventos','eventos_hoje','calor']){e3[k]=null;e3.indisponivel[k]=motivo}
  (await t.proximo(4)).responde(resposta(4,{estado:e3,amostra:{telas:null,req:null}}));
  ok(await ate(()=>t.texto('.monitoramento-caminho').includes(motivo)),'caminho indisponível com o motivo');
  for(const s of['.monitoramento-rotas','.monitoramento-calor','.monitoramento-usuarios','.monitoramento-registro','.monitoramento-seguranca','.monitoramento-erros']){
    ok(t.texto(s+' .monitoramento-indisponivel')===motivo&&t.$(s+' .monitoramento-conteudo').hidden,s+' indisponível esconde os números');
  }
  e3.indisponivel={};
  (await t.proximo(5)).responde(resposta(5,{estado:e}));
  ok(await ate(()=>!t.$('.monitoramento-rotas .monitoramento-conteudo').hidden&&t.texto('.monitoramento-rotas .monitoramento-indisponivel')===''),'volta ao normal');
  ok(linhas('.monitoramento-celula')[0]===celula,'o mapa é atualizado no lugar');
  t.fim();
}

const DIA=86400000;
function estadoCheio(){
  const e=copia(EXEMPLO.estado),base=Date.UTC(2026,11,1,12);
  e.disponibilidade.dias=Array.from({length:30},(_,i)=>({data:new Date(base-(29-i)*DIA).toISOString().slice(0,10),
    estado:i===7?'queda':i===19?'reinicio':i===25?'lento':i===3?'desligado':i<2?'sem_dados':'no_ar',eventos:i===7?['fora do ar 14 min']:[]}));
  e.eventos=[];
  return e;
}
const linhasDe=(t,s)=>[...t.d.querySelectorAll('#monitoramentoboard '+s)];

async function blocosDaGravacao(){
  const t=montar();t.abrir();
  const e=estadoCheio();
  (await t.proximo(1)).responde(resposta(1,{estado:e}));
  ok(await ate(()=>t.$('.monitoramento-diaa')),'disponibilidade na tela');
  const dias=linhasDe(t,'.monitoramento-diaa');
  ok(dias.length===30&&dias[7].dataset.estado==='queda'&&dias[7].title==='09/11 · fora do ar 14 min','um dia por barra: '+dias[7].title);
  ok(dias[10].title.endsWith('100% no ar')&&dias[3].dataset.estado==='desligado'&&dias[0].title.endsWith('sem dados'),'no ar, desligado e sem dados');
  const disp=t.texto('.monitoramento-disponibilidade');
  for(const parte of['99,9%','1 · 14 min','7 min','29/11','Parou sem registro de parada.'])ok(disp.includes(parte),'disponibilidade mostra "'+parte+'"');

  const g=t.texto('.monitoramento-gargalos');
  for(const parte of['Aparelho perdendo batimentos','3,1% em 5 min','aba escondida','Confira o sinal','1 pede ação'])ok(g.includes(parte),'gargalo mostra "'+parte+'"');

  ok(t.texto('.monitoramento-alertas-botao').includes('1')&&linhasDe(t,'.monitoramento-alerta').length===1,'contador no topo e um alerta');
  ok(linhasDe(t,'.monitoramento-regra').length===1&&t.$('.monitoramento-chave').getAttribute('aria-pressed')==='true','regra com chave ligada');
  ok(t.texto('.monitoramento-alertas').includes('voltou ao normal'),'histórico de alertas');
  const anuncio=t.$('.monitoramento-anuncio');
  ok(anuncio.getAttribute('aria-live')==='polite','alertas novos são anunciados ao leitor de tela');

  const proc=linhasDe(t,'.monitoramento-processo');
  ok(proc.length===1&&proc[0].textContent.includes('server.py')&&proc[0].textContent.includes('python.exe')&&proc[0].textContent.includes('298 MB')&&proc[0].textContent.includes('estável'),'processo com memória como o Gerenciador: '+proc[0].textContent);
  const hw=t.texto('.monitoramento-hardware');
  for(const parte of['SSD EXEMPLO','saudável','41 °C','8.000 h','na tomada','22 min'])ok(hw.includes(parte),'hardware mostra "'+parte+'"');
  const tr=t.texto('.monitoramento-trafego');
  ok(tr.includes('C:')&&tr.includes('68%')&&t.$('.monitoramento-rede-in').getAttribute('d').startsWith('M'),'tráfego e discos: '+tr);
  ok(tr.includes('Todos os discos')&&tr.includes('fila 0,0'),'leitura, gravação e fila de disco: '+tr);
  const cap=t.texto('.monitoramento-capacidade');
  ok(cap.includes('163 de 240 GB')&&cap.includes('Últimos 30 dias.'),'capacidade');
  const integ=t.texto('.monitoramento-integridade');
  for(const parte of['store.json inteiro','3,2 MB','cópia .bak','186 arquivos','3 de 4','Restauração: nunca registrado','14 cópias'])ok(integ.includes(parte),'integridade mostra "'+parte+'"');
  ok(!t.$('.monitoramento-integridade button'),'sem botão de testar restauração');
  ok(t.$('.monitoramento-integridadebloco .monitoramento-erros'),'erros ficam dentro da integridade');

  // reconhecer
  t.$('.monitoramento-alerta button').click();
  const c1=await t.chamada(1);
  ok(c1.url==='/api/local/monitoramento/alerta/reconhecer'&&c1.corpo.id==='a1'&&c1.corpo.rev===3,'reconhecer manda id e revisão: '+JSON.stringify(c1.corpo));
  const vista=copia(e.alertas);vista.ativos[0].reconhecido=true;c1.responde(vista);
  ok(await ate(()=>t.texto('.monitoramento-alerta button')==='Reconhecido'&&t.$('.monitoramento-alerta button').disabled),'fica reconhecido na hora');
  ok(t.texto('.monitoramento-alertas-botao').includes('0'),'reconhecido sai da contagem');

  // chave da regra, com conflito
  t.$('.monitoramento-chave').click();
  const c2=await t.chamada(2);
  ok(c2.url.endsWith('/regra')&&c2.corpo.id==='cpu'&&c2.corpo.ligada===false&&c2.corpo.rev===3,'chave manda a regra: '+JSON.stringify(c2.corpo));
  c2.recusa(409,'Essa regra foi alterada em outro aparelho.');
  ok(await ate(()=>t.avisos.some(a=>a[0].includes('outro aparelho')&&a[1]==='bad')),'409 avisa');
  ok(t.$('.monitoramento-chave').getAttribute('aria-pressed')==='true','e a chave volta ao que o servidor diz');
  t.$('.monitoramento-chave').click();
  const c3=await t.chamada(3),v3=copia(e.alertas);v3.rev=4;v3.regras[0].ligada=false;c3.responde(v3);
  ok(await ate(()=>t.$('.monitoramento-chave').getAttribute('aria-pressed')==='false'),'chave desligada depois da resposta');

  // limite e duração
  const campo=t.$('.monitoramento-limite-campo');
  ok(campo.value==='85'&&campo.min==='50'&&campo.max==='100','limite com a faixa');
  campo.value='70';campo.dispatchEvent(new t.w.Event('change',{bubbles:true}));
  const c4=await t.chamada(4);
  ok(c4.corpo.limite===70&&c4.corpo.rev===4&&c4.corpo.duracao_s===300,'mudar o limite grava: '+JSON.stringify(c4.corpo));
  c4.responde(v3);
  campo.value='';campo.dispatchEvent(new t.w.Event('change',{bubbles:true}));await dorme(50);
  ok(t.chamadas.length===4,'campo vazio não é enviado');

  // som: desligado até a pessoa ativar, e só toca em alerta novo
  const novo=copia(e);novo.alertas=copia(v3);novo.alertas.regras[0].som=true;
  novo.alertas.ativos=[{id:'b1',regra:'cpu',nivel:'ruim',titulo:'Processador alto',texto:'x',desde:1796122500000,reconhecido:false,sem_leitura:false}];
  (await t.proximo(2)).responde(resposta(2,{estado:novo}));
  ok(await ate(()=>anuncio.textContent.includes('Processador alto')),'anuncia o alerta novo');
  ok(t.sons.length===0,'som desligado por padrão');
  const som=t.$('.monitoramento-som');
  som.click();
  ok(som.getAttribute('aria-pressed')==='true'&&t.w.localStorage.getItem('monitoramento-som')==='1','ativar o som fica guardado neste navegador');
  const depois=copia(novo);depois.alertas.ativos.push(Object.assign({},depois.alertas.ativos[0],{id:'b2'}));
  (await t.proximo(3)).responde(resposta(3,{estado:depois}));
  ok(await ate(()=>t.sons.length===1),'alerta novo com som toca uma vez');
  (await t.proximo(4)).responde(resposta(4,{estado:depois}));await dorme(150);
  ok(t.sons.length===1,'o mesmo alerta não toca de novo');

  // silêncio de 1 h neste navegador; o backup avisa mesmo assim
  const silencio=t.$('.monitoramento-silenciar');
  ok(silencio&&silencio.textContent==='Silenciar por 1 h','botão de silêncio com o som ligado');
  silencio.click();
  const ate1h=Number(t.w.localStorage.getItem('monitoramento-silencio'))-Date.now();
  ok(ate1h>3590000&&ate1h<=3600000&&silencio.textContent.startsWith('Silêncio até ')&&silencio.getAttribute('aria-pressed')==='true','silêncio guardado por 1 h: '+silencio.textContent);
  const calado=copia(depois);calado.alertas.ativos.push(Object.assign({},calado.alertas.ativos[0],{id:'b3'}));
  (await t.proximo(5)).responde(resposta(5,{estado:calado}));
  await ate(()=>linhasDe(t,'.monitoramento-alerta').length===3);await dorme(80);
  ok(t.sons.length===1,'em silêncio o alerta novo não toca');
  const urgente=copia(calado);
  urgente.alertas.regras.push(Object.assign({},urgente.alertas.regras[0],{id:'backup',nome:'Backup',som:true,limite:null,duracao_s:null,min:null,max:null}));
  urgente.alertas.ativos.push(Object.assign({},urgente.alertas.ativos[0],{id:'k1',regra:'backup',titulo:'Backup falhou'}));
  (await t.proximo(6)).responde(resposta(6,{estado:urgente}));
  ok(await ate(()=>t.sons.length===2),'o aviso de backup fura o silêncio');
  silencio.click();
  ok(silencio.textContent==='Silenciar por 1 h'&&!t.w.localStorage.getItem('monitoramento-silencio'),'cancelar o silêncio');
  ok(t.texto('.monitoramento-alertas').includes('backup avisa mesmo em silêncio'),'a tela explica o silêncio');

  // o limite desenhado no gráfico é o da regra
  const limite=copia(urgente);limite.alertas.regras[0].limite=70;
  (await t.proximo(7)).responde(resposta(7,{estado:limite}));
  ok(await ate(()=>t.texto('.monitoramento-limite-nome')==='limite do processador 70%'),'linha de limite segue a regra: '+t.texto('.monitoramento-limite-nome'));
  const alturaDe70=4+(Number(t.$('.monitoramento-grafico svg').getAttribute('viewBox').split(' ')[3])-8)*0.3;
  ok(Math.abs(Number(t.$('.monitoramento-limite').getAttribute('y1'))-alturaDe70)<0.01,'e na altura de 70%: '+t.$('.monitoramento-limite').getAttribute('y1'));

  // arquivo menor que 1 KB aparece em bytes, não como "0 KB"
  const miudo=copia(limite);miudo.integridade.store.bytes=383;
  (await t.proximo(8)).responde(resposta(8,{estado:miudo}));
  ok(await ate(()=>t.texto('.monitoramento-integridade').includes('383 bytes')),'store.json pequeno em bytes: '+t.texto('.monitoramento-integridade').slice(0,80));

  // estados vazios e sem gravação
  const vazio=copia(limite);vazio.gargalos=[];vazio.alertas.ativos=[];vazio.alertas.historico=[];vazio.alertas.aviso='O arquivo das regras de aviso está ilegível.';
  (await t.proximo(9)).responde(resposta(9,{estado:vazio}));
  // o texto de "vazio" existe escondido desde a montagem: o que vale é ele aparecer
  const aparece=s=>{const n=t.$(s+' .monitoramento-vazio');return !!n&&!n.hidden};
  ok(await ate(()=>t.texto('.monitoramento-alertas').includes('ilegível')),'aviso das regras ilegíveis');
  ok(aparece('.monitoramento-gargalos')&&t.texto('.monitoramento-gargalos').includes('Nenhum gargalo agora.'),'sem gargalo');
  ok(aparece('.monitoramento-alertas')&&t.texto('.monitoramento-alertas').includes('Nenhum alerta ativo'),'sem alerta ativo');
  const sem=copia(vazio),motivo='O histórico não está sendo gravado.';
  for(const k of['disponibilidade','gargalos','alertas','capacidade','processos','hardware','integridade']){sem[k]=null;sem.indisponivel[k]=motivo}
  (await t.proximo(10)).responde(resposta(10,{estado:sem}));
  ok(await ate(()=>t.texto('.monitoramento-disponibilidade').includes(motivo)),'sem gravação diz o motivo');
  for(const s of['.monitoramento-disponibilidade','.monitoramento-gargalos','.monitoramento-alertas','.monitoramento-capacidade','.monitoramento-processos','.monitoramento-hardware','.monitoramento-integridade'])
    ok(t.texto(s+' .monitoramento-indisponivel')===motivo&&t.$(s+' .monitoramento-conteudo').hidden,s+' indisponível');
  t.fim();
}

const historicoDe=(periodo,rota)=>({v:1,periodo,passo_s:60,de:1796119200000,ate:1796122800000,pontos:[],lacunas:[],
  rotas:[{metodo:'GET',rota,p95:15,n:40,por_min:0.7,erros:0}],nucleo:{pico:null,media:null}});

async function periodoTrocadoERenovado(){
  const t=montar();let adiante=0;const real=t.w.performance.now.bind(t.w.performance);
  Object.defineProperty(t.w.performance,'now',{value:()=>real()+adiante,configurable:true});
  t.abrir();
  (await t.proximo(1)).responde(resposta(1,{estado:estadoCheio()}));
  await ate(()=>t.$('.monitoramento-rota'));
  const svg=t.$('.monitoramento-grafico svg');svg.getBoundingClientRect=()=>({left:0,width:600});
  t.$('.monitoramento-grafico').dispatchEvent(new t.w.MouseEvent('pointermove',{clientX:600,bubbles:true}));
  ok(!t.$('.monitoramento-balao').hidden,'balão ao passar o mouse');
  const botoes=linhasDe(t,'.monitoramento-periodos button');
  botoes[1].click();botoes[2].click();
  const lenta=await t.chamada(1),nova=await t.chamada(2);
  nova.responde(historicoDe('24h','/api/dia'));
  await ate(()=>t.texto('.monitoramento-rotas').includes('/api/dia'));
  lenta.responde(historicoDe('1h','/api/hora'));await dorme(150);
  ok(t.texto('.monitoramento-rotas').includes('/api/dia')&&botoes[2].getAttribute('aria-pressed')==='true','a resposta atrasada de um período não passa por cima do escolhido');
  ok(t.$('.monitoramento-balao').hidden,'trocar de período apaga o balão');
  adiante=61000;
  const renova=await t.chamada(3);
  ok(renova&&renova.url.endsWith('/historico/24h'),'o período aberto é renovado depois de 1 min');
  renova.recusa(503,'O histórico não está sendo gravado.');await dorme(2300);
  ok(t.chamadas.length===3,'falha na renovação não vira um pedido por segundo: '+t.chamadas.length);
  t.fim();
}

async function periodosEExportar(){
  const t=montar();t.abrir();
  const e=estadoCheio();e.sessoes.lista[0].modulo='=HYPERLINK("x")';
  (await t.proximo(1)).responde(resposta(1,{estado:e}));
  await ate(()=>t.$('.monitoramento-rota'));
  const botoes=linhasDe(t,'.monitoramento-periodos button');
  ok(botoes.every(b=>!b.disabled),'todos os períodos liberados');
  botoes[1].click();
  const c=await t.chamada(1);
  ok(c.url==='/api/local/monitoramento/historico/1h'&&c.corpo===undefined,'pede o histórico de 1 h: '+c.url);
  const agora=1796122800000,ponto=(min,cpu)=>({t:agora-min*60000,cpu:[cpu,cpu+20],mem:[40,45],rede_in:[1000,2000],rede_out:[500,900],disco_le:[0,0],disco_grava:[0,0],telas:2,p50:5,p95:10,p99:20,n:30,erros:0});
  c.responde({v:1,periodo:'1h',passo_s:60,de:agora-3600000,ate:agora,pontos:[ponto(40,10),ponto(39,20),ponto(10,30)],lacunas:[],
    rotas:[{metodo:'GET',rota:'/api/historico-teste',p95:15,n:40,por_min:0.7,erros:0}],nucleo:{pico:50,media:20}});
  ok(await ate(()=>t.texto('.monitoramento-consumo').includes('última hora')),'título diz o período real');
  ok(t.texto('.monitoramento-pico')==='50%'&&t.texto('.monitoramento-media')==='20%','pico e média do período');
  const d=t.$('.monitoramento-linha-cpu').getAttribute('d');
  ok((d.match(/M/g)||[]).length===2&&d.startsWith('M200.0'),'gráfico do período, com o buraco aberto: '+d);
  ok(t.texto('.monitoramento-rotas').includes('/api/historico-teste')&&t.texto('.monitoramento-rotas').includes('última hora'),'rotas do período');
  ok(botoes[1].getAttribute('aria-pressed')==='true'&&botoes[0].getAttribute('aria-pressed')==='false','botão marcado');
  (await t.proximo(2)).responde(resposta(2,{estado:e,amostra:{cpu:99}}));await dorme(150);
  ok(t.texto('.monitoramento-pico')==='50%'&&t.texto('[data-cartao="cpu"] .monitoramento-valor')==='99','o ao vivo segue nos cartões sem trocar o gráfico do período');
  botoes[2].click();
  (await t.chamada(2)).recusa(503,'O histórico não está sendo gravado.');
  ok(await ate(()=>t.avisos.some(a=>a[0].includes('não está sendo gravado'))),'erro do histórico avisa');
  botoes[0].click();
  (await t.proximo(3)).responde(resposta(3,{estado:e}));
  ok(await ate(()=>t.texto('.monitoramento-consumo').includes('15 minutos')&&t.texto('.monitoramento-rotas').includes('/api/store')),'voltar para 15 min usa o ao vivo');

  t.$('.monitoramento-exportar').click();
  ok(t.baixados.length===1&&/^monitoramento-.*\.csv$/.test(t.nomes[0]),'baixa um CSV: '+t.nomes[0]);
  const csv=await new Promise(r=>{const f=new t.w.FileReader();f.onload=()=>r(f.result);f.readAsText(t.baixados[0])});
  for(const parte of['Seção;Item;Valor','Saúde;Nota;92','PC-EXEMPLO','/api/store','192.0.2.21'])ok(csv.includes(parte),'CSV traz "'+parte+'"');
  ok(!/;=HYPERLINK/.test(csv)&&csv.includes("'=HYPERLINK"),'texto que começa com = não vira fórmula');
  t.fim();
}

(async()=>{
  try{await botao();await aoVivo();await recusas();await blocosDosPedidos();await blocosDaGravacao();await periodoTrocadoERenovado();await periodosEExportar()}catch(e){console.log('FAIL erro: '+e.stack);process.exitCode=1}
})();
