const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/modulos_locais_check.js   (PYTHON=... troca o interpretador)
// O app inteiro com NEST_LOCAL=1: os scripts de local/<nome>/ entram como scripts clássicos no mesmo escopo
// global do app.js, então uma constante de topo com o mesmo nome derruba o módulo (SyntaxError) e a tela some.
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-mods-'));
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3');
const MODS=['producao','custos','indicadores','demandas','fiscal'];
let PORT=0;
// fila de conexões 64 (padrão 5): com a máquina ocupada a página pede vários arquivos de uma vez e o Windows recusava
function startServer(){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from http.server import ThreadingHTTPServer;ThreadingHTTPServer.request_queue_size=64;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
  const p=spawn(PY,[...(PY==='py'?['-3']:[]),'-c',code],{env:{...process.env,NEST_DATA:data,NEST_LOCAL:'1',NEST_LOCAL_DIR:path.join(REPO,'local')}});
  let out='';p.stderr.on('data',d=>{if(process.env.E2E_VERBOSE)process.stderr.write(d)});
  p.stdout.on('data',d=>{out+=d;const m=/^(\d+)\s/.exec(out);if(m&&!PORT){PORT=+m[1];res(p)}});
  p.on('exit',c=>rej(new Error('servidor saiu com código '+c)));
  setTimeout(()=>rej(new Error('servidor não subiu em 15 s')),15000).unref();
})}
function killTree(p){if(!p||p.exitCode!==null)return;if(process.platform==='win32')spawnSync('taskkill',['/T','/F','/PID',String(p.pid)]);else p.kill('SIGKILL')}
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
(async()=>{
  const srv=await startServer(),erros=[];
  try{
    const dom=await JSDOM.fromURL('http://127.0.0.1:'+PORT+'/',{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,beforeParse(w){
      w.fetch=(u,o)=>fetch(new URL(u,'http://127.0.0.1:'+PORT).href,o);
      w.matchMedia=w.matchMedia||(q=>({matches:false,media:q,onchange:null,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){},dispatchEvent(){return false}}));
      w.Element.prototype.scrollIntoView=w.Element.prototype.scrollIntoView||function(){};
      Object.defineProperty(w,'crypto',{value:require('crypto').webcrypto});
      w.addEventListener('error',e=>erros.push(e.message));
    }}),w=dom.window;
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
  }finally{killTree(srv);fs.rmSync(data,{recursive:true,force:true,maxRetries:20,retryDelay:250})}   // o Windows demora a soltar a pasta
})().catch(e=>{console.log('FAIL '+e.message);process.exitCode=1;}).finally(()=>process.exit());   // gravação pendente do app.js não pode rodar na janela já fechada
