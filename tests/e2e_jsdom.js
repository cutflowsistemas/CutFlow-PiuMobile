const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/e2e_jsdom.js   (PYTHON=... troca o interpretador)
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-e2e-'));
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3');
let PORT=0;
// porta livre escolhida pelo próprio servidor (porta 0); ele imprime a porta na 1a linha
function startServer(){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from http.server import ThreadingHTTPServer;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
  const p=spawn(PY,[...(PY==='py'?['-3']:[]),'-c',code],{env:{...process.env,NEST_DATA:data}});
  let out='';p.stderr.on('data',d=>{if(process.env.E2E_VERBOSE)process.stderr.write(d)});
  p.stdout.on('data',d=>{out+=d;const m=/^(\d+)\s/.exec(out);if(m&&!PORT){PORT=+m[1];res(p)}});
  p.on('exit',c=>rej(new Error('servidor saiu com código '+c)));
  setTimeout(()=>rej(new Error('servidor não subiu em 15 s')),15000).unref();
})}
function killTree(p){if(!p||p.exitCode!==null)return;if(process.platform==='win32')spawnSync('taskkill',['/T','/F','/PID',String(p.pid)]);else p.kill('SIGKILL')}
const dxf=(items)=>{let o='0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n';for(const it of items)o+=it;return o+'0\nENDSEC\n0\nEOF\n'};
const rect=(x,y,w,h)=>`0\nLWPOLYLINE\n8\n0\n90\n4\n70\n1\n10\n${x}\n20\n${y}\n10\n${x+w}\n20\n${y}\n10\n${x+w}\n20\n${y+h}\n10\n${x}\n20\n${y+h}\n`;
const circ=(x,y,r)=>`0\nCIRCLE\n8\n0\n10\n${x}\n20\n${y}\n40\n${r}\n`;
async function boot(){
  const dom=await JSDOM.fromURL('http://127.0.0.1:'+PORT+'/',{runScripts:'dangerously',resources:'usable',pretendToBeVisual:true,beforeParse(w){
    w.fetch=(u,o)=>fetch(new URL(u,'http://127.0.0.1:'+PORT).href,o);
    w.matchMedia=w.matchMedia||(q=>({matches:false,media:q,onchange:null,addListener(){},removeListener(){},addEventListener(){},removeEventListener(){},dispatchEvent(){return false}}));
    w.Element.prototype.scrollIntoView=w.Element.prototype.scrollIntoView||function(){};
    Object.defineProperty(w,'crypto',{value:require('crypto').webcrypto});
    w.File.prototype.arrayBuffer=function(){return new Promise(r=>{const fr=new w.FileReader();fr.onload=()=>r(fr.result);fr.readAsArrayBuffer(this)})};
    w.TextDecoder=TextDecoder;w.URL.createObjectURL=b=>{w.__blobs=(w.__blobs||[]);w.__blobs.push(b);return 'blob:x'};w.URL.revokeObjectURL=()=>{};
    w.HTMLAnchorElement.prototype.click=function(){w.__dl=(w.__dl||[]);w.__dl.push(this.download)};
    w.addEventListener('error',e=>console.log('PAGE ERROR',e.message));
  }});
  const t0=Date.now();
  while(Date.now()-t0<30000){
    try{const S=dom.window.eval('S'),el=dom.window.document.querySelector('#saved');
      if(S&&S.projectId&&el&&/salvo|servidor/.test(el.textContent))break}catch(e){}
    await new Promise(r=>setTimeout(r,100));
  }
  return dom.window}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
(async()=>{
  const srv=await startServer();
  try{
    let w=await boot(),$=s=>w.document.querySelector(s);
    ok(!!$('#prodboard')&&/salvo|servidor/.test($('#saved').textContent),'página carrega e conecta ao servidor: '+$('#saved').textContent);
    // sem tela de projetos: a área de encaixe interna já vem aberta
    ok(w.eval('S').projectId==='mesa','área de encaixe aberta');
    // importar 2 arquivos (15 mm e 18 mm do mesmo modelo) + duplicado
    const mk=(n,c)=>new w.File([c],n,{type:'text/plain'});
    const f15=mk('Bacio_15mm.dxf',dxf([rect(0,0,300,200),circ(150,100,30)])),f18=mk('Bacio_18mm.dxf',dxf([rect(0,0,300,200),circ(150,100,35)])),dup=mk('Copia.dxf',dxf([rect(0,0,300,200),circ(150,100,30)]));
    const lateral=mk('Lateral.dxf',dxf([rect(0,0,500,80)]));
    await w.startImport([f15,f18,dup,lateral]);await sleep(500);
    ok(!$('#impModal').hidden,'tela de revisão aberta');
    const rows=w.eval('IMP').rows;
    ok(rows[0].th===15&&rows[0].thSrc.includes('nome'),'espessura 15 inferida do nome e marcada como inferida');
    ok(rows[1].th===18,'espessura 18 inferida');
    ok(rows[2].dup&&!rows[2].include,'arquivo idêntico detectado por hash e desmarcado: '+rows[2].dup);
    ok(rows[3].thSrc==='padrão','lateral sem espessura = padrão (pendência)');
    // cria modelo e atribui
    $('#setName').value='Bacio de poltrona';
    w.eval('S').sets.push({id:'mbacio',name:'Bacio de poltrona',color:'#4cc9f0',isolate:false,together:false});
    rows[0].model='mbacio';rows[1].model='mbacio';w.impRender();
    $('#impOk').click();await sleep(300);
    ok(w.eval('S').parts.length===3,'3 peças importadas (duplicado ignorado): '+w.eval('S').parts.length);
    const b15=w.eval('S').parts.find(p=>p.th===15),b18=w.eval('S').parts.find(p=>p.th===18);
    ok(w.partColor(b15)===w.partColor(b18)&&w.partColor(b15)==='#4cc9f0','mesma cor do modelo em 15 mm e 18 mm');
    ok(w.eval('S').parts.find(p=>p.name.startsWith('Lateral')).groupId==='','lateral sem modelo = pendente');
    await w.flush();await sleep(300);
    // encaixar (motor do navegador)
    $('#srv').checked=false;$('#secs').value='10';$('#go').click();
    for(let i=0;i<120&&!/^Pronto/.test($('#nmsg').textContent);i++)await sleep(500);
    ok(!!w.eval('S').res,'encaixe concluído');
    // exportar EPS da aba atual
    const origAsk=w.ask;let askText='';w.ask=async t=>{askText=t;return true};
    console.log('DBG disabled',$('[data-x=eps][data-xm=each]').disabled,'tab',w.eval('S').tab,'snap',!!w.eval('S').snap,'nmsg',$('#nmsg').textContent);
    $('[data-x=eps][data-xm=each]').click();await sleep(1500);
    console.log('DBG toast',$('#toast').textContent);console.log(askText.split('\n').slice(0,6).join(' | '));
    ok((w.__dl||[]).some(n=>/^01-1[58]MM-Aco_carbono-ENCAIXE\.eps$/.test(n)),'EPS com nome padrão chapa-espessura-material-planejamento: '+JSON.stringify(w.__dl));
    const blob=w.__blobs[w.__blobs.length-1],blobText=await new Promise(r=>{const fr=new w.FileReader();fr.onload=()=>r(fr.result);fr.onerror=()=>r('');fr.readAsText(blob)});// o Blob do jsdom não tem .text()
    ok(/^%!PS-Adobe-3.0 EPSF-3.0/.test(blobText||''),'conteúdo EPS válido');
    ok(/pendentes de classificação/.test(askText),'aviso de peças sem modelo na revisão antes de exportar');
    $('[data-x=eps][data-xm=each]').click();await sleep(1500);
    ok(new Set(w.__dl).size===w.__dl.length/2,'exportar de novo gera os mesmos nomes (a ordem de corte não muda)');
    // ajuste manual: clicar pega a peça, ela gira na mão, clicar de novo solta
    w.svgPoint=(svg,x,y)=>[x,y];   // jsdom não tem layout: coordenada da tela = mm da chapa
    const ev=(el,type,x,y,o={})=>el.dispatchEvent(new w.MouseEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:0,...o}));
    const key=(k,o={})=>w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:k,bubbles:true,...o}));
    $('#manOn').click();
    const MAN=w.eval('MAN'),gr=()=>w.eval('S').res[w.eval('S').tab],g=w.eval('S').groups[w.eval('S').tab];
    const pc=()=>$('#stage svg[data-si="0"] path.pc[data-pi="0"]'),sv=()=>$('#stage svg[data-si="0"]');
    const q0=gr().sheets[0].placed[0],a0=q0.a;
    ev(pc(),'pointerdown',q0.x+1,q0.y+1);ev(pc(),'pointerup',q0.x+1,q0.y+1);
    ok(MAN.carry&&MAN.carry.src==='sheet'&&!MAN.carry.justPicked,'clique pega a peça (fica na mão)');
    ok(/na mão/.test($('#manInfo').textContent)&&/Clique/.test($('.man-hint').textContent),'barra mostra a peça na mão e a dica de soltar');
    key('r');const a1=MAN.carry.a;
    ok(q0.it.rot==='0'||a1!==a0,'R gira a peça na mão: '+a0+'° → '+a1+'°');
    key('R',{shiftKey:true});ok(MAN.carry.a===a0,'Shift+R volta o giro');
    const c=MAN.carry,tx=g.w-c.w-60,ty=g.h-c.h-60;
    ev(sv(),'pointermove',tx+c.ox,ty+c.oy);await sleep(60);
    ok(!!$('#stage path.carry')&&!$('#stage path.carry').classList.contains('bad'),'peça na mão desenhada no cursor, verde onde cabe');
    ev(sv(),'pointermove',-200,-200);await sleep(60);
    ok($('#stage path.carry').classList.contains('bad'),'vermelha onde invade a margem');
    const u0=MAN.undo.length;ev(sv(),'pointerdown',-200,-200);ev(sv(),'pointerup',-200,-200);
    ok(!!MAN.carry&&MAN.undo.length===u0,'clicar onde não cabe: continua na mão, nada gravado');
    ev(sv(),'pointerdown',tx+c.ox,ty+c.oy);ev(sv(),'pointerup',tx+c.ox,ty+c.oy);
    const q1=gr().sheets[0].placed[0];
    ok(!MAN.carry&&Math.abs(q1.x-tx)<0.01&&Math.abs(q1.y-ty)<0.01&&MAN.undo.length===u0+1,'segundo clique solta no lugar: '+q1.x.toFixed(1)+','+q1.y.toFixed(1));
    ev(pc(),'pointerdown',q1.x+1,q1.y+1);ev(pc(),'pointerup',q1.x+1,q1.y+1);key('Escape');
    ok(!MAN.carry&&gr().sheets[0].placed[0].x===q1.x,'Esc devolve a peça sem mexer');
    // arrastar e soltar continua funcionando
    ev(pc(),'pointerdown',q1.x+1,q1.y+1);ev(sv(),'pointermove',q1.x-29,q1.y+1);ev(sv(),'pointerup',q1.x-29,q1.y+1);
    ok(!MAN.carry&&Math.abs(gr().sheets[0].placed[0].x-(q1.x-30))<0.01,'arrastar e soltar move a peça');
    // bandeja: Delete com a peça na mão guarda; clicar na bandeja pega de volta
    const n0=gr().sheets[0].placed.length,f0=(gr().fail||[]).length;
    ev(pc(),'pointerdown',gr().sheets[0].placed[0].x+1,gr().sheets[0].placed[0].y+1);ev(pc(),'pointerup',0,0);key('Delete');
    ok(gr().sheets[0].placed.length===n0-1&&gr().fail.length===f0+1&&!MAN.carry,'Delete com a peça na mão leva para a bandeja');
    const tb=()=>$(`[data-tray="${f0}"]`);ev(tb(),"pointerdown",0,0);ev(tb(),"pointerup",0,0);
    ok(MAN.carry&&MAN.carry.src==='tray','clique na bandeja pega a peça');
    ok($('#carryGhost')&&$('#carryGhost').style.display==='block','peça da bandeja aparece no cursor logo ao pegar');
    ok(!$('#carryHud').hidden&&!!$('#carryHud [data-hud="r"]'),'painel de giro aparece com a peça na mão');
    const ta=MAN.carry.a;$('#carryHud [data-hud="r"]').click();
    ok(MAN.carry.it.rot==='0'||MAN.carry.a!==ta,'botão ↻ do painel gira a peça na mão');$('#carryHud [data-hud="l"]').click();
    const t=MAN.carry,ux=g.w-t.w-60,uy=g.h-t.h-60;ev(sv(),'pointermove',ux+t.ox,uy+t.oy);await sleep(60);
    ok($('#carryGhost').style.display==='none'&&!!$('#stage path.carry'),'sobre a chapa: some o fantasma, vale a prévia na chapa');ev(sv(),'pointerdown',ux+t.ox,uy+t.oy);ev(sv(),'pointerup',ux+t.ox,uy+t.oy);
    ok(!MAN.carry&&gr().sheets[0].placed.length===n0&&gr().fail.length===f0,'da bandeja para a chapa com dois cliques');
    ok($('#carryHud').hidden,'painel some ao soltar');
    key('z',{ctrlKey:true});ok(gr().fail.length===f0+1,'Ctrl+Z desfaz a colocação');
    $('#manOn').click();
    await w.flush();await sleep(300);
    await w.flush?.();w.close();
    // reinício: nova página, mesmo servidor/dados
    w=await boot();$=s=>w.document.querySelector(s);
    ok(w.eval('S').projectId&&w.eval('S').parts.length===3,'após reabrir: projeto e 3 peças restaurados');
    ok(w.eval('S').sets.some(s=>s.id==='mbacio'&&s.color==='#4cc9f0'),'cor do modelo persistida após reiniciar');
    const st=JSON.parse(fs.readFileSync(path.join(data,'store.json'),'utf8'));
    ok(!st.history&&!st.exports,'store.json não carrega mais histórico nem exportações');
    const hist=fs.readFileSync(path.join(data,'history.jsonl'),'utf8').trim().split(/\n/).map(JSON.parse);
    const kinds=hist.map(h=>h.kind);
    ok(['import','export'].every(k=>kinds.includes(k)),'histórico: '+kinds.join(', '));
    const ex=fs.readFileSync(path.join(data,'exports.jsonl'),'utf8').trim().split(/\n/).map(JSON.parse)[0].detail;
    ok(ex.files[0].ok&&ex.files[0].sources.length>0&&ex.project.code==='MESA','exportação registrada com origem, projeto e validação');
    // produto novo: base separada da área de encaixe
    await w.eval('newProduct')();await sleep(600);
    ok(w.eval('PR').id&&w.eval('PR').doc.parts.length===0&&w.eval('S').parts.length===3,'novo produto começa vazio e não mexe no encaixe');
    // CDR: o navegador manda para /api/cdr e lê o DXF de volta (aqui, a saída real do conversor para tests/fixtures/amostra.cdr)
    {const cdrDxf=fs.readFileSync(path.join(__dirname,'fixtures','amostra_cdr.dxf'),'utf8'),real=w.fetch,sent=[];
     w.fetch=(u,o)=>{if(u==='/api/cdr'){sent.push(o);return Promise.resolve(new Response(cdrDxf))}return real(u,o)};
     const row=await w.analyze(new w.File(['CDR'],'Placa_6mm.cdr'));
     const dims=row.parts.map(p=>Math.round(p.w)+'x'+Math.round(p.h)).sort().join(' ');
     ok(sent.length===1&&decodeURIComponent(sent[0].headers['X-Filename'])==='Placa_6mm.cdr','CDR vai para /api/cdr com o nome');
     ok(!row.err&&row.th===6&&dims==='100x100 145x100 300x200 50x50 50x50','CDR vira peças em mm (placa, peça curva até x=545, grupo, PowerClip): '+(row.err||dims));
     ok(row.warn.some(x=>/texto/.test(x)),'texto do CDR ignorado com aviso: '+row.warn.join('; '));
     w.fetch=(u,o)=>u==='/api/cdr'?Promise.resolve(new Response('Não foi possível ler este CDR (x).',{status:400})):real(u,o);
     const bad=await w.analyze(new w.File(['x'],'Ruim.cdr'));
     ok(/Não foi possível ler este CDR/.test(bad.err)&&!bad.parts.length,'CDR ilegível mostra o erro do servidor na revisão');
     w.fetch=real}
    await w.flush?.();w.close();
  }finally{killTree(srv)}
})().catch(e=>{console.log('FAIL erro: '+(e&&e.stack||e));process.exitCode=1}).finally(()=>process.exit());   // janela jsdom aberta não pode prender o processo
