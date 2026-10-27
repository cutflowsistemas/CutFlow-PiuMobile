const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// Módulo Demandas (local/demandas) contra o servidor REAL com NEST_LOCAL=1 e NEST_DATA temporário.
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/demandas_check.js   (PYTHON=... troca o interpretador)
// Fluxo: ADM cria setores e pessoa, cria demanda (título com <img onerror>), mapa (ordem, idle/hasLate/pick, filtro),
// pessoa entra com o código, aceita (botão do cartão não abre a gaveta), pausa, retoma, conclui; Produtos sem vazamento de estilo.
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-dem-'));
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3');
let PORT=0;
function startServer(){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from http.server import ThreadingHTTPServer;ThreadingHTTPServer.request_queue_size=64;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
  const p=spawn(PY,[...(PY==='py'?['-3']:[]),'-c',code],{env:{...process.env,NEST_DATA:data,NEST_LOCAL:'1',NEST_LOCAL_DIR:path.join(REPO,'local')}});
  let out='';p.stderr.on('data',d=>{if(process.env.E2E_VERBOSE)process.stderr.write(d)});
  p.stdout.on('data',d=>{out+=d;const m=/^(\d+)\s/.exec(out);if(m&&!PORT){PORT=+m[1];res(p)}});
  p.on('exit',c=>rej(new Error('servidor saiu com código '+c)));
  setTimeout(()=>rej(new Error('servidor não subiu em 15 s')),15000).unref();
})}
function killTree(p){if(!p||p.exitCode!==null)return;if(process.platform==='win32')spawnSync('taskkill',['/T','/F','/PID',String(p.pid)]);else p.kill('SIGKILL')}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
async function boot(){
  const dom=await JSDOM.fromURL('http://127.0.0.1:'+PORT+'/',{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,beforeParse(w){
    w.fetch=(u,o)=>fetch(new URL(u,'http://127.0.0.1:'+PORT).href,o);   // jsdom não tem fetch: o do Node, com a origem do servidor
    w.matchMedia=w.matchMedia||(q=>({matches:false,media:q,onchange:null,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){},dispatchEvent(){return false}}));
    w.Element.prototype.scrollIntoView=w.Element.prototype.scrollIntoView||function(){};
    Object.defineProperty(w,'crypto',{value:require('crypto').webcrypto});
    w.addEventListener('error',e=>console.log('PAGE ERROR',e.message));
  }});
  const w=dom.window;
  for(let t0=Date.now();Date.now()-t0<30000;await sleep(100))try{if(w.eval('S').ready&&w.NestLocal.views.demandas&&w.document.getElementById('dmboard'))break}catch(e){}
  return w;
}
(async()=>{
  const srv=await startServer();
  try{
    const w=await boot(),d=w.document,$=s=>d.querySelector(s),$$=s=>[...d.querySelectorAll(s)];
    const until=async(f,ms=5000)=>{for(const t0=Date.now();Date.now()-t0<ms;await sleep(50))try{if(f())return true}catch(e){}return false};
    const click=s=>{const el=typeof s==='string'?$(s):s;if(!el)throw new Error('não achei '+s);el.click();return el};
    const type=(s,v,ev='input')=>{const el=$(s);if(!el)throw new Error('não achei '+s);el.value=v;el.dispatchEvent(new w.Event(ev,{bubbles:true}))};
    const toast=()=>($('#dm-toast')||{}).textContent||'';
    const css=fs.readFileSync(path.join(REPO,'local/demandas/demandas.css'),'utf8');
    ok(!!w.NestLocal.views.demandas,'módulo registrou NestLocal.views.demandas');
    const nav=$('.nav[data-view="demandas"][data-local="demandas"]');
    ok(nav&&nav.previousElementSibling&&nav.previousElementSibling.dataset.view==='export','botão no rail logo depois de Exportar');
    ok(!!d.getElementById('dm-i-dem')&&!!d.getElementById('dm-i-painel'),'ícones injetados no sprite');
    // regra de escopo do CSS: todo seletor sob #dmboard ou main[data-view="demandas"]
    const sels=css.replace(/\/\*[\s\S]*?\*\//g,'').replace(/@keyframes[^{]+\{(?:[^{}]*\{[^{}]*\})*[^{}]*\}/g,'').replace(/@media[^{]+\{/g,'').match(/[^{}]+(?=\{)/g).flatMap(s=>s.split(',')).map(s=>s.trim()).filter(Boolean);
    const solto=sels.filter(s=>!/^(#dmboard|main\[data-view="demandas"\])/.test(s));
    ok(sels.length>100&&!solto.length,'CSS: '+sels.length+' seletores, todos com escopo '+solto.slice(0,5).join(' | '));
    ok(!/@keyframes (?!dm-)/.test(css),'keyframes com prefixo dm-');
    w.showView('demandas');
    ok(await until(()=>!$('#dm-login').hidden&&$('#dm-login .dm-lgcard')),'abre em "Quem é você?"');
    ok(w.getComputedStyle($('#dmboard')).display==='flex','#dmboard aparece na tela Demandas');
    // ADM (computador principal: papel maquina)
    click('[data-act=lgk][data-v=adm]');click('.dm-lgbtn');
    ok(await until(()=>$('#dm-login').hidden&&$('.dm-tab[data-v=painel]')),'Administrador entra como Escritório '+toast());
    // setores
    const novoSetor=async(nome,sig)=>{click('[data-act=tab][data-v=admin]');await until(()=>$('[data-act=newsector]'));click('[data-act=newsector]');type('#dm-sf-name',nome);type('#dm-sf-id',sig);click('[data-act=sf-save]');return until(()=>!$('#dm-modal').classList.contains('dm-on')&&$$('.dm-scard').some(c=>c.textContent.includes(nome)))};
    ok(await novoSetor('Planejamento','PCP'),'cria setor PCP '+toast());
    ok(await novoSetor('Corte CNC','CNC'),'cria setor CNC '+toast());
    ok(await novoSetor('Almoxarifado','ALM'),'cria setor ALM (fica sem demanda) '+toast());
    // pessoa
    click('[data-act=newuser]');type('#dm-uf-name','Carlos');type('#dm-uf-sec','CNC','change');await sleep(50);type('#dm-uf-code','1234');click('[data-act=uf-save]');
    ok(await until(()=>!$('#dm-modal').classList.contains('dm-on')&&/Carlos/.test(toast())),'cria pessoa Carlos (CNC) com código '+toast());
    // demanda com tentativa de XSS no título
    const XSS='<img src=x onerror="window.__xss=1"> Corte de chapas';
    click('.dm-hdnew');await until(()=>$('#dm-fm-title'));
    type('#dm-fm-title',XSS);type('#dm-fm-fromS','PCP','change');type('#dm-fm-toS','CNC','change');await sleep(50);
    click('[data-act=m-reason]');await sleep(30);click('[data-act=m-est][data-v="30"]');await sleep(30);click('[data-act=m-submit]');
    ok(await until(()=>!$('#dm-modal').classList.contains('dm-on')),'demanda criada '+toast());
    click('[data-act=tab][data-v=sol]');
    ok(await until(()=>$$('.dm-card').some(c=>c.querySelector('.dm-nm').textContent===XSS)),'título aparece como texto');
    ok(!$('#dmboard img')&&w.__xss===undefined,'o <img onerror> não virou elemento nem rodou');
    // mapa de setores
    click('[data-act=tab][data-v=painel]');await until(()=>$$('.dm-tile').length===3);
    const ordem=()=>$$('.dm-tile').map(t=>t.dataset.v);
    ok(ordem()[0]==='CNC','"Mais críticos": CNC (com demanda) primeiro: '+ordem());
    click('[data-act=msort][data-v=az]');await sleep(50);
    ok(ordem().join()==='ALM,CNC,PCP','A–Z pelo nome: '+ordem());
    ok($('.dm-tile[data-v=ALM]').classList.contains('dm-idle')&&!$('.dm-tile[data-v=CNC]').classList.contains('dm-idle'),'setor sem demanda tem dm-idle');
    ok(!$('.dm-tile[data-v=CNC]').classList.contains('dm-hasLate'),'sem atraso: sem dm-hasLate');
    const realNow=w.Date.now.bind(w.Date);w.Date.now=()=>realNow()+2*3600000;   // 2 h depois: a demanda de 30 min passa do prazo
    click('[data-act=tab][data-v=sol]');click('[data-act=tab][data-v=painel]');
    // o número do KPI entra pela contagem animada (começa em 0): espera ela terminar
    ok(await until(()=>$('.dm-tile[data-v=CNC]').classList.contains('dm-hasLate')&&$('.dm-kpi[data-v=late] b').textContent==='1',3000),'prazo estourado: dm-hasLate e KPI Atrasadas');
    w.Date.now=realNow;
    click('.dm-tile[data-v=CNC]');
    ok($('.dm-tile[data-v=CNC]').classList.contains('dm-pick'),'clique no setor marca dm-pick');
    ok(await until(()=>$('#dm-fSec')&&$('#dm-fSec').value==='CNC'),'vai para Solicitações filtrado por CNC');
    ok($$('.dm-card').length>=1&&$$('.dm-card').every(c=>[...c.querySelectorAll('.dm-abbr')].some(a=>a.textContent==='CNC')),'só cartões do CNC');
    // pessoa entra com o código
    click('#dm-uchip');await until(()=>$('#dm-mbox [data-act=lgk]'));
    click('[data-act=lgk][data-v=op]');click('[data-act=lgs][data-v=CNC]');
    await until(()=>$('.dm-lguser'));click('.dm-lguser');
    type('#dm-lg-code','9999');click('#dm-lgform [type=submit]');
    ok(await until(()=>$('#dm-lg-fld.dm-err')),'código errado: mensagem do servidor no campo: '+(($('#dm-lg-fld .dm-em')||{}).textContent||''));
    type('#dm-lg-code','1234');click('#dm-lgform [type=submit]');
    ok(await until(()=>$('.dm-ophead')&&/Carlos/.test($('.dm-ophead h2').textContent)),'Carlos entra pelo código');
    click('[data-act=opf][data-v=pend]');await until(()=>$('.dm-ocard'));
    const oc=()=>$('.dm-ocard'),st=()=>oc()&&oc().dataset.st;
    click(oc().querySelector('[data-act=accept]'));
    await sleep(30);ok(!$('#dm-drawer').classList.contains('dm-on'),'botão do cartão não abre a gaveta');
    ok(await until(()=>st()==='prog'||st()==='late'),'aceitar: em andamento '+toast());
    click(oc().querySelector('h3'));
    ok(await until(()=>$('#dm-drawer').classList.contains('dm-on')),'clique no cartão abre a gaveta');
    ok($('#dm-drawer h2').textContent===XSS,'gaveta mostra o título escapado');
    click('#dm-drawer [data-act=pause]');await until(()=>$('[data-act=m-pause-ok]'));click('[data-act=m-pause-ok]');
    ok(await until(()=>oc()&&oc().dataset.st==='pause'),'pausar '+toast());
    click('#dm-drawer [data-act=resume]');ok(await until(()=>oc()&&oc().dataset.st!=='pause'),'retomar');
    click('#dm-drawer [data-act=finish]');await until(()=>$('[data-act=m-finish-ok]'));click('[data-act=m-finish-ok]');
    ok(await until(()=>/concluída/i.test(toast())),'concluir '+toast());
    click('#dm-drawer [data-act=close]');click('[data-act=opf][data-v=done]');
    ok(await until(()=>oc()&&oc().dataset.st==='done'),'aparece em Concluídas');
    // outra tela: nada do módulo vaza
    const probe=['#go','#panel','.nav[data-view="produtos"]','.top'].map(s=>$(s)).filter(Boolean);
    w.showView('produtos');await sleep(50);
    ok(w.getComputedStyle($('#dmboard')).display==='none','em Produtos o #dmboard some');
    const st1=probe.map(e=>{const c=w.getComputedStyle(e);return [c.display,c.backgroundColor,c.color,c.fontFamily,c.padding].join('|')});
    const link=$('link[href*="demandas.css"]');ok(!!link,'CSS do módulo carregado pelo loadModules');
    const par=link.parentNode,nx=link.nextSibling;link.remove();await sleep(50);
    const st0=probe.map(e=>{const c=w.getComputedStyle(e);return [c.display,c.backgroundColor,c.color,c.fontFamily,c.padding].join('|')});
    par.insertBefore(link,nx);
    ok(probe.length>=3&&st0.join()===st1.join(),'estilos do CutFlow iguais com e sem demandas.css ('+probe.length+' elementos)');
  }finally{killTree(srv);fs.rmSync(data,{recursive:true,force:true})}
  console.log(process.exitCode?'houve falhas':'tudo certo');
})().catch(e=>{console.log('FAIL '+e.stack);process.exitCode=1}).finally(()=>process.exit());   // janela jsdom aberta não pode prender o processo
