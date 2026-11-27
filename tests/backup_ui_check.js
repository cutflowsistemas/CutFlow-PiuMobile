const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// Cartões Backup, Módulos e Licença (Sistema) contra o servidor REAL com NEST_DATA temporário.
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/backup_ui_check.js   (PYTHON=... troca o interpretador)
// BACKUP_UI_STUB=1 troca só as rotas /api/backup|modulos|licenca por um servidor falso que segue o contrato (enquanto o server.py não tem as rotas).
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-bkui-')),dest=fs.mkdtempSync(path.join(os.tmpdir(),'nest-bkdest-'));
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3'),STUB=process.env.BACKUP_UI_STUB==='1',PW='senha-de-teste-123';
let PORT=0;
function startServer(){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from http.server import ThreadingHTTPServer;ThreadingHTTPServer.request_queue_size=64;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
  const p=spawn(PY,[...(PY==='py'?['-3']:[]),'-c',code],{env:{...process.env,NEST_DATA:data}});
  let out='';p.stderr.on('data',d=>{if(process.env.E2E_VERBOSE)process.stderr.write(d)});
  p.stdout.on('data',d=>{out+=d;const m=/^(\d+)\s/.exec(out);if(m&&!PORT){PORT=+m[1];res(p)}});
  p.on('exit',c=>rej(new Error('servidor saiu com código '+c)));
  setTimeout(()=>rej(new Error('servidor não subiu em 15 s')),15000).unref();
})}
function killTree(p){if(!p||p.exitCode!==null)return;if(process.platform==='win32')spawnSync('taskkill',['/T','/F','/PID',String(p.pid)]);else p.kill('SIGKILL')}
// servidor falso: mesmo formato e mesmas recusas do contrato
function stub(){const st={config:{auto:false,intervalo_h:24,manter:10,destino:'',tem_senha:false},arquivos:[],ultimo:null,senha:'',mods:[{nome:'<img src=x>',versao:'1.0',ok:false,erro:'<img src=y>'}]};
  const view=()=>({config:{...st.config},arquivos:st.arquivos,ultimo:st.ultimo}),lic={ok:false,cliente:'',validade:'',modulos:[],maquina:'abc123',erro:'Nenhuma licença carregada.'};
  return(p,b)=>{
    if(p==='/api/backup')return[200,view()];
    if(p==='/api/backup/config'){if(!(b.intervalo_h>=1&&b.intervalo_h<=720))return[400,'Intervalo inválido.'];Object.assign(st.config,{auto:b.auto,intervalo_h:b.intervalo_h,manter:b.manter,destino:b.destino});if(b.senha){st.senha=b.senha;st.config.tem_senha=true}return[200,view()]}
    if(p==='/api/backup/agora'){if(!st.senha&&!b.senha)return[400,'Defina a senha do backup.'];const a='cutflow-'+(st.arquivos.length+1)+'.cfbak';st.arquivos.unshift({arquivo:a,data:'2026-10-24T10:00:00',bytes:2048});st.ultimo={quando:'2026-10-24T10:00:00',ok:true,erro:''};return[200,{arquivo:a}]}
    if(p==='/api/backup/restaurar')return b.senha===st.senha?[200,{ok:true,antes:'antes-restaurar-x'}]:[400,'Senha errada ou arquivo danificado.'];
    if(p==='/api/modulos')return[200,{compilado:false,modulos:st.mods,licenca:lic}];
    if(p==='/api/modulos/remover'){st.mods=st.mods.filter(m=>m.nome!==b.nome);return[200,{ok:true}]}
    if(p==='/api/modulos/instalar')return[400,'Pacote de módulo inválido.'];
    if(p==='/api/licenca')return b?[400,'Licença inválida.']:[200,lic];
    return null}}
async function boot(){let deny=false;const fake=STUB&&stub(),calls=[];
  const dom=await JSDOM.fromURL('http://127.0.0.1:'+PORT+'/',{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,beforeParse(w){
    w.fetch=async(u,o)=>{const p=new URL(u,'http://127.0.0.1:'+PORT).pathname,b=o&&o.body?JSON.parse(o.body):undefined;
      if(/^\/api\/(backup|modulos|licenca)/.test(p)){calls.push({p,b});
        if(deny)return new Response('Só no computador principal.',{status:403});  // aparelho da rede (403 do servidor: tests/test_security.py)
        const r=fake&&fake(p,b);if(r)return r[0]===200?new Response(JSON.stringify(r[1]),{status:200}):new Response(r[1],{status:r[0]})}
      return fetch(new URL(u,'http://127.0.0.1:'+PORT).href,o)};
    w.matchMedia=w.matchMedia||(q=>({matches:false,media:q,onchange:null,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){},dispatchEvent(){return false}}));
    w.Element.prototype.scrollIntoView=w.Element.prototype.scrollIntoView||function(){};
    Object.defineProperty(w,'crypto',{value:require('crypto').webcrypto});
    w.File.prototype.arrayBuffer=function(){return new Promise(r=>{const fr=new w.FileReader();fr.onload=()=>r(fr.result);fr.readAsArrayBuffer(this)})};
    w.TextDecoder=TextDecoder;w.addEventListener('error',e=>console.log('PAGE ERROR',e.message));
  }});
  for(let t0=Date.now();Date.now()-t0<30000;await sleep(100))try{if(dom.window.eval('S').ready)break}catch(e){}
  const w=dom.window;w.__deny=v=>{deny=v};w.__calls=calls;return w}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
(async()=>{
  const srv=await startServer();
  try{
    const w=await boot(),$=s=>w.document.querySelector(s),toast=()=>$('#toast').hidden?'':$('#toast').className+' | '+$('#toast').textContent;
    const until=async(f,ms=4000)=>{for(const t0=Date.now();Date.now()-t0<ms;await sleep(50))if(f())return true;return false};
    const setFile=(id,name,bytes)=>{const f=new w.File([bytes],name),el=$(id);Object.defineProperty(el,'files',{value:[f],configurable:true});el.dispatchEvent(new w.Event('change'))};
    console.log(STUB?'MODO STUB: rotas falsas seguindo o contrato (rodar de novo sem BACKUP_UI_STUB quando o server.py tiver /api/backup)':'MODO REAL: servidor '+PORT);
    w.showView('sistema');
    ok(await until(()=>!$('#bk').hidden&&!$('#mods').hidden&&!$('#lic').hidden),'cartões Backup, Módulos e Licença aparecem no computador principal '+toast());
    ok($('#maqNote').hidden,'sem aviso de "só no computador principal"');
    ok($('#bkPick').hidden,'sem Electron: botão Escolher… escondido');
    // salvar configuração
    $('#bkAuto').checked=true;$('#bkInt').value='2';$('#bkKeep').value='3';$('#bkDir').value=dest;$('#bkPw').value=PW;
    $('#toast').hidden=true;$('#bkSave').click();
    ok(await until(()=>/ok/.test(toast())),'salvar configuração: '+toast());
    ok($('#bkPw').value===''&&/manter/.test($('#bkPw').placeholder),'senha limpa do campo e placeholder "deixe em branco para manter"');
    ok(!w.document.documentElement.outerHTML.includes(PW),'senha não fica no DOM');
    if(!STUB){const cfg=fs.readFileSync(path.join(data,'backup.json'),'utf8'),c=JSON.parse(cfg);
      ok(c.intervalo_h===2&&c.manter===3&&c.auto===true&&c.destino===dest,'backup.json gravado pelo servidor: '+cfg.slice(0,200));
      ok(!cfg.includes(PW),'senha não aparece em texto no backup.json')}
    // reabrir a tela: valores voltam do servidor
    $('#bkInt').value='99';w.showView('sistema');ok(await until(()=>$('#bkInt').value==='2'),'reabrir Sistema relê a configuração do servidor');
    // fazer backup agora
    $('#toast').hidden=true;$('#bkNow').click();
    ok(await until(()=>/Backup criado/.test(toast())&&$('#bkList [data-bk]')),'fazer backup agora: '+toast());
    ok(/backup automático/.test($('#bkMsg').textContent)&&/KB|B/.test($('#bkList .pair span').textContent),'status e lista com data e tamanho: '+$('#bkList').textContent);
    if(!STUB)ok(fs.readdirSync(dest).some(n=>n.endsWith('.cfbak')),'arquivo .cfbak criado na pasta: '+fs.readdirSync(dest).join(', '));
    // restaurar: senha errada recusa, cancelar não chama o servidor, senha certa restaura
    const realAsk=w.ask,pa=realAsk('Senha?','OK',false,true);$('#askPw').value='abc';$('#askYes').click();
    ok(await pa==='abc'&&$('#askPw').value===''&&$('#askPw').hidden,'ask com senha devolve o texto e limpa o campo');
    const n0=w.__calls.length;w.ask=async()=>false;$('#bkList [data-bk]').click();await sleep(300);
    ok(!w.__calls.slice(n0).some(c=>c.p==='/api/backup/restaurar'),'cancelar não restaura');
    let asked='';w.ask=async(t,y,d,pw)=>{asked=t;return pw?'errada':true};$('#toast').hidden=true;$('#bkList [data-bk]').click();
    ok(await until(()=>/bad/.test(toast())),'senha errada: servidor recusa e o erro aparece: '+toast());
    ok(/cópia de segurança e serão substituídos/.test(asked),'confirmação avisa da cópia de segurança');
    w.ask=async(t,y,d,pw)=>pw?PW:true;$('#toast').hidden=true;$('#bkList [data-bk]').click();
    ok(await until(()=>/restaurado/.test(toast())),'senha certa restaura: '+toast());
    if(!STUB)ok(fs.existsSync(path.join(data,'backups'))&&fs.readdirSync(path.join(data,'backups')).some(n=>n.startsWith('antes-restaurar')),'cópia "antes-restaurar" criada');
    await sleep(1000);
    // Fiscal com problema: o backup sai sem ele, a tela avisa e a lista marca
    if(!STUB){fs.writeFileSync(path.join(data,'fiscal.db'),'lixo'.repeat(1000));
      $('#toast').hidden=true;$('#bkNow').click();
      ok(await until(()=>/bad/.test(toast())&&/Backup criado sem o Fiscal/.test(toast())&&/ficou de fora/.test(toast())),'Fiscal danificado: aviso ao fazer backup: '+toast());
      ok(await until(()=>$('#bkList [data-sf]')&&/sem o Fiscal/.test($('#bkList [data-sf]').parentElement.textContent)),'lista marca o backup sem o Fiscal: '+$('#bkList').textContent);
      let perg='';w.ask=async t=>{perg=t;return false};if($('#bkList [data-sf]'))$('#bkList [data-sf]').click();await sleep(300);
      ok(/dados atuais do Fiscal continuam como estão/.test(perg),'confirmação avisa que o Fiscal atual fica: '+perg);
      perg='';const completo=$('#bkList [data-bk]:not([data-sf])');if(completo)completo.click();await sleep(300);
      ok(!!completo&&perg&&!/Fiscal/.test(perg),'backup completo não fala do Fiscal: '+perg)}
    w.eval('renderBk')({config:{},arquivos:[],ultimo:{quando:'2026-10-24T10:00:00',ok:true,erro:null,aviso:'Motivo de teste.'}});
    ok(/sem o Fiscal: Motivo de teste\./.test($('#bkMsg').textContent)&&$('#bkMsg').classList.contains('w'),'último automático sem o Fiscal fica em destaque: '+$('#bkMsg').textContent);
    // módulos: pacote inválido é recusado com a mensagem do servidor
    ok(/Nenhum módulo|Remover/.test($('#modList').textContent),'lista de módulos: '+$('#modList').textContent);
    $('#toast').hidden=true;setFile('#modFile','falso.cfmod',new Uint8Array([80,75,3,4,1,2,3]));
    ok(await until(()=>/bad/.test(toast())),'módulo inválido recusado: '+toast());
    // vários de uma vez: um recusado não impede o próximo, e o aviso cita cada arquivo
    {const el=$('#modFile'),n0=w.__calls.length,fl=['a.cfmod','b.cfmod'].map(n=>new w.File([new Uint8Array([1,2])],n));
      Object.defineProperty(el,'files',{value:fl,configurable:true});$('#toast').hidden=true;el.dispatchEvent(new w.Event('change'));
      ok(await until(()=>/a\.cfmod/.test(toast())&&/b\.cfmod/.test(toast())),'vários módulos: cada um tentado e citado: '+toast());
      ok(w.__calls.slice(n0).filter(c=>c.p==='/api/modulos/instalar').length===2,'uma chamada por arquivo')}
    // licença
    ok(/Código da máquina/.test($('#licInfo').textContent)&&$('#licInfo code'),'licença mostra o código da máquina: '+$('#licInfo').textContent);
    $('#toast').hidden=true;setFile('#licFile','falsa.cflic','{"cliente":"<img src=x onerror=alert(1)>"}');
    ok(await until(()=>/bad/.test(toast())),'licença inválida recusada: '+toast());
    ok(!$('#licInfo img')&&!$('#modList img'),'texto do servidor não vira HTML');
    if($('#modList [data-mod]')){const nm=$('#modList [data-mod]').dataset.mod;w.ask=async()=>true;$('#toast').hidden=true;$('#modList [data-mod]').click();
      ok(await until(()=>/removido/.test(toast())),'remover módulo: '+toast());
      ok(w.__calls.some(c=>c.p==='/api/modulos/remover'&&c.b.nome===nm),'remover manda o nome do módulo')}
    // aparelho da rede: rotas respondem 403 e os cartões somem
    w.__deny(true);w.showView('sistema');
    ok(await until(()=>$('#bk').hidden&&$('#mods').hidden&&$('#lic').hidden&&!$('#maqNote').hidden),'403: cartões escondidos e aviso de uma linha');
    w.close();
  }finally{killTree(srv)}
})().catch(e=>{console.log('FAIL erro: '+(e&&e.stack||e));process.exitCode=1}).finally(()=>process.exit());   // janela jsdom aberta não pode prender o processo
