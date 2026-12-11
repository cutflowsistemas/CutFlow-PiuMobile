const {JSDOM,VirtualConsole}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// rodar: NODE_PATH=tools/fiscal-web/node_modules node tests/fiscal_check.js   (PYTHON=... troca o interpretador)
// O fluxo da tela do Fiscal (o React compilado, no Shadow DOM) dentro do Piu Core, contra o server.py e o módulo reais:
// cadastrar cliente, importar XML, ver a nota e o diagnóstico, auditar, exportar e reler quando outro aparelho grava.
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-fiscal-ui-'));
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
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
const dorme=ms=>new Promise(r=>setTimeout(r,ms));
const url=u=>new URL(u,'http://127.0.0.1:'+PORT).href;
const api=async(m,rota,b=null,q={})=>{const r=await fetch(url('/api/local/fiscal/'+rota),{method:'POST',body:JSON.stringify({m,q,b})});if(!r.ok)throw Error(rota+' '+r.status+' '+await r.text());return(await r.json()).data};

// NF-e sintética: uma conforme e uma remessa com cClassTrib errado
const cnpj=b=>{for(const pesos of[[5,4,3,2,9,8,7,6,5,4,3,2],[6,5,4,3,2,9,8,7,6,5,4,3,2]]){const r=[...b].reduce((a,d,i)=>a+Number(d)*pesos[i],0)%11;b+=r<2?0:11-r}return b};
const dv=k=>{let soma=0,p=2;for(let i=k.length-1;i>=0;i--){soma+=Number(k[i])*p;p=p===9?2:p+1}const r=soma%11;return r<2?0:11-r};
const EMPRESA=cnpj('556677880001'),FORN=cnpj('112233440001');
function nfe(numero,cfop,cclass){
  const k=`412610${FORN}55001${String(numero).padStart(9,'0')}1${String(numero*7919%1e8).padStart(8,'0')}`,chave=k+dv(k);
  const lugar='<cMun>4115200</cMun><xMun>Maringá</xMun><UF>PR</UF>';
  return `<?xml version="1.0" encoding="UTF-8"?><nfeProc versao="4.00" xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe${chave}" versao="4.00"><ide><cUF>41</cUF><natOp>VENDA</natOp><mod>55</mod><serie>1</serie><nNF>${numero}</nNF><dhEmi>2026-10-20T10:00:00-03:00</dhEmi><tpNF>1</tpNF></ide><emit><CNPJ>${FORN}</CNPJ><xNome>Tecidos da Serra</xNome><enderEmit>${lugar}</enderEmit><CRT>3</CRT></emit><dest><CNPJ>${EMPRESA}</CNPJ><xNome>Oficina Modelo</xNome><enderDest>${lugar}</enderDest></dest><det nItem="1"><prod><cProd>1</cProd><xProd>Tecido linho</xProd><NCM>52093100</NCM><CFOP>${cfop}</CFOP><uCom>UN</uCom><qCom>1.0000</qCom><vUnCom>100.00</vUnCom><vProd>100.00</vProd></prod><imposto><ICMS><ICMS00><CST>00</CST><vICMS>12.00</vICMS></ICMS00></ICMS><PIS><PISAliq><CST>01</CST><vPIS>1.65</vPIS></PISAliq></PIS><COFINS><COFINSAliq><CST>01</CST><vCOFINS>7.60</vCOFINS></COFINSAliq></COFINS><IBSCBS><CST>${cfop==='5949'?'410':'000'}</CST><cClassTrib>${cclass}</cClassTrib></IBSCBS></imposto></det><total><ICMSTot><vProd>100.00</vProd><vNF>100.00</vNF></ICMSTot></total></infNFe></NFe><protNFe versao="4.00"><infProt><chNFe>${chave}</chNFe><nProt>1${String(numero).padStart(14,'0')}</nProt><cStat>100</cStat></infProt></protNFe></nfeProc>`;
}

(async()=>{
  const srv=await startServer(),erros=[];
  let dom=null,modulo=null;
  try{
    const vc=new VirtualConsole();
    vc.on('jsdomError',e=>{if(!/Could not parse CSS|Not implemented/.test(e.message))erros.push(e.message+(e.detail&&e.detail.message?' '+e.detail.message:''))});
    vc.on('error',(...a)=>erros.push(a.map(String).join(' ').slice(0,300)));
    const baixados=[];
    dom=await JSDOM.fromURL(url('/'),{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,virtualConsole:vc,beforeParse(w){
      w.fetch=(u,o)=>fetch(url(u),o);
      w.matchMedia=w.matchMedia||(q=>({matches:false,media:q,onchange:null,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){},dispatchEvent(){return false}}));
      w.Element.prototype.scrollIntoView=function(){};
      w.Element.prototype.scrollTo=w.Element.prototype.scrollTo||function(){};
      w.scrollTo=function(){};
      w.ResizeObserver=w.ResizeObserver||class{observe(){}unobserve(){}disconnect(){}};   // o jsdom não tem
      w.URL.createObjectURL=b=>{baixados.push(b);return'blob:teste'};w.URL.revokeObjectURL=()=>{};
      w.HTMLAnchorElement.prototype.click=function(){if(this.download)baixados.nome=this.download;else this.dispatchEvent(new w.MouseEvent('click',{bubbles:true,cancelable:true,composed:true,button:0}))};
      Object.defineProperty(w,'crypto',{value:require('crypto').webcrypto});
      w.addEventListener('error',e=>erros.push(e.message));
    }});
    const w=dom.window,d=w.document;
    const sombra=()=>d.getElementById('fiscalboard')?.shadowRoot;
    const $=s=>sombra()?.querySelector(s),$$=s=>[...(sombra()?.querySelectorAll(s)||[])];
    const texto=()=>$('fx-body')?.textContent||'';
    async function espera(cond,oque,ms=20000){
      for(const t0=Date.now();Date.now()-t0<ms;await dorme(50)){const r=await cond();if(r)return r}
      throw Error('não aconteceu: '+oque+' | tela: '+texto().slice(0,600)+' | erros: '+JSON.stringify(erros.slice(0,3)));
    }
    const botao=(rotulo,sel='button,a')=>$$(sel).find(b=>b.textContent.trim()===rotulo||b.getAttribute('aria-label')===rotulo);
    const clica=el=>el.dispatchEvent(new w.MouseEvent('click',{bubbles:true,cancelable:true,composed:true,button:0}));
    const escreve=(el,v)=>{Object.getOwnPropertyDescriptor(w.HTMLInputElement.prototype,'value').set.call(el,v);el.dispatchEvent(new w.Event('input',{bubbles:true}))};
    const ir=async(tela)=>{clica(await espera(()=>$$('nav.side a').find(a=>a.textContent.trim()===tela),'item '+tela+' no menu'));await espera(()=>$('h1')&&$$('h1').some(h=>h.textContent.includes(tela==='Importar'?'Importar notas':tela)),'tela '+tela)};

    await espera(()=>{try{return w.NestLocal.views.fiscal}catch(e){return null}},'o módulo registrar a tela',30000);
    modulo=w.NestLocal.views.fiscal;
    await espera(()=>d.querySelector('.nav[data-view="fiscal"]'),'o botão Fiscal na barra');
    ok(!sombra(),'o app só é montado quando a tela é aberta');
    w.eval("showView('fiscal')");
    await espera(()=>$('nav.side'),'o app montar dentro do Shadow DOM');
    ok(d.querySelector('main').dataset.view==='fiscal'&&w.location.hash.startsWith('#fiscal'),'a tela abre e o endereço ganha #fiscal');

    await ir('Clientes');
    clica(await espera(()=>botao('Novo cliente')||botao('Cadastrar cliente'),'botão de novo cliente'));
    await espera(()=>$('#cf-cnpj')||d.querySelector('#cf-cnpj'),'o formulário de cliente');
    const campo=s=>$(s)||d.querySelector(s);   // a janela é um portal do módulo
    escreve(campo('#cf-cnpj'),EMPRESA);escreve(campo('#cf-name'),'Oficina Modelo');
    const salvar=[...campo('#cf-cnpj').closest('form').querySelectorAll('button')].find(b=>b.type==='submit');
    clica(salvar);
    await espera(async()=>(await api('GET','clients')).length===1,'o cliente gravado no servidor');
    await espera(()=>texto().includes('Oficina Modelo'),'o cliente na tela');
    ok(true,'cliente cadastrado pela tela');

    await ir('Importar');
    const entrada=await espera(()=>$('input[type="file"]'),'o campo de arquivo');
    const alvo=(await api('GET','clients'))[0].id;
    const arquivos=[new w.File([nfe(501,'5102','000001')],'nota-501.xml'),new w.File([nfe(502,'5949','000001')],'nota-502.xml')];
    Object.defineProperty(entrada,'files',{configurable:true,value:arquivos});
    entrada.dispatchEvent(new w.Event('change',{bubbles:true}));
    await espera(async()=>{const u=await api('GET','uploads');return u.length===2&&u.every(x=>x.status==='CONCLUIDO')},'os dois envios concluídos');
    await espera(()=>texto().includes('nota-501.xml')&&texto().includes('nota-502.xml'),'os envios na lista da tela');
    ok((await api('GET','notes',null,{clientId:alvo})).total===2,'duas notas importadas pela tela');

    await ir('Notas');
    await espera(()=>$$('tbody tr').length===2&&texto().includes('Tecidos da Serra'),'as duas notas na tabela');
    ok(true,'a lista de notas mostra o fornecedor');
    const linha=$$('tbody tr').find(tr=>tr.textContent.includes('502'));
    clica(linha);
    await espera(()=>$('aside.drawer.on')&&$('aside.drawer.on').textContent.includes('Tecido linho'),'a gaveta com o item da nota');
    ok(/nota=/.test(w.location.hash),'o endereço guarda a nota aberta');
    const detalhe=await api('GET','notes/'+(await api('GET','notes',null,{clientId:alvo,q:'502'})).rows[0].id);
    const achado=detalhe.checks.find(c=>c.severity==='erro');
    ok(achado&&$('aside.drawer.on').textContent.includes(achado.title),'o diagnóstico mostra a regra que falhou');

    await ir('Auditoria');
    await espera(()=>achado&&texto().includes(achado.title),'a regra com erro na auditoria');
    clica(botao('Rodar auditoria'));
    await espera(()=>texto().includes('Auditoria concluída: 2 notas'),'o aviso de auditoria concluída');
    ok(true,'auditoria rodada pela tela');
    clica(await espera(()=>botao('Exportar')||$$('button').find(b=>/Exportar/.test(b.textContent)),'o botão de exportar'));
    clica(await espera(()=>$$('button,[role="menuitem"]').find(b=>/CSV/.test(b.textContent)),'a opção CSV'));
    await espera(()=>baixados.length&&baixados.nome,'o arquivo baixado');
    ok(baixados.nome==='auditoria-'+EMPRESA+'.csv','exportação baixa o CSV do cliente');

    // outro aparelho grava: o Piu Core chama refresh() quando a revisão muda e a tela relê sem remontar
    await ir('Clientes');
    const antes=$('fx-body');
    await api('POST','clients',{name:'Marcenaria Nova',cnpj:cnpj('998877660001'),regime:'MEI'});
    await modulo.refresh();
    await espera(()=>texto().includes('Marcenaria Nova'),'o cliente criado por fora aparecer');
    ok($('fx-body')===antes&&modulo.rev()>0,'refresh() relê os dados sem remontar a tela');

    w.eval("showView('produtos')");
    await espera(()=>!w.location.hash.startsWith('#fiscal'),'o endereço voltar a ser o do Piu Core');
    ok(true,'sair da tela devolve o endereço');
    ok(!erros.length,'nenhum erro de script no fluxo: '+JSON.stringify(erros.slice(0,5)));
  }finally{
    try{modulo&&modulo.remover&&modulo.remover();dom&&dom.window.close()}catch(e){}
    killTree(srv);try{fs.rmSync(data,{recursive:true,force:true,maxRetries:5,retryDelay:200})}catch(e){}
  }
})().catch(e=>{console.log('FAIL '+e.message);process.exitCode=1;}).finally(()=>setTimeout(()=>process.exit(process.exitCode||0),300).unref());
