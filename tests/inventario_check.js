const {JSDOM}=require('jsdom'),fs=require('fs'),path=require('path');
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/inventario_check.js
// A tela do Inventário com o servidor fingido, mais a conferência do QR da etiqueta contra a norma.
const PASTA=path.resolve(__dirname,'..','local','inventario');
const QR=fs.readFileSync(path.join(PASTA,'inventario_qr.js'),'utf8');
const FONTE=fs.readFileSync(path.join(PASTA,'inventario.js'),'utf8');
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
const igual=(a,b,m)=>ok(JSON.stringify(a)===JSON.stringify(b),m+(JSON.stringify(a)===JSON.stringify(b)?'':' | veio '+JSON.stringify(a)));
const dorme=ms=>new Promise(r=>setTimeout(r,ms));
async function ate(f,ms=4000){for(let t0=Date.now();Date.now()-t0<ms;await dorme(10))try{if(f())return true}catch(e){}return false}
const copia=o=>JSON.parse(JSON.stringify(o));
const XSS='<img src=x onerror="window.invadiu=1">';

/* ---------- QR: leitor escrito aqui, só com o que a norma manda (sem usar nada do gerador) ---------- */
const FORMATOS_M=['101010000010010','101000100100101','101111001111100','101101101001011','100010111111001','100000011001110','100111110010111','100101010100000'];
const MASCARAS=[(x,y)=>(x+y)%2===0,(x,y)=>y%2===0,(x,y)=>x%3===0,(x,y)=>(x+y)%3===0,(x,y)=>(Math.floor(x/3)+Math.floor(y/2))%2===0,
  (x,y)=>x*y%2+x*y%3===0,(x,y)=>(x*y%2+x*y%3)%2===0,(x,y)=>((x+y)%2+x*y%3)%2===0];
const EXP=[],LOG=[];for(let i=0,v=1;i<255;i++){EXP[i]=v;LOG[v]=i;v<<=1;if(v&256)v^=0x11d}
const mul=(a,b)=>a&&b?EXP[(LOG[a]+LOG[b])%255]:0;
function reservado(x,y){
  if(x<9&&y<9)return true; if(x>=21&&y<9)return true; if(x<9&&y>=21)return true;   // localizadores, separadores e formato
  if(x===6||y===6)return true;                                                     // réguas
  return x>=20&&x<=24&&y>=20&&y<=24;                                               // alinhamento da versão 3
}
function lerQR(m){
  const bit=(x,y)=>m[y][x]?1:0;
  const pos=[[8,0],[8,1],[8,2],[8,3],[8,4],[8,5],[8,7],[8,8],[7,8],[5,8],[4,8],[3,8],[2,8],[1,8],[0,8]];
  const formato=pos.map(([x,y])=>bit(x,y)).reverse().join('');
  const outra=[];for(let i=0;i<8;i++)outra.push(bit(28-i,8));for(let i=8;i<15;i++)outra.push(bit(8,29-15+i));
  const mascara=FORMATOS_M.indexOf(formato);
  if(mascara<0||outra.reverse().join('')!==formato)return{erro:'formato '+formato};
  const bits=[];
  for(let d=28,sobe=true;d>0;d-=2,sobe=!sobe){
    if(d===6)d=5;
    for(let n=0;n<29;n++){const y=sobe?28-n:n;for(const x of [d,d-1])if(!reservado(x,y))bits.push(bit(x,y)^(MASCARAS[mascara](x,y)?1:0))}
  }
  const bytes=[];for(let i=0;i+8<=bits.length;i+=8)bytes.push(parseInt(bits.slice(i,i+8).join(''),2));
  const sindromes=[];for(let s=0;s<26;s++)sindromes.push(bytes.reduce((acc,c)=>mul(acc,EXP[s])^c,0));
  const dados=bytes.slice(0,44).map(b=>b.toString(2).padStart(8,'0')).join('');
  const n=parseInt(dados.slice(4,12),2),texto=[];
  for(let i=0;i<n;i++)texto.push(parseInt(dados.slice(12+i*8,20+i*8),2));
  return{total:bytes.length,modo:dados.slice(0,4),sindromes,texto:Buffer.from(texto).toString('utf8')};
}
function testarQR(){
  const w={};new Function('window',QR)(w);
  const gerar=w.InventarioQR;
  // exemplo clássico da norma (1-M, "HELLO WORLD"): 16 palavras de dados e 10 de correção
  igual(gerar.correcao([32,91,11,120,209,114,220,77,67,64,236,17,236,17,236,17],10),[196,35,39,119,235,215,231,226,93,23],'Reed-Solomon do exemplo da norma');
  for(const cod of ['PM-0001','PM-10000','PAT/9.9_X','ABCDEFGHIJKLMNOPQRST','A','http://192.168.0.10:8080/#i=TI-0007','http://255.255.255.255:8080/#i=PC-10000']){
    const m=gerar(cod),r=lerQR(m);
    ok(m.length===29&&m.every(l=>l.length===29),cod+': matriz 29x29');
    ok(!r.erro,cod+': informação de formato válida (nível M, cópias iguais) '+(r.erro||''));
    if(r.erro)continue;
    ok(r.total===70&&r.sindromes.every(s=>s===0),cod+': 44 palavras e correção de erro confere');
    igual([r.modo,r.texto],['0100',cod],cod+': o texto lido é o código');
    const olho=(ox,oy)=>[0,1,2,3,4,5,6].map(y=>[0,1,2,3,4,5,6].map(x=>m[oy+y][ox+x]?'#':'.').join('')).join('|');
    const OLHO='#######|#.....#|#.###.#|#.###.#|#.###.#|#.....#|#######';
    ok(olho(0,0)===OLHO&&olho(22,0)===OLHO&&olho(0,22)===OLHO,cod+': três localizadores');
    ok([8,9,10,11,12,13,14,15,16,17,18,19,20].every(i=>!!m[6][i]===(i%2===0)&&!!m[i][6]===(i%2===0)),cod+': réguas alternadas');
    ok(!!m[21][8]&&!!m[22][22]&&!m[21][22]&&!!m[20][22],cod+': módulo escuro e alinhamento');
  }
  let erro=false;try{gerar('X'.repeat(43))}catch(e){erro=true}
  ok(erro,'texto que não cabe é recusado');
  let cabe42=true;try{gerar('X'.repeat(42))}catch(e){cabe42=false}
  ok(cabe42,'42 bytes cabem (o limite da versão 3)');
}

/* ---------- tela ---------- */
const item=(n,mais={})=>({id:'it'+n,cod:'PM-000'+n,nome:'Item '+n,cat:'Máquina',marca:'Marca',modelo:'Mod'+n,serie:'S'+n,desc:'',local:'loc0',pos:'P',resp:'R',
  cond:'novo',data:'2020-03-12',valor:100000*n,forn:'F',nf:'12',gar:'',sit:'uso',fotos:[],docs:[],hist:[{t:1700000000,texto:'Cadastrado',detalhe:'',por:'Ana'}],_rv:1,...mais});
const SLOTS=[['cpu','Processador','Processador'],['placa','Placa-mãe','Placa-mãe'],['ram1','Memória 1','Memória RAM'],['ram2','Memória 2','Memória RAM'],
  ['video','Placa de vídeo','Placa de vídeo'],['fonte','Fonte','Fonte'],['disco1','Disco principal','HD / SSD'],['disco2','Segundo disco','HD / SSD']].map(([id,nome,tipo])=>({id,nome,tipo}));
const TIPOS={'Monitor':{campos:['tela','conexao'],rede:false},'Impressora':{campos:['tecnologia','conexao'],rede:true},'Memória RAM':{campos:['espec'],rede:false},
  'Placa de vídeo':{campos:['espec'],rede:false},'HD / SSD':{campos:['tecnologia','cap'],rede:false}};
const ROTULOS={tela:'Tamanho da tela',conexao:'Conexão',tecnologia:'Tecnologia',espec:'Especificação',cap:'Capacidade',so:'Sistema operacional',
  programas:'Programas principais',host:'Nome na rede',ip:'IP',mac:'MAC',remoto:'Código de acesso remoto'};
const VISTA={rev:7,proximo:'PM-0004',pode_apagar:true,categorias:['Máquina','Medição','Outro'],
  proximos:{geral:'PM-0004',ti:'TI-0005',pc:'PC-0002'},categorias_pc:['Desktop','Notebook'],tipos_ti:TIPOS,rotulos:ROTULOS,slots:SLOTS,
  locais:[{id:'loc0',nome:'Corte',_rv:0},{id:'loc1',nome:'Pintura',_rv:0}],
  itens:[item(1,{valor:129090,cond:'usado'}),item(2,{local:'loc1',sit:'manut',valor:5000000,cat:'Medição'}),item(3,{sit:'baixado',valor:700})]};

function montar(hash=''){
  const dom=new JSDOM('<!doctype html><html><body><svg><defs><symbol id="i-box"></symbol></defs></svg>'
    +'<nav><button class="nav" data-view="presets">Presets</button></nav><main data-view="produtos"><section id="planboard"></section></main></body></html>',
    {runScripts:'outside-only',pretendToBeVisual:true,url:'http://127.0.0.1/'+hash});
  const w=dom.window,d=w.document,chamadas=[],avisos=[],perguntas=[],baixados=[],impressos=[];
  w.NestLocal={views:{}};
  w.api=(u,corpo)=>new Promise((res,rej)=>chamadas.push({url:u,corpo:corpo&&copia(corpo),responde:v=>res(copia(v)),recusa(status,msg){rej(Object.assign(new w.Error(msg),{status}))}}));
  w.toast=(m,tipo)=>avisos.push([m,tipo]);
  w.ask=(texto,botao,perigo)=>new Promise(res=>perguntas.push({texto,botao,perigo,responde:res}));
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'))};
  w.URL.createObjectURL=b=>{baixados.push(b);return'blob:teste'};w.URL.revokeObjectURL=()=>{};
  w.HTMLAnchorElement.prototype.click=function(){impressos.push(['baixou',this.download])};
  w.print=()=>impressos.push(['imprimiu',d.querySelectorAll('#inventarioprint .inventario-etq').length,(d.getElementById('inventariopagina')||{}).textContent]);
  // com link de etiqueta (#i=...) o programa abre noutra tela e o módulo é que chama o showView; senão já está na tela
  if(hash)w.showView=v=>{d.querySelector('main').dataset.view=v;w.NestLocal.views[v].open()};
  w.eval(QR);w.eval(FONTE);
  if(!hash)d.querySelector('main').dataset.view='inventario';   // como o showView faz antes do open()
  const $=s=>d.querySelector('#inventarioboard '+s),$$=s=>[...d.querySelectorAll('#inventarioboard '+s)];
  const botao=(texto,dentro='')=>$$(dentro+' button').find(b=>b.textContent.trim()===texto&&!b.closest('[hidden]'));
  const escrever=(s,v)=>{const e=$(s);e.value=v;e.dispatchEvent(new w.Event('input',{bubbles:true}))};
  const enviar=s=>$(s).dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  return{w,d,chamadas,avisos,perguntas,baixados,impressos,$,$$,botao,escrever,enviar,
    async chamada(n){await ate(()=>chamadas.length>=n);return chamadas[n-1]},
    codigos:()=>$$('.inventario-tab tbody tr .inventario-cod').map(e=>e.textContent),
    texto:s=>($(s)||{}).textContent||''};
}
async function aberta(vista=VISTA){
  const t=montar();t.w.NestLocal.views.inventario.open();
  (await t.chamada(1)).responde(vista);await ate(()=>t.codigos().length===vista.itens.length||vista.itens.length===0);
  return t;
}

async function testarTela(){
  let t=montar();
  ok(!!t.w.NestLocal.views.inventario&&!!t.d.querySelector('.nav[data-local="inventario"]')&&!!t.d.querySelector('#inventarioboard.board.modulo-tela')&&!!t.d.querySelector('symbol#i-inventario'),'registra tela, botão, seção e ícone');
  ok(t.w.NestLocal.views.inventario.rev()===null,'sem dados, rev é null');
  t.w.NestLocal.views.inventario.open();
  ok(t.texto('.inventario-lista').includes('Carregando'),'mostra Carregando antes da resposta');
  (await t.chamada(1)).recusa(503,'Dados do inventário ilegíveis.');
  await ate(()=>t.texto('.inventario-lista').includes('ilegíveis'));
  ok(t.texto('.inventario-lista').includes('ilegíveis'),'erro do servidor aparece na tela');
  t.botao('Tentar de novo').click();
  (await t.chamada(2)).responde({...VISTA,itens:[]});
  await ate(()=>t.texto('.inventario-lista').includes('Nenhum item cadastrado'));
  ok(t.texto('.inventario-lista').includes('Nenhum item cadastrado'),'estado vazio');

  t=await aberta();
  ok(t.chamadas[0].url==='/api/local/inventario'&&t.chamadas[0].corpo===undefined,'a leitura é um GET');
  ok(t.w.NestLocal.views.inventario.rev()===7,'rev vem dos dados');
  igual(t.codigos(),['PM-0001','PM-0002','PM-0003'],'lista os itens');
  igual(t.$$('.inventario-kpi b').map(e=>e.textContent.replace(/\s/g,' ')),['2','R$ 51.290,90','1','0'],'totais sem os baixados');
  {// celular: ⋯ guarda Exportar e Etiquetas, o botão de filtros mostra o resto, e a lista só anima ao abrir a tela
    const topo=t.$('.inventario-topo .inventario-btns'),mais=t.$('.inventario-mais-btn'),fl=t.$('.inventario-filtros'),fb=t.$('.inventario-filtrar');
    ok(!!mais&&mais.getAttribute('aria-expanded')==='false'&&!topo.classList.contains('aberto'),'⋯ do topo começa fechado');
    ok(!!t.botao('Exportar planilha','.inventario-menu')&&!!t.botao('Imprimir etiquetas','.inventario-menu'),'Exportar e Etiquetas ficam no menu do topo');
    mais.click();ok(topo.classList.contains('aberto')&&mais.getAttribute('aria-expanded')==='true','⋯ abre o menu do topo');
    mais.click();ok(!topo.classList.contains('aberto')&&mais.getAttribute('aria-expanded')==='false','⋯ fecha o menu do topo');
    ok(!!fb&&fb.getAttribute('aria-label')==='Filtros'&&!fl.classList.contains('aberto'),'filtros começam recolhidos');
    fb.click();ok(fl.classList.contains('aberto')&&fb.getAttribute('aria-expanded')==='true','botão abre os filtros');
    fb.click();ok(!fl.classList.contains('aberto')&&fb.getAttribute('aria-expanded')==='false','botão recolhe os filtros');
    ok(t.d.getElementById('inventarioboard').classList.contains('inventario-anima'),'abrir a tela dispara a animação de entrada');
    t.d.getElementById('inventarioboard').classList.remove('inventario-anima');
    t.$$('.inventario-abas button').find(b=>b.dataset.aba==='pc').click();
    ok(t.d.getElementById('inventarioboard').classList.contains('inventario-anima'),'trocar de aba anima de novo');
    t.$$('.inventario-abas button').find(b=>b.dataset.aba==='geral').click();
  }

  const filtro=async(s,v,esperado,msg)=>{t.escrever(s,v);igual(t.codigos(),esperado,msg);t.botao('Limpar filtros').click()};
  await filtro('[name=busca]','mod2',['PM-0002'],'busca por modelo');
  await filtro('[name=busca]','s3',['PM-0003'],'busca por nº de série');
  await filtro('[name=local]','loc1',['PM-0002'],'filtro por local');
  await filtro('[name=categoria]','Medição',['PM-0002'],'filtro por categoria');
  await filtro('[name=situacao]','baixado',['PM-0003'],'filtro por status');
  await filtro('[name=min]','1.290,90',['PM-0001','PM-0002'],'valor mínimo inclui o igual');
  await filtro('[name=max]','1.290,90',['PM-0001','PM-0003'],'valor máximo inclui o igual');
  await filtro('[name=max]','1290.89',['PM-0003'],'ponto com dois dígitos é decimal, não milhar');
  t.escrever('[name=min]','abc');
  ok(t.$('[name=min]').getAttribute('aria-invalid')==='true'&&t.codigos().length===3,'valor que não é número é marcado e ignorado');
  t.escrever('[name=min]','');
  ok(!t.$('[name=min]').hasAttribute('aria-invalid'),'a marca sai ao apagar');
  igual(t.codigos().length,3,'Limpar filtros devolve tudo');

  // cadastro
  t=await aberta();
  t.botao('Cadastrar item').click();
  ok(t.$('.inventario-form').open&&t.$('.inventario-form [name=cod]').value==='PM-0004','abre com o próximo código');
  t.enviar('.inventario-form form');
  ok(t.texto('.inventario-form .inventario-erro').includes('Nome')&&t.chamadas.length===1,'obrigatórios barram antes de enviar');
  t.escrever('.inventario-form [name=nome]','Tupia');t.escrever('.inventario-form [name=cat]','Outro');t.escrever('.inventario-form [name=local]','loc1');
  for(const[ruim]of[['12,345'],['1.2.3'],['-5'],['']]){t.escrever('.inventario-form [name=valor]',ruim);t.enviar('.inventario-form form')}
  ok(t.chamadas.length===1&&t.texto('.inventario-form .inventario-erro').includes('Valor'),'valor mal escrito não é enviado');
  t.escrever('.inventario-form [name=valor]','1.250,90');
  t.enviar('.inventario-form form');t.enviar('.inventario-form form');
  const c=await t.chamada(2);
  ok(t.chamadas.length===2,'dois cliques enviam uma vez só');
  igual([c.url,c.corpo.rev,c.corpo.item.id,c.corpo.item.cod,c.corpo.item.nome,c.corpo.item.valor,c.corpo.item.cond,c.corpo.item.sit,c.corpo.item.local],
    ['/api/local/inventario/salvar',undefined,undefined,'PM-0004','Tupia',125090,'novo','uso','loc1'],'cadastro vai com o valor em centavos');
  c.recusa(409,'Já existe um item com o código PM-0004.');
  const recarga=await t.chamada(3);
  ok(recarga.url==='/api/local/inventario'&&recarga.corpo===undefined,'depois do 409 recarrega os dados');
  recarga.responde(VISTA);
  await ate(()=>t.texto('.inventario-form .inventario-erro').includes('Já existe'));
  ok(t.$('.inventario-form').open&&t.$('.inventario-form [name=nome]').value==='Tupia','recusa mantém o que foi digitado');
  t.enviar('.inventario-form form');
  const novo=item(4,{nome:'Tupia'});
  (await t.chamada(4)).responde({...VISTA,rev:8,itens:[...VISTA.itens,novo],id:'it4'});
  await ate(()=>!t.$('.inventario-form').open);
  ok(!t.$('.inventario-ficha').hidden&&t.texto('.inventario-ficha h2')==='Tupia','depois de salvar abre a ficha do item');

  // atualização de outro aparelho não apaga o que está sendo digitado
  t=await aberta();
  t.botao('Cadastrar item').click();t.escrever('.inventario-form [name=nome]','Meio digitado');t.escrever('[name=busca]','item');
  t.w.NestLocal.views.inventario.refresh();
  (await t.chamada(2)).responde({...VISTA,rev:9});
  await ate(()=>t.w.NestLocal.views.inventario.rev()===9);
  ok(t.$('.inventario-form [name=nome]').value==='Meio digitado'&&t.$('[name=busca]').value==='item','refresh preserva formulário e filtros');

  // ficha, mover, manutenção, baixa, excluir
  t=await aberta();
  t.$$('.inventario-tab tbody tr')[0].click();
  ok(t.texto('.inventario-ficha').includes('PM-0001')&&t.texto('.inventario-ficha').replace(/\s/g,' ').includes('R$ 1.290,90')&&t.texto('.inventario-ficha').includes('12/03/2020'),'ficha mostra código, valor e data');
  ok(!!t.$('.inventario-ficha .inventario-etq svg rect'),'ficha traz a etiqueta com o código desenhado');
  t.botao('Mover de local','.inventario-ficha').click();
  t.escrever('.inventario-mover [name=local]','loc1');t.escrever('.inventario-mover [name=motivo]','layout');
  t.enviar('.inventario-mover form');
  let p=await t.chamada(2);
  igual([p.url,p.corpo],['/api/local/inventario/mover',{rev:7,id:'it1',local:'loc1',pos:'',resp:'R',motivo:'layout'}],'mover manda a revisão vista');
  p.responde({...VISTA,rev:8,id:'it1'});await ate(()=>!t.$('.inventario-mover').open);
  t.escrever('.inventario-ficha [name=status]','aguarda');t.$('.inventario-ficha [name=status]').dispatchEvent(new t.w.Event('change'));
  p=await t.chamada(3);
  igual([p.url,p.corpo.rev,p.corpo.item.id,p.corpo.item.sit,p.corpo.item.valor],['/api/local/inventario/salvar',8,'it1','aguarda',129090],'trocar o status na ficha grava o item');
  p.responde({...VISTA,rev:9,id:'it1'});await ate(()=>t.w.NestLocal.views.inventario.rev()===9);
  t.botao('Dar baixa','.inventario-ficha').click();
  t.enviar('.inventario-pergunta form');
  ok(t.chamadas.length===3,'baixa sem motivo não é enviada');
  t.escrever('.inventario-pergunta [name=resposta]','queimou');t.enviar('.inventario-pergunta form');
  p=await t.chamada(4);
  igual([p.url,p.corpo],['/api/local/inventario/baixa',{rev:9,id:'it1',motivo:'queimou'}],'baixa com motivo');
  p.responde({...VISTA,rev:10,id:'it1'});await ate(()=>!t.$('.inventario-pergunta').open);
  t.botao('Excluir','.inventario-ficha').click();
  ok(t.perguntas.length===1&&t.perguntas[0].perigo===true&&t.perguntas[0].texto.includes('PM-0001'),'excluir pede confirmação de perigo');
  t.perguntas[0].responde(false);await dorme(30);
  ok(t.chamadas.length===4,'cancelar não exclui');
  t.botao('Excluir','.inventario-ficha').click();t.perguntas[1].responde(true);
  p=await t.chamada(5);
  igual([p.url,p.corpo],['/api/local/inventario/excluir',{rev:10,id:'it1'}],'exclui');
  p.responde({...VISTA,rev:11,itens:VISTA.itens.slice(1)});await ate(()=>t.$('.inventario-ficha').hidden);
  ok(t.$('.inventario-ficha').hidden&&t.codigos().length===2,'a ficha do item excluído fecha');

  // quem não pode apagar
  t=await aberta({...VISTA,pode_apagar:false});
  t.$$('.inventario-tab tbody tr')[0].click();
  ok(!t.botao('Dar baixa','.inventario-ficha')&&!t.botao('Excluir','.inventario-ficha')&&!!t.botao('Mover de local','.inventario-ficha'),'sem permissão não há baixa nem excluir');
  t.$$('.inventario-tab tbody tr')[2].click();
  ok(!t.botao('Reativar','.inventario-ficha')&&!t.botao('Mover de local','.inventario-ficha'),'item baixado não se move; reativar é só de quem pode');

  // anexos
  t=await aberta({...VISTA,itens:[item(1,{fotos:[{id:'a0123456789abcdef',nome:'f.jpg',tipo:'jpg',bytes:3}],docs:[{id:'afedcba9876543210',nome:'nota.pdf',tipo:'pdf',bytes:3}]})]});
  t.$$('.inventario-tab tbody tr')[0].click();
  p=await t.chamada(2);
  ok(p.url==='/api/local/inventario/anexo/a0123456789abcdef'&&p.corpo===undefined,'a foto é buscada ao abrir a ficha');
  p.responde({tipo:'jpg',nome:'f.jpg',dados:'/9j/'});
  await ate(()=>t.$('.inventario-fotos img').getAttribute('src'));
  ok(t.$('.inventario-fotos img').getAttribute('src')==='data:image/jpeg;base64,/9j/','foto mostrada');
  t.botao('Baixar','.inventario-ficha').click();
  p=await t.chamada(3);p.responde({tipo:'pdf',nome:'nota.pdf',dados:'JVBERi0='});
  await ate(()=>t.impressos.length===1);
  igual(t.impressos[0],['baixou','nota.pdf'],'documento baixa com o nome dele');
  const campo=t.$('.inventario-ficha input[data-classe="doc"]');
  Object.defineProperty(campo,'files',{value:[new t.w.File(['%PDF-1'],'manual.pdf',{type:'application/pdf'})],configurable:true});
  campo.dispatchEvent(new t.w.Event('change'));
  p=await t.chamada(4);
  igual([p.url,p.corpo],['/api/local/inventario/anexo/enviar',{id:'it1',classe:'doc',nome:'manual.pdf',dados:'JVBERi0x'}],'envia o documento em base64');

  // locais
  t=await aberta();
  t.botao('Locais da fábrica').click();
  igual(t.$$('.inventario-local h3').map(e=>e.textContent),['Corte','Pintura'],'um cartão por local');
  ok(!t.botao('Apagar','.inventario-local'),'local com item não se apaga');
  t.botao('Novo local').click();t.escrever('.inventario-pergunta [name=resposta]','Docas');t.enviar('.inventario-pergunta form');
  p=await t.chamada(2);
  igual([p.url,p.corpo],['/api/local/inventario/local/salvar',{local:{nome:'Docas'}}],'cria local');
  p.responde({...VISTA,rev:8,locais:[...VISTA.locais,{id:'loc9',nome:'Docas',_rv:8}]});
  await ate(()=>t.$$('.inventario-local h3').length===3);
  t.botao('Apagar','.inventario-local').click();t.perguntas[0].responde(true);
  p=await t.chamada(3);
  igual([p.url,p.corpo],['/api/local/inventario/local/apagar',{rev:8,id:'loc9'}],'apaga o local vazio');

  // exportar e imprimir
  t=await aberta({...VISTA,itens:[item(1,{nome:'=HYPERLINK("x")',desc:'a;"b"\nc',valor:129090}),item(2)]});
  t.botao('Exportar planilha').click();
  igual(t.impressos[0],['baixou','inventario.csv'],'baixa a planilha');
  const csv=await new Promise(r=>{const f=new t.w.FileReader();f.onload=()=>r(f.result);f.readAsText(t.baixados[0])});
  const linhas=csv.replace(/^\uFEFF/,'').split('\r\n');
  ok(linhas[0].startsWith('"Código";"Nome";"Categoria"'),'cabeçalho');
  ok(linhas[1].includes('"\'=HYPERLINK(""x"")"'),'célula que viraria fórmula sai como texto');
  ok(linhas[1].includes('"1290,90"')&&linhas[1].includes('"a;""b""\nc"'),'valor sem milhar e texto escapado');
  igual(linhas.filter(Boolean).length,3,'uma linha por item');
  t.escrever('[name=busca]','PM-0002');
  t.botao('Imprimir etiquetas').click();
  ok(t.$('.inventario-etiquetas').open&&t.impressos.length===1,'abre a escolha do tamanho antes de imprimir');
  t.enviar('.inventario-etiquetas form');
  igual(t.impressos[1],['imprimiu',1,'@page{size:100mm 30mm;margin:0}'],'imprime só os filtrados, no tamanho maior');
  t.w.dispatchEvent(new t.w.Event('afterprint'));
  ok(!t.d.getElementById('inventarioprint')&&!t.d.body.classList.contains('inventario-imprimindo'),'limpa depois de imprimir');

  await testarEtiquetas();
  await testarTI();
  await testarComputadores();
  await testarSeparar();
  await testarBusca();
  await testarLinkQR();
  await testarLinkAbre();

  // texto do servidor nunca vira HTML
  t=await aberta({...VISTA,locais:[{id:'loc0',nome:XSS,_rv:0}],itens:[item(1,{nome:XSS,desc:XSS,marca:XSS,hist:[{t:1,texto:XSS,detalhe:XSS,por:XSS}]})]});
  t.$$('.inventario-tab tbody tr')[0].click();t.botao('Locais da fábrica').click();
  ok(!t.d.querySelector('#inventarioboard img[src="x"]')&&t.texto('.inventario-ficha h2')===XSS,'dados entram como texto');
}

/* ---------- etiquetas, TI e computadores ---------- */
const peca=(n,cat,mais={})=>item(n,{id:'ti'+n,cod:'TI-000'+n,area:'ti',cat,nome:cat+' '+n,sit:'novo',qtd:1,valor:10000,resp:'',...mais});
const PC=item(9,{id:'pc1',cod:'PC-0001',area:'pc',cat:'Desktop',nome:'PC do PCP',resp:'Ana',valor:300000,so:'Windows 11',programas:'Promob',host:'PCP-01',ip:'10.0.0.5',mac:'',remoto:''});
const MISTA={...VISTA,itens:[item(1),PC,
  peca(1,'Placa de vídeo',{sit:'uso',pc:'pc1',slot:'video',espec:'8 GB',resp:'Ana'}),
  peca(2,'Placa de vídeo',{espec:'12 GB'}),
  peca(3,'Memória RAM',{qtd:4,espec:'DDR4 8 GB'}),
  peca(4,'Impressora',{sit:'venda',tecnologia:'Térmica',host:'ARGOX',ip:'10.0.0.9',venda:{valor:35000,comprador:'Rui',data:'2026-11-05'}})]};
async function mista(vista=MISTA){
  const t=montar();t.w.NestLocal.views.inventario.open();
  (await t.chamada(1)).responde(vista);await ate(()=>t.w.NestLocal.views.inventario.rev()===vista.rev);
  t.aba=a=>t.$('[data-aba='+a+']').click();
  t.linha=cod=>t.$$('.inventario-tab tbody tr').find(r=>r.querySelector('.inventario-cod').textContent===cod);
  t.limpo=s=>t.texto(s).replace(/\s/g,' ');
  t.mudar=(s,v)=>{t.escrever(s,v);t.$(s).dispatchEvent(new t.w.Event('change'))};
  t.visivel=s=>{const e=t.$(s);return !!e&&!e.closest('[hidden]')};
  return t;
}

async function testarEtiquetas(){
  const t=await mista();
  t.aba('ti');t.linha('TI-0004').click();
  t.botao('Etiqueta','.inventario-ficha').click();
  const textos=()=>t.$('.inventario-previa .inventario-etq').textContent;
  const tamanho=v=>t.mudar('.inventario-etiquetas [name=tamanho]',v);
  for(const parte of ['Piu Mobile · TI','TI-0004','Impressora 4','Marca · Mod4','À venda','S/N S4','Corte','Rede: ARGOX · 10.0.0.9'])
    ok(textos().includes(parte),'etiqueta 100x30 traz '+parte);
  ok(!!t.$('.inventario-previa .inventario-etq svg rect'),'etiqueta traz o QR');
  tamanho('60x30');ok(textos().includes('Impressora 4')&&textos().includes('Marca · Mod4')&&textos().includes('Corte')&&!textos().includes('Piu Mobile'),'60x30');
  tamanho('50x25');ok(textos().includes('Impressora 4')&&textos().includes('Marca · Mod4')&&textos().includes('À venda')&&!textos().includes('Corte'),'50x25 corta o local');
  tamanho('40x25');ok(textos().includes('TI-0004')&&textos().includes('Mod4')&&textos().includes('À venda')&&!textos().includes('Impressora 4'),'40x25 fica com código, modelo e status');
  ok(!t.visivel('.inventario-etiquetas [name=largura]'),'medidas só aparecem em outro tamanho');
  tamanho('outro');
  t.escrever('.inventario-etiquetas [name=largura]','500');t.escrever('.inventario-etiquetas [name=altura]','5');t.escrever('.inventario-etiquetas [name=copias]','3');
  ok(t.visivel('.inventario-etiquetas [name=largura]')&&t.limpo('.inventario-etiquetas').includes('3 etiqueta(s) de 100 x 20 mm'),'medidas fora da faixa são trazidas para dentro');
  t.escrever('.inventario-etiquetas [name=largura]','80');t.escrever('.inventario-etiquetas [name=altura]','28');
  t.enviar('.inventario-etiquetas form');
  igual(t.impressos[0],['imprimiu',3,'@page{size:80mm 28mm;margin:0}'],'imprime as cópias no tamanho escolhido');
  t.w.dispatchEvent(new t.w.Event('afterprint'));
  ok(!t.d.getElementById('inventariopagina'),'a regra de página sai depois');
  t.botao('Etiqueta','.inventario-ficha').click();
  igual([t.$('.inventario-etiquetas [name=tamanho]').value,t.$('.inventario-etiquetas [name=largura]').value,t.$('.inventario-etiquetas [name=altura]').value],['outro','80','28'],'lembra o último tamanho');
}

async function testarTI(){
  let t=await mista();
  igual(t.codigos(),['PM-0001'],'a aba Itens não mostra TI nem computadores');
  igual(t.$$('.inventario-n').map(e=>e.textContent),['1','4','1'],'quantos há em cada aba');
  t.aba('ti');
  igual(t.codigos(),['TI-0001','TI-0002','TI-0003','TI-0004'],'aba TI');
  ok(t.linha('TI-0001').textContent.includes('Em PC-0001')&&t.linha('TI-0003').textContent.includes('DDR4 8 GB'),'mostra onde está instalada e os detalhes');
  igual(t.$$('.inventario-kpi b').map(e=>e.textContent.replace(/\s/g,' ')),['4','R$ 400,00','0','0'],'totais só do TI');
  t.escrever('[name=busca]','arg');igual(t.codigos(),['TI-0004'],'busca pelo nome na rede');
  t.aba('geral');t.aba('ti');igual(t.codigos().length,4,'trocar de aba limpa os filtros');

  t.botao('Cadastrar TI').click();
  igual([t.$('.inventario-form [name=cod]').value,t.$('.inventario-form [name=sit]').value,t.$('.inventario-form [name=qtd]').value],['TI-0005','novo','1'],'cadastro de TI já vem preenchido');
  ok(!t.visivel('.inventario-form [name=tela]')&&!t.visivel('.inventario-form [name=host]'),'sem tipo, sem campos próprios');
  t.mudar('.inventario-form [name=cat]','Monitor');
  ok(t.visivel('.inventario-form [name=tela]')&&!t.visivel('.inventario-form [name=espec]')&&!t.visivel('.inventario-form [name=host]'),'campos do monitor');
  t.mudar('.inventario-form [name=cat]','Impressora');
  ok(t.visivel('.inventario-form [name=host]')&&!t.visivel('.inventario-form [name=tela]'),'impressora tem rede');
  t.escrever('.inventario-form [name=nome]','Argox');t.escrever('.inventario-form [name=local]','loc0');t.escrever('.inventario-form [name=valor]','10');
  t.escrever('.inventario-form [name=qtd]','0');t.enviar('.inventario-form form');
  ok(t.chamadas.length===1&&t.texto('.inventario-form .inventario-erro').includes('Quantidade'),'quantidade zero não é enviada');
  t.escrever('.inventario-form [name=qtd]','2');t.escrever('.inventario-form [name=ip]','10.0.0.7');t.enviar('.inventario-form form');
  let p=await t.chamada(2);
  igual([p.corpo.item.area,p.corpo.item.cat,p.corpo.item.qtd,p.corpo.item.ip,p.corpo.item.valor,p.corpo.rev],['ti','Impressora',2,'10.0.0.7',1000,undefined],'cadastro de TI enviado');

  t=await mista();t.aba('ti');t.linha('TI-0001').click();
  ok(t.$('.inventario-ficha [name=status]').disabled&&!t.botao('Excluir','.inventario-ficha')&&!t.botao('Mover de local','.inventario-ficha')&&!t.botao('Dar baixa','.inventario-ficha'),'peça instalada não muda de status, lugar nem sai');
  ok(t.limpo('.inventario-ficha').includes('PC-0001 · PC do PCP'),'diz em que computador está');
  t.botao('Editar','.inventario-ficha').click();
  ok(t.$('.inventario-form [name=local]').disabled&&t.$('.inventario-form [name=sit]').disabled&&t.$('.inventario-form [name=cat]').disabled,'edição trava o que é do computador');
  t.enviar('.inventario-form form');
  p=await t.chamada(2);
  ok(p.corpo.item.sit===undefined&&p.corpo.item.id==='ti1'&&p.corpo.item.espec==='8 GB','edita sem mandar status');

  t=await mista();t.aba('ti');t.linha('TI-0004').click();
  ok(t.limpo('.inventario-ficha').includes('R$ 350,00')&&t.limpo('.inventario-ficha').includes('05/11/2026'),'ficha mostra a venda');
  t.botao('Marcar como vendido','.inventario-ficha').click();
  igual([t.$('.inventario-peca [name=valor]').value,t.$('.inventario-peca [name=vendida]').value,t.$('.inventario-peca [name=comprador]').value],['350,00','1','Rui'],'venda já preenchida');
  t.enviar('.inventario-peca form');
  p=await t.chamada(2);
  igual([p.url,p.corpo],['/api/local/inventario/venda',{rev:7,id:'ti4',venda:{valor:35000,vendida:true,comprador:'Rui',data:'2026-11-05'}}],'marca como vendido');

  t=await mista();t.aba('ti');t.linha('TI-0002').click();
  t.mudar('.inventario-ficha [name=status]','venda');
  ok(t.$('.inventario-peca').open&&t.chamadas.length===1&&t.$('.inventario-ficha [name=status]').value==='novo','escolher À venda pede os dados antes');
  t.enviar('.inventario-peca form');
  ok(t.chamadas.length===1&&t.texto('.inventario-peca .inventario-erro').includes('valor de venda'),'venda sem valor não vai');
}

async function testarSeparar(){
  let t=await mista();t.aba('ti');t.linha('TI-0002').click();
  ok(!t.botao('Separar','.inventario-ficha'),'uma unidade não se separa');
  t.linha('TI-0003').click();
  t.botao('Separar','.inventario-ficha').click();
  igual([t.$('.inventario-separar [name=qtd]').value,t.$('.inventario-separar [name=sit]').value],['1',''],'separar abre com uma unidade e sem status');
  for(const ruim of ['0','4','x']){t.escrever('.inventario-separar [name=qtd]',ruim);t.enviar('.inventario-separar form')}
  ok(t.chamadas.length===1&&t.texto('.inventario-separar .inventario-erro').includes('de 1 a 3'),'quantidade fora do lote não é enviada');
  t.escrever('.inventario-separar [name=qtd]','2');t.enviar('.inventario-separar form');
  ok(t.chamadas.length===1&&t.texto('.inventario-separar .inventario-erro').includes('status'),'exige o status');
  t.escrever('.inventario-separar [name=sit]','lixo');t.escrever('.inventario-separar [name=motivo]','queimou');t.enviar('.inventario-separar form');
  const p=await t.chamada(2);
  igual([p.url,p.corpo],['/api/local/inventario/separar',{rev:7,id:'ti3',qtd:2,sit:'lixo',motivo:'queimou'}],'separa as unidades');
  const nova=peca(5,'Memória RAM',{qtd:2,sit:'lixo'});
  p.responde({...MISTA,rev:8,itens:[...MISTA.itens,nova],id:'ti5'});
  await ate(()=>!t.$('.inventario-separar').open);
  ok(t.texto('.inventario-ficha').includes('TI-0005'),'abre a ficha das unidades separadas');
}

async function testarBusca(){
  const t=await mista();
  const enter=()=>t.$('[name=busca]').dispatchEvent(new t.w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
  t.escrever('[name=busca]','TI-000');
  ok(t.texto('.inventario-lista').includes('Nada nesta aba')&&!!t.botao('TI (4)','.inventario-lista'),'diz em que aba está o que não há nesta');
  enter();
  ok(t.$('.inventario-ficha').hidden,'Enter com código incompleto não abre nada');
  t.botao('TI (4)','.inventario-lista').click();
  ok(t.codigos().length===4&&t.$('[name=busca]').value==='TI-000','vai para a aba mantendo a busca');
  t.aba('geral');t.escrever('[name=busca]','nada disso');
  ok(t.texto('.inventario-lista').includes('Nada encontrado'),'o que não existe em aba nenhuma continua não encontrado');
  t.escrever('[name=busca]',' pc-0001 ');enter();
  ok(!t.$('.inventario-ficha').hidden&&t.texto('.inventario-ficha h2')==='PC do PCP','ler o código abre a ficha de qualquer aba');
  ok(t.$('[data-aba=pc]').getAttribute('aria-pressed')==='true'&&t.$('[name=busca]').value===''&&t.codigos()[0]==='PC-0001','e leva para a aba do item');
}

async function testarLinkQR(){
  const REDE={on:true,porta:8080,enderecos:['192.168.0.10','10.0.0.4']};
  const t=await mista({...MISTA,rede:REDE});
  const textoQR=()=>{const m=Array.from({length:29},()=>new Array(29).fill(false));
    t.$$('.inventario-previa .inventario-etq svg rect').forEach(q=>{m[+q.getAttribute('y')][+q.getAttribute('x')]=true});
    const r=lerQR(m);return r.erro||r.texto};
  const campoEnd='.inventario-etiquetas [name=endereco]',aviso=()=>t.limpo('.inventario-etiquetas');
  t.aba('ti');t.linha('TI-0004').click();t.botao('Etiqueta','.inventario-ficha').click();
  igual(t.$(campoEnd).value,'http://192.168.0.10:8080','sugere o primeiro IP da rede e a porta');
  igual(textoQR(),'http://192.168.0.10:8080/#i=TI-0004','o QR leva o link que abre o cadastro');
  ok(!aviso().includes('desligado')&&!aviso().includes('Sem endereço'),'endereço bom e rede ligada: sem aviso');
  t.escrever(campoEnd,'');
  igual(textoQR(),'TI-0004','sem endereço o QR leva só o código');
  ok(aviso().includes('Sem endereço'),'avisa que o celular não abre o cadastro');
  t.escrever(campoEnd,'192.168.0.10');
  ok(aviso().includes('Endereço inválido')&&textoQR()==='TI-0004','endereço sem http:// é recusado e o QR volta ao código');
  t.enviar('.inventario-etiquetas form');
  ok(t.impressos.length===0&&t.texto('.inventario-etiquetas .inventario-erro').includes('Endereço inválido'),'não imprime com endereço inválido');
  t.escrever(campoEnd,'http://10.0.0.4:8080/');
  ok(aviso().includes('Endereço inválido'),'barra no fim é recusada');
  t.escrever(campoEnd,'http://servidor-muito-comprido.fabrica.local:8080');
  ok(aviso().includes('grande demais')&&textoQR()==='TI-0004','endereço que não cabe no QR é recusado');
  t.escrever(campoEnd,'http://10.0.0.4:8080');t.enviar('.inventario-etiquetas form');
  ok(t.impressos.length===1,'endereço bom imprime');
  t.w.dispatchEvent(new t.w.Event('afterprint'));
  t.botao('Etiqueta','.inventario-ficha').click();
  igual(t.$(campoEnd).value,'http://10.0.0.4:8080','lembra o endereço digitado');
  t.escrever(campoEnd,'');t.enviar('.inventario-etiquetas form');t.w.dispatchEvent(new t.w.Event('afterprint'));
  t.botao('Etiqueta','.inventario-ficha').click();
  igual(t.$(campoEnd).value,'','lembra também "sem endereço"');
  ok(t.$$('.inventario-ficha .inventario-etq svg rect').length>0,'a prévia da ficha usa o mesmo QR');

  const dom=await mista({...MISTA,rede:{...REDE,on:false,dominio:'https://core.exemplo.com.br'}});
  dom.aba('ti');dom.linha('TI-0004').click();dom.botao('Etiqueta','.inventario-ficha').click();
  igual(dom.$(campoEnd).value,'https://core.exemplo.com.br','o domínio próprio vem antes do IP da rede');
  ok(!dom.limpo('.inventario-etiquetas').includes('desligado'),'com o domínio, rede desligada não gera aviso');
  dom.escrever(campoEnd,'http://192.168.0.10:8080');
  ok(dom.limpo('.inventario-etiquetas').includes('desligado'),'com o IP da rede, o aviso volta');
  // abrir a janela não grava a sugestão: se o domínio passar a existir, ele aparece
  const d1=await mista({...MISTA,rede:REDE});
  d1.aba('ti');d1.linha('TI-0004').click();d1.botao('Etiqueta','.inventario-ficha').click();
  igual(d1.w.localStorage.getItem('inventario-endereco2'),null,'abrir a janela não grava a sugestão');
  d1.escrever('.inventario-etiquetas [name=endereco]','http://10.0.0.9:8080');
  igual(d1.w.localStorage.getItem('inventario-endereco2'),'http://10.0.0.9:8080','digitar grava');
  const off=await mista({...MISTA,rede:{...REDE,on:false}});
  off.aba('ti');off.linha('TI-0004').click();off.botao('Etiqueta','.inventario-ficha').click();
  ok(off.limpo('.inventario-etiquetas').includes('desligado'),'avisa quando o acesso pela rede está desligado');
  const sem=await mista({...MISTA,rede:{on:false,porta:0,enderecos:[]}});
  sem.aba('ti');sem.linha('TI-0004').click();sem.botao('Etiqueta','.inventario-ficha').click();
  igual(sem.$(campoEnd).value,'','sem IP na rede não há sugestão');
}

async function testarLinkAbre(){
  // o módulo pede os dados mais de uma vez e uma espera a outra: responde tudo o que aparecer
  const responder=async t=>{const id=setInterval(()=>t.chamadas.forEach(c=>{if(!c.feita){c.feita=true;c.responde(MISTA)}}),5);t.parar=()=>clearInterval(id)};
  let t=montar('#i=TI-0004');
  await responder(t);
  await ate(()=>t.texto('.inventario-ficha h2')==='Impressora 4');
  ok(t.d.querySelector('main').dataset.view==='inventario','o link muda para a tela do Inventário');
  ok(t.texto('.inventario-ficha h2')==='Impressora 4'&&t.$('[data-aba=ti]').getAttribute('aria-pressed')==='true','abre a ficha, na aba do cadastro');
  igual(t.w.location.hash,'','o endereço volta ao normal (recarregar não reabre)');
  t.w.location.hash='#i=PC-0001';
  await ate(()=>t.texto('.inventario-ficha h2')==='PC do PCP');
  ok(t.texto('.inventario-ficha h2')==='PC do PCP','um segundo link na mesma página também abre');
  t.parar();t=montar('#i=XX-9999');
  await responder(t);
  await ate(()=>t.avisos.length>0);
  ok(t.avisos[0][0].includes('XX-9999')&&t.avisos[0][1]==='bad'&&t.$('.inventario-ficha').hidden,'código que não existe avisa e não abre nada');
  t.parar();t=montar('#outra-coisa');
  ok(t.chamadas.length===0&&t.w.location.hash==='#outra-coisa','outro endereço não é tocado');
}

async function testarComputadores(){
  let t=await mista();t.aba('pc');
  igual(t.codigos(),['PC-0001'],'aba Computadores');
  ok(t.linha('PC-0001').textContent.includes('8 GB')&&t.linha('PC-0001').textContent.includes('PCP-01 · 10.0.0.5'),'configuração e rede na lista');
  t.linha('PC-0001').click();
  const linha=nome=>t.$$('.inventario-peca-linha').find(l=>l.querySelector('b').textContent===nome);
  const clicar=(nome,rotulo)=>[...linha(nome).querySelectorAll('button')].find(b=>b.textContent===rotulo).click();
  igual(t.$$('.inventario-peca-linha').length,8,'as oito posições');
  ok(t.limpo('.inventario-ficha').includes('Máquina R$ 3.000,00 + peças R$ 100,00'),'valor da máquina e das peças');

  clicar('Placa de vídeo','Substituir');
  igual([...t.$('.inventario-peca [name=nova]').options].map(o=>o.value),['','ti2'],'só peças do tipo que estão no estoque');
  t.enviar('.inventario-peca form');ok(t.texto('.inventario-peca .inventario-erro').includes('peça que entra'),'exige a peça');
  t.escrever('.inventario-peca [name=nova]','ti2');t.enviar('.inventario-peca form');
  ok(t.texto('.inventario-peca .inventario-erro').includes('destino')&&t.chamadas.length===1,'exige o destino');
  ok(!t.visivel('.inventario-peca [name=valor]'),'valor só quando o destino é venda');
  t.mudar('.inventario-peca [name=destino]','venda');
  ok(t.visivel('.inventario-peca [name=valor]'),'destino venda pede o valor');
  t.escrever('.inventario-peca [name=valor]','200');t.escrever('.inventario-peca [name=motivo]','upgrade');t.enviar('.inventario-peca form');
  let p=await t.chamada(2);
  igual([p.url,p.corpo],['/api/local/inventario/peca',{rev:7,id:'pc1',slot:'video',nova:'ti2',destino:'venda',motivo:'upgrade',venda:{valor:20000,vendida:false,comprador:'',data:''}}],'substitui e dá destino');

  t=await mista();t.aba('pc');t.linha('PC-0001').click();
  clicar('Placa de vídeo','Retirar');t.mudar('.inventario-peca [name=destino]','lixo');t.enviar('.inventario-peca form');
  p=await t.chamada(2);
  igual(p.corpo,{rev:7,id:'pc1',slot:'video',destino:'lixo',motivo:''},'retira para o lixo');

  t=await mista();t.aba('pc');t.linha('PC-0001').click();
  clicar('Memória 1','Instalar');
  ok(t.$('.inventario-peca [name=nova]').options[1].textContent.includes('(4 un.)'),'o lote diz quantas há');
  t.botao('Não está na lista: cadastrar peça no TI').click();
  igual([t.$('.inventario-form [name=cat]').value,t.$('.inventario-form [name=local]').value,t.$('.inventario-form [name=cod]').value],['Memória RAM','loc0','TI-0005'],'cadastro da peça já no tipo certo');
  t.escrever('.inventario-form [name=nome]','Pente novo');t.escrever('.inventario-form [name=valor]','150');t.enviar('.inventario-form form');
  p=await t.chamada(2);
  igual([p.url,p.corpo.rev,p.corpo.instalar,p.corpo.item.area],['/api/local/inventario/salvar',7,{id:'pc1',slot:'ram1'},'ti'],'cadastra e instala de uma vez');

  t=await mista();t.aba('pc');
  t.botao('Cadastrar computador').click();
  ok(!t.visivel('.inventario-form [name=qtd]')&&!!t.$('.inventario-form [name=so]')&&!t.$('.inventario-form [name=senha]'),'formulário do computador: sem quantidade nem senha');
  igual(t.$('.inventario-form [name=peca-fonte]').options[0].textContent,'Sem estoque no TI','avisa quando não há peça');
  t.escrever('.inventario-form [name=nome]','PC novo');t.escrever('.inventario-form [name=cat]','Desktop');t.escrever('.inventario-form [name=local]','loc0');
  t.escrever('.inventario-form [name=valor]','0');t.escrever('.inventario-form [name=peca-ram1]','ti3');t.escrever('.inventario-form [name=peca-video]','ti2');
  t.enviar('.inventario-form form');
  p=await t.chamada(2);
  igual([p.corpo.item.area,p.corpo.item.qtd,p.corpo.rev,p.corpo.pecas],['pc',1,7,{ram1:'ti3',video:'ti2'}],'computador novo com as peças do TI');

  t=await mista();t.aba('pc');
  t.botao('Exportar planilha').click();
  igual(t.impressos[0],['baixou','inventario-computadores.csv'],'planilha dos computadores');
  const csv=await new Promise(r=>{const f=new t.w.FileReader();f.onload=()=>r(f.result);f.readAsText(t.baixados[0])});
  ok(csv.includes('"Placa de vídeo"')&&csv.includes('"TI-0001 Placa de vídeo 1"')&&csv.includes('"PCP-01"'),'colunas das peças e da rede');
  t.aba('locais');
  ok(t.texto('.inventario-local').includes('PCs'),'locais contam por área');
  [...t.$('.inventario-local').querySelectorAll('button')].find(b=>b.textContent==='Ver itens').click();
  igual(t.codigos(),['PM-0001'],'Ver itens abre a lista do local');
}

(async()=>{
  testarQR();
  await testarTela();
})().catch(e=>{console.log('FAIL erro: '+(e&&e.stack||e));process.exitCode=1}).finally(()=>setTimeout(()=>process.exit(process.exitCode||0),50));
