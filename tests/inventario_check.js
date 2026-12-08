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
  if(x<9&&y<9)return true; if(x>=17&&y<9)return true; if(x<9&&y>=17)return true;   // localizadores, separadores e formato
  if(x===6||y===6)return true;                                                     // réguas
  return x>=16&&x<=20&&y>=16&&y<=20;                                               // alinhamento da versão 2
}
function lerQR(m){
  const bit=(x,y)=>m[y][x]?1:0;
  const pos=[[8,0],[8,1],[8,2],[8,3],[8,4],[8,5],[8,7],[8,8],[7,8],[5,8],[4,8],[3,8],[2,8],[1,8],[0,8]];
  const formato=pos.map(([x,y])=>bit(x,y)).reverse().join('');
  const outra=[];for(let i=0;i<8;i++)outra.push(bit(24-i,8));for(let i=8;i<15;i++)outra.push(bit(8,25-15+i));
  const mascara=FORMATOS_M.indexOf(formato);
  if(mascara<0||outra.reverse().join('')!==formato)return{erro:'formato '+formato};
  const bits=[];
  for(let d=24,sobe=true;d>0;d-=2,sobe=!sobe){
    if(d===6)d=5;
    for(let n=0;n<25;n++){const y=sobe?24-n:n;for(const x of [d,d-1])if(!reservado(x,y))bits.push(bit(x,y)^(MASCARAS[mascara](x,y)?1:0))}
  }
  const bytes=[];for(let i=0;i+8<=bits.length;i+=8)bytes.push(parseInt(bits.slice(i,i+8).join(''),2));
  const sindromes=[];for(let s=0;s<16;s++)sindromes.push(bytes.reduce((acc,c)=>mul(acc,EXP[s])^c,0));
  const dados=bytes.slice(0,28).map(b=>b.toString(2).padStart(8,'0')).join('');
  const n=parseInt(dados.slice(4,12),2),texto=[];
  for(let i=0;i<n;i++)texto.push(parseInt(dados.slice(12+i*8,20+i*8),2));
  return{total:bytes.length,modo:dados.slice(0,4),sindromes,texto:Buffer.from(texto).toString('utf8')};
}
function testarQR(){
  const w={};new Function('window',QR)(w);
  const gerar=w.InventarioQR;
  // exemplo clássico da norma (1-M, "HELLO WORLD"): 16 palavras de dados e 10 de correção
  igual(gerar.correcao([32,91,11,120,209,114,220,77,67,64,236,17,236,17,236,17],10),[196,35,39,119,235,215,231,226,93,23],'Reed-Solomon do exemplo da norma');
  for(const cod of ['PM-0001','PM-10000','PAT/9.9_X','ABCDEFGHIJKLMNOPQRST','A']){
    const m=gerar(cod),r=lerQR(m);
    ok(m.length===25&&m.every(l=>l.length===25),cod+': matriz 25x25');
    ok(!r.erro,cod+': informação de formato válida (nível M, cópias iguais) '+(r.erro||''));
    if(r.erro)continue;
    ok(r.total===44&&r.sindromes.every(s=>s===0),cod+': 44 palavras e correção de erro confere');
    igual([r.modo,r.texto],['0100',cod],cod+': o texto lido é o código');
    const olho=(ox,oy)=>[0,1,2,3,4,5,6].map(y=>[0,1,2,3,4,5,6].map(x=>m[oy+y][ox+x]?'#':'.').join('')).join('|');
    const OLHO='#######|#.....#|#.###.#|#.###.#|#.###.#|#.....#|#######';
    ok(olho(0,0)===OLHO&&olho(18,0)===OLHO&&olho(0,18)===OLHO,cod+': três localizadores');
    ok([8,9,10,11,12,13,14,15,16].every(i=>!!m[6][i]===(i%2===0)&&!!m[i][6]===(i%2===0)),cod+': réguas alternadas');
    ok(!!m[17][8]&&!!m[18][18]&&!m[17][18]&&!!m[16][18],cod+': módulo escuro e alinhamento');
  }
  let erro=false;try{gerar('X'.repeat(27))}catch(e){erro=true}
  ok(erro,'texto que não cabe é recusado');
}

/* ---------- tela ---------- */
const item=(n,mais={})=>({id:'it'+n,cod:'PM-000'+n,nome:'Item '+n,cat:'Máquina',marca:'Marca',modelo:'Mod'+n,serie:'S'+n,desc:'',local:'loc0',pos:'P',resp:'R',
  cond:'novo',data:'2020-03-12',valor:100000*n,forn:'F',nf:'12',gar:'',sit:'uso',fotos:[],docs:[],hist:[{t:1700000000,texto:'Cadastrado',detalhe:'',por:'Ana'}],_rv:1,...mais});
const VISTA={rev:7,proximo:'PM-0004',pode_apagar:true,categorias:['Máquina','Medição','Outro'],
  locais:[{id:'loc0',nome:'Corte',_rv:0},{id:'loc1',nome:'Pintura',_rv:0}],
  itens:[item(1,{valor:129090,cond:'usado'}),item(2,{local:'loc1',sit:'manut',valor:5000000,cat:'Medição'}),item(3,{sit:'baixado',valor:700})]};

function montar(){
  const dom=new JSDOM('<!doctype html><html><body><svg><defs><symbol id="i-box"></symbol></defs></svg>'
    +'<nav><button class="nav" data-view="presets">Presets</button></nav><main data-view="produtos"><section id="planboard"></section></main></body></html>',
    {runScripts:'outside-only',pretendToBeVisual:true,url:'http://127.0.0.1/'});
  const w=dom.window,d=w.document,chamadas=[],avisos=[],perguntas=[],baixados=[],impressos=[];
  w.NestLocal={views:{}};
  w.api=(u,corpo)=>new Promise((res,rej)=>chamadas.push({url:u,corpo:corpo&&copia(corpo),responde:v=>res(copia(v)),recusa(status,msg){rej(Object.assign(new w.Error(msg),{status}))}}));
  w.toast=(m,tipo)=>avisos.push([m,tipo]);
  w.ask=(texto,botao,perigo)=>new Promise(res=>perguntas.push({texto,botao,perigo,responde:res}));
  w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
  w.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new w.Event('close'))};
  w.URL.createObjectURL=b=>{baixados.push(b);return'blob:teste'};w.URL.revokeObjectURL=()=>{};
  w.HTMLAnchorElement.prototype.click=function(){impressos.push(['baixou',this.download])};
  w.print=()=>impressos.push(['imprimiu',d.querySelectorAll('#inventarioprint .inventario-etq').length]);
  w.eval(QR);w.eval(FONTE);
  d.querySelector('main').dataset.view='inventario';   // como o showView faz antes do open()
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

  const filtro=async(s,v,esperado,msg)=>{t.escrever(s,v);igual(t.codigos(),esperado,msg);t.botao('Limpar filtros').click()};
  await filtro('[name=busca]','mod2',['PM-0002'],'busca por modelo');
  await filtro('[name=busca]','s3',['PM-0003'],'busca por nº de série');
  await filtro('[name=local]','loc1',['PM-0002'],'filtro por local');
  await filtro('[name=categoria]','Medição',['PM-0002'],'filtro por categoria');
  await filtro('[name=situacao]','baixado',['PM-0003'],'filtro por situação');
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
  t.botao('Enviar para manutenção','.inventario-ficha').click();
  p=await t.chamada(3);
  igual([p.url,p.corpo],['/api/local/inventario/manutencao',{rev:8,id:'it1',em:true}],'manutenção');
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
  igual(t.impressos[1],['imprimiu',1],'imprime só os filtrados');
  t.w.dispatchEvent(new t.w.Event('afterprint'));
  ok(!t.d.getElementById('inventarioprint')&&!t.d.body.classList.contains('inventario-imprimindo'),'limpa depois de imprimir');

  // texto do servidor nunca vira HTML
  t=await aberta({...VISTA,locais:[{id:'loc0',nome:XSS,_rv:0}],itens:[item(1,{nome:XSS,desc:XSS,marca:XSS,hist:[{t:1,texto:XSS,detalhe:XSS,por:XSS}]})]});
  t.$$('.inventario-tab tbody tr')[0].click();t.botao('Locais da fábrica').click();
  ok(!t.d.querySelector('#inventarioboard img[src="x"]')&&t.texto('.inventario-ficha h2')===XSS,'dados entram como texto');
}

(async()=>{
  testarQR();
  await testarTela();
})().catch(e=>{console.log('FAIL erro: '+(e&&e.stack||e));process.exitCode=1}).finally(()=>setTimeout(()=>process.exit(process.exitCode||0),50));
