const {JSDOM}=require('jsdom'),{spawn,spawnSync}=require('child_process'),fs=require('fs'),os=require('os'),path=require('path');
// Integração do Editor de Peças com o app (sem o editor de verdade: jsdom não roda ES module).
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/editor_e2e.js   (PYTHON=... troca o interpretador)
// O servidor roda com ROOT numa pasta temporária (cópia da página + editor/ falso) e NEST_DATA temporário:
// nada em editor/ nem em data/ é tocado.
const REPO=path.resolve(__dirname,'..');
const data=fs.mkdtempSync(path.join(os.tmpdir(),'nest-ed-data-')),root=fs.mkdtempSync(path.join(os.tmpdir(),'nest-ed-root-'));
for(const f of ['index.html','app.js','tema.js'])if(fs.existsSync(path.join(REPO,f)))fs.copyFileSync(path.join(REPO,f),path.join(root,f));
fs.mkdirSync(path.join(root,'editor'));
for(const f of ['editor.js','editor.css','sketch.js','esboco.js'])fs.writeFileSync(path.join(root,'editor',f),'/* falso */');
fs.writeFileSync(path.join(root,'editor','esboco_bg.wasm'),Buffer.from([0,0x61,0x73,0x6d]));
const PY=process.env.PYTHON||(process.platform==='win32'?'py':'python3');
let PORT=0;
function startServer(){return new Promise((res,rej)=>{
  const code=`import sys;sys.path.insert(0,${JSON.stringify(REPO)});import server;from pathlib import Path;server.ROOT=Path(${JSON.stringify(root)});from http.server import ThreadingHTTPServer;ThreadingHTTPServer.request_queue_size=64;s=ThreadingHTTPServer(('127.0.0.1',0),server.Handler);print(s.server_address[1],flush=True);s.serve_forever()`;
  const p=spawn(PY,[...(PY==='py'?['-3']:[]),'-c',code],{env:{...process.env,NEST_DATA:data}});
  let out='';p.stderr.on('data',d=>{if(process.env.E2E_VERBOSE)process.stderr.write(d)});
  p.stdout.on('data',d=>{out+=d;const m=/^(\d+)\s/.exec(out);if(m&&!PORT){PORT=+m[1];res(p)}});
  p.on('exit',c=>rej(new Error('servidor saiu com código '+c)));
  setTimeout(()=>rej(new Error('servidor não subiu em 15 s')),15000).unref();
})}
function killTree(p){if(!p||p.exitCode!==null)return;if(process.platform==='win32')spawnSync('taskkill',['/T','/F','/PID',String(p.pid)]);else p.kill('SIGKILL')}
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
  await new Promise(r=>setTimeout(r,1200));return dom.window}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);if(!c)process.exitCode=1};
const rect=(W,H)=>[[0,0],[W,0],[W,H],[0,H]];
// esboço com marcas que nunca podem aparecer num arquivo de corte
const SK={v:1,name:'ESBOCO_SECRETO',guides:[{id:'gd1',o:'h',at:123.5},{id:'gd2',o:'v',at:-40}],ents:[{id:'p1',t:'pt',x:0,y:0},{id:'p2',t:'pt',x:600,y:0},{id:'l1',t:'line',a:'p1',b:'p2'}],
  cons:[{id:'k1',t:'horizontal',e:['l1']}],dims:[{id:'d1',name:'COTA_SECRETA',t:'hdist',e:['p1','p2'],expr:'L',driven:false,at:[300,-66]}],feats:[],groups:[]};
const readBlob=(w,b)=>new Promise(r=>{const fr=new w.FileReader();fr.onload=()=>r(String(fr.result));fr.onerror=()=>r('');fr.readAsText(b)});
(async()=>{
  const srv=await startServer();
  try{
    const w=await boot(),$=s=>w.document.querySelector(s),api=(p,b)=>w.api(p,b);
    await sleep(300);
    ok(!$('script[src="/editor/editor.js"]')&&!$('link[href="/editor/editor.css"]'),'boot não baixa o editor (só ao abrir)');
    w.ensureEditor().catch(()=>{});w.ensureEditor().catch(()=>{});   // jsdom não roda ES module: fica pendente, só confere a injeção
    ok(w.document.querySelectorAll('script[type="module"][src="/editor/editor.js"]').length===1&&w.document.querySelectorAll('link[rel="stylesheet"][href="/editor/editor.css"]').length===1,'abrir o editor: editor.js como ES module e editor.css, uma vez só');
    ok(!!$('#partEditor')&&$('#partEditor').hidden,'contêiner do editor existe e começa oculto');
    // stub da API pública (§6): grava o que recebe; rebuildPart refaz o retângulo com a largura L
    const calls=[];
    w.PartEditor={open(o){calls.push(o)},close(){},rebuildPart(prod,part,set){if(set.L==='bad')return{...part,sketch:{...part.sketch,ents:[...part.sketch.ents,part.sketch.ents[0]]}};const L=+set.L||600,q=w.makeParts([rect(L,400)])[0];return{...part,...q,sketch:{...part.sketch,name:'Esboço L'+L}}}};
    // produto com uma peça com esboço + uma peça antiga sem esboço
    const pid='prEd1',now=new Date().toISOString(),base=w.makeParts([rect(600,400)])[0];
    const parts=[{...base,id:1,sig:w.eval('partSig')(base),qty:2,mirror:false,rot:'auto',gap:null,mar:null,mat:'MDF',th:18,name:'Lateral <b>x</b>',fileId:'',sketch:SK},
      {...w.makeParts([rect(300,200)])[0],id:2,qty:1,mirror:false,rot:'auto',gap:null,mar:null,mat:'MDF',th:18,name:'Fundo',fileId:''}];
    await api('/api/product/'+pid,{name:'Poltrona',uid:2,files:[],parts,params:[{name:'L',expr:'600',desc:'largura'}],createdAt:now});
    w.eval('prodIdx')().push({id:pid,name:'Poltrona',parts:2,units:3,createdAt:now});
    await w.openProduct(pid);const PR=w.eval('PR');PR.edit=true;w.renderProduct();
    ok($('[data-pp="1"] [data-pedit]')&&!$('[data-pp="1"] [data-pedit]').disabled,'botão "Editar peça" no card com o módulo ativo');
    ok($('[data-pp="1"] .ppart-name').value==='Lateral <b>x</b>'&&!$('[data-pp="1"] b'),'nome da peça escapado no card');
    $('[data-pp="1"] [data-pedit]').click();await sleep(300);
    const o=calls[0];
    ok(o&&o.partId===1&&o.product.id===pid&&o.product.params[0].name==='L'&&typeof o.calc.makeParts==='function'&&typeof o.calc.partSig==='function','PartEditor.open recebe produto, peça e calc {makeParts, partSig}');
    o.product.parts[0].name='mexido';ok(PR.doc.parts[0].name==='Lateral <b>x</b>','editor recebe uma cópia (mudar a cópia não mexe no produto)');
    // salvar: geometria nova, esboço e params; qty/nome/material ficam
    const big=w.makeParts([rect(700,400)])[0],rev0=PR.rev;
    const r1=await o.onSave({part:{...big,id:1,qty:99,name:'trocado',sketch:{...SK,name:'ESBOCO_SECRETO2'},geo:'abcdef01'},params:[{name:'L',expr:'700'}]});
    let d=await api('/api/product/'+pid);
    ok(r1.rev===d.rev&&d.rev===rev0+1,'onSave grava com a rev do produto: '+rev0+' → '+d.rev);
    ok(d.parts[0].w===700&&d.parts[0].qty===2&&d.parts[0].name==='Lateral <b>x</b>'&&d.parts[0].mat==='MDF'&&d.parts[0].sketch.name==='ESBOCO_SECRETO2'&&d.params[0].expr==='700','peça trocada no produto: geometria/esboço novos, quantidade/nome/material mantidos');
    ok(d.parts[0].sig===w.eval('partSig')(d.parts[0])&&d.parts[0].sig!==parts[0].sig,'sig recalculado pelo partSig do app');
    ok(d.parts[1].name==='Fundo'&&!d.parts[1].sketch,'peça antiga sem esboço intacta');
    ok(JSON.stringify(d.parts[0].sketch.guides)==='[{"id":"gd1","o":"h","at":123.5},{"id":"gd2","o":"v","at":-40}]','guias do esboço gravadas (não somem ao salvar)');
    // esboço inválido: servidor recusa, tela volta ao gravado
    let err=null;try{await o.onSave({part:{...big,id:1,sketch:{...SK,ents:[...SK.ents,{id:'p1',t:'pt',x:1,y:1}]}}})}catch(e){err=e}
    ok(err&&/repetido/.test(err.message)&&PR.doc.parts[0].sketch.name==='ESBOCO_SECRETO2','esboço com ID repetido: recusado pelo servidor ('+(err&&err.message)+') e nada muda na tela');
    // 409: outra janela grava antes
    d=await api('/api/product/'+pid);await api('/api/product/'+pid,{...d,name:'Outra janela',rev:d.rev});
    err=null;try{await o.onSave({part:{...w.makeParts([rect(800,400)])[0],id:1,sketch:SK}})}catch(e){err=e}
    d=await api('/api/product/'+pid);
    ok(err&&/outra janela/.test(err.message)&&d.name==='Outra janela'&&d.parts[0].w===700&&PR.doc.parts[0].w===700,'409: nada sobrescrito, tela não muda e o editor recebe o erro');
    o.onClose();await sleep(400);
    ok(PR.doc.name==='Outra janela'&&PR.rev===d.rev,'ao fechar o editor depois do 409, o produto é recarregado do servidor');
    // variantes
    PR.edit=true;w.renderProduct();$('[data-pp="1"] [data-pedit]').click();await sleep(200);const o2=calls[1];
    let asked=[];w.ask=async t=>{asked.push(t);return true};
    await o2.onGenerateVariants([{id:'P',name:'Poltrona P',set:{L:'520'}}]);
    d=await api('/api/product/'+pid);const vp=d.variants&&d.variants[0]&&d.variants[0].product;
    let v=vp&&await api('/api/product/'+vp);
    ok(asked.length===1&&/Criar 1/.test(asked[0]),'gerar variante pede confirmação');
    ok(v&&v.origin.base===pid&&v.origin.variant==='P'&&v.origin.baseRev===d.rev&&v.parts[0].w===520&&v.parts[1].name==='Fundo'&&v.params[0].expr==='520','variante criada como produto com origin.baseRev = rev da base e peça recalculada');
    ok(w.eval('prodIdx')().some(x=>x.id===vp&&x.name==='Poltrona P'),'variante entra no índice de produtos');
    asked=[];await o2.onGenerateVariants([{id:'P',name:'Poltrona P',set:{L:'520'}}]);
    ok(!asked.length&&(await api('/api/product/'+vp)).rev===v.rev,'variante já atualizada: nada gravado nem perguntado');
    asked=[];await o2.onGenerateVariants([{id:'P',name:'Poltrona P',set:{L:'480'}}]);
    d=await api('/api/product/'+pid);v=await api('/api/product/'+vp);
    ok(asked.length===1&&/Atualizar 1/.test(asked[0])&&/sobrescrit/.test(asked[0])&&v.parts[0].w===480&&v.origin.baseRev===d.rev,'atualizar variante pede confirmação antes de sobrescrever e grava a nova baseRev');
    w.ask=async t=>{asked.push(t);return false};asked=[];
    await o2.onGenerateVariants([{id:'P',name:'Poltrona P',set:{L:'450'}}]);
    ok((await api('/api/product/'+vp)).parts[0].w===480,'cancelar a confirmação não sobrescreve a variante');
    w.ask=async()=>true;
    // variante com o produto apagado: vira variante nova em vez de derrubar a função
    await api('/api/product/'+vp+'/delete',{});
    let res=null;err=null;try{res=await o2.onGenerateVariants([{id:'P',name:'Poltrona P',set:{L:'480'}}])}catch(e){err=e}
    const vp2=res&&res[0]&&res[0].product;d=await api('/api/product/'+pid);
    ok(!err&&vp2&&vp2!==vp&&d.variants[0].product===vp2&&(await api('/api/product/'+vp2)).parts[0].w===480,'produto de variante apagado: recriado como variante nova ('+(err&&err.message)+' '+JSON.stringify([vp,res,d.variants]));
    // falha no meio: nada fica meio gravado (variante já gravada é desfeita, base não muda)
    const revB=d.rev,files0=fs.readdirSync(data).filter(f=>/^product_.*\.json$/.test(f)).length;
    err=null;try{await o2.onGenerateVariants([{id:'Q',name:'Q',set:{L:'500'}},{id:'R',name:'R',set:{L:'bad'}}])}catch(e){err=e}
    d=await api('/api/product/'+pid);
    ok(err&&/repetido|desconhecido/.test(err.message)&&d.rev===revB&&d.variants.length===1&&PR.doc.variants.length===1&&fs.readdirSync(data).filter(f=>/^product_.*\.json$/.test(f)).length===files0&&!w.eval('prodIdx')().some(x=>x.name==='Q'),'falha numa variante: a já gravada é desfeita e a base fica como estava');
    // erro na gravação da base: variantes desfeitas
    const realSave=w.eval('prodSave');w.eval('prodSave=async()=>{throw Error("base recusada")}');
    err=null;try{await o2.onGenerateVariants([{id:'S',name:'S',set:{L:'510'}}])}catch(e){err=e}
    w.__realSave=realSave;w.eval('prodSave=window.__realSave');
    ok(err&&/base recusada/.test(err.message)&&PR.doc.variants.length===1&&fs.readdirSync(data).filter(f=>/^product_.*\.json$/.test(f)).length===files0,'base recusada: variante gravada antes é desfeita, base.variants volta '+JSON.stringify([err&&err.message,PR.doc.variants,files0]));
    o2.onClose();
    // planejamento → encaixe: peça copiada leva prodRev/prodPart/geo e não leva esboço
    w.ask=async()=>true;
    w.eval('plans')().push({id:'plE',name:'PL-EDITOR',createdAt:now,items:[{id:pid,qty:1,color:'#ff6a1a'}]});w.eval('PL').id='plE';
    await w.sendPlan();await sleep(300);
    const S=w.eval('S'),cp=S.parts.find(p=>p.prodPart===1);
    d=await api('/api/product/'+pid);
    ok(cp&&cp.prodRev===d.rev&&/^[0-9a-f]{16}$/.test(cp.geo)&&!('sketch' in cp)&&S.parts.every(p=>!p.sketch),'sendPlan grava prodRev e geo; esboço fica no produto');
    // encaixar no navegador e exportar: arquivos de corte sem cotas nem esboço
    $('#srv').checked=false;$('#secs').value='5';$('#go').disabled=false;$('#go').click();
    for(let i=0;i<120&&!/^Pronto/.test($('#nmsg').textContent);i++)await sleep(500);
    ok(!!S.res,'encaixe concluído');
    const marks=/ESBOCO_SECRETO|COTA_SECRETA|sketch|"dims"|"params"|guides|gd1/;
    for(const fmt of ['dxf','svg','eps']){const n0=(w.__blobs||[]).length;await w.exportAs(fmt,'each');await sleep(fmt==='eps'?1500:300);
      const B=(w.__blobs||[]).slice(n0),txt=(await Promise.all(B.map(b=>readBlob(w,b)))).join('\n');
      ok(B.length>0&&txt.length>100&&!marks.test(txt),fmt.toUpperCase()+': '+B.length+' arquivo(s) sem cotas, esboço nem parâmetros')}
    // produto mudou só nome/quantidade: encaixe continua valendo
    d=await api('/api/product/'+pid);d.parts[0].qty=5;await api('/api/product/'+pid,{...d,name:'Poltrona renomeada'});
    ok(!(await w.checkProdStale()).length,'só nome/quantidade mudados no produto: encaixe não fica desatualizado');
    // produto com geometria editada depois do envio: aviso e exportação bloqueada
    await w.openProduct(pid);PR.edit=true;w.renderProduct();$('[data-pp="1"] [data-pedit]').click();await sleep(200);
    await calls[calls.length-1].onSave({part:{...w.makeParts([rect(650,400)])[0],id:1,sketch:SK}});await sleep(300);
    ok(S.prodStale.length===1&&/Peças alteradas desde o encaixe — reencaixar/.test($('#nmsg').textContent),'peça editada depois do envio: aviso "'+$('#nmsg').textContent+'"');
    w.status('Pronto: encaixe calculado.',false);   // o que o encaixe escreve na linha de status
    ok(!$('#staleMsg').hidden&&/reencaixar: Poltrona/.test($('#staleMsg').textContent)&&/Pronto/.test($('#nmsg').textContent),'aviso fixo continua visível depois do status do encaixe');
    const n1=(w.__dl||[]).length;await w.exportAs('dxf','each');await w.exportAs('eps','each');await sleep(500);
    ok((w.__dl||[]).length===n1&&/reencaixar/.test($('#toast').textContent),'exportação bloqueada com o encaixe desatualizado: '+$('#toast').textContent);
    // Fase 3: entidades de origem (src) no referencial da peça, em mm
    const DX=(ents,u=4)=>'0\nSECTION\n2\nHEADER\n9\n$INSUNITS\n70\n'+u+'\n0\nENDSEC\n0\nSECTION\n2\nENTITIES\n'+ents.join('')+'0\nENDSEC\n0\nEOF\n';
    const lw=(pts,cl)=>'0\nLWPOLYLINE\n8\n0\n90\n'+pts.length+'\n70\n'+(cl?1:0)+'\n'+pts.map(([x,y,bu])=>'10\n'+x+'\n20\n'+y+'\n'+(bu?'42\n'+bu+'\n':'')).join('');
    const txt=DX([lw([[1000,500],[1600,500,1],[1600,900],[1000,900]],true),'0\nCIRCLE\n8\n0\n10\n1300\n20\n700\n40\n20\n',
      '0\nLINE\n8\nREBAIXO_5\n10\n1100\n20\n600\n11\n1200\n21\n600\n','0\nARC\n8\n0\n10\n1300\n20\n800\n40\n30\n50\n0\n51\n90\n',
      lw([[3000,0],[3100,0],[3100,50],[3000,50]],true)]);
    const pr=w.parseDXF(txt,'auto'),ch=w.chain(pr.segs,.05),mp=w.makeParts([...pr.closed,...ch.loops],'x.dxf',pr.src);
    const big2=mp.find(q=>q.w>600),small=mp.find(q=>q.w===100);
    ok(big2&&big2.src.length===4&&JSON.stringify(big2.src.find(e=>e[0]==='P'))==='["P",1,[0,0,0,600,0,1,600,400,0,0,400,0]]','LWPOLYLINE com bulge vira P no referencial da peça: '+JSON.stringify(big2&&big2.src));
    ok(big2&&JSON.stringify(big2.src.filter(e=>e[0]!=='P'))==='[["C",300,200,20],["L",100,100,200,100,"REBAIXO_5"],["A",300,300,30,0,90]]','CIRCLE/LINE (com camada)/ARC transladados para a origem da peça');
    ok(small&&small.src.length===1&&small.src[0][2][0]===0,'cada entidade vai só para a peça que a contém');
    const inch=w.makeParts(w.parseDXF(DX([lw([[0,0],[10,0],[10,5],[0,5]],true),'0\nCIRCLE\n8\n0\n10\n5\n20\n2.5\n40\n1\n'],1),'auto').closed,'',w.parseDXF(DX([lw([[0,0],[10,0],[10,5],[0,5]],true),'0\nCIRCLE\n8\n0\n10\n5\n20\n2.5\n40\n1\n'],1),'auto').src)[0];
    ok(JSON.stringify(inch.src[1])==='["C",127,63.5,25.4]','arquivo em polegadas: src em mm');
    // importação de produto grava src no servidor; projeto (encaixe) não guarda
    await w.openProduct(pid);PR.edit=true;w.renderProduct();
    await w.startProdImport([new w.File([txt],'Lateral_18mm.dxf',{type:'text/plain'})]);await sleep(400);$('#impOk').click();await sleep(1200);
    d=await api('/api/product/'+pid);const imp=d.parts.find(q=>q.src&&q.w>600);
    ok(imp&&imp.src.length===4,'importação no produto grava src no servidor');
    ok(S.parts.every(q=>!q.src),'encaixe não leva src');
    // Fase 5: biblioteca de peças-modelo
    await w.openProduct(pid);PR.edit=true;w.renderProduct();$('[data-pp="1"] [data-pedit]').click();await sleep(200);const o3=calls[calls.length-1];
    ok(o3.library&&typeof o3.library.list==='function'&&typeof o3.onExport==='function','PartEditor.open recebe library e onExport');
    ok(o3.nestInfo.length===1&&o3.nestInfo[0].plan==='plE'&&o3.nestInfo[0].name==='PL-EDITOR'&&!!o3.nestInfo[0].at,'nestInfo: planejamento enviado que usa o produto '+JSON.stringify(o3.nestInfo));
    await o3.onSave({part:PR.doc.parts[0],variants:[{id:'P',name:'Poltrona P',set:{L:'480'}},{id:'G',name:'Poltrona G',set:{L:'700'}}]});
    d=await api('/api/product/'+pid);
    ok(d.variants.length===2&&d.variants[0].product===vp2&&!d.variants[1].product&&d.variants[1].set.L==='700','onSave grava a tabela de variantes e mantém o produto já gerado');
    err=null;try{await o3.onSave({part:PR.doc.parts[0],variants:[{id:'Z',name:'Z',set:{NAO:'1'}}]})}catch(e){err=e}
    ok(err&&/inexistente/.test(err.message)&&PR.doc.variants.length===2,'variante com parâmetro inexistente recusada; tela volta ao gravado');
    // "Aplicar a todas as peças": outras peças reconstruídas na mesma gravação
    const f2=w.makeParts([rect(320,210)])[0],revA=PR.rev;
    await o3.onSave({part:PR.doc.parts[0],rebuilt:[{id:2,...f2,geo:'beef01',name:'NAO',qty:77,sketch:SK}]});
    d=await api('/api/product/'+pid);const p2=d.parts.find(q=>q.id===2);
    ok(d.rev===revA+1&&p2.w===320&&p2.h===210&&p2.geo==='beef01'&&p2.name==='Fundo'&&p2.qty===1&&!p2.sketch&&p2.sig===w.eval('partSig')(p2),'rebuilt: só a geometria das outras peças muda, sig recalculado, uma gravação só (rev '+revA+' → '+d.rev+')');
    {const ln=[[[0,5],[3,5]]];PR.doc.parts.find(q=>q.id===2).ln=[[[9,9],[8,8]]];
     await o3.onSave({part:{...PR.doc.parts[0],ln},rebuilt:[{id:2,...f2,geo:'beef01',ln}]});d=await api('/api/product/'+pid);
     ok(JSON.stringify(d.parts.find(q=>q.id===2).ln)===JSON.stringify(ln)&&JSON.stringify(d.parts[0].ln)===JSON.stringify(ln),'piques da peça editada e das reconstruídas vêm do editor (esboço)');
     await o3.onSave({part:{...PR.doc.parts[0],ln:undefined},rebuilt:[{id:2,...f2,geo:'beef01'}]});d=await api('/api/product/'+pid);
     ok(!('ln' in d.parts.find(q=>q.id===2))&&!('ln' in d.parts[0]),'reconstruída sem pique no esboço: sai o ln antigo')}
    err=null;try{await o3.onSave({part:PR.doc.parts[0],rebuilt:[{id:999,...f2}]})}catch(e){err=e}
    ok(err&&/reconstruída/.test(err.message)&&(await api('/api/product/'+pid)).rev===d.rev,'rebuilt com peça inexistente: recusado sem gravar');
    d=await api('/api/product/'+pid);await api('/api/product/'+pid,{...d,rev:d.rev});
    err=null;try{await o3.onSave({part:{...PR.doc.parts[0],...w.makeParts([rect(610,400)])[0]},rebuilt:[{id:2,...w.makeParts([rect(330,210)])[0]}]})}catch(e){err=e}
    ok(err&&/outra janela/.test(err.message)&&PR.doc.parts.find(q=>q.id===2).w===320&&PR.doc.parts[0].w!==610,'409 com rebuilt: todas as peças voltam ao gravado');
    o3.onClose();await sleep(400);await w.openProduct(pid);PR.edit=true;w.renderProduct();$('[data-pp="1"] [data-pedit]').click();await sleep(200);
    const added=await o3.library.add({name:'Pé <i>torneado</i>',part:{...PR.doc.parts[0],qty:7}});
    let lib=await o3.library.list();
    ok(lib.length===1&&lib[0].id===added.id&&lib[0].name==='Pé <i>torneado</i>'&&lib[0].part.sketch&&!('qty' in lib[0].part),'biblioteca: add/list (só a peça, sem quantidade/giro do produto)');
    err=null;try{await o3.library.add({name:'Ruim',part:{rings:[[[0,0],[1,0],[NaN,1]]]}})}catch(e){err=e}
    ok(err&&/finito/.test(err.message)&&(await o3.library.list()).length===1,'biblioteca: peça inválida recusada pelo servidor');
    await w.flush();ok(JSON.parse(fs.readFileSync(path.join(data,'store.json'),'utf8')).library.length===1,'índice da biblioteca gravado em store.json');
    ok(await o3.library.remove(added.id)&&!(await o3.library.list()).length&&fs.readdirSync(data).some(f=>f.startsWith('part_'+added.id+'.json.excluido-')),'biblioteca: remove (arquivo marcado como excluído, não apagado)');
    // Fase 5: DXF de desenho baixado pelo app, separado do corte
    const nd=(w.__dl||[]).length,nb=(w.__blobs||[]).length;
    const got=o3.onExport({name:'Lateral cotada',text:'0\nSECTION\n2\nENTITIES\n0\nDIMENSION\n0\nENDSEC\n0\nEOF\n',type:'application/dxf'});
    ok(got==='Lateral_cotada.dxf'&&w.__dl[nd]===got&&/DIMENSION/.test(await readBlob(w,w.__blobs[nb])),'onExport baixa o DXF de desenho: '+got);
    ok(o3.onExport({name:'../x.exe',text:'a',type:'text/plain'})==='x.exe.txt','onExport: nome limpo e extensão só da lista');
    o3.onClose();
    // relatório (prévia/PDF) também bloqueado com o encaixe desatualizado
    S.pdf=null;$('#pdfGo').click();await sleep(400);
    ok(!S.pdf&&/reencaixar/.test($('#toast').textContent),'PDF do relatório bloqueado com o encaixe desatualizado');
    // falha fechada: sem resposta do servidor bloqueia; produto apagado = desatualizado
    const realApi=w.api;w.api=async()=>{throw Error('rede caiu')};const L1=await w.checkProdStale();w.api=realApi;
    ok(L1.length&&/não foi possível conferir/.test(L1[0])&&!L1[0].includes(pid),'erro de rede ao conferir: bloqueia com aviso ('+L1[0]+')');
    await api('/api/product/'+pid,{...(await api('/api/product/'+pid)),parts:(await api('/api/product/'+pid)).parts});   // rev muda, geometria igual
    S.parts.forEach(q=>{if(q.product===pid)q.geo=w.geoOf((PR.doc.parts.find(x=>x.id===q.prodPart)||{}))});
    ok(!(await w.checkProdStale()).length,'(controle) geometria igual: não desatualizado');
    await api('/api/product/'+pid+'/delete',{});
    ok((await w.checkProdStale()).length===1,'produto apagado depois do envio: encaixe desatualizado '+JSON.stringify(S.prodStale));
    // produto excluído (fora do índice também): aviso com o nome, nunca o id
    S.store.products=w.eval('prodIdx')().filter(x=>x.id!==pid);await w.checkProdStale();
    ok(S.prodStale.length===1&&S.prodStale[0]===S.parts.find(q=>q.product===pid).name.split(' · ')[0]+' (produto excluído)'&&!S.prodStale[0].includes(pid)&&!$('#staleMsg').textContent.includes(pid),'produto excluído: aviso com o nome e "(produto excluído)", sem o id: '+S.prodStale[0]);
    // excluir outro planejamento não mexe no encaixe
    const mesa=w.eval('curProj')(),nP=S.parts.length;w.eval('plans')().push({id:'plX',name:'PL-OUTRO',createdAt:now,items:[]});asked=[];w.ask=async t=>{asked.push(t);return true};
    await w.deletePlan('plX');ok(S.parts.length===nP&&nP>0&&mesa.plan==='plE'&&!/área de encaixe/.test(asked[0]),'excluir outro planejamento: área de encaixe intacta');
    // excluir o planejamento que está no encaixe: confirmação avisa e a área fica vazia, gravada no servidor
    asked=[];w.ask=async t=>{asked.push(t);return false};await w.deletePlan('plE');
    ok(S.parts.length===nP&&w.eval('plans')().some(p=>p.id==='plE'),'cancelar a exclusão: nada muda');
    ok(asked[0]&&asked[0].includes('Ele está na área de encaixe: as '+nP+' peça(s) e o encaixe calculado também saem.'),'confirmação avisa que o encaixe sai: '+JSON.stringify(asked[0]));
    w.ask=async()=>true;await w.deletePlan('plE');await sleep(1500);   // sem flush: a gravação automática leva a área vazia
    ok(!w.eval('plans')().some(p=>p.id==='plE')&&S.parts.length===0&&!S.res&&!S.snap&&!S.savedNest&&!S.prodStale.length&&$('#staleMsg').hidden&&!$('#staleMsg').textContent,'excluir o planejamento enviado: área de encaixe limpa e sem aviso');
    {const m=w.eval('curProj')();ok(!('plan' in m)&&!('product' in m)&&!('prodRules' in m),'mesa sem vínculo com o planejamento')}
    ok((await api('/api/project/'+S.projectId)).parts.length===0,'área vazia gravada no servidor');
    ok(!(await w.checkProdStale()).length,'sem planejamento, sem aviso de reencaixar');
    // estado antigo: mesa aponta para planejamento já excluído (antes desta versão ou em outro aparelho)
    const M=()=>w.eval('curProj')(),ghost=()=>{S.parts=[{id:1,name:'Poltrona · Lateral',product:pid,prodRev:1,prodPart:1,geo:'x',rings:[[[0,0],[1,0],[1,1]]],w:1,h:1,A:1,holes:0,qty:1,on:true,th:18,mat:'MDF'}];M().plan='plFantasma';M().product='PL-FANTASMA'};
    ghost();S.readonly=true;await w.checkProdStale();
    ok(S.parts.length===1&&M().plan==='plFantasma','só leitura: não limpa a área de outra aba');
    const toast0=w.toast;let lastToast='';w.toast=(m,k)=>{lastToast=m;return toast0(m,k)};S.readonly=false;await w.flush();ok((await api('/api/project/'+S.projectId)).parts.length===1,'(controle) peça fantasma gravada no servidor');
    await w.checkProdStale();w.toast=toast0;await sleep(1500);ok((await api('/api/project/'+S.projectId)).parts.length===0,'limpeza automática também grava a área vazia no servidor');
    ok(S.parts.length===0&&!('plan' in M())&&!S.prodStale.length&&$('#staleMsg').hidden&&lastToast==='Planejamento excluído: área de encaixe limpa.','planejamento que não existe mais: área limpa ao conferir, sem aviso ('+lastToast+')');
    ghost();delete M().plan;await w.checkProdStale();
    ok(S.parts.length===1&&S.prodStale.length===1,'peças de produto sem planejamento na mesa: continua só o aviso (não apaga)');S.parts=[];w.render();
    w.close();
    // sem o módulo: nenhum botão nem script
    fs.unlinkSync(path.join(root,'editor','editor.js'));
    const w2=await boot();await sleep(300);await w2.openProduct(pid);w2.eval('PR').edit=true;w2.renderProduct();
    ok(!w2.document.querySelector('[data-pedit]')&&!w2.document.querySelector('script[src="/editor/editor.js"]'),'sem editor/editor.js: sem botão "Editar peça" e sem carregar o módulo');
    w2.close();
  }finally{killTree(srv)}
})().catch(e=>{console.log('FAIL erro: '+(e&&e.stack||e));process.exitCode=1}).finally(()=>process.exit());   // janela jsdom aberta não pode prender o processo
