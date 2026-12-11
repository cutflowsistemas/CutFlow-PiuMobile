const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/e2e_jsdom.js   (PYTHON=... troca o interpretador)
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-e2e-'));
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3');
let PORT=0;
// porta livre escolhida pelo próprio servidor (porta 0); ele imprime a porta na 1a linha
function startServer(){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from http.server import ThreadingHTTPServer;ThreadingHTTPServer.request_queue_size=64;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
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
    // prévia do PDF em folhas A4: mesma divisão do PDF (chapas por folha), cabeçalho/rodapé, navegação e ao vivo
    {const real=w.document.createElement.bind(w.document),mkc=()=>new Proxy({},{get:(t,k)=>k in t?t[k]:(k==='measureText'?()=>({width:100}):()=>{}),set:(t,k,v)=>{t[k]=v;return true}});
     w.document.createElement=t=>{if(t!=='canvas')return real(t);const c=real('canvas');c.getContext=mkc;return c};
     let m;try{m=w.eval('reportModel')()}catch(e){ok(false,'reportModel: '+e.message)}
     if(m){const n=m.order.length,sh=w.eval('showModel'),pm=w.eval('pageModel');
       for(const per of['1','2','4','8']){$('#pdfPer').value=per;const P=pm(m,true);
         ok(P.per===+per&&P.pages.length===Math.max(1,Math.ceil(n/+per))&&P.pages.flat().length===n&&P.pages.every(p=>p.length<=+per),'pageModel '+per+' por folha: '+P.pages.length+' folha(s) para '+n+' chapa(s)')}
       $('#pdfPer').value='1';sh(m);
       const pgs=[...$('#modalBody').querySelectorAll('.pv-page')];
       ok(pgs.length===n&&pgs.every((p,i)=>p.querySelector('.pv-ft').textContent.includes('Página '+(i+1)+' de '+n)),'prévia: uma folha A4 por chapa, com "Página i de n"');
       ok(pgs.every(p=>p.querySelector('.pv-hd'))&&pgs.filter(p=>p.querySelector('.pv-sum')).length===1&&!!pgs[0].querySelector('.pv-sum'),'prévia: cabeçalho em todas e resumo só na 1ª folha');
       ok($('#pvPg').textContent.endsWith(' de '+n)&&/1 por folha/.test($('#pvOpt').textContent),'prévia: indicador de página e resumo das opções: '+$('#pvPg').textContent+' / '+$('#pvOpt').textContent);
       $('#modal').hidden=false;$('#pdfPer').value='8';$('#pdfPer').dispatchEvent(new w.Event('change'));
       ok($('#modalBody').querySelectorAll('.pv-page').length===Math.max(1,Math.ceil(n/8)),'prévia ao vivo: trocar chapas por folha redesenha');
       $('#pdfOutline').checked=true;$('#pdfOutline').dispatchEvent(new w.Event('change'));
       ok(/só contorno/.test($('#pvOpt').textContent),'prévia ao vivo: "só contorno" aparece no resumo');
       $('#pdfOutline').checked=false;$('#pdfOutline').dispatchEvent(new w.Event('change'));
       $('#pvBar [data-z="1.5"]').click();ok($('#pvPages').style.getPropertyValue('--pvz')==='1.5','zoom 150%');
       $('#pvBar [data-z="fit"]').click();$('#modal').hidden=true;$('#pdfPer').value='auto'}
     w.document.createElement=real}
    const blob=w.__blobs[w.__blobs.length-1],blobText=await new Promise(r=>{const fr=new w.FileReader();fr.onload=()=>r(fr.result);fr.onerror=()=>r('');fr.readAsText(blob)});// o Blob do jsdom não tem .text()
    ok(/^%!PS-Adobe-3.0 EPSF-3.0/.test(blobText||''),'conteúdo EPS válido');
    ok(/pendentes de classificação/.test(askText),'aviso de peças sem modelo na revisão antes de exportar');
    $('[data-x=eps][data-xm=each]').click();await sleep(1500);
    ok(new Set(w.__dl).size===w.__dl.length/2,'exportar de novo gera os mesmos nomes (a ordem de corte não muda)');
    // sobra pelo contorno das peças: degraus a `espaço` mm, maior retângulo livre
    {const Sx=w.eval('S'),k=Sx.tab,gg=Sx.groups[k],o=Sx.snap.opt,keep={rem:Sx.store.settings.remnant,start:o.start,dir:o.dir};
      ok(!!$('#remMode option[value="perfil"]'),'opção "Contorno das peças" no corte da sobra');
      Sx.store.settings.remnant={mode:'perfil',min:50};o.start='bl';o.dir='col';
      const gr0=()=>Sx.res[k].sheets[0],G=+w.eval('usedOf')(k).gap||0,fake={placed:[{x:50,y:50,w:100,h:200},{x:160,y:50,w:100,h:100}]},rr=w.remnantOf(k,fake);
      const want=[[0,0],[0,50-G],[260+G,50-G],[260+G,150+G],[150+G,150+G],[150+G,250+G],[0,250+G],[0,gg.h]];
      ok(rr&&rr.cut.length===1&&JSON.stringify(rr.cut[0].map(p=>p.map(v=>+v.toFixed(6))))===JSON.stringify(want.map(p=>p.map(v=>+v.toFixed(6)))),'degraus seguem as peças a '+G+' mm, linha contínua até a borda da chapa: '+JSON.stringify(rr&&rr.cut));
      const hit=(r,b)=>r[0]<b.x+b.w&&r[2]>b.x&&r[1]<b.y+b.h&&r[3]>b.y;
      ok(rr.rects.length===1&&!fake.placed.some(b=>hit(rr.rects[0],b))&&/^sobra \d+ × \d+ mm$/.test(rr.text),'retângulo da sobra livre de peças: '+rr.text);
      const real=w.remnantOf(k,gr0());
      ok(real&&(real.cut.length?real.cut.every(l=>l.every((p,i)=>(!i||p[0]===l[i-1][0]||p[1]===l[i-1][1])&&p[0]>=0&&p[0]<=gg.w&&p[1]>=0&&p[1]<=gg.h&&
        !gr0().placed.some(b=>p[0]>b.x-G+0.01&&p[0]<b.x+b.w+G-0.01&&p[1]>b.y-G+0.01&&p[1]<b.y+b.h+G-0.01))):/descarte/.test(real.text)),'no encaixe real: só degraus, dentro da chapa e a '+G+' mm das peças');
      // faixa de uma peça começando dentro do espaço de outra: a linha não pode encostar
      const f2={placed:[{x:10,y:100,w:100,h:100},{x:10,y:10,w:30,h:G+84}]},r2=w.remnantOf(k,f2);
      ok(r2.cut.length&&r2.cut.every(l=>l.every((p,i)=>!i||!f2.placed.some(b=>{const xa=Math.min(p[0],l[i-1][0]),xb=Math.max(p[0],l[i-1][0]),ya=Math.min(p[1],l[i-1][1]),yb=Math.max(p[1],l[i-1][1]);
        return xb>b.x-G+0.01&&xa<b.x+b.w+G-0.01&&yb>b.y-G+0.01&&ya<b.y+b.h+G-0.01}))),'degraus com faixas intercaladas: nenhum trecho a menos de '+G+' mm: '+JSON.stringify(r2.cut));
      Sx.store.settings.remnant={mode:'perfil',min:1e6};ok(/descarte/.test(w.remnantOf(k,fake).text),'sobra menor que a mínima: descarte');
      Sx.store.settings.remnant=keep.rem;o.start=keep.start;o.dir=keep.dir}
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
    ev(sv(),'pointermove',-5000,-5000);await sleep(60);
    ok($('#stage path.carry').classList.contains('bad'),'vermelha longe de qualquer lugar livre');
    {const r=w.carryCompute();ok(r&&Math.abs(r.q.x-(-5000-c.ox))<0.01&&Math.abs(r.q.y-(-5000-c.oy))<0.01,'sem lugar livre perto: a prévia fica no cursor')}
    const u0=MAN.undo.length;ev(sv(),'pointerdown',-5000,-5000);ev(sv(),'pointerup',-5000,-5000);
    ok(!!MAN.carry&&MAN.undo.length===u0,'clicar onde não cabe: continua na mão, nada gravado');
    // em cima da vizinha: com Alt fica vermelha; sem Alt pula para a posição livre mais próxima
    {const P=gr().sheets[0].placed,nb={...P[0],x:1000,y:600};P.push(nb);   // vizinha provisória (o encaixe do teste tem 1 peça por chapa)
      const cx=nb.x+nb.w/2-c.w/2+c.ox,cy=nb.y+nb.h/2-c.h/2+c.oy;
      ev(sv(),'pointermove',cx,cy,{altKey:true});await sleep(60);
      ok($('#stage path.carry').classList.contains('bad'),'com Alt, em cima da vizinha: vermelha (sem ímã)');
      ev(sv(),'pointermove',cx,cy);await sleep(60);const r=w.carryCompute();
      ok(r&&r.ok&&!$('#stage path.carry').classList.contains('bad')&&Math.hypot(r.q.x-(cx-c.ox),r.q.y-(cy-c.oy))<=Math.max(c.w,c.h)+12.01,
        'em cima da vizinha: pula para a posição livre mais próxima ('+(r&&r.q.x.toFixed(1))+','+(r&&r.q.y.toFixed(1))+')');
      const fx={placed:[{...nb,x:500,y:500}]},pq={...gr().sheets[0].placed[0],x:500+nb.w-5,y:500};
      w.nearestFit(fx,g,pq,-1);const need=w.eval("needOf")(w.bodyOf(pq),w.bodyOf(fx.placed[0]));
      const ob=w.bodyOf(fx.placed[0]),pb=w.bodyOf(pq);
      ok(Math.abs(pq.y-500)<0.01&&Math.abs(pb.bb[0]-(ob.bb[2]+need))<0.05,'vai para o encosto mais próximo (direita, mesma linha): bb '+pb.bb[0].toFixed(2)+' vs '+(ob.bb[2]+need).toFixed(2));
      {const tq={...pq,x:3,y:4};ok(w.nearestFit({placed:[]},{w:5,h:5},tq,-1)===false&&tq.x===3&&tq.y===4,'chapa menor que a peça: não cabe e a peça fica onde estava')}
      ok(w.fitsAt(fx,g,pq,-1)&&Math.abs(w.bodyGap(w.bodyOf(pq),w.bodyOf(fx.placed[0]),need+1)-need)<0.05,'peça sobreposta encosta a exatamente '+need+' mm da vizinha');P.pop()}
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
    // roda do mouse gira a peça na mão; botão do meio arrasta a vista; a barra sai da frente do cursor
    {const wh=(o={})=>$('#stage').dispatchEvent(new w.WheelEvent('wheel',{deltaY:100,bubbles:true,cancelable:true,...o}));
      const it0=MAN.carry.it,rot0=it0.rot;it0.rot='free';MAN.step=90;await sleep(130);
      const a0=MAN.carry.a;let e1=wh();ok(MAN.carry.a===((a0-90)%360+360)%360&&!e1,'roda sozinha gira a peça na mão (e não rola a lista)');
      wh();ok(MAN.carry.a===((a0-90)%360+360)%360,'duas voltas da roda em menos de 120 ms contam uma');
      await sleep(130);wh({deltaY:-100,shiftKey:true});ok(MAN.carry.a===a0,'Shift+roda continua girando (para o outro lado)');
      await sleep(130);const a1=MAN.carry.a;ok(wh({ctrlKey:true})&&MAN.carry.a===a1,'Ctrl+roda não gira (é o zoom)');
      it0.rot=rot0;
      const st=$('#stage'),cv=$('#stage .cv'),pe=(t,x,y,b)=>w.document.dispatchEvent(new w.MouseEvent(t,{bubbles:true,clientX:x,clientY:y,button:b})),pd=(el,x,y,b,t='pointerdown')=>el.dispatchEvent(new w.MouseEvent(t,{bubbles:true,cancelable:true,clientX:x,clientY:y,button:b}));
      const errs=[];w.addEventListener('error',e=>errs.push(e.message));cv.scrollLeft=40;cv.scrollTop=30;const carry0=MAN.carry,n1=gr().sheets[0].placed.length;
      ok(pd(cv,100,100,0,'mousedown')===true&&pd(cv,100,100,1,'mousedown')===false,'botão do meio: mousedown cancelado (sem autoscroll do navegador), botão esquerdo não');
      ok(pd(cv,100,100,0)===true&&!st.classList.contains('panning'),'botão esquerdo não inicia o arrasto da vista');
      ok(pd(cv,100,100,1)===false&&st.classList.contains('panning'),'botão do meio inicia o arrasto da vista');
      pe('pointermove',70,85,0);ok(cv.scrollLeft===70&&cv.scrollTop===45,'arrastar a vista move a chapa na direção do mouse: '+cv.scrollLeft+','+cv.scrollTop);
      pe('pointerup',70,85,0);ok(st.classList.contains('panning'),'soltar outro botão não termina o arrasto');
      pe('pointerup',70,85,1);ok(!st.classList.contains('panning'),'soltar o botão do meio termina o arrasto');
      pe('pointermove',0,0,0);ok(cv.scrollLeft===70&&!errs.length,'sem arrasto o mouse não rola a vista nem dá erro: '+errs);
      ok(MAN.carry===carry0&&gr().sheets[0].placed.length===n1,'o arrasto não pega nem solta peça');
      {const de={scrollTop:100,scrollHeight:0,clientHeight:0},d0=100;Object.defineProperty(w.document,"scrollingElement",{configurable:true,value:de});let v=30;Object.defineProperty(cv,'scrollTop',{configurable:true,get:()=>v,set:x=>{v=Math.max(0,Math.min(50,x))}});
        pd(cv,100,100,1);pe('pointermove',100,40,0);ok(v===50&&de.scrollTop===d0+40,'a chapa rola até o fim e o que sobra rola a lista: '+v+','+de.scrollTop);pe('pointerup',100,40,1);
        de.scrollTop=d0;v=30;pd(st,100,100,1);pe("pointermove",100,70,0);ok(de.scrollTop===d0+30&&v===30,'fora da chapa o arrasto rola só a lista: '+de.scrollTop);pe('pointerup',100,70,1);
        delete cv.scrollTop;cv.scrollTop=0;delete w.document.scrollingElement}
      ok(/roda do mouse giram/.test($('.man-hint').textContent)&&/roda apertada arrasta/.test($('.man-hint').textContent),'dica com a peça na mão cita a roda e o arrasto da vista');
      pd(cv,100,100,1);pe('pointercancel',100,100,1);ok(!st.classList.contains('panning'),'pointercancel termina o arrasto');
      const hud=$('#carryHud'),box=(l,t,r,b)=>{hud.getBoundingClientRect=()=>({left:l,top:t,right:r,bottom:b,width:r-l,height:b-t})};
      box(300,600,700,680);hud.classList.remove('top');
      ev(sv(),'pointermove',100,300);ok(!hud.classList.contains('top'),'ponteiro longe da barra: ela fica embaixo');
      ev(sv(),'pointermove',100,640);ok(!hud.classList.contains('top'),'ponteiro na altura da barra mas longe dela de lado: fica embaixo');
      ev(sv(),'pointermove',500,560);ok(!hud.classList.contains('top'),'ponteiro a mais de 24 px acima da barra: fica embaixo');
      ev(sv(),'pointermove',710,590);ok(hud.classList.contains('top'),'ponteiro a menos de 24 px ao lado da barra: ela sobe');hud.classList.remove('top');
      ev(sv(),'pointermove',500,590);ok(hud.classList.contains('top'),'ponteiro chegando na barra: ela sobe');
      box(300,72,700,152);ev(sv(),'pointermove',500,300);ok(hud.classList.contains('top'),'ponteiro longe da barra de cima: ela continua em cima');
      ev(sv(),'pointermove',500,170);ok(!hud.classList.contains('top'),'ponteiro chegando na barra de cima: ela volta para baixo');
      hud.classList.add("top");w.carryCancel();ok(hud.hidden&&!hud.classList.contains('top'),'sem peça na mão a barra some e volta para baixo');
      {const S2=w.eval('S');let turned=0;const t0=w.turnSel;w.turnSel=()=>{turned++};ok(wh()===true&&!turned,'sem peça na mão a roda não gira nem é cancelada (segue rolando a lista)');w.turnSel=t0;
        const man=S2.manual;S2.manual=false;const cv2=$('#stage .cv');ok(pd(cv2,100,100,1,'mousedown')===true&&pd(cv2,100,100,1)===true&&!st.classList.contains('panning'),'fora do ajuste manual o botão do meio não arrasta nem é cancelado');S2.manual=man;MAN.sel=null}
      const css=require('fs').readFileSync(require('path').join(__dirname,'..','index.html'),'utf8');
      ok(/\.carry-hud\{[^}]*pointer-events:none/.test(css)&&/\.carry-hud button\{[^}]*pointer-events:auto/.test(css)&&/\.carry-hud\.top\{[^}]*top:72px/.test(css),'CSS: barra não bloqueia o clique, botões sim, e sobe para 72px');
      ok(/\.panning/.test(css),'CSS: cursor de arrasto');
      ev(tb(),"pointerdown",0,0);ev(tb(),"pointerup",0,0)}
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
    // código do produto: opcional, vai para o arquivo e o índice, busca acha, repetido só avisa, cópia nasce sem código
    {const W=s=>w.eval(s),typ=(el,v)=>{el.value=v;el.dispatchEvent(new w.Event('input',{bubbles:true}));el.dispatchEvent(new w.Event('change',{bubbles:true}))};
     const id1=W('PR').id;ok($('#prodCode').value===''&&!$('#prodCode').readOnly&&$('#prodCodeDup').hidden,'produto novo: código vazio e editável, sem aviso');
     ok($('#prodSide .pcode').hidden,'sem código: resumo sem etiqueta');
     typ($('#prodCode'),'  MES-0042 ');ok(!$('#prodSide .pcode').hidden&&$('#prodSide .pcode').textContent==='MES-0042','resumo mostra o código enquanto digita');await W('prodFlush')();
     const f1=JSON.parse(fs.readFileSync(path.join(data,'product_'+id1+'.json'),'utf8'));
     ok(W('PR').doc.code==='MES-0042'&&f1.code==='MES-0042'&&W('prodIdx')().find(x=>x.id===id1).code==='MES-0042'&&$('#prodCode').value==='MES-0042','código sem espaços no produto, no arquivo e no índice');
     $('#prodEdit').checked=false;$('#prodEdit').dispatchEvent(new w.Event('change'));
     ok($('#prodCode').readOnly,'com Edição desligada o código fica só leitura');
     typ($('#prodCode'),'OUTRO');ok(W('PR').doc.code==='MES-0042','só leitura: digitar não muda o código');
     await W('dupProduct')();await sleep(300);const id2=W('PR').id;
     ok(id2!==id1&&W('PR').doc.code===''&&W('prodIdx')().find(x=>x.id===id2).code==='','cópia do produto nasce sem código');
     W('PR').edit=true;W('renderProduct')();typ($('#prodCode'),'mes-0042');
     ok(!$('#prodCodeDup').hidden&&/Código já usado em/.test($('#prodCodeDup').textContent),'código repetido (sem diferenciar maiúsculas) mostra aviso');
     await W('prodFlush')();ok(JSON.parse(fs.readFileSync(path.join(data,'product_'+id2+'.json'),'utf8')).code==='mes-0042','repetido só avisa: grava mesmo assim');
     typ($('#prodCode'),'');ok($('#prodCodeDup').hidden,'código vazio nunca é repetido');await W('prodFlush')();
     await W('openProduct')(null);$('#prodFilter').value='mes-00';$('#prodFilter').dispatchEvent(new w.Event('input'));
     const cards=[...w.document.querySelectorAll('#prodList [data-prod]')];
     ok(cards.length===1&&cards[0].dataset.prod===id1&&cards[0].querySelector('.pcode').textContent==='MES-0042','busca pelo código acha o produto e o card mostra o código');
     $('#prodFilter').value='';$('#prodFilter').dispatchEvent(new w.Event('input'));
     await W('openProduct')(id1);ok($('#prodCode').value==='MES-0042'&&$('#prodSide .pcode').textContent==='MES-0042','reabrir mantém o código (campo e resumo)');
     $('#prodEdit').checked=true;$('#prodEdit').dispatchEvent(new w.Event('change'))}   // os testes de importação abaixo editam este produto
    // visualizador do encaixe só em Encaixar: Exportar, Presets e Sistema mostram só o painel e não recolhem
    {const sv=w.eval('showView'),m=$('main');
     for(const v of['export','presets','sistema']){sv(v);sv(v,true);ok(m.dataset.view===v&&!m.classList.contains('nopanel'),v+': clicar de novo no menu não esconde o painel')}
     ok(!$('#xClose')&&!/ev-export|ev-presets|ev-sistema/.test(w.document.documentElement.innerHTML),'sem botão de fechar painel nem avisos do visualizador por tela');
     sv('encaixe');sv('encaixe',true);ok(m.classList.contains('nopanel'),'encaixe: o painel continua recolhível');sv('encaixe',true);sv('produtos')}
    // resultado do encaixe (kpi) só no módulo Encaixar; materiais nascem recolhidos e a expansão é lembrada
    {const sv=w.eval('showView');
     for(const v of['produtos','planejamento','export'])sv(v),ok(['#kpi','#saved','#go'].every(s=>$(s).hidden),'kpi, "salvo" e botão Encaixar ocultos em '+v);
     sv('encaixe');ok(['#kpi','#saved','#go'].every(s=>!$(s).hidden),'kpi, "salvo" e botão visíveis em encaixe');
     const gs=[...w.document.querySelectorAll('#groups .grp')];
     ok(gs.length>0&&gs.every(g=>g.classList.contains('min')&&g.querySelector('[data-gmin]').getAttribute('aria-expanded')==='false'),'materiais nascem recolhidos');
     const k=gs[0].dataset.k;gs[0].querySelector('[data-gmin]').click();ok(!gs[0].classList.contains('min'),'seta expande o material');
     w.eval('render()');ok(!w.document.querySelector('#groups .grp[data-k="'+k+'"]').classList.contains('min'),'material expandido continua expandido ao redesenhar');
     w.document.querySelector('#groups .grp[data-k="'+k+'"] [data-gmin]').click();sv('produtos')}
    // relatório econômico: fundo branco, cotas maiores e peças só com contorno (espessura escolhida)
    {const calls=[],mk=()=>new Proxy({},{get:(t,k)=>k in t?t[k]:(k==='measureText'?()=>({width:100}):(...a)=>{calls.push([k,...a])}),set:(t,k,v)=>{t[k]=v;calls.push(['set:'+k,v]);return true}});
     const real=w.document.createElement.bind(w.document);let ctxs=[];
     w.document.createElement=t=>{if(t!=='canvas')return real(t);const c=real('canvas');c.getContext=()=>{const x=mk();ctxs.push(x);return x};return c};
     const sheet={placed:[{x:0,y:0,rings:[[[0,0],[10,0],[10,10]]],it:{A:50,color:'#ff6a1a'}}]},g={w:1850,h:2750};
     const run=()=>{calls.length=0;w.eval('drawSheet')(sheet,g,20,null,true,1140);return calls.map(c=>c.join(':')).join('|')};
     const off=run();
     ok(/set:fillStyle:#ffffff\|fillRect:0:0/.test(off),'fundo do desenho da chapa é branco');
     ok(/fill:evenodd/.test(off),'sem a opção: peças preenchidas');
     $('#pdfOutline').checked=true;$('#pdfLw').value='8';
     const on=run();
     ok(!/fill:evenodd/.test(on),'só contorno: peças sem preenchimento');
     ok(/set:lineWidth:8/.test(on),'só contorno: espessura escolhida (8)');
     ok(w.eval('pdfOpts')().outline&&w.eval('pdfOpts')().lw===8,'pdfOpts lê opção e espessura');
     w.eval('S').pdf={bytes:1,name:'x',fingerprint:'x'};$('#pdfOutline').checked=false;$('#pdfOutline').dispatchEvent(new w.Event('change'));
     ok(w.eval('S').pdf===null&&$('#pdfLwBox').hidden,'mudar a opção invalida o PDF e esconde a espessura');
     $('#pdfOutline').checked=true;$('#pdfOutline').dispatchEvent(new w.Event('change'));ok(!$('#pdfLwBox').hidden,'espessura aparece com a opção marcada');
     const fa=w.eval('fingerprint')({job:'j',preset:{},opt:{},rulesText:'',totals:{},legend:[],groups:[]});$('#pdfOutline').checked=false;
     ok(fa!==w.eval('fingerprint')({job:'j',preset:{},opt:{},rulesText:'',totals:{},legend:[],groups:[]}),'a opção entra no fingerprint do PDF');
     w.document.createElement=real;$('#pdfLw').value='5';$('#pdfOutline').dispatchEvent(new w.Event('change'))}
    // temas de cor (Sistema › Tema): aplicar, persistir, voltar ao padrão, ignorar valor inválido; contraste de cada tema
    {const sv=w.eval('showView'),html=w.document.documentElement,grid=()=>[...w.document.querySelectorAll('#temaGrid [data-tema-id]')];
     sv('sistema');const T=w.eval('TEMAS');
     ok(grid().length===T.length&&T.length===8&&T.some(t=>t.id==='piucore')&&grid().filter(b=>b.getAttribute('aria-pressed')==='true').length===1,'aba Sistema lista Padrão + 7 temas (com o Piu Core), um marcado');
     const pick=id=>{grid().find(b=>b.dataset.temaId===id).click()};
     pick('lima');ok(html.dataset.tema==='lima'&&w.localStorage.getItem('cf-tema')==='lima'&&grid().find(b=>b.dataset.temaId==='lima').getAttribute('aria-pressed')==='true','tema Lima aplicado e guardado');
     ok(w.document.querySelector('meta[name=theme-color]').content==='#0c0c0d','theme-color acompanha o tema');
     pick('');ok(!html.dataset.tema&&w.localStorage.getItem('cf-tema')===null,'Padrão remove o atributo e o valor guardado');
     html.dataset.tema='invalido';ok(w.eval('temaAtual')()==='','tema inválido é tratado como Padrão');delete html.dataset.tema;
     let ev=0;w.document.addEventListener('cf-tema',()=>ev++);pick('claro');ok(ev===1,'troca de tema avisa os módulos (cf-tema)');pick('');
     const src=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8'),h2=c=>[1,3,5].map(i=>parseInt(c.substr(i,2),16)),
       Lm=c=>{const r=h2(c).map(v=>{v/=255;return v<=.03928?v/12.92:((v+.055)/1.055)**2.4});return .2126*r[0]+.7152*r[1]+.0722*r[2]},
       cr=(a,b)=>{const x=Lm(a),y=Lm(b);return(Math.max(x,y)+.05)/(Math.min(x,y)+.05)};
     for(const t of T.filter(x=>x.id)){const m=src.match(new RegExp('html\\[data-tema="'+t.id+'"\\]\\{([^}]*)\\}')),v={};
       ok(!!m,'tokens do tema '+t.id+' existem em index.html');if(!m)continue;m[1].split(';').forEach(p=>{const i=p.indexOf(':');if(i>0)v[p.slice(0,i).replace('--','')]=p.slice(i+1)});
       ok(v.bg===t.cores[0]&&v.ac===t.cores[2]&&v.tx===t.cores[3],t.id+': cores do cartão batem com os tokens');
       ok(cr(v.tx,v.bg)>=7&&cr(v.mu,v.bg)>=4.5&&cr(v.mu,v.sf)>=4.5&&cr(v.on,v.ac)>=4.5&&cr(v.ac,v.bg)>=3&&cr(v.ac,v.sf)>=3,t.id+': contraste do texto, texto suave e acento')}}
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
     // leitor rápido: a revisão avisa e deixa reler pelo CorelDRAW, mantendo o que foi escolhido na linha
     {const pedidos=[];let falha=false;
      w.fetch=(u,o)=>{if(u!=='/api/cdr')return real(u,o);const corel=o.headers['X-Cdr-Corel']==='1';pedidos.push(corel);
        return Promise.resolve(corel&&falha?new Response('Corel fora.',{status:400}):new Response(cdrDxf,{headers:{'X-Cdr-Leitor':corel?'corel':'tracedraw'}}))};
      const q=s=>w.document.querySelector(s),r0=await w.analyze(new w.File(['CDR'],'Rapido_6mm.cdr'));
      w.reviewImport([r0]);const sv=q('#sepNo');if(sv&&!q('#sepModal').hidden)sv.click();
      ok(r0.rapido&&/leitor rápido: confira as peças/.test(q('#impBody').textContent)&&!!q('#impBody [data-corel]'),'revisão avisa que o CDR veio do leitor rápido');
      const th=q('#impBody [data-k="th"]');th.value='15';th.dispatchEvent(new w.Event('input',{bubbles:true}));
      falha=true;q('#impBody [data-corel]').click();await sleep(300);
      ok(!!q('#impBody [data-corel]')&&!q('#impBody [data-corel]').disabled&&!q('#impOk').disabled,'releitura que falha mantém a linha e libera importar');
      falha=false;q('#impBody [data-corel]').click();ok(q('#impBody [data-corel]').disabled&&q('#impOk').disabled,'durante a releitura não dá para importar nem pedir de novo');
      await sleep(300);
      ok(!q('#impBody [data-corel]')&&q('#impBody [data-k="th"]').value==='15'&&pedidos.join()==='false,true,true','relido pelo Corel: sem o aviso e com a espessura escolhida: '+pedidos.join());
      q('#impNo').click()}
     w.fetch=real}
    // redesenho de Exportar, Presets e Sistema: grades que usam a largura, ids de sempre nos blocos novos
    {const html=fs.readFileSync(path.join(__dirname,'..','index.html'),'utf8'),sec=v=>w.document.querySelector('.sec[data-view="'+v+'"]'),inn=(v,id)=>!!sec(v).querySelector('#'+id);
     ok(!/\.panel>\.sec\{width:100%;max-width:760px/.test(html)&&/\.panel>\.sec\{width:100%;max-width:1280px/.test(html),'as 3 telas usam até 1280 px (não mais 760)');
     ok(/main\[data-view="export"\] \.xdock \.body\{display:grid/.test(html)&&/\.pr-grid\{grid-template-columns:280px/.test(html)&&/main\[data-view="sistema"\] \.sec \.body\{display:grid/.test(html),'grades de Exportar, Presets e Sistema definidas');
     const steps=[...sec('export').querySelectorAll('.xstep')];
     ok(steps.length===5&&steps[4].querySelector('#xSheets')&&!steps[1].querySelector('#xSheets')&&steps[0].querySelector('#job,#xScope')&&steps[2].querySelector('#remMode,#xMode')&&steps[3].querySelector('#pdfKind,#pdfOutline')&&steps[3].querySelector('.g2 #pdfPer'),'Exportar: 4 passos e cartão próprio de chapas a exportar (largura total)');
     ok(!html.includes('class="g4 subbody"')&&html.includes('.pin-grid{display:grid')&&!!sec('sistema').querySelector('#netPins .pin-grid .pin-card #netPinV')&&html.includes('grid-template-rows:auto auto auto')&&html.includes('main[data-view="sistema"] .sec .body{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--s3);align-items:stretch}'),'sem classe subbody forçando coluna, PINs em mini-cartões e linhas da grade automáticas');
     ok(['presetList','presetName','presetSave','unit','defMat'].every(i=>inn('presets',i))&&!!sec('presets').querySelector('.pr-grid .pr-list #presetList')&&!!sec('presets').querySelector('.pr-grid .pr-form #presetSave'),'Presets: lista e formulário lado a lado, ids mantidos');
     ok(['temaGrid','net','bk','mods','lic','bkPw','bkInt'].every(i=>inn('sistema',i))&&!!sec('sistema').querySelector('#bk .g3 #bkPw'),'Sistema: blocos e ids mantidos, backup com 3 campos na linha')}
    // celular: barra de baixo com 3 atalhos + "Mais"; a folha lista as telas visíveis e abre a escolhida
    {const D=w.document,vis=[...D.querySelectorAll('.rail .nav[data-view]')].filter(b=>!b.hidden),fav=()=>[...D.querySelectorAll('.rail .nav[data-view].m-fav')].filter(b=>!b.hidden).map(b=>b.dataset.view),sh=D.getElementById('maisSheet'),mais=D.getElementById('navMais');
     const antes=fav();
     ok(!!mais&&!!sh&&sh.hidden&&antes.includes('produtos')&&antes.includes('planejamento')&&antes.length===3,'barra de baixo: Produtos, Planejamento e uma terceira tela');
     mais.click();const itens=[...sh.querySelectorAll('.ms-it')];
     ok(!sh.hidden&&mais.getAttribute('aria-expanded')==='true'&&itens.length===vis.length&&itens.every(i=>vis.some(b=>b.dataset.view===i.dataset.view)),'"Mais" lista exatamente as telas do menu que estão visíveis');
     ok(!itens.some(i=>i.dataset.view==='usuarios')||!D.querySelector('.rail .nav[data-view="usuarios"]').hidden,'tela escondida do menu não aparece no "Mais"');
     D.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
     ok(sh.hidden&&mais.getAttribute('aria-expanded')==='false','Esc fecha o "Mais"');
     mais.click();[...sh.querySelectorAll('.ms-it')].find(i=>i.dataset.view==='export').click();
     ok(sh.hidden&&D.querySelector('main').dataset.view==='export'&&fav().includes('export')&&fav().length===3,'escolher no "Mais" abre a tela e ela vira o 3º atalho');
     mais.click();sh.querySelector('[data-fechar]').click();ok(sh.hidden,'toque no fundo fecha o "Mais"')}
    // Piques: linhas abertas dentro da peça (no perímetro e soltas no meio) vão com ela até a exportação
    {const W=s=>w.eval(s),L=(a,b)=>`0\nLINE\n8\n0\n10\n${a[0]}\n20\n${a[1]}\n11\n${b[0]}\n21\n${b[1]}\n`,J=JSON.stringify,R=v=>J(v,(k,x)=>typeof x==='number'?+x.toFixed(6):x);
     const openPoly=p=>'0\nLWPOLYLINE\n8\n0\n90\n'+p.length+'\n70\n0\n'+p.map(([x,y])=>'10\n'+x+'\n20\n'+y+'\n').join('');
     const tri='0\nLWPOLYLINE\n8\n0\n90\n3\n70\n1\n10\n600\n20\n0\n10\n700\n20\n0\n10\n600\n20\n100\n';
     const txt=dxf([rect(0,0,200,100),L([0,50],[5,50]),openPoly([[100,40],[110,40],[110,60]]),L([150,30],[160,30]),L([140,30],[150,30]),
       rect(500,0,50,50),tri,L([300,300],[310,300]),L([690,90],[695,95])]);
     const ch=W('chain')(W('parseDXF')(txt,'auto').segs,.05);
     ok(ch.loops.length===0&&ch.lines.length===5&&ch.open===5&&ch.lines.some(l=>J(l)===J([[140,30],[150,30],[160,30]])),
       'cadeia aberta em vários LINE vira uma linha só, andando pelas duas pontas: '+J(ch.lines));
     const row=await W('analyze')(new w.File([txt],'Lateral_15mm.dxf')),A=row.parts.find(p=>p.w===200),sq=row.parts.find(p=>p.w===50),T=row.parts.find(p=>p.w===100&&p.h===100);
     const got=(A&&A.ln||[]).map(l=>J(l)).sort(),want=[[[0,50],[5,50]],[[100,40],[110,40],[110,60]],[[140,30],[150,30],[160,30]]].map(l=>J(l)).sort();
     ok(row.parts.length===3&&J(got)===J(want),'pique do perímetro, polilinha e cadeia soltas no meio agrupados à peça: '+J(got));
     ok(sq&&!('ln' in sq)&&T&&!('ln' in T)&&row.marks===3,'peça sem pique não ganha o campo; linha na caixa do triângulo mas fora dele não entra');
     ok(row.parts.loose===2&&row.warn.includes('2 linha(s) aberta(s) fora das peças ignorada(s)')&&!row.warn.some(x=>/cadeia/.test(x)),'linhas fora das peças: ignoradas com aviso '+J(row.warn));
     const B=row.parts.find(p=>p.w===200&&p.at);ok(J(Object.keys(B))===J(['rings','w','h','A','holes','ln','src']),'ln no referencial da peça, sem campos extras: '+J(Object.keys(B)));
     const off=W('makeParts')([[[1000,1000],[1200,1000],[1200,1100],[1000,1100]]],'x',[],[[[1000,1050],[1005,1050]]]);
     ok(J(off[0].ln)===J([[[0,50],[5,50]]])&&off.loose===0,'pique movido para a origem da peça');
     ok(W('makeParts')([[[0,0],[10,0],[10,10],[0,10]]],'x',[],[[[5,5]]]).loose===0,'linha de 1 ponto não conta');
     const sqr=(x,y,s)=>[[x,y],[x+s,y],[x+s,y+s],[x,y+s]],nest=W('makeParts')([sqr(1000,0,300),sqr(1050,50,200),sqr(1110,110,80)],'x',[],[[[1140,150],[1160,150]]]);
     ok(nest.length===2&&J(nest.find(p=>p.w===80).ln)===J([[[30,40],[50,40]]])&&!('ln' in nest.find(p=>p.w===300)),'peça dentro do furo de outra: o pique vai para a menor que o contém');
     ok(J(W('makeParts')([sqr(0,0,100)],'x',[],[[[100,20],[95,20]]])[0].ln)===J([[[100,20],[95,20]]]),'pique que começa no lado direito: vale o meio da linha, não a ponta');
     const fora=W('makeParts')([sqr(0,0,100)],'x',[],[[[50,70],[105,70]]]);ok(fora.loose===1&&!('ln' in fora[0]),'linha com o meio dentro mas saindo da peça não entra');
     W('reviewImport')([row]);ok($('#impBody').textContent.includes('3 contorno(s) → 3 peça(s) · 3 pique(s)'),'revisão mostra os piques: '+$('#impBody .imp-meta').textContent);$('#impNo').click();
     const sig=W('partSig');ok(sig({A:100,w:10,h:20,holes:1})==='25|20|10|1'&&sig({A:100,w:10,h:20,holes:1,ln:[]})==='25|20|10|1'&&sig({A:100,w:10,h:20,holes:1,ln:[[[0,0],[1,1]],[[2,2],[3,3]]]})==='25|20|10|1|2',
       'assinatura: peça sem pique igual a antes; com pique leva a contagem');
     // na chapa: giro e espelho iguais aos do contorno
     const it={rings:[[[0,0],[200,0],[200,100],[0,100]]],ln:[[[0,50],[5,50]]]},mk=W('marksOf'),tf=W('tf');
     const q90={it,a:90,mi:0,x:1000,y:500,rings:tf(it.rings,90,0).rings},qm={it,a:0,mi:1,x:1000,y:500};
     ok(R(mk(q90))===J([[[1050,500],[1050,505]]])&&R(mk(qm))===J([[[1200,550],[1195,550]]]),'piques giram e espelham com a peça: '+R(mk(q90))+' '+R(mk(qm)));
     ok(R(mk({...q90,x:0,y:0}))===J([[[50,0],[50,5]]])&&R(mk(q90))===J([[[1050,500],[1050,505]]]),'cache por giro não prende a posição');
     ok(R(mk({it:{...it,ln:[[[0,0],[1,0]]]},a:90,mi:0,x:0,y:0}))===J([[[100,0],[100,1]]])&&J(mk({it:{rings:it.rings},a:0,x:0,y:0}))==='[]','outra peça, outro resultado; sem pique, nada');
     ok(R(mk({it,a:0,mi:0,x:0,y:0}))===J([[[0,50],[5,50]]]),'cache separa espelhado de não espelhado no mesmo giro');
     const ln0=it.ln;it.ln=[[[0,10],[5,10]]];ok(R(mk({it,a:0,mi:0,x:0,y:0}))===J([[[0,10],[5,10]]]),'piques trocados na peça: o cache refaz');it.ln=ln0;
     const sh={placed:[q90]},g={w:3000,h:1250},snap=W('S').snap;W('S').snap=null;
     const dx=W('dxfSheets')([{sh,g}]);
     ok(/0\nPOLYLINE\n8\nPIQUE\n66\n1\n70\n0\n0\nVERTEX\n8\nPIQUE\n10\n1050\.0000\n20\n500\.0000\n0\nVERTEX\n8\nPIQUE\n10\n1050\.0000\n20\n505\.0000\n0\nSEQEND/.test(dx),'DXF: pique como polilinha aberta na camada PIQUE');
     ok(R(W('epsCut')(sh).marks)===J([[[1050,500],[1050,505]]])&&!('marks' in W('epsCut')({placed:[{...q90,it:{rings:it.rings}}]})),'EPS recebe os piques (e nada quando não há)');
     const svg=W('sheetSVG')(sh,g,true);ok(svg.includes('class="pq" d="M1050.0 -500.0L1050.0 -505.0"')&&svg.includes('stroke="#000"'),'SVG exportado e visualizador desenham os piques');
     W('S').snap={opt:{common:{mode:'laser'}}};const svgC=W('sheetSVG')({placed:[{...q90,blk:'b1'}]},g,true);
     ok(svgC.includes('class="pq" d="M1050.0 -500.0L1050.0 -505.0"'),'SVG exportado com corte comum também leva os piques');
     W('S').snap=snap;
     // gravação no produto e na biblioteca: o servidor guarda e devolve
     await W('api')('/api/product/pqtest',{name:'Piques',parts:[{id:1,rings:it.rings,ln:it.ln}]});
     const back=await W('api')('/api/product/pqtest');ok(J(back.parts[0].ln)===J(it.ln),'produto grava e reabre com os piques');
     let recusa='';try{await W('api')('/api/product/pqtest',{name:'Piques',rev:back.rev,parts:[{id:1,ln:[[[0,0]]]}]})}catch(e){recusa=e.message}
     ok(/2 pontos ou mais/.test(recusa),'pique inválido recusado pelo servidor: '+recusa);
     await W('api')('/api/product/pqtest/delete',{})}
    // Separar por material: arquivo com colunas "MDF 18MM", "COMP 15MM"... e a caixinha em volta de cada título
    {const W=s=>w.eval(s),preset=(id,mat,th,cw,ch)=>({id,name:mat+' '+th,mat,th,w:cw||2750,h:ch||1850,gap:5,mar:10,savedAt:'2026-10-26T12:00:00Z'});
     const PS=[preset('p6','MDF',6),preset('p10','MDF',10),preset('p18','MDF',18),preset('p25','MDF',25),preset('c15','Compensado',15,2200,1600),preset('d3','Duratex',3,2750,1220)];
     W('S').store.presets=PS;
     // funções puras
     const tp=t=>{const p=W('tituloPreset')(t,PS);return p?p.id:null};
     ok(tp('MDF 18MM')==='p18'&&tp('COMP 15MM')==='c15'&&tp('comp. 15 mm')==='c15'&&tp('DURATEX')==='d3'&&tp('Placa MDF 6mm')==='p6',
       'título casa com o preset pelo início do material e a espessura (COMP 15MM → Compensado 15)');
     ok(tp('MDF')===null&&tp('MDF 12MM')===null&&tp('PINUS 18MM')===null&&tp('18MM')===null&&tp('Compensado 15,0 MM')==='c15',
       'título ambíguo, espessura sem preset ou material desconhecido não casa');
     ok(W('mtextPlain')('{\\fArial|b1;MDF}\\P18MM \\{x\\} \\\\P')==='MDF 18MM {x} \\P','MTEXT perde a formatação e guarda o texto (escapes literais)');
     const V0={k:2,x:10,y:300},Z=W('vZoom')(V0,1.5,110,200,0.1,10),mundo=(V,sx,sy)=>[(sx-V.x)/V.k,(V.y-sy)/V.k];
     ok(Math.abs(mundo(V0,110,200)[0]-mundo(Z,110,200)[0])<1e-9&&Math.abs(mundo(V0,110,200)[1]-mundo(Z,110,200)[1])<1e-9&&Z.k===3,
       'zoom na rodinha mantém parado o ponto sob o cursor');
     ok(W('vZoom')(V0,100,0,0,0.1,10).k===10&&W('vZoom')(V0,1e-6,0,0,0.1,10).k===0.1,'zoom respeita os limites');
     const F=W('vFit')({x0:0,y0:0,x1:200,y1:100},500,300,50);
     ok(F.k===2&&F.x===50&&F.y===250,'ajustar ao desenho centraliza com margem (y do desenho para cima)');
     // DXF com as colunas
     const o=[],poly=p=>o.push('0\nLWPOLYLINE\n8\n0\n90\n'+p.length+'\n70\n1\n'+p.map(([x,y])=>'10\n'+x+'\n20\n'+y+'\n').join(''));
     const rect=(x,y,w2,h)=>poly([[x,y],[x+w2,y],[x+w2,y+h],[x,y+h]]),text=(t,x,y)=>o.push('0\nTEXT\n8\n0\n1\n'+t+'\n10\n'+x+'\n20\n'+y+'\n40\n40\n');
     [['DURATEX',0],['MDF 18MM',1500],['COMP 15MM',3200],['MDF 6MM',5000]].forEach(([t,x])=>{text(t,x+20,3020);rect(x,3000,t.length*26+40,80)});
     o.push('0\nMTEXT\n8\n0\n1\n{\\fArial;OBS}\\Pveio\n10\n0\n20\n3500\n40\n30\n');
     rect(1400,1800,1060,450);rect(1450,1850,960,350);rect(1400,1300,1060,460);rect(2300,900,80,120);   // MDF 18: moldura com furo, painel, peça pequena
     [3200,3300,3400].forEach(x=>rect(x,1700,40,320));rect(3200,2200,80,130);                         // compensado
     rect(5000,2000,600,400);                                                                               // MDF 6
     const dxf2='0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n4\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n'+o.join('')+'0\nENDSEC\n0\nEOF\n';
     const r0=W('parseDXF')(dxf2,'auto');
     ok(r0.texts.length===5&&r0.texts[1].t==='MDF 18MM'&&r0.texts[1].x===1520&&r0.texts[4].t==='OBS veio'&&r0.closed.length===13,'TEXT e MTEXT viram textos com posição; não viram contorno');
     ok(W('parseDXF')(dxf2.replace('$INSUNITS\n70\n4','$INSUNITS\n70\n5'),'auto').texts[1].x===15200,'textos seguem a unidade do arquivo (cm → mm)');
     ok(tp('COMPENSÁDO 15MM')==='c15','acento no título não atrapalha');
     const rowX=await W('analyze')(new w.File([dxf2],'x.dxf')),iM=rowX.parts.findIndex(q=>q.at[0]===1400&&q.at[1]===1800);
     rowX.asg[iM]='p25';const sx=W('sugestao')(rowX,PS);
     ok(sx.n===4&&sx.asg[iM]==='p25'&&sx.asg.filter(x=>x==='p18').length===2,'sugestão não apaga o que já foi escolhido à mão');
     const sep=$('#sepModal'),svgS=$('#sepSvg'),SEP=()=>W('SEP');
     const tela=([X,Y])=>{const V=SEP().V;return[V.x+X*V.k,V.y-Y*V.k]};
     const pe=(type,[x,y],o2={})=>svgS.dispatchEvent(new w.MouseEvent(type,{clientX:x,clientY:y,bubbles:true,button:0,...o2}));
     const banda=$('#sepBand');let bandaViu=null;
     const arrasta=(a,b,o2)=>{pe('pointerdown',tela(a),o2);pe('pointermove',tela([(a[0]+b[0])/2,(a[1]+b[1])/2]),o2);
       bandaViu=banda.style.display!=='none'&&+banda.getAttribute('width')>0;pe('pointerup',tela(b),o2)};
     const tecla=k=>w.document.dispatchEvent(new w.KeyboardEvent('keydown',{key:k,bubbles:true}));
     const idx=(x,y)=>SEP().r.parts.findIndex(q=>Math.abs(q.at[0]-x)<1e-6&&Math.abs(q.at[1]-y)<1e-6);
     const clica=(x,y)=>{const e=svgS.querySelector('path[data-i="'+idx(x,y)+'"]');e.dispatchEvent(new w.MouseEvent('pointerdown',{bubbles:true,clientX:1,clientY:1}));
       e.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true,clientX:1,clientY:1}))};
     // produto aberto: importação vai para ele
     await W('startProdImport')([new w.File([dxf2],'BRAVO 1BE recortes.dxf')]);await sleep(200);
     ok(!sep.hidden&&!$('#impModal').hidden,'arquivo com títulos de 2 ou mais presets abre o visualizador sozinho');
     const a0=SEP().asg,de=(x,y)=>a0[idx(x,y)];
     ok(de(1400,1800)==='p18'&&de(1400,1300)==='p18'&&de(2300,900)==='p18'&&de(3300,1700)==='c15'&&de(3200,2200)==='c15'&&de(5000,2000)==='p6',
       'sugestão pelos textos: cada peça no preset da sua coluna');
     ok(de(0,3000)==='skip'&&de(1500,3000)==='skip'&&de(3200,3000)==='skip'&&a0.filter(x=>x==='skip').length===4,'caixinha em volta de cada título fica fora');
     ok(svgS.querySelectorAll('#sepWorld path').length===12&&$('#sepTxt').children.length===5&&/12 peça/.test($('#sepFile').textContent),'desenho com todas as peças (a moldura com furo é uma) e os textos');
     ok([...svgS.querySelectorAll('#sepWorld path'),...$('#sepTxt').children].every(e=>e.namespaceURI==='http://www.w3.org/2000/svg')&&[...$('#sepTxt').children].every(e=>e.localName==='text'),'peças e textos são elementos SVG (path e text)');
     ok($('#sepPresets').querySelectorAll('.sep-mat').length===3&&/Compensado[\s\S]*Duratex[\s\S]*MDF/.test($('#sepPresets').textContent),'presets agrupados por material');
     // arrastar: seleciona só as peças inteiras dentro; tecla 1 = primeiro do painel (Compensado 15)
     arrasta([1300,800],[2500,1790]);
     ok(bandaViu&&banda.style.display==='none','retângulo de seleção aparece ao arrastar e some ao soltar');
     ok(SEP().sel.size===2&&SEP().sel.has(idx(1400,1300))&&SEP().sel.has(idx(2300,900))&&!$('#sepFab').hidden,'arrastar seleciona as peças inteiras dentro do retângulo e mostra a barra');
     tecla('1');ok(SEP().asg[idx(1400,1300)]==='c15'&&SEP().asg[idx(2300,900)]==='c15'&&!SEP().sel.size&&$('#sepFab').hidden,'tecla 1 aplica o primeiro preset e limpa a seleção');
     arrasta([1300,800],[2500,1790]);arrasta([3150,1650],[3450,2400],{shiftKey:true});
     ok(SEP().sel.size===6,'Shift soma uma nova área à seleção');
     $('#sepFab').querySelector('[data-sp=""]').click();
     ok(SEP().asg[idx(3200,1700)]===null&&SEP().asg[idx(1400,1300)]===null,'"Sem preset" na barra devolve as peças ao material da linha');
     clica(5000,2000);ok(SEP().sel.size===1,'clique seleciona uma peça');tecla('Delete');
     ok(SEP().asg[idx(5000,2000)]==='skip','Delete marca para não importar');
     clica(1400,1800);$('#sepPresets').querySelector('[data-sp="p25"]').click();
     ok(SEP().asg[idx(1400,1800)]==='p25'&&/1 · MDF 25 mm/.test($('#sepSum').textContent),'chip do painel aplica e o resumo conta');
     const k0=SEP().V.k;$('#sepZin').click();ok(Math.abs(SEP().V.k/k0-1.3)<1e-9&&$('#sepPct').textContent==='130%','+ aumenta o zoom');
     $('#sepZfit').click();ok(Math.abs(SEP().V.k-k0)<1e-9,'ajustar volta ao desenho inteiro');
     clica(2300,900);tecla('Escape');ok(!sep.hidden&&!SEP().sel.size,'Esc com seleção só limpa a seleção');
     $('#sepOk').click();
     ok(sep.hidden&&/Editar separação/.test($('#impBody').textContent)&&/1 · MDF 25 mm/.test($('#impBody .imp-sep').textContent),'confirmar leva a separação para a revisão');
     $('#impOk').click();await sleep(300);
     const PR=W('PR'),fid=PR.doc.files[PR.doc.files.length-1].id,porGrupo={};
     for(const q of PR.doc.parts.filter(q=>q.fileId===fid)){const k=q.mat+' '+q.th;porGrupo[k]=(porGrupo[k]||0)+q.qty}
     const linha=W('PR').doc.files[W('PR').doc.files.length-1],daLinha=linha.mat+' '+linha.th;
     ok(porGrupo['MDF 25']===1&&porGrupo[daLinha]===6&&Object.keys(porGrupo).length===2&&Object.values(porGrupo).reduce((a,b)=>a+b,0)===7,
       'produto: cada grupo com o material do preset, "não importar" fora, sem preset com o material da linha: '+JSON.stringify(porGrupo));
     ok(PR.doc.files[PR.doc.files.length-1].fora===5&&PR.doc.parts.every(q=>!('at' in q)),'arquivo registra os que ficaram fora; posição no desenho não é gravada');
     // área de encaixe: botão "Separar por material" na linha e cancelar não muda nada
     const s0=W('S').parts.length;
     await W('startImport')([new w.File([dxf2],'Outro.dxf')]);await sleep(200);
     $('#sepNo').click();ok(sep.hidden&&W('IMP').rows[0].asg.filter(x=>x==='p18').length===3,'cancelar mantém a sugestão já aplicada na linha');
     $('#impBody').querySelector('[data-sep]').click();ok(!sep.hidden,'botão da linha abre o visualizador');
     arrasta([-100,-100],[9000,9000]);$('#sepPresets').querySelector('[data-sp="p10"]').click();$('#sepNo').click();
     ok(W('IMP').rows[0].asg.every(x=>x!=='p10'),'cancelar descarta o que foi mudado no visualizador');
     $('#impBody').querySelector('[data-sep]').click();tecla('a');tecla('3');$('#sepOk').click();$('#impOk').click();await sleep(300);
     const novos=W('S').parts.slice(s0);
     ok(novos.length&&novos.every(q=>q.mat==='MDF'&&q.th===6&&q.matSrc==='seleção'),'área de encaixe: todas as peças no preset da tecla 3 (MDF 6) — '+novos.length+' registro(s)')}
    /* ---- otimizador de geometria (Modo 1): Worker simulado, Worker ausente, desligado e Worker que falha ---- */
    {const W=s=>w.eval(s),pl=pts=>'0\nLWPOLYLINE\n8\n0\n90\n'+pts.length+'\n70\n1\n'+pts.map(([x,y])=>'10\n'+x+'\n20\n'+y+'\n').join('');
     const dens=[[0,0],[50,0],[100,0],[200,0],[200,50],[200,100],[100,100],[0,100],[0,50]],txt=dxf([pl(dens)]),area0=20000;
     const nR=r=>r.parts[0].rings[0].length;
     // 1) sem Worker (o jsdom não tem): a peça fica como no arquivo e o aviso diz por quê
     ok(typeof w.Worker==='undefined','jsdom não tem Worker');
     const r0=await W('analyze')(new w.File([txt],'Denso_1.dxf'));await r0.go;
     ok(r0.parts.length===1&&nR(r0)===9&&r0.warn.some(x=>/otimizador de geometria indisponível/.test(x)),'sem Worker: importa com a geometria original e informa: '+JSON.stringify(r0.warn));
     await W('goApply')([r0]);ok(nR(r0)===9,'sem Worker: confirmar não muda a peça');
     // 2) Worker simulado que roda o geomopt de verdade
     const M=await import('../geomopt.js');
     w.Worker=class{postMessage(d){const r=JSON.parse(JSON.stringify(M.optimizeParts(d.parts,d.cfg)));setTimeout(()=>this.onmessage&&this.onmessage({data:r}),5)}terminate(){}};
     const r1=await W('analyze')(new w.File([txt],'Denso_2.dxf'));
     ok(nR(r1)===9,'antes de confirmar, a peça mostra a geometria original');
     await r1.go;ok(r1.warn.some(x=>/geometria otimizada: 9 → 4 nós \(−55,6%\)/.test(x)),'relatório na revisão: '+JSON.stringify(r1.warn));
     await W('goApply')([r1]);
     const q=r1.parts[0],ar=Math.abs(w.eval('area')(q.rings[0]));
     ok(q.rings[0].length===4&&Math.abs(ar-area0)<1e-6&&q.w===200&&q.h===100&&q.A===area0,'ao confirmar: 4 nós, mesma área, caixa e A da peça: '+JSON.stringify(q.rings[0]));
     await W('goApply')([r1]);ok(q.rings[0].length===4,'aplicar de novo não faz nada');
     // 3) desligado: nem chama o Worker
     w.localStorage.setItem('nest-geomopt','off');let chamou=0;const Wk=w.Worker;w.Worker=class extends Wk{constructor(...a){super(...a);chamou++}};
     const r2=await W('analyze')(new w.File([txt],'Denso_3.dxf'));
     ok(!r2.go&&chamou===0&&r2.warn.every(x=>!/geometria/.test(x))&&nR(r2)===9,'desligado: caminho antigo, sem Worker nem aviso');
     w.localStorage.removeItem('nest-geomopt');
     // 4) Worker que falha no carregamento
     w.Worker=class{postMessage(){setTimeout(()=>this.onerror&&this.onerror({}),5)}terminate(){}};
     const r3=await W('analyze')(new w.File([txt],'Denso_4.dxf'));await r3.go;
     ok(r3.warn.some(x=>/o otimizador não carregou/.test(x))&&nR(r3)===9,'Worker que não carrega: importação segue com a geometria original');
     delete w.Worker}
    await w.flush?.();w.close();
  }finally{killTree(srv)}
})().catch(e=>{console.log('FAIL erro: '+(e&&e.stack||e));process.exitCode=1}).finally(()=>process.exit());   // janela jsdom aberta não pode prender o processo
