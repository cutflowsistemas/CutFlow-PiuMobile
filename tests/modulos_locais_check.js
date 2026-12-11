const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/modulos_locais_check.js   (PYTHON=... troca o interpretador)
// O app inteiro com NEST_LOCAL=1: os scripts de local/<nome>/ entram como scripts clássicos no mesmo escopo
// global do app.js, então uma constante de topo com o mesmo nome derruba o módulo (SyntaxError) e a tela some.
const REPO=path.resolve(__dirname,'..');
const tmp=n=>fs.mkdtempSync(path.join(os.tmpdir(),n));
const apaga=p=>fs.rmSync(p,{recursive:true,force:true,maxRetries:20,retryDelay:250});   // o Windows demora a soltar a pasta
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3');
const MODS=['producao','custos','indicadores','demandas','fiscal','monitoramento','inventario'];
// fila de conexões 64 (padrão 5): com a máquina ocupada a página pede vários arquivos de uma vez e o Windows recusava
function startServer(data,modulos){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from http.server import ThreadingHTTPServer;ThreadingHTTPServer.request_queue_size=64;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
  const p=spawn(PY,[...(PY==='py'?['-3']:[]),'-c',code],{env:{...process.env,NEST_DATA:data,NEST_LOCAL:'1',NEST_LOCAL_DIR:modulos}});
  let out='';p.stderr.on('data',d=>{if(process.env.E2E_VERBOSE)process.stderr.write(d)});
  p.stdout.on('data',d=>{out+=d;const m=/^(\d+)\s/.exec(out);if(m)res({p,url:'http://127.0.0.1:'+m[1]+'/'})});
  p.on('exit',c=>rej(new Error('servidor saiu com código '+c)));
  setTimeout(()=>rej(new Error('servidor não subiu em 15 s')),15000).unref();
})}
function killTree(p){if(!p||p.exitCode!==null)return;if(process.platform==='win32')spawnSync('taskkill',['/T','/F','/PID',String(p.pid)]);else p.kill('SIGKILL')}
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
const dorme=ms=>new Promise(r=>setTimeout(r,ms));
async function ate(f,ms=30000){for(let t0=Date.now();Date.now()-t0<ms;await dorme(100))try{if(f())return true}catch(e){}return false}
// eu: finge o /api/eu de um aparelho da rede (a trava do servidor tem teste próprio em tests/test_operador.py)
async function abrir(url,erros,eu){
  const dom=await JSDOM.fromURL(url,{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,beforeParse(w){
    w.fetch=(u,o)=>eu&&u==='/api/eu'?Promise.resolve(new Response(JSON.stringify(eu),{headers:{'Content-Type':'application/json'}})):fetch(new URL(u,url).href,o);
    w.matchMedia=w.matchMedia||(q=>({matches:false,media:q,onchange:null,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){},dispatchEvent(){return false}}));
    w.Element.prototype.scrollIntoView=w.Element.prototype.scrollIntoView||function(){};
    Object.defineProperty(w,'crypto',{value:require('crypto').webcrypto});
    w.addEventListener('error',e=>erros.push(e.message));
  }});
  return dom.window;
}
async function modulosDoRepositorio(){
  const data=tmp('nest-mods-'),{p,url}=await startServer(data,path.join(REPO,'local')),erros=[];
  try{
    const w=await abrir(url,erros);
    const vistas=()=>{try{return w.NestLocal.views}catch(e){return{}}};
    const scripts=()=>MODS.every(n=>w.document.querySelector('script[src*="'+n+'.js"]'));
    // espera os <script> dos módulos entrarem e terminarem: registrou a tela ou deu erro de script
    for(let t0=Date.now();Date.now()-t0<30000;await new Promise(r=>setTimeout(r,100)))
      if(scripts()&&(MODS.every(n=>vistas()[n])||erros.length))break;
    await new Promise(r=>setTimeout(r,300));
    ok(scripts(),'loadModules() pôs os scripts dos módulos locais na página');
    ok(!erros.length,'nenhum erro de script ao carregar app + módulos: '+JSON.stringify(erros));
    for(const n of MODS)ok(!!vistas()[n],'NestLocal.views.'+n+' registrada');
    ok(MODS.every(n=>w.document.querySelector('.nav[data-local="'+n+'"]')&&!w.document.querySelector('.nav[data-local="'+n+'"]').hidden),'botão de cada módulo visível no menu');
    w.close();
  }finally{killTree(p);apaga(data)}
}

/* Módulo novo (docs/MODULOS.md), fora de todas as listas do núcleo: nome, descrição e ícone vêm do INFO do api.py. */
const NOVO={nome:'Estoque <b>&',descricao:'Entradas <img src=x> e "saídas"',icone:'i-estoque'};
function modulosNovos(){
  const dir=tmp('nest-mods-novos-');
  // seminfo: sem INFO, vale o nome da pasta; custos: o nome que o núcleo já tem vence o INFO
  for(const[n,info]of[['estoque',NOVO],['seminfo',null],['custos',{nome:'Invasor',descricao:'Outra coisa',icone:'i-estoque'}]]){
    const m=path.join(dir,n);fs.mkdirSync(m);
    fs.writeFileSync(path.join(m,'api.py'),(info?'INFO = '+JSON.stringify(info)+'\n':'')+'STATIC = PAGE = ("'+n+'.js",)\ndef handle(method, rest, body, ctx):\n    return {}\n');
    const simbolo=n==='estoque'?"const y=document.createElementNS('http://www.w3.org/2000/svg','symbol');y.id='i-estoque';document.querySelector('svg symbol').parentNode.append(y);":'';
    fs.writeFileSync(path.join(m,n+'.js'),"(function(){const s=document.createElement('section');s.className='board modulo-tela';s.id='"+n+"board';const p=document.getElementById('planboard');p.parentNode.insertBefore(s,p);"+simbolo+"window.NestLocal.views."+n+"={open(){},rev:()=>null,refresh(){}}})();\n");
  }
  return dir;
}
// o jsdom não aplica o !important: confere se alguma regra [data-papel…]{display:none} pega o elemento
function escondido(w,id){
  const el=w.document.getElementById(id);
  return [...w.document.styleSheets].flatMap(f=>{try{return[...f.cssRules]}catch(e){return[]}})
    .some(r=>r.selectorText&&r.selectorText.includes('[data-papel')&&r.style.display==='none'&&el.matches(r.selectorText));
}
const carregados=w=>['estoque','seminfo','custos'].every(n=>w.NestLocal.views[n]);

async function telaUsuarios(url,erros){
  const w=await abrir(url,erros),d=w.document,$=s=>d.querySelector(s);
  ok(await ate(()=>carregados(w)),'módulo novo: os três módulos de teste registraram a tela');
  const r=await fetch(url+'api/usuarios/criar',{method:'POST',body:JSON.stringify({login:'ana',nome:'Ana',senha:'senha-teste-123',modulos:['estoque','seminfo','custos']})});
  ok(r.status===200,'módulo novo: usuário com os módulos novos gravado ('+r.status+')');
  $('.nav[data-view="usuarios"]').click();
  ok(await ate(()=>$('#usr .u-row')),'Usuários: a lista abriu');
  const chips=[...d.querySelectorAll('#usr .u-mods .u-chip')].map(c=>c.textContent).sort();
  ok(JSON.stringify(chips)===JSON.stringify(['Custos',NOVO.nome,'seminfo'].sort()),'Usuários: etiquetas usam INFO, pasta e nome do núcleo: '+JSON.stringify(chips));
  const busca=$('#uBusca');busca.value='estoque <b>';busca.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(d.querySelectorAll('#usr .u-row').length===1,'Usuários: a busca acha pelo nome do INFO');
  $('#uNovo').click();
  const cartao=m=>{const l=d.querySelector('#usr input[name=umod][value='+m+']').closest('label');
    return{nome:l.querySelector('b').textContent,desc:l.querySelector('small').textContent,icone:l.querySelector('use')?.getAttribute('href'),tags:l.querySelector('b').children.length+l.querySelector('small').children.length}};
  const e=cartao('estoque'),s=cartao('seminfo'),c=cartao('custos');
  ok(e.nome===NOVO.nome&&e.desc===NOVO.descricao&&e.tags===0&&!$('#usr img'),'Usuários: nome e descrição do INFO como texto, sem virar HTML: '+JSON.stringify(e));
  ok(e.icone==='#i-estoque','Usuários: ícone do INFO ('+e.icone+')');
  ok(s.nome==='seminfo'&&s.desc==='Módulo local'&&s.icone==='#i-box','Usuários: sem INFO, nome da pasta, "Módulo local" e i-box: '+JSON.stringify(s));
  ok(c.nome==='Custos'&&c.desc==='Custos e orçamento'&&c.icone==='#i-box','Usuários: o INFO não troca nome, descrição nem ícone de módulo do núcleo: '+JSON.stringify(c));
  d.querySelector('#usr input[name=umod][value=estoque]').click();
  const resumo=[...d.querySelectorAll('#uSum .u-chip')].map(x=>x.textContent);
  ok(JSON.stringify(resumo)===JSON.stringify([NOVO.nome])&&!$('#uSum b'),'Usuários: o resumo usa o nome do INFO: '+JSON.stringify(resumo));
  w.close();
}

async function aparelhoLimitado(url,erros){
  const w=await abrir(url,erros,{papel:'completo',usuario:'ana',nome:'Ana',admin:false,pessoa:null,modulos:['estoque','seminfo','custos']}),d=w.document;
  ok(await ate(()=>d.documentElement.dataset.papel==='limitado'&&d.querySelector('.oper-tabs')&&d.querySelector('main').dataset.view==='estoque'),'acesso só a módulos: abre no módulo novo, com abas');
  const abas=[...d.querySelectorAll('.oper-tabs button[data-view]')];
  ok(JSON.stringify(abas.map(b=>b.textContent))===JSON.stringify([NOVO.nome,'seminfo','💰 Custos'])&&abas.every(b=>!b.children.length),
    'acesso só a módulos: abas com INFO, pasta e rótulo do núcleo: '+JSON.stringify(abas.map(b=>b.textContent)));
  ok(escondido(w,'planboard'),'acesso só a módulos: tela do núcleo escondida');
  ok(!escondido(w,'estoqueboard')&&!escondido(w,'seminfoboard'),'acesso só a módulos: a tela do módulo novo aparece');
  d.documentElement.dataset.papel='operador';
  ok(escondido(w,'estoqueboard'),'aparelho do chão: a tela do módulo novo continua escondida');
  w.close();
}

async function moduloNovo(){
  const data=tmp('nest-mods-data-'),dir=modulosNovos(),{p,url}=await startServer(data,dir),erros=[];
  try{
    await telaUsuarios(url,erros);
    await aparelhoLimitado(url,erros);
    ok(!erros.length,'módulo novo: nenhum erro de script: '+JSON.stringify(erros));
  }finally{killTree(p);apaga(data);apaga(dir)}
}

(async()=>{await modulosDoRepositorio();await moduloNovo()})()
  .catch(e=>{console.log('FAIL '+e.message);process.exitCode=1;}).finally(()=>process.exit());   // gravação pendente do app.js não pode rodar na janela já fechada
