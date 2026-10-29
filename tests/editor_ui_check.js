// Teste da interface do Editor de Peças (editor/editor.js) em jsdom, com o solver WASM e a geometria reais.
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/editor_ui_check.js
// jsdom não carrega ES modules: o teste importa esboco.js/sketch.js no Node e injeta no lugar dos dois `import` do editor.
const {JSDOM}=require('jsdom'),{spawnSync}=require('child_process'),fs=require('fs'),path=require('path'),{pathToFileURL}=require('url');
const REPO=path.resolve(__dirname,'..'),ED=path.join(REPO,'editor');
let pass=0,fail=0;const ok=(c,m)=>{console.log((c?'PASS ':'FAIL ')+m);c?pass++:fail++;if(!c)process.exitCode=1};
const sleep=ms=>new Promise(r=>setTimeout(r,ms));

/* duplos de teste das funções do app.js (makeParts/partSig): o editor não as implementa, só chama */
function makeParts(rings){const ar=r=>r.reduce((s,p,i)=>{const q=r[(i+1)%r.length];return s+p[0]*q[1]-q[0]*p[1]},0)/2;
  const main=rings.filter(r=>!r.lay).sort((a,b)=>Math.abs(ar(b))-Math.abs(ar(a)));if(!main.length)return[];
  const xs=main[0].map(p=>p[0]),ys=main[0].map(p=>p[1]),x0=Math.min(...xs),y0=Math.min(...ys),mv=r=>r.map(p=>[p[0]-x0,p[1]-y0]);
  const pk=rings.filter(r=>r.lay).map(r=>({r:mv(r),d:+r.lay.split('_')[1],k:/^FURO/.test(r.lay)?'furo':'rebaixo'}));
  return[{rings:main.map(mv),w:Math.max(...xs)-x0,h:Math.max(...ys)-y0,A:Math.abs(ar(main[0]))-main.slice(1).reduce((s,r)=>s+Math.abs(ar(r)),0),holes:main.length-1,...(pk.length?{pk}:{})}]}
const partSig=p=>[Math.round(p.A/4),Math.round(Math.max(p.w,p.h)),Math.round(Math.min(p.w,p.h)),p.holes].join('|');

function product(){
  const sk={v:1,name:'Esboço1',ents:[{id:'p1',t:'pt',x:0,y:0},{id:'p2',t:'pt',x:600,y:0},{id:'p3',t:'pt',x:600,y:460},{id:'p4',t:'pt',x:0,y:460},
      {id:'l1',t:'line',a:'p1',b:'p2'},{id:'l2',t:'line',a:'p2',b:'p3'},{id:'l3',t:'line',a:'p3',b:'p4'},{id:'l4',t:'line',a:'p4',b:'p1'}],
    cons:[{id:'k1',t:'horizontal',e:['l1']},{id:'k2',t:'vertical',e:['l2']},{id:'k3',t:'horizontal',e:['l3']},{id:'k4',t:'vertical',e:['l4']},{id:'k5',t:'fix',e:['p1']}],
    dims:[{id:'d1',name:'D1',t:'hdist',e:['p1','p2'],expr:'L',driven:false,at:[300,-60]},{id:'d2',name:'D2',t:'vdist',e:['p1','p4'],expr:'P',driven:false,at:[-60,230]}],feats:[],groups:[]};
  return{id:'pr1',rev:7,name:'Poltrona Lótus',params:[{name:'L',expr:'600',desc:'largura'},{name:'P',expr:'460',desc:'altura'},{name:'esp',expr:'18',desc:'espessura'}],variants:[],
    parts:[{id:1,name:'Lateral',qty:2,mat:'MDF',th:18,rot:'auto',rings:[[[0,0],[600,0],[600,460],[0,460]]],w:600,h:460,A:276000,holes:0,sketch:sk},
      {id:2,name:'Travessa',qty:1,mat:'MDF',th:18,rot:'auto',rings:[[[0,0],[300,0],[300,80],[0,80]]],w:300,h:80,A:24000,holes:0},
      {id:3,name:'Lateral B',qty:1,mat:'MDF',th:18,rot:'auto',rings:[[[0,0],[600,0],[600,460],[0,460]]],w:600,h:460,A:276000,holes:0,sketch:JSON.parse(JSON.stringify(sk))},
      {id:4,name:'Quebrada',qty:1,mat:'MDF',th:18,rot:'auto',rings:[[[0,0],[600,0],[600,460],[0,460]]],w:600,h:460,A:276000,holes:0,sketch:{...JSON.parse(JSON.stringify(sk)),dims:[{...sk.dims[0],expr:'Xnope'},sk.dims[1]]}}]}}

(async()=>{
  const E=await import(pathToFileURL(path.join(ED,'esboco.js')).href);E.initSync({module:fs.readFileSync(path.join(ED,'esboco_bg.wasm'))});
  const G=await import(pathToFileURL(path.join(ED,'sketch.js')).href);
  let src=fs.readFileSync(path.join(ED,'editor.js'),'utf8');
  const imp1="import init, * as E from './esboco.js';",imp2="import * as G from './sketch.js';";
  ok(src.includes(imp1)&&src.includes(imp2),'editor.js importa ./esboco.js e ./sketch.js (contrato §4/§5)');
  ok(!/\beval\s*\(|new Function|Function\s*\(/.test(src),'sem eval/Function no editor');
  src=src.replace(imp1,'const E=window.__E,init=async()=>{};').replace(imp2,'const G=window.__G;').replace(/export default API;\s*$/,'');
  const dom=new JSDOM('<!doctype html><html><body><button id="opener">abrir</button><div id="partEditor" class="part-editor" hidden></div></body></html>',{runScripts:'outside-only',pretendToBeVisual:true,url:'http://localhost/'});
  const w=dom.window,d=w.document;w.__E=E;w.__G=G;w.Element.prototype.scrollIntoView=function(){};
  w.addEventListener('error',e=>console.log('PAGE ERROR',e.message));
  w.eval(src);const PE=w.PartEditor;ok(!!PE&&typeof PE.open==='function'&&typeof PE.rebuildPart==='function'&&typeof PE.close==='function','window.PartEditor exposto');
  const $=s=>d.querySelector(s),$$=s=>[...d.querySelectorAll(s)];
  const ev=(el,type,o={})=>el.dispatchEvent(new w.MouseEvent(type,{bubbles:true,cancelable:true,button:0,...o}));
  const key=(el,k,o={})=>el.dispatchEvent(new w.KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true,...o}));
  const ST=()=>PE._state();const pt=id=>ST().sk.ents.find(e=>e.id===id);
  const scr=(x,y)=>{const vb=ST().vb;return[(x-vb.x)/vb.w*1000,(-y-vb.y)/vb.h*600]};   // jsdom: canvas 1000 × 600 a partir de 0,0
  const at=(x,y,o={})=>{const[cx,cy]=scr(x,y);return{clientX:cx,clientY:cy,...o}};
  const saved=[],gen=[],exported=[];let closed=0;
  /* duplos de teste do app: biblioteca em memória, exportação capturada, encaixes do produto */
  const LIBM=new Map();let libN=0;
  const library={list:async()=>[...LIBM.values()],add:async({name,part})=>{const id='m'+(++libN);LIBM.set(id,{id,name,part:JSON.parse(JSON.stringify(part))});return{id,name}},remove:async id=>LIBM.delete(id)};
  const nestInfo=[{plan:'pl1',name:'OP 123 · Poltronas',at:'2026-10-10T10:00:00Z'}];
  const onExport=x=>{exported.push(x);return x.name};
  $('#opener').focus();
  await PE.open({product:product(),partId:1,calc:{makeParts,partSig},onSave:async x=>{saved.push(x);return{rev:8}},onClose:()=>{closed++},onGenerateVariants:async v=>{gen.push(v);return v.map(x=>({id:x.id,product:'n'+x.id}))},nestInfo,library,onExport});
  ok(!$('#partEditor').hidden&&!!$('#pe'),'open() monta a UI dentro de #partEditor e tira hidden');
  ok(/Lateral/.test($('[data-r=title]').textContent)&&/rev 7/.test($('[data-r=title]').textContent),'título: '+$('[data-r=title]').textContent.trim());
  ok(Math.abs(pt('p2').x-600)<1e-6&&Math.abs(pt('p4').y-460)<1e-6,'geometria resolvida pelo solver real');
  ok(ST().sol.state==='full','estado totalmente definido: '+ST().sol.state);
  ok($$('[data-dim]').length>=2&&$$('[data-ent]').length>=8,'canvas desenha entidades e cotas');
  ok(/Totalmente/.test($('[data-r=stchip]').textContent),'barra de status: '+$('[data-r=stchip]').textContent);

  /* ---- Modificar com equação ---- */
  const dimEl=k=>$(`[data-dim="${k}"]`);
  ev(dimEl('d1'),'dblclick');ok(!$('[data-r=modify]').hidden&&ST().modKey==='d1','duplo clique na cota abre Modificar');
  const mi=$('[data-r=modIn]');ok(/= L/.test(mi.value),'Modificar mostra a equação: '+mi.value);
  mi.value='= L / 2';mi.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(Math.abs(pt('p2').x-300)<1e-6,'pré-visualização reconstrói ao digitar (x = '+pt('p2').x+')');
  mi.value='= es';mi.dispatchEvent(new w.Event('input',{bubbles:true}));ok(!!d.querySelector('.pe-ta')&&/esp/.test(d.querySelector('.pe-ta').textContent),'autocompletar sugere variáveis ao digitar');
  key(mi,'Enter');ok(mi.value==='= esp'&&!d.querySelector('.pe-ta'),'Enter na sugestão completa o nome: '+mi.value);
  mi.value='= L / 2';key(mi,'Enter');ok($('[data-r=modify]').hidden&&ST().sk.dims[0].expr==='L / 2','Enter grava a equação: '+ST().sk.dims[0].expr);
  const h1=ST().hist.length;
  ev(dimEl('d1'),'dblclick');mi.value='= L / 0';mi.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(mi.classList.contains('pe-err')&&Math.abs(pt('p2').x-300)<1e-6,'erro (divisão por zero) mantém a última solução válida: '+$('[data-r=modMsg]').textContent);
  key(mi,'Escape');ok($('[data-r=modify]').hidden&&ST().sk.dims[0].expr==='L / 2','Esc restaura');
  ev(dimEl('d1'),'dblclick');mi.value='= "D2@Esboço1"';key(mi,'Enter');ok(Math.abs(pt('p2').x-460)<1e-6,'equação com nome de cota entre aspas');
  ev(dimEl('d1'),'dblclick');mi.value='= L';mi.dispatchEvent(new w.Event('input',{bubbles:true}));key(mi,'ArrowUp');ok(/^601/.test(mi.value),'seta ↑ incrementa 1 mm: '+mi.value);
  mi.focus();mi.dispatchEvent(new w.WheelEvent('wheel',{deltaY:-1,bubbles:true,cancelable:true}));ok(/^602/.test(mi.value),'roda do mouse incrementa: '+mi.value);key(mi,'ArrowDown',{shiftKey:true});ok(/^592/.test(mi.value),'Shift+↓ decrementa 10: '+mi.value);
  key(mi,'Escape');
  ev(dimEl('d1'),'dblclick');$('[data-r=modName]').value='Largura';$('[data-r=modName]').dispatchEvent(new w.Event('change',{bubbles:true}));
  ok(ST().sk.dims[0].name==='Largura','renomear cota pela caixa Modificar');
  $('[data-r=modRef]').click();ok(ST().sk.dims[0].driven===true,'botão ( ) torna a cota acionada');$('[data-r=modRef]').click();ok(ST().sk.dims[0].driven===false,'e volta a acionadora');
  mi.value='= L';key(mi,'Enter');ok(Math.abs(pt('p2').x-600)<1e-6,'volta a = L');
  ok(ST().hist.length>h1,'histórico registrou as alterações');

  /* ---- desfazer / refazer ---- */
  const before=ST().sk.dims[0].expr;key(d.body,'z',{ctrlKey:true});const und=ST().sk.dims[0];
  ok(ST().fut.length===1,'Ctrl+Z desfaz (expr '+und.expr+')');key(d.body,'y',{ctrlKey:true});ok(ST().sk.dims[0].expr===before&&ST().fut.length===0,'Ctrl+Y refaz');

  /* ---- Equações: OK e Cancelar ---- */
  $('[data-cmd="eq"]').click();ok(!$('[data-r=eqModal]').hidden,'diálogo Equações abre');
  const gIn=()=>$$('[data-r=eqTable] input[data-kind=g][data-f=expr]').find(i=>i.dataset.id==='L');
  gIn().value='700';gIn().dispatchEvent(new w.Event('input',{bubbles:true}));ok(Math.abs(pt('p2').x-700)<1e-6,'reconstrução automática ao digitar na tabela');
  $('[data-r=eqCancel]').click();ok($('[data-r=eqModal]').hidden&&Math.abs(pt('p2').x-600)<1e-6&&ST().params[0].expr==='600','Cancelar restaura tudo');
  $('[data-cmd="eq"]').click();gIn().value='650';gIn().dispatchEvent(new w.Event('input',{bubbles:true}));$('[data-r=eqOk]').click();
  ok($('[data-r=eqModal]').hidden&&ST().params[0].expr==='650'&&Math.abs(pt('p2').x-650)<1e-6,'OK aplica (L = 650)');
  $('[data-cmd="eq"]').click();
  for(const v of['dims','ord','eq']){$(`.pe-vb[data-view=${v}]`).click();ok($(`.pe-vb[data-view=${v}]`).getAttribute('aria-pressed')==='true'&&$$('[data-r=eqTable] tr').length>1,'vista '+v)}
  $('[data-r=eqFilter]').value='esp';$('[data-r=eqFilter]').dispatchEvent(new w.Event('input'));ok($$('[data-r=eqTable] input[data-kind=g][data-f=expr]').length===1,'filtro por nome');
  $('[data-r=eqFilter]').value='';$('[data-r=eqFilter]').dispatchEvent(new w.Event('input'));
  const ng=$('[data-r=eqTable] input[data-kind=newg]');ng.value='folga';ng.dispatchEvent(new w.Event('change',{bubbles:true}));ok(ST().params.some(g=>g.name==='folga'),'adicionar variável global');
  const ng2=$('[data-r=eqTable] input[data-kind=newg]');ng2.value='x';ng2.dispatchEvent(new w.Event('change',{bubbles:true}));
  const xi=$$('[data-r=eqTable] input[data-kind=g][data-f=expr]').find(i=>i.dataset.id==='x');xi.value='x * 2';xi.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(/circular|erro/i.test(xi.closest('tr').querySelector('.pe-ev').textContent),'referência circular aparece em vermelho: '+xi.closest('tr').querySelector('.pe-ev').textContent);
  $(`[data-delg="x"]`).click();ok(!ST().params.some(g=>g.name==='x'),'excluir variável');
  $('[data-r=angU]').value='rad';$('[data-r=angU]').dispatchEvent(new w.Event('change'));ok(ST().ang==='rad','unidade angular');$('[data-r=angU]').value='deg';$('[data-r=angU]').dispatchEvent(new w.Event('change'));
  $('[data-r=autoRb]').checked=false;gIn().value='620';gIn().dispatchEvent(new w.Event('input',{bubbles:true}));ok(Math.abs(pt('p2').x-650)<1e-6,'sem reconstrução automática a geometria espera o OK');
  $('[data-r=eqOk]').click();ok(Math.abs(pt('p2').x-620)<1e-6,'OK reconstrói');
  const lin=$('#pe');key(lin,'z',{ctrlKey:true});ok(ST().params[0].expr==='650','Equações OK vira um passo de desfazer');

  /* ---- atalhos não interceptam digitação ---- */
  const sr=$('[data-r=srch]');sr.focus();key(sr,'l');key(sr,'Delete');ok(ST().tool==='select','tecla L num campo não troca de ferramenta');
  key(sr,'z',{ctrlKey:true});ok(ST().params[0].expr==='650','Ctrl+Z num campo não desfaz o modelo');
  sr.value='retâng';sr.dispatchEvent(new w.Event('input',{bubbles:true}));ok(!!$('.pe-fly')&&/Retângulo/.test($('.pe-fly').textContent),'pesquisa de comandos lista resultados');
  key(sr,'Enter');ok(ST().tool.startsWith('rect'),'Enter executa o 1º resultado: '+ST().tool);
  key(d.body,'Escape');ok(ST().tool==='select','Esc volta à seleção');
  key(d.body,'l');ok(ST().tool==='line','L fora de campo = Linha');key(d.body,'Escape');key(d.body,'F6');ok(ST().tool==='select','F6 não é atalho (tabela §4.5)');
  const sx=ST().vb.x+3000;ST().vb={...ST().vb,x:sx};key(d.body,'F4');ok(ST().vb.x!==sx&&ST().vb.x<0,'F4 enquadra a peça');
  key(d.body,'F10');ok(ST().tool==='node','F10 = ferramenta Nó');key(d.body,'Escape');

  /* ---- desenho e cota ---- */
  const cv=$('[data-r=cv]'),n0=ST().sk.ents.length;
  $('[data-cmd="line"]').click();ev(cv,'pointerdown',at(100,100));ev(cv,'pointerdown',at(250,103));
  ok(ST().sk.ents.length===n0+3,'Linha: 2 cliques criam 2 pontos e 1 linha');
  ok(ST().sk.cons.some(c=>c.t==='horizontal'&&c.e.length===1&&ST().sk.ents.find(e=>e.id===c.e[0]&&e.t==='line'&&!['l1','l3'].includes(e.id))),'relação horizontal inferida ao desenhar');
  key(d.body,'Escape');key(d.body,'Escape');
  const ln=ST().sk.ents.filter(e=>e.t==='line').pop();
  $('[data-cmd="dim"]').click();ev($(`[data-ent="${ln.id}"] .pe-hit`),'pointerdown',at(170,105));ev(cv,'pointerdown',at(170,140));
  ok(ST().sk.dims.some(x=>x.t==='len'&&x.e[0]===ln.id)&&!$('[data-r=modify]').hidden,'Cota inteligente numa linha abre Modificar');
  const md=ST().sk.dims.find(x=>x.t==='len'&&x.e[0]===ln.id);mi.value='200';key(mi,'Enter');
  const L2=ST().sk.ents.find(e=>e.id===ln.id),pa=pt(L2.a),pb=pt(L2.b);ok(Math.abs(Math.hypot(pb.x-pa.x,pb.y-pa.y)-200)<1e-4,'cota dirige a linha (200 mm)');
  key(d.body,'Escape');
  $('[data-cmd="dim"]').click();ev($('[data-ent="l1"] .pe-hit'),'pointerdown',at(300,0));ev(cv,'pointerdown',at(300,-30));
  ok(!$('[data-r=ask]').hidden&&/Tornar cota acionada/.test($('[data-r=askTitle]').textContent),'cota que sobredefine pergunta "Tornar cota acionada?"');
  $('[data-ask="0"]').click();ok(ST().sk.dims.some(x=>x.e[0]==='l1'&&x.driven),'resposta padrão: cota acionada (referência)');
  key(d.body,'Escape');

  /* ---- arrasto de ponto livre (um passo de desfazer ao soltar) ---- */
  const free=ST().sk.ents.find(e=>e.t==='pt'&&ST().sol.free.has(e.id));const hd=ST().hist.length;
  if(free){const x0=free.x,y0=free.y;ev($(`[data-ent="${free.id}"] .pe-hitf`),'pointerdown',at(x0,y0));d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,...at(x0,y0+40)}));
    await sleep(60);d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true}));const f2=pt(free.id);
    ok(Math.abs(f2.y-y0)>1&&ST().hist.length===hd+1,`arrasto move o ponto livre e vira 1 ação (${y0.toFixed(1)} → ${f2.y.toFixed(1)})`)}
  else ok(false,'esperava ponto livre para arrastar');

  /* ---- Definir totalmente ---- */
  $('[data-tab="esboco"]').click();$('[data-cmd="fully"]').click();ok(ST().sol.state!=='under'||/Definir/.test($('[data-r=toast]').textContent),'Definir totalmente: '+ST().sol.state+' · '+$('[data-r=toast]').textContent);

  /* ---- Reparar esboço ---- */
  $('[data-r=stchip]').click();ok(/Reparar esboço/.test($('[data-r=pbody]').textContent),'chip de estado abre Reparar esboço');

  /* ---- recurso de marcenaria ---- */
  const nr=ST().out.rings.length;$('[data-tab="marc"]').click();$('[data-cmd="f:hole"]').click();
  ok(!!ST().featEdit&&/Furo/.test($('[data-r=pbody]').textContent),'Furo abre o painel do recurso');
  ev(cv,'pointerdown',at(500,300));ok(ST().featEdit.f.p.x==='500','clique no desenho posiciona o recurso');
  $('[data-r=pbody] [data-pm=ok]').click();ok(!ST().featEdit&&ST().out.rings.length===nr+1,'OK cria o furo no contorno de saída');
  const fh=ST().sk.feats[0];ok($$(`[data-dim^="f:${fh.id}:"]`).length>=3,'parâmetros do recurso aparecem no desenho');
  ev($(`[data-dim="f:${fh.id}:d"]`),'dblclick');mi.value='= esp';key(mi,'Enter');ok(fh.p.d==='esp'||ST().sk.feats[0].p.d==='esp','Modificar edita parâmetro de recurso com equação');
  $('[data-ptab=tree]').click();ev($(`[data-tfeat="${ST().sk.feats[0].id}"]`),'dblclick');ok(ST().sk.feats[0].on===false&&ST().out.rings.length===nr,'duplo clique na árvore suprime o recurso');

  /* ---- variantes ---- */
  $('[data-ptab=cfg]').click();$('[data-r=pbody] [data-c=vadd]').click();ok(ST().variants.length===1,'nova variante');
  const vi=$$('[data-vset]').find(i=>i.dataset.vp==='L');vi.value='500';vi.dispatchEvent(new w.Event('change',{bubbles:true}));
  ev($(`[data-var="${ST().variants[0].id}"]`),'dblclick');ok(ST().variant===ST().variants[0].id&&Math.abs(pt('p2').x-500)<1e-6,'duplo clique ativa a variante (L = 500)');
  const sel=$('[data-rvar]');sel.value='';sel.dispatchEvent(new w.Event('change',{bubbles:true}));ok(!ST().variant&&Math.abs(pt('p2').x-650)<1e-6,'seletor do painel direito volta à base');

  /* ---- salvar: a linha aberta desenhada antes impede (contorno não fecha) até virar construção ---- */
  key(d.body,'s',{ctrlKey:true});await sleep(20);ok(!saved.length&&/não fecha|solta|aberto/i.test($('[data-r=toast]').textContent),'salvar recusa contorno aberto: '+$('[data-r=toast]').textContent);
  ST().sel=new Set([ln.id]);ST().selDim=null;ST().featEdit=null;ST().pmMode=null;$('[data-ptab=pm]').click();const ax=$('[data-r=pbody] [data-pf=aux]');ax.checked=true;ax.dispatchEvent(new w.Event('change',{bubbles:true}));
  ok(ST().sk.ents.find(e=>e.id===ln.id).aux===true,'geometria de construção pelo painel');
  key(d.body,'s',{ctrlKey:true});await sleep(20);
  ok(saved.length===1&&Array.isArray(saved[0].part.rings)&&saved[0].part.sketch&&saved[0].part.geo&&Array.isArray(saved[0].params),'Ctrl+S chama onSave com rings/sketch/geo/params · '+$('[data-r=toast]').textContent);
  ok(saved[0]&&Array.isArray(saved[0].variants)&&saved[0].variants.length===1&&saved[0].variants[0].set.L==='500','onSave leva a tabela de variantes');
  ok(saved[0]&&Math.abs(saved[0].part.w-650)<1e-6,'peça salva com a largura da base: '+(saved[0]&&saved[0].part.w));
  $('[data-ptab=cfg]').click();$('[data-r=pbody] [data-c=genv]').click();await sleep(20);ok(gen.length===1&&gen[0][0].set.L==='500','Gerar variantes chama onGenerateVariants');

  /* ---- §6 nestInfo: "Saída para o encaixe" ---- */
  ok(/1 encaixe/.test($('[data-r=right]').textContent)&&/OP 123/.test($('[data-r=right]').textContent),'Saída para o encaixe lista os encaixes reais (nestInfo)');

  /* ---- nomes de parâmetros de recurso (feats.names) ---- */
  const fz=ST().sk.feats[0];$('[data-ptab=tree]').click();ev($(`[data-tfeat="${fz.id}"]`),'dblclick');ok(fz.on!==false||ST().sk.feats[0].on!==false,'recurso reativado');
  const F0=()=>ST().sk.feats[0];
  ev($(`[data-dim="f:${F0().id}:y"]`),'dblclick');mi.value='= "D3@'+F0().name+'" * 10';key(mi,'Enter');ok(F0().p.y==='"D3@'+F0().name+'" * 10','parâmetro de recurso referencia outro: '+F0().p.y);
  ev($(`[data-dim="f:${F0().id}:d"]`),'dblclick');$('[data-r=modName]').value='Diam';$('[data-r=modName]').dispatchEvent(new w.Event('change',{bubbles:true}));
  ok(F0().names&&F0().names.d==='Diam'&&F0().p.y==='"Diam@'+F0().name+'" * 10','renomear parâmetro de recurso grava names e atualiza as equações: '+F0().p.y);
  key(mi,'Escape');
  /* ---- unidade pos (coordenada pode ser 0 ou negativa) ---- */
  ev($(`[data-dim="f:${F0().id}:x"]`),'dblclick');mi.value='-5';mi.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(!ST().ev.dims[`f:${F0().id}:x`].err&&ST().ev.dims[`f:${F0().id}:x`].v===-5,'posição de recurso aceita valor negativo (unit pos)');key(mi,'Escape');
  $('[data-tab="marc"]').click();$('[data-cmd="f:offset"]').click();const fo=ST().featEdit.f;const oi=$('[data-fp=d]');oi.value='-2';oi.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(!ST().ev.dims[`f:${fo.id}:d`].err,'offset de contorno aceita negativo (unit off)');$('[data-r=pbody] [data-pm=cancel]').click();
  {const n0=ST().sk.ents.filter(e=>(e.t==='line'||e.t==='arc')&&!e.aux).length;$('[data-cmd="f:offset"]').click();const oi2=$('[data-fp=d]');oi2.value='3';oi2.dispatchEvent(new w.Event('input',{bubbles:true}));
   $('[data-r=pbody] [data-c=featsk]').click();const cur=ST().sk.ents.filter(e=>(e.t==='line'||e.t==='arc')),aux=cur.filter(e=>e.aux).length;
   ok(!ST().featEdit&&!ST().sk.feats.some(f=>f.t==='offset')&&aux>=n0&&cur.length-aux>=n0,'offset de contorno › Converter em esboço: '+$('[data-r=toast]').textContent);
   $('[data-cmd=undo]').click();ok(ST().sk.ents.filter(e=>e.aux).length<aux,'desfazer a conversão em 1 passo')}

  /* ---- origem ---- */
  {const o=pt('o0');ok(o&&o.aux&&Math.abs(o.x)<1e-9&&Math.abs(o.y)<1e-9&&ST().sk.cons.some(c=>c.t==='fix'&&c.e[0]==='o0'),'origem: ponto fixo de construção em (0, 0)');
   key(d.body,'a',{ctrlKey:true});ok(!ST().sel.has('o0'),'Selecionar tudo não pega a origem');key(d.body,'Escape')}
  /* ---- cotas acompanham a geometria (mudar o valor da Largura) ---- */
  {const E=id=>ST().sk.ents.find(x=>x.id===id),P=id=>{const e=E(id);return e.t==='pt'?[e.x,e.y]:e.t==='line'?[(E(e.a).x+E(e.b).x)/2,(E(e.a).y+E(e.b).y)/2]:[E(e.c).x,E(e.c).y]};
   const anc=d=>{const g=d.e.map(P);return[g.reduce((t,q)=>t+q[0],0)/g.length,g.reduce((t,q)=>t+q[1],0)/g.length]};
   const ds=ST().sk.dims.filter(d=>Array.isArray(d.at)),at0=ds.map(d=>[...d.at]),an0=ds.map(anc),W=ds.find(d=>d.name==='Largura');
   const ex0=W.expr;W.expr=String(+(ST().ev.dims[W.id]?ST().ev.dims[W.id].v:600)+100);key(d.body,'b',{ctrlKey:true});
   const mv=ds.map((x,i)=>{const a1=anc(x);return[a1[0]-an0[i][0],a1[1]-an0[i][1],x.at[0]-at0[i][0],x.at[1]-at0[i][1]]});
   ok(mv.some(m=>Math.abs(m[0])>1)&&mv.every(m=>Math.abs(m[0]-m[2])<0.02&&Math.abs(m[1]-m[3])<0.02),'cotas acompanham a geometria ao mudar o parâmetro: '+mv.filter(m=>Math.abs(m[0])>1).length+' cota(s) deslocada(s)');
   W.expr=ex0;key(d.body,'b',{ctrlKey:true})}
  /* ---- DXF de desenho (com cota acionada entre parênteses) ---- */
  $('[data-tab="aval"]').click();$('[data-r=ribbon] [data-cmd="exportdxf"]').click();await sleep(20);
  ok(exported.length===1&&/AC1009/.test(exported[0].text)&&/COTAS/.test(exported[0].text)&&/\.dxf$/.test(exported[0].name),'Exportar DXF de desenho chama drawingDXF e onExport: '+(exported[0]&&exported[0].name));
  ok(ST().sk.dims.some(x=>x.driven)&&/\(\d/.test(exported[0].text),'cota acionada sai entre parênteses no desenho');

  /* ---- réguas e guias ---- */
  const cvr={left:0,top:0,width:1000,height:600,right:1000,bottom:600,x:0,y:0};cv.getBoundingClientRect=()=>cvr;
  const ngd=(ST().sk.guides||[]).length;
  ev($('[data-r=rulx]'),'pointerdown',{clientX:300,clientY:-5});d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,...at(100,100)}));d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true,...at(100,100)}));
  const gd=ST().sk.guides[ngd];ok(gd&&gd.o==='h'&&Math.abs(gd.at-100)<0.01,'arrastar da régua cria guia horizontal em y = '+(gd&&gd.at));
  ok(/<text/.test($('[data-r=rulx]').innerHTML)&&/<text/.test($('[data-r=ruly]').innerHTML),'réguas desenhadas com marcas em mm');
  key(d.body,'Escape');$('[data-tab="esboco"]').click();$('[data-cmd="line"]').click();ev(cv,'pointerdown',at(700,103));ev(cv,'pointerdown',at(800,104));
  const gl=ST().sk.ents.filter(e=>e.t==='line').pop(),ga=pt(gl.a);ok(Math.abs(ga.y-100)<1e-6,'snap na guia ao desenhar (y = '+ga.y+')');key(d.body,'Escape');key(d.body,'Escape');
  ok(!ST().out.rings.some(r=>r.some(p=>Math.abs(p[1]-100)<1e-9&&p[0]>900)),'guia não entra no contorno');
  const gel=$(`[data-guide="${gd.id}"] .pe-hit`);ev(gel,'pointerdown',at(300,100));d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,clientX:300,clientY:-5}));d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true,clientX:300,clientY:-5}));
  ok(!ST().sk.guides.some(g=>g.id===gd.id),'arrastar a guia de volta à régua exclui');

  /* ---- aparar inteligente (traço) e até o mais próximo (clique) ---- */
  const nl=()=>ST().sk.ents.filter(e=>e.t==='line').length;
  $('[data-cmd="line"]').click();ev(cv,'pointerdown',at(1000,300));ev(cv,'pointerdown',at(1200,300));key(d.body,'Escape');
  ev(cv,'pointerdown',at(1100,250));ev(cv,'pointerdown',at(1100,380));key(d.body,'Escape');key(d.body,'Escape');
  const l0=nl();$('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="trim"]').click();ok(ST().tool==='trim','Aparar inteligente ativo');
  ev(cv,'pointerdown',at(1150,320));for(const y of[310,300,290])d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,...at(1150,y)}));d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true,...at(1150,280)}));
  ok(/Aparar inteligente/.test($('[data-r=toast]').textContent)&&nl()>=l0-1,'traço arrastado apara (ops.smartTrim): '+$('[data-r=toast]').textContent);
  const vline=ST().sk.ents.filter(e=>e.t==='line').find(e=>Math.abs(pt(e.a).x-1100)<1e-6&&Math.abs(pt(e.b).x-1100)<1e-6&&Math.max(pt(e.a).y,pt(e.b).y)>350);
  key(d.body,'Escape');$('[data-r=ribbon] .pe-car[data-fly="trim,trimn,extend"]').click();$$('.pe-fly button')[1].click();ok(ST().tool==='trimn','Aparar até o mais próximo ativo');
  if(vline){ev($(`[data-ent="${vline.id}"] .pe-hit`),'pointerdown',at(1100,360));ok(/Aparar/.test($('[data-r=toast]').textContent),'clique apara o trecho (ops.trim): '+$('[data-r=toast]').textContent)}else ok(false,'linha vertical para aparar não encontrada');
  key(d.body,'Escape');delete cv.getBoundingClientRect;

  /* ---- setas movem a seleção pelo solver ---- */
  const fl=ST().sk.ents.filter(e=>e.t==='line').find(e=>ST().sol.free.has(e.id)||ST().sol.free.has(e.a));
  if(fl){const m0=refPt0(fl);ST().sel=new Set([fl.id]);key(d.body,'ArrowRight',{shiftKey:true});const m1=refPt0(fl);ok(Math.abs(m1[0]-m0[0]-10)<1e-3,'Shift+→ move a entidade livre 10 mm')}else ok(false,'sem linha livre para mover com as setas');
  function refPt0(l){const a=pt(l.a),b=pt(l.b);return[(a.x+b.x)/2,(a.y+b.y)/2]}

  /* ---- copiar (vale para outra abertura) ---- */

  const rp=PE.rebuildPart(product(),product().parts[0],{L:'520'});ok(rp&&!rp.err&&Math.abs(rp.w-520)<1e-6,'rebuildPart recalcula com outro conjunto (w = '+(rp&&rp.w)+')');
  const re=PE.rebuildPart(product(),product().parts[0],{L:'0'});ok(re&&re.err,'rebuildPart devolve {err} com valor inválido: '+(re&&re.err));

  /* ---- todo comando do ribbon, flyouts, menus, HUD e barra rápida faz algo ---- */
  const sig=()=>{if(!$("#pe"))return "fechado";const s=ST();return JSON.stringify([s.tool,s.pmMode,s.ptab,s.showDim,s.showNames,s.showRel,s.showGrid,s.snapOn,s.snap,s.ang,s.rightOn,!!s.featEdit,s.sk.ents.length,s.sk.cons.length,s.sk.dims.length,s.hist.length,s.vb,
    $('[data-r=eqModal]').hidden,$('[data-r=ask]').hidden,$('#partEditor').hidden,$('[data-r=toast]').hidden?'':$('[data-r=toast]').textContent,$('[data-r=pbody]').textContent.slice(0,80)])};
  const reset=()=>{for(let i=0;i<3;i++){if(!$('[data-r=ask]').hidden)$('[data-r=ask] [data-ask]:last-child').click();if(!$('[data-r=eqModal]').hidden)$('[data-r=eqCancel]').click();key(d.body,'Escape')}
    ST().sel=new Set(['l1']);ST().ptab='pm';ST().vb={...ST().vb,x:ST().vb.x+77};$('[data-r=toast]').hidden=true;$('[data-r=toast]').textContent=''};
  const tried=new Set(),bad=[];
  const opts={nestInfo:[],library,onExport,product:product(),partId:1,calc:{makeParts,partSig},onSave:async x=>{saved.push(x)},onClose:()=>{closed++},onGenerateVariants:async v=>{gen.push(v);return[]}};
  const again=async()=>{if(!$("#pe"))await PE.open(opts)};
  async function tryCmd(id,clickFn){await again();reset();const s0=sig();clickFn();await sleep(5);const s1=sig();tried.add(id);if(s0===s1)bad.push(id);await again()}
  const TABS=$$('[data-tab]').map(b=>b.dataset.tab);
  for(const t of TABS){$(`[data-tab="${t}"]`).click();
    for(const id of $$('[data-r=ribbon] [data-cmd]').map(b=>b.dataset.cmd)){if(id==='close')continue;$(`[data-tab="${t}"]`).click();await tryCmd(id,()=>{$(`[data-tab="${t}"]`).click();$(`[data-r=ribbon] [data-cmd="${id}"]`).click()})}
    for(const car of $$('[data-r=ribbon] .pe-car').map(c=>c.dataset.fly)){for(const id of car.split(',')){$(`[data-tab="${t}"]`).click();
      await tryCmd(id,()=>{$(`[data-tab="${t}"]`).click();$(`[data-r=ribbon] .pe-car[data-fly="${car}"]`).click();$('.pe-fly').querySelectorAll('button')[car.split(',').indexOf(id)].click()})}}}
  ok(!bad.length,`ribbon + flyouts: ${tried.size} comandos, todos mudam algo${bad.length?' · sem efeito: '+bad.join(', '):''}`);
  const bad2=[];let nm=0;
  for(const mb of $$('[data-menu]')){const n=$$('.pe-fly button').length;mb.click();const items=$$('.pe-fly button');ok(items.length>0,'menu '+mb.textContent+' abre com '+items.length+' itens');
    for(let i=0;i<items.length;i++){await again();reset();$(`[data-menu="${mb.dataset.menu}"]`).click();const it=$$('.pe-fly button')[i],lbl=it.textContent;if(/Fechar editor/.test(lbl))continue;const s0=sig();it.click();await sleep(5);nm++;if(sig()===s0)bad2.push(lbl.trim())}}
  ok(!bad2.length,`menus: ${nm} itens, todos mudam algo${bad2.length?' · sem efeito: '+bad2.join(', '):''}`);
  await again();const bad3=[],hq=$$('[data-r=hud] [data-cmd], [data-r=qa] [data-cmd], .pe-corner [data-cmd]').map(b=>[b.closest('[data-r=hud]')?'[data-r=hud]':b.closest('[data-r=qa]')?'[data-r=qa]':'.pe-corner',b.dataset.cmd]);
  for(const[p,id]of hq){await again();reset();const s0=sig();$(`${p} [data-cmd="${id}"]`).click();await sleep(5);if(sig()===s0)bad3.push(id)}
  ok(!bad3.length,'HUD, barra rápida e canto: todos mudam algo'+(bad3.length?' · sem efeito: '+bad3.join(', '):''));
  await again();reset();

  /* ---- menu de contexto ---- */
  ev($('[data-ent="l1"] .pe-hit'),'contextmenu',{button:2,clientX:100,clientY:100});ok(!!$('.pe-fly')&&/Excluir/.test($('.pe-fly').textContent),'botão direito abre menu de contexto da entidade');key(d.body,'Escape');

  /* ---- cadeia, converter em arco e reduzir nós (canto r 40 tessellado em 12 segmentos) ---- */
  {const ring=[[0,0],[600,0],[600,420]];for(let k=1;k<12;k++){const t=k/12*Math.PI/2;ring.push([560+40*Math.cos(t),420+40*Math.sin(t)])}ring.push([560,460],[0,460]);
    ST().sk=G.fromRings([ring]);ST().sel=new Set();$('[data-r=qa] [data-cmd="rebuild"]').click();
    const lines=()=>ST().sk.ents.filter(e=>e.t==='line').length,nArc=()=>ST().sk.ents.filter(e=>e.t==='arc').length,L8=ST().sk.ents.filter(e=>e.t==='line')[7].id,toastT=()=>$('[data-r=toast]').textContent;
    ev($(`[data-ent="${L8}"] .pe-hit`),'contextmenu',{button:2,clientX:100,clientY:100});$$('.pe-fly button').find(b=>/Selecionar cadeia tangente/.test(b.textContent)).click();
    ok(ST().sel.size===12,'Selecionar cadeia tangente pega só os 12 segmentos do arredondado: '+ST().sel.size);
    const P7=ST().sk.ents.find(x=>x.id===L8).a;ST().sel=new Set();const cvE=$('[data-r=cv]'),o7={altKey:true,clientX:200,clientY:200};
    const el1=$(`[data-ent="${P7}"] .pe-hitf`);ev(el1,'pointerdown',o7);ev(cvE,'pointerup',o7);const el2=$(`[data-ent="${P7}"] .pe-hitf`);
    ok(el1!==el2&&!el1.isConnected,'1º clique redesenha o SVG (o dblclick nativo se perde)');ev(el2,'pointerdown',o7);ev(cvE,'pointerup',o7);
    ok(ST().sel.size===12,'Alt + duplo clique (dois pointerdown) num nó do arredondado = cadeia tangente: '+ST().sel.size);
    ev($(`[data-ent="${P7}"] .pe-hitf`),'contextmenu',{button:2,clientX:100,clientY:100});ok(ST().sel.size===12&&/Converter em arco/.test($('.pe-fly').textContent),'botão direito num nó da seleção mantém a seleção e oferece Converter em arco');key(d.body,'Escape');
    ev($(`[data-ent="${L8}"] .pe-hit`),'contextmenu',{button:2,clientX:100,clientY:100});ok(ST().sel.size===12&&/Reduzir nós/.test($('.pe-fly').textContent),'botão direito numa linha da seleção mantém a seleção');key(d.body,'Escape');
    ST().sel=new Set();
    ev($(`[data-ent="${P7}"] .pe-hitf`),'contextmenu',{button:2,clientX:100,clientY:100});ok(/Selecionar cadeia tangente/.test($('.pe-fly').textContent),'menu de contexto do nó tem Selecionar cadeia');key(d.body,'Escape');
    {const w0=ST().vb.w;for(let i=0;i<10;i++)$('[data-r=cv]').dispatchEvent(new w.WheelEvent('wheel',{deltaY:-100,bubbles:true,cancelable:true,clientX:300,clientY:300}));ok(w0/ST().vb.w>10,'10 cliques de roda aproximam > 10×: '+(w0/ST().vb.w).toFixed(1));$('[data-r=qa] [data-cmd="rebuild"]').click()}
    ST().sel=new Set();ev($(`[data-ent="${L8}"] .pe-hit`),'dblclick',{altKey:true});ok(ST().sel.size===12,'Alt + duplo clique = cadeia tangente');
    ev($(`[data-ent="${L8}"] .pe-hit`),'contextmenu',{button:2,clientX:100,clientY:100});$$('.pe-fly button').find(b=>/^Selecionar cadeia$/.test(b.textContent.trim())).click();ok(ST().sel.size===lines(),'Selecionar cadeia pega o contorno inteiro');
    ST().sel=new Set(G.chainOf(ST().sk,null,L8,{tangent:true}));ev($(`[data-ent="${L8}"] .pe-hit`),'contextmenu',{button:2,clientX:100,clientY:100});
    $$('.pe-fly button').find(b=>/Converter em arco \(ajuste\)/.test(b.textContent)).click();
    ok(nArc()===1&&lines()===4&&/arco R 40/.test(toastT()),'Converter em arco (menu de contexto): '+toastT());
    key(d.body,'z',{ctrlKey:true});ok(nArc()===0&&lines()===16,'desfazer volta os 12 segmentos em 1 passo');
    ST().sel=new Set(G.chainOf(ST().sk,null,L8,{tangent:true}));$('[data-tab="esboco"]').click();$('[data-r=ribbon] .pe-car[data-fly="soffset,sfitarc,sreduce"]').click();$$('.pe-fly button')[1].click();
    ok(ST().tool==='sfitarc'&&!!$('[data-r=pbody] [data-tp=ftol]'),'ferramenta Converter em arco com desvio no painel');
    {const q=ST().sk.ents.find(x=>x.t==='pt'&&Math.abs(x.x-575.31)<0.1);q.x+=0.03;q.y+=0.03}   // nó fora do círculo: desvio ~0,04 mm
    const ft=$('[data-r=pbody] [data-tp=ftol]');ft.value='0.01';ft.dispatchEvent(new w.Event('input',{bubbles:true}));ft.dispatchEvent(new w.Event('change',{bubbles:true}));
    $('[data-r=pbody] [data-c=toolapply]').click();ok(nArc()===0&&/tolerância de 0,01/.test(toastT()),'desvio acima do editado recusa: '+toastT());
    key(d.body,'Escape');ST().sel=new Set();$('[data-r=ribbon] .pe-car[data-fly="soffset,sfitarc,sreduce"]').click();$$('.pe-fly button')[2].click();ok(ST().tool==='sreduce','ferramenta Reduzir nós');
    {const rm=$('[data-r=pbody] [data-red=max]');rm.checked=true;rm.dispatchEvent(new w.Event('change',{bubbles:true}))}   // §9.4: o padrão agora é Exato; a tolerância só existe no Máximo
    const rt=$('[data-r=pbody] [data-tp=rtol]');rt.value='2';rt.dispatchEvent(new w.Event('input',{bubbles:true}));rt.dispatchEvent(new w.Event('change',{bubbles:true}));
    const n0=lines();$('[data-r=pbody] [data-c=toolapply]').click();ok(lines()<n0&&/\d+ nó\(s\) removido\(s\) \(peça toda\)/.test(toastT()),'Reduzir nós na peça toda: '+toastT());
    key(d.body,'z',{ctrlKey:true});ok(lines()===n0,'desfazer Reduzir nós em 1 passo');key(d.body,'Escape')}


  /* ---- fechar: pergunta se há alterações, devolve o foco ---- */
  PE.close();$('#opener').focus();await PE.open(opts);const c0=closed;
  ST().sel=new Set(['l1','l2','l3','l4']);key(d.body,'c',{ctrlKey:true});ok(/Copiado: 4 entidade/.test($('[data-r=toast]').textContent),'Ctrl+C copia: '+$('[data-r=toast]').textContent);
  const gi=$('[data-r=right] input[data-g="L"]');gi.value='610';gi.dispatchEvent(new w.Event('change',{bubbles:true}));ok(Math.abs(pt('p2').x-610)<1e-6,'variável global editada no painel direito');
  $('.pe-closeb').click();ok(!$('[data-r=ask]').hidden&&/Fechar editor/.test($('[data-r=askTitle]').textContent),'Fechar com alterações pergunta');
  $$('[data-r=ask] [data-ask]').find(b=>/Descartar/.test(b.textContent)).click();
  ok(closed===c0+1&&$('#partEditor').hidden&&$('#partEditor').innerHTML==='','close() esvazia, põe hidden e chama onClose');
  ok(d.activeElement===$('#opener'),'foco volta para quem abriu');

  /* ---- peça sem esboço: converte o contorno ---- */
  const saved2=[];await PE.open({product:product(),partId:2,calc:{makeParts,partSig},onSave:async x=>{saved2.push(x)},onClose:()=>{},library,onExport,nestInfo:[]});
  ok(ST().sk.ents.filter(e=>e.t==='line').length===4&&ST().sol.state==='under','peça antiga vira esboço livre (4 linhas, subdefinido)');
  ok(/Nenhum encaixe/.test($('[data-r=right]').textContent),'nestInfo vazio: avisa que salvar não afeta encaixes');
  /* ---- Aplicar a todas as peças (§4.6): outras peças com esboço via rebuildPart -> onSave.rebuilt ---- */
  const gL=$('[data-r=right] input[data-g="L"]');gL.value='700';gL.dispatchEvent(new w.Event('change',{bubbles:true}));
  $('[data-r=right] [data-c=applyall]').click();ok(!$('[data-r=ask]').hidden&&/Quebrada/.test($('[data-r=askTxt]').textContent),'Aplicar a todas lista a peça com erro: '+$('[data-r=askTxt]').textContent);
  $('[data-r=ask] [data-ask="0"]').click();await sleep(30);
  const rb=saved2[0]&&saved2[0].rebuilt;ok(Array.isArray(rb)&&rb.length===2&&rb.every(q=>q.rings&&q.geo&&Number.isFinite(q.A)),'onSave recebe rebuilt com as peças reconstruídas (ids '+(rb||[]).map(q=>q.id).join(',')+')');
  ok(rb&&rb.find(q=>q.id===1)&&Math.abs(rb.find(q=>q.id===1).w-700)<1e-6&&!rb.some(q=>q.id===4),'peças seguem o novo L = 700 e a quebrada fica de fora');
  ok(saved2[0]&&saved2[0].params.find(g=>g.name==='L').expr==='700','params novos vão junto');
  /* ---- colar em outra peça: relações e cotas internas preservadas ---- */
  const c0n=[ST().sk.ents.length,ST().sk.cons.length,ST().sk.dims.length];key(d.body,'v',{ctrlKey:true});
  ok(ST().sk.ents.length===c0n[0]+8&&ST().sk.cons.length-c0n[1]>=4&&ST().sk.dims.length-c0n[2]>=2,`Ctrl+V em outra peça: +${ST().sk.ents.length-c0n[0]} entidades, +${ST().sk.cons.length-c0n[1]} relações, +${ST().sk.dims.length-c0n[2]} cotas`);
  ok(ST().sk.dims.slice(c0n[2]).some(x=>x.expr==='L'||/^\d/.test(x.expr)),'cotas coladas mantêm as expressões');
  key(d.body,'z',{ctrlKey:true});ok(ST().sk.ents.length===c0n[0],'colar desfaz em 1 passo');
  /* ---- biblioteca de peças-modelo ---- */
  $('[data-ptab=lib]').click();await sleep(20);ok(/Nenhum modelo/.test($('[data-r=pbody]').textContent),'aba Biblioteca lista (vazia)');
  $('[data-libname]').value='Travessa padrão';$('[data-r=pbody] [data-c=libadd]').click();await sleep(30);
  ok(LIBM.size===1&&[...LIBM.values()][0].part.sketch&&/Travessa padrão/.test($('[data-r=pbody]').textContent),'salvar peça atual como modelo (library.add)');
  const n1=ST().sk.ents.length;$('[data-libins]').click();ok(ST().sk.ents.length-1===(n1-1)*2,'inserir modelo como nova geometria (+'+(ST().sk.ents.length-n1)+'; a origem não duplica)');
  $('[data-librm]').click();ok(!$('[data-r=ask]').hidden,'remover pede confirmação');$('[data-r=ask] [data-ask="0"]').click();await sleep(30);ok(LIBM.size===0,'remover da biblioteca (library.remove)');
  /* ---- alças de seleção (escala, escala num eixo, rotação, inclinação) ---- */
  PE.close();await PE.open({product:product(),partId:2,calc:{makeParts,partSig},onSave:async()=>{},onClose:()=>{}});
  const L4=ST().sk.ents.filter(e=>e.t==='line').map(e=>e.id);ST().sel=new Set(L4);ST().hmode='scale';
  const rr=()=>{const b={x0:1e9,y0:1e9,x1:-1e9,y1:-1e9};for(const e of ST().sk.ents)if(e.t==='pt'&&e.id!=='o0'){b.x0=Math.min(b.x0,e.x);b.y0=Math.min(b.y0,e.y);b.x1=Math.max(b.x1,e.x);b.y1=Math.max(b.y1,e.y)}return b};
  const hh=()=>$$('[data-h]');
  $('[data-r=hud] [data-cmd="fit"]').click();ST().sel=new Set(L4);$('[data-r=hud] [data-cmd="showrel"]').click();$('[data-r=hud] [data-cmd="showrel"]').click();   // redesenha com a seleção
  ok(hh().length===8,'8 alças de escala na seleção');
  const drag=async(h,from,to,o={})=>{ev($(`[data-h="${h}"]`),'pointerdown',at(...from));d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,...at(...to),...o}));await sleep(40);d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true,...at(...to)}))};
  let hb=ST().hist.length;await drag('ne',[300,80],[600,160]);let B=rr();ok(Math.abs(B.x1-B.x0-600)<1e-3&&Math.abs(B.y1-B.y0-160)<1e-3&&ST().hist.length===hb+1,`alça de canto: escala proporcional ×2 (${(B.x1-B.x0).toFixed(1)} × ${(B.y1-B.y0).toFixed(1)}), 1 passo`);
  hb=ST().hist.length;await drag('e',[600,80],[900,80]);B=rr();ok(Math.abs(B.x1-B.x0-900)<1e-3&&Math.abs(B.y1-B.y0-160)<1e-3&&ST().hist.length===hb+1,`alça lateral: só a largura (${(B.x1-B.x0).toFixed(1)} × ${(B.y1-B.y0).toFixed(1)})`);
  key(d.body,'z',{ctrlKey:true});B=rr();ok(Math.abs(B.x1-B.x0-600)<1e-3,'desfazer volta a escala lateral');
  ev($(`[data-ent="${L4[0]}"] .pe-hit`),'pointerdown',at(10,0));d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true}));ok(ST().hmode==='rot'&&$$('.pe-hrot').length===4&&$$('.pe-hskew').length===4,'clicar de novo na seleção mostra alças de rotação (4) e inclinação (4)');
  B=rr();const cx=(B.x0+B.x1)/2,cy=(B.y0+B.y1)/2;hb=ST().hist.length;await drag('ne',[B.x1,B.y1],[cx-(B.y1-cy),cy+(B.x1-cx)]);
  B=rr();ok(Math.abs(B.x1-B.x0-160)<0.01&&Math.abs(B.y1-B.y0-600)<0.01&&ST().hist.length===hb+1,`alça de rotação gira 90° (${(B.x1-B.x0).toFixed(1)} × ${(B.y1-B.y0).toFixed(1)})`);
  key(d.body,'z',{ctrlKey:true});B=rr();const c2=[(B.x0+B.x1)/2,(B.y0+B.y1)/2];hb=ST().hist.length;
  await drag('n',[c2[0],B.y1],[c2[0]+80,B.y1]);const pts=ST().sk.ents.filter(e=>e.t==='pt'&&e.id!=='o0'),top=pts.filter(p=>Math.abs(p.y-B.y1)<1e-6),bot=pts.filter(p=>Math.abs(p.y-B.y0)<1e-6);
  ok(top.length===2&&bot.length===2&&Math.abs(Math.min(...top.map(p=>p.x))-Math.min(...bot.map(p=>p.x))-80)<1e-3&&ST().hist.length===hb+1,'alça de inclinação desloca o topo 80 mm (paralelogramo)');
  key(d.body,'z',{ctrlKey:true});
  /* ---- barra de propriedades ---- */
  const L1=L4[0];ST().sel=new Set([L1]);ST().selDim=null;ST().pmMode=null;$('[data-ptab=pm]').click();
  const prop=(k,v)=>{const i=$(`[data-r=pbody] [data-prop="${k}"]`);i.value=v;i.dispatchEvent(new w.Event('change',{bubbles:true}))};
  ok(!!$('[data-r=pbody] [data-prop=len]')&&!!$('[data-r=pbody] [data-prop=ang]')&&!!$('[data-r=pbody] [data-prop=w]'),'barra de propriedades da linha: X, Y, largura, altura, comprimento, ângulo');
  const ln1=()=>{const e=ST().sk.ents.find(x=>x.id===L1),a=pt(e.a),b=pt(e.b);return Math.hypot(b.x-a.x,b.y-a.y)};
  prop('len','= L / 4');const dl=ST().sk.dims.find(x=>x.t==='len'&&x.e[0]===L1);ok(dl&&dl.expr==='L / 4'&&Math.abs(ln1()-150)<1e-4,'comprimento com fórmula cria cota "L / 4" (150 mm)');
  prop('len','200');ok(dl.expr==='200'&&Math.abs(ln1()-200)<1e-4,'editar de novo ajusta a mesma cota');
  hb=ST().hist.length;prop('x','50');ok(ST().hist.length===hb+1,'X aplica mover (1 passo)');
  ST().sel=new Set(L4);$('[data-ptab=pm]').click();const b0=rr();prop('w','= 2 * 150');const b1=rr();ok(Math.abs(b1.x1-b1.x0-300)<1e-3,'largura do conjunto por fórmula (= 300): '+(b1.x1-b1.x0).toFixed(1));
  key(d.body,'Escape');$('[data-tab="esboco"]').click();$('[data-cmd="circle"]').click();ev(cv,'pointerdown',at(1000,1000));ev(cv,'pointerdown',at(1020,1000));key(d.body,'Escape');key(d.body,'Escape');
  const cc=ST().sk.ents.filter(e=>e.t==='circle').pop();ST().sel=new Set([cc.id]);$('[data-ptab=pm]').click();prop('r','30');
  ok(ST().sk.dims.some(x=>x.t==='radius'&&x.e[0]===cc.id&&x.expr==='30')&&Math.abs(ST().sk.ents.find(e=>e.id===cc.id).r-30)<1e-6,'raio do círculo cria cota de raio');
  /* ---- linha do ponto médio (ops.draw linemid) e arco tangente partindo de arco ---- */
  const nm0=ST().sk.cons.length;$('[data-r=ribbon] .pe-car[data-fly="line,cline,midline"]').click();$$('.pe-fly button')[2].click();ok(ST().tool==='midline','Linha do ponto médio ativa');
  ev(cv,'pointerdown',at(1500,0));ev(cv,'pointerdown',at(1560,30));const ml=ST().sk.cons.slice(nm0).find(c=>c.t==='midpoint');
  ok(!!ml&&Math.abs(pt(ST().sk.ents.find(e=>e.id===ml.e[1]).a).x-1440)<1e-6,'ops.draw linemid: linha simétrica com relação de ponto médio');key(d.body,'Escape');
  $('[data-r=ribbon] .pe-car[data-fly="arcc,arct,arc3"]').click();$$('.pe-fly button')[2].click();ev(cv,'pointerdown',at(1700,0));ev(cv,'pointerdown',at(1800,0));ev(cv,'pointerdown',at(1750,30));key(d.body,'Escape');
  const arc1=ST().sk.ents.filter(e=>e.t==='arc').pop(),endp=pt(arc1.b);
  $('[data-r=ribbon] .pe-car[data-fly="arcc,arct,arc3"]').click();$$('.pe-fly button')[1].click();ok(ST().tool==='arct','Arco tangente ativo');
  ev($(`[data-ent="${arc1.b}"] .pe-hitf`),'pointerdown',at(endp.x,endp.y));ev(cv,'pointerdown',at(endp.x-60,endp.y-60));
  const arc2=ST().sk.ents.filter(e=>e.t==='arc').pop();ok(arc2.id!==arc1.id&&ST().sk.cons.some(c=>c.t==='tangent'&&c.e.includes(arc1.id)&&c.e.includes(arc2.id)),'arco tangente partindo de um arco');key(d.body,'Escape');
  /* ---- nomes: sem " @ ; e sem reservados do avaliador ---- */
  const toastT=()=>$('[data-r=toast]').textContent;
  const rd=ST().sk.dims.find(x=>x.t==='radius');ev($(`[data-dim="${rd.id}"]`),'dblclick');const mn=$('[data-r=modName]'),old=rd.name;
  for(const bad of['a@b','a;b','a"b']){mn.value=bad;mn.dispatchEvent(new w.Event('change',{bubbles:true}));ok(ST().sk.dims.find(x=>x.id===rd.id).name===old&&/aspas|arroba|ponto e vírgula/.test(toastT()),`nome de cota "${bad}" recusado: ${toastT()}`)}
  key(mi,'Escape');
  $('[data-cmd="eq"]').click();
  for(const bad of['sin','SQRT','__proto__','Pi','iif','x;y']){const ngi=$('[data-r=eqTable] input[data-kind=newg]');ngi.value=bad;ngi.dispatchEvent(new w.Event('change',{bubbles:true}));
    ok(!ST().params.some(g=>g.name===bad)&&/reservado|aspas|letras/.test(toastT()),`variável "${bad}" recusada: ${toastT()}`)}
  const gi2=$$('[data-r=eqTable] input[data-kind=g][data-f=name]').find(i=>i.dataset.id==='P');gi2.value='"max"';gi2.dispatchEvent(new w.Event('change',{bubbles:true}));ok(ST().params.some(g=>g.name==='P')&&/reservado/.test(toastT()),'renomear variável para reservado é recusado');
  $('[data-r=eqCancel]').click();
  $('[data-tab="marc"]').click();$('[data-cmd="f:hole"]').click();const fn=$('[data-r=pbody] [data-fname]'),fn0=ST().featEdit.f.name;fn.value='Furo;1';fn.dispatchEvent(new w.Event('change',{bubbles:true}));
  ok(ST().featEdit.f.name===fn0&&/ponto e vírgula/.test(toastT()),'nome de recurso com ; recusado');
  ev($(`[data-dim="f:${ST().featEdit.f.id}:d"]`),'dblclick');mn.value='D@x';mn.dispatchEvent(new w.Event('change',{bubbles:true}));ok(!(ST().sk.feats.slice(-1)[0].names||{}).d,'nome de parâmetro de recurso com @ recusado');key(mi,'Escape');
  $('[data-r=pbody] [data-pm=cancel]')&&$('[data-r=pbody] [data-pm=cancel]').click();
  $('[data-ptab=cfg]').click();$('[data-r=pbody] [data-c=vadd]').click();const vn=$('[data-r=pbody] [data-vname]'),vn0=ST().variants[0].name;vn.value='Var@1';vn.dispatchEvent(new w.Event('change',{bubbles:true}));
  ok(ST().variants[0].name===vn0&&/arroba/.test(toastT()),'nome de variante com @ recusado');
  /* ---- "Normal a" em 2D = enquadrar, e o rótulo diz isso ---- */
  ok(/enquadra/.test($('[data-r=hud] [data-cmd="normal"]').title),'Normal a explica que enquadra: '+$('[data-r=hud] [data-cmd="normal"]').title);
  /* ---- "=" inicial opcional em todo campo de valor/equação ---- */
  const vs=$$('[data-r=pbody] [data-vset]').find(i=>i.dataset.vp==='L');vs.value='= 520';vs.dispatchEvent(new w.Event('change',{bubbles:true}));ok(ST().variants[0].set.L==='520','tabela de variantes aceita "= 520"');
  const gr=$('[data-r=right] input[data-g="P"]');gr.value='= 470';gr.dispatchEvent(new w.Event('change',{bubbles:true}));ok(ST().params.find(g=>g.name==='P').expr==='470','variável global no painel aceita "= 470"');
  $('[data-cmd="eq"]').click();const ge=$$('[data-r=eqTable] input[data-kind=g][data-f=expr]').find(i=>i.dataset.id==='P');ge.value='= L / 2';ge.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(ST().params.find(g=>g.name==='P').expr==='L / 2'&&!ST().ev.params.P.err,'Equações aceitam "= L / 2"');$('[data-r=eqCancel]').click();
  $('[data-tab="marc"]').click();$('[data-cmd="f:holeRow"]').click();const fpn=$('[data-r=pbody] [data-fp=n]');fpn.value='= 3 + 1';fpn.dispatchEvent(new w.Event('input',{bubbles:true}));
  ok(ST().featEdit.f.p.n==='3 + 1'&&!ST().ev.dims[`f:${ST().featEdit.f.id}:n`].err,'campo do recurso (D1 Quantidade de furos) aceita "= 3 + 1"');$('[data-r=pbody] [data-pm=cancel]').click();
  PE.close();
  /* ---- src sai quando a geometria muda ---- */
  const pS=product().parts[0];pS.src=[{t:'LINE'}];pS.geo=null;
  const sameGeo=PE.rebuildPart(product(),pS,{});ok(sameGeo&&!sameGeo.err&&Array.isArray(sameGeo.src),'mesma geometria: src mantido');
  const chg=PE.rebuildPart(product(),pS,{L:'650'});ok(chg&&!chg.err&&!('src' in chg),'geometria mudou: src apagado');
  /* ---- rings sem ruído de ponto flutuante (1e-6 mm, sem -0) ---- */
  const coords=q=>[...q.rings.flat(),...(q.pk||[]).flatMap(k=>k.r)].flat();
  const clean=v=>v===Math.round(v*1e6)/1e6&&!Object.is(v,-0)&&!(v!==0&&Math.abs(v)<1e-6);
  const allC=[...coords(chg),...coords(saved[0].part),...saved2[0].rebuilt.flatMap(coords)];ok(allC.length>8&&allC.every(clean),`rings/pk arredondados a 1e-6 mm (${allC.length} coordenadas, 1º ponto ${JSON.stringify(saved[0].part.rings[0][0])})`);
  /* ---- rodada 6: achados do navegador ---- */
  let revS=7;const saved3=[],gen3=[];
  const o3=()=>({product:product(),partId:1,calc:{makeParts,partSig},library,onExport,nestInfo:[],onClose:()=>{},
    onSave:async x=>{saved3.push(x);return{rev:revS}},onGenerateVariants:async v=>{gen3.push(v);return Object.assign(v.map(z=>({id:z.id,product:'n'})),{rev:9})}});
  await library.add({name:'Modelo R6',part:product().parts[0]});
  await PE.open(o3());const T3=()=>$('[data-r=toast]').textContent,ed=()=>$('[data-r=editing]').textContent;
  /* 1) Modificar aberto + Inserir da biblioteca + Esc: a inserção fica (não é apagada pelo retrato do Modificar) */
  ev(dimEl('d2'),'dblclick');ok(!$('[data-r=modify]').hidden,'Modificar aberto');
  $('[data-ptab=lib]').click();await sleep(30);const ne0=ST().sk.ents.length;$('[data-libins]').click();
  key(d.body,'Escape');ok(ST().sk.ents.length-1===(ne0-1)*2&&/alterado/.test(ed())&&$('[data-r=modify]').hidden,`inserir modelo com Modificar aberto vira ação real (${ne0} → ${ST().sk.ents.length}; ${ed()})`);
  /* 2) dois contornos externos: salvar recusa com mensagem clara */
  key(d.body,'s',{ctrlKey:true});await sleep(20);ok(!saved3.length&&/uma só|peças separadas/.test(T3()),'dois contornos externos: salvar recusa: '+T3());
  key(d.body,'z',{ctrlKey:true});ok(ST().sk.ents.length===ne0,'desfazer remove a inserção');
  PE.close();await PE.open({...o3(),calc:{makeParts:r=>[...makeParts(r),...makeParts(r)],partSig}});
  key(d.body,'s',{ctrlKey:true});await sleep(20);ok(!saved3.length&&/2 peças separadas/.test(T3()),'makeParts com 2 peças: recusa (não pega a 1ª em silêncio): '+T3());
  PE.close();await PE.open(o3());
  /* 1b/6) "Peça salva" só se gravou; rev exibida acompanha */
  const gP=$('[data-r=right] input[data-g="P"]');gP.value='470';gP.dispatchEvent(new w.Event('change',{bubbles:true}));
  revS=8;key(d.body,'s',{ctrlKey:true});await sleep(20);ok(saved3.length===1&&/Peça salva \(rev 8\)/.test(T3())&&/rev 8/.test($('[data-r=title]').textContent),'salvar mostra a rev nova e o título acompanha: '+T3());
  key(d.body,'s',{ctrlKey:true});await sleep(20);ok(/Nada mudou/.test(T3())&&!/Peça salva/.test(T3()),'app não gravou (rev igual): não diz "Peça salva": '+T3());
  /* 3) variável em erro: OK avisa; salvar, gerar variantes e aplicar a todas recusam listando */
  $('[data-cmd="eq"]').click();const ng3=$('[data-r=eqTable] input[data-kind=newg]');ng3.value='q';ng3.dispatchEvent(new w.Event('change',{bubbles:true}));
  const qi=$$('[data-r=eqTable] input[data-kind=g][data-f=expr]').find(i=>i.dataset.id==='q');qi.value='q * 2';qi.dispatchEvent(new w.Event('input',{bubbles:true}));
  $('[data-r=eqOk]').click();ok(/com erro em: q/.test(T3()),'OK das Equações avisa a variável em erro: '+T3());
  const n3=saved3.length;key(d.body,'s',{ctrlKey:true});await sleep(20);ok(saved3.length===n3&&/Variável q/.test(T3()),'salvar recusa com variável em erro: '+T3());
  ST().variants.push({id:'V1',name:'V1',set:{L:'500'}});$('[data-ptab=cfg]').click();$('[data-r=pbody] [data-c=genv]').click();await sleep(20);ok(!gen3.length&&/variáveis com erro/.test(T3()),'gerar variantes recusa: '+T3());
  $('[data-r=right] [data-c=applyall]').click();ok($('[data-r=ask]').hidden&&/variáveis com erro/.test(T3()),'aplicar a todas recusa: '+T3());
  $('[data-cmd="eq"]').click();$(`[data-r=eqTable] [data-delg="q"]`).click();$('[data-r=eqOk]').click();
  /* 6b) rev devolvida por Gerar variantes */
  $('[data-ptab=cfg]').click();$('[data-r=pbody] [data-c=genv]').click();await sleep(30);
  if(!$('[data-r=ask]').hidden)$('[data-r=ask] [data-ask="0"]').click();await sleep(40);ok(gen3.length===1&&/rev 9/.test($('[data-r=title]').textContent),'rev exibida após Gerar variantes: '+$('[data-r=title]').textContent);
  /* 4) Reparar: cota que contradiz = "em conflito", não "redundante" */
  ST().sk.dims.push({id:'d9',name:'D9',t:'len',e:['l1'],expr:'500',driven:false,at:[300,-120]});$('[data-r=qa] [data-cmd="rebuild"]').click();$('[data-r=stchip]').click();
  const rpt=$('[data-r=pbody]').textContent;ok(/D9@Esboço1 em conflito/.test(rpt)&&!/D9@Esboço1 redundante/.test(rpt),'Reparar rotula conflito como conflito');
  ST().sk.dims.pop();$('[data-r=qa] [data-cmd="rebuild"]').click();
  /* 5) mensagem de recurso sem nome repetido */
  $('[data-tab="marc"]').click();$('[data-cmd="f:hole"]').click();const fx=$('[data-r=pbody] [data-fp=x]');fx.value='5000';fx.dispatchEvent(new w.Event('input',{bubbles:true}));$('[data-r=pbody] [data-pm=ok]').click();
  key(d.body,'s',{ctrlKey:true});await sleep(20);ok(/Furo\d+/.test(T3())&&!/(Furo\d+): \1:/.test(T3()),'mensagem de recurso sem nome duplicado: '+T3());
  PE.close();

  /* ======== §9 (23/10): modo escuro, spline, padrão linear, espelho, reduzir nós, configurações, atalhos, repetir ======== */
  const LS=w.localStorage,r2t=v=>Math.round(v*100)/100;LS.clear();
  const chg9=el=>el.dispatchEvent(new w.Event('change',{bubbles:true})),ku=k=>d.body.dispatchEvent(new w.KeyboardEvent('keyup',{key:k,bubbles:true,cancelable:true}));
  const up9=()=>d.dispatchEvent(new w.MouseEvent('pointerup',{bubbles:true})),mv9=(x,y)=>d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,...at(x,y)}));
  const cv9=()=>$('[data-r=cv]'),MI=()=>$('[data-r=modIn]'),hasPt=(x,y)=>ST().sk.ents.some(e=>e.t==='pt'&&Math.abs(e.x-x)<1e-6&&Math.abs(e.y-y)<1e-6);
  const view9=()=>{ST().vb={x:-100,y:-450,w:800,h:480};$('[data-r=hud] [data-cmd="showrel"]').click();$('[data-r=hud] [data-cmd="showrel"]').click()};   // 0,8 mm/px; redesenha
  const prod9=()=>{const p=product();p.parts[0].sketch={v:1,name:'Esboço1',ents:[],cons:[],dims:[],feats:[],groups:[]};return p};
  const saved9=[];const o9=(pr=prod9(),id=1)=>({product:pr,partId:id,calc:{makeParts,partSig},library,onExport,nestInfo:[],onClose:()=>{},onSave:async x=>{saved9.push(x);return{rev:8}}});
  /* ---- modo escuro ---- */
  LS.setItem('pe-dark','1');await PE.open(o9());
  ok(ST().dark&&$('#pe').classList.contains('pe-dark')&&LS.getItem('pe-dark')===null&&JSON.parse(LS.getItem('pe-cfg')).dark===true,'pe-dark antigo migrado para pe-cfg e removido');
  $('[data-r=hud] [data-cmd="dark"]').click();ok(!$('#pe').classList.contains('pe-dark')&&JSON.parse(LS.getItem('pe-cfg')).dark===false,'modo escuro: alternar grava em pe-cfg');
  PE.close();await PE.open(o9());ok(!ST().dark&&!$('#pe').classList.contains('pe-dark'),'modo escuro: o claro continua padrão e é lembrado');
  $('[data-r=hud] [data-cmd="dark"]').click();PE.close();await PE.open(o9());ok(ST().dark&&$('#pe').classList.contains('pe-dark'),'modo escuro: persiste ao reabrir');$('[data-r=hud] [data-cmd="dark"]').click();
  {const css=fs.readFileSync(path.join(ED,'editor.css'),'utf8'),blk=re=>(re.exec(css)||[])[1]||'',toks=b=>new Map([...b.matchAll(/(--pe-[\w-]+)\s*:\s*([^;]+)/g)].map(m=>[m[1],m[2].trim()]));
   const L=toks(blk(/#pe\{([^}]*)\}/)),D=toks(blk(/#pe\.pe-dark\{([^}]*)\}/)),col=[...L].filter(([,v])=>/^#[0-9a-f]{3,8}$|^\d+,\d+,\d+$/i.test(v)).map(([k])=>k),miss=col.filter(k=>!D.has(k));
   ok(col.length>100&&!miss.length,`todo token de cor --pe-* do bloco claro (${col.length}) redefinido em #pe.pe-dark${miss.length?' · faltam: '+miss.join(', '):''}`);
   ok(!/#[0-9a-f]{3,8}\b/i.test(fs.readFileSync(path.join(ED,'editor.js'),'utf8')),'nenhuma cor hex fixa no SVG/HTML do editor.js (tudo por var(--pe-*))')}
  /* ---- spline ---- */
  ok(!!$('[data-r=ribbon] [data-cmd="spline"] svg')&&$$('[data-menu]').some(b=>{b.click();const r=$$('.pe-fly button').some(x=>(x.querySelector('span')||{}).textContent==='Spline');key(d.body,'Escape');return r}),'Spline no ribbon (com ícone) e no menu Inserir');
  view9();key(d.body,'s');ok(ST().tool==='spline','S = Spline (atalho padrão)');
  for(const q of[[100,100],[300,80],[320,260],[120,280]])ev(cv9(),'pointerdown',at(...q));
  mv9(200,150);await sleep(40);ok($$('[data-r=cv] .pe-prev').length===1&&$$('[data-r=cv] .pe-sppt').length===4,'prévia ao vivo da curva e dos nós');
  ev(cv9(),'pointerdown',at(101,101));
  const S1=ST().sk.ents.find(e=>e.t==='spline');ok(S1&&S1.closed&&S1.p.length===4,'4 cliques + clique no 1º ponto fecham a spline');
  ok(ST().out.rings.length===1&&ST().out.rings[0].length>20&&ST().chk.ok,'spline fechada vira o contorno da peça ('+(ST().out.rings[0]||[]).length+' pontos tesselados)');
  ok(/L/.test(($(`[data-ent="${S1.id}"] .pe-ent`)||{getAttribute:()=>''}).getAttribute('d')),'spline desenhada como curva no canvas');
  key(d.body,'Escape');
  {const hn=ST().hist.length,r0=JSON.stringify(ST().out.rings[0]),n=pt(S1.p[1]),x0=n.x,y0=n.y;
   ev($(`[data-ent="${S1.p[1]}"] .pe-hitf`),'pointerdown',at(x0,y0));mv9(x0+30,y0+20);await sleep(60);up9();
   ok(Math.abs(pt(S1.p[1]).x-x0-30)<0.5&&JSON.stringify(ST().out.rings[0])!==r0&&ST().hist.length===hn+1,'arrastar um nó muda o anel e vira 1 ação de desfazer');
   key(d.body,'z',{ctrlKey:true});ok(Math.abs(pt(S1.p[1]).x-x0)<1e-6,'desfazer volta o nó')}
  {const n0=S1.p.map(id=>[pt(id).x,pt(id).y]),q=G.shape(ST().sk,null,S1.id).pts[6];
   ev($(`[data-ent="${S1.id}"] .pe-hit`),'pointerdown',at(...q));mv9(q[0]+20,q[1]-10);await sleep(60);up9();
   ok(S1.p.every((id,i)=>Math.abs(pt(id).x-n0[i][0]-20)<0.05&&Math.abs(pt(id).y-n0[i][1]+10)<0.05),'arrastar a spline translada os nós sem pular (alvo = média dos nós)');key(d.body,'z',{ctrlKey:true})}
  {const ns=ST().sk.ents.length;$('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="spline"]').click();ev(cv9(),'pointerdown',at(400,100));ev(cv9(),'pointerdown',at(450,150));key(d.body,'Escape');
   ok(ST().sk.ents.length===ns&&!ST().draw.pts.length&&ST().tool==='spline','Esc cancela a spline em andamento')}
  ev(cv9(),'pointerdown',at(400,100));ev(cv9(),'pointerdown',at(450,150));ev(cv9(),'pointerdown',at(500,120));key(d.body,'Enter');
  const S2=ST().sk.ents.filter(e=>e.t==='spline').pop();ok(S2.id!==S1.id&&!S2.closed&&S2.p.length===3,'Enter termina a spline aberta (3 nós)');
  ev(cv9(),'pointerdown',at(400,0));ev(cv9(),'pointerdown',at(450,30));ev(cv9(),'pointerdown',at(450,30));
  const S3=ST().sk.ents.filter(e=>e.t==='spline').pop();ok(S3.id!==S2.id&&S3.p.length===2,'duplo clique termina a spline (2 nós)');key(d.body,'Escape');
  {const q=G.shape(ST().sk,null,S2.id).pts[8];ev($(`[data-ent="${S2.id}"] .pe-hit`),'contextmenu',{button:2,...at(...q)});$$('.pe-fly button').find(b=>/Inserir nó aqui/.test(b.textContent)).click();
   ok(ST().sk.ents.find(e=>e.id===S2.id).p.length===4,'inserir nó na spline (menu de contexto)');
   const mid=ST().sk.ents.find(e=>e.id===S2.id).p[1];ST().sel=new Set([mid]);key(d.body,'Delete');const s2=ST().sk.ents.find(e=>e.id===S2.id);
   ok(s2&&s2.p.length===3&&!s2.p.includes(mid),'Del num nó selecionado exclui o nó e mantém a spline')}
  {$$('[data-menu]').find(b=>/Ferramentas/.test(b.textContent)).click();$$('.pe-fly button').find(b=>/Spline em linhas/.test(b.textContent)).click();ok(ST().tool==='spl2l','Ferramentas › Spline em linhas');
   const nl=ST().sk.ents.filter(e=>e.t==='line').length,q=G.shape(ST().sk,null,S3.id).pts[3];ev($(`[data-ent="${S3.id}"] .pe-hit`),'pointerdown',at(...q));
   ok(!ST().sk.ents.some(e=>e.id===S3.id)&&ST().sk.ents.filter(e=>e.t==='line').length>nl+2&&/linha/.test(toastT()),'Spline em linhas (ops.splineToLines): '+toastT());key(d.body,'Escape')}
  {const st=ST().sel.size;ST().sel=new Set([S1.id]);$('[data-ptab=pm]').click();ok(/Spline/.test($('[data-r=pbody]').textContent)&&/Nós/.test($('[data-r=pbody]').textContent)&&!$('[data-r=pbody] [data-rel]'),'painel da spline: nós e comprimento; sem relações na curva (só nos pontos)')}
  /* ---- parametrização com o solver real: cota hdist "= L" entre dois nós ---- */
  PE.close();saved9.length=0;await PE.open(o9());view9();
  key(d.body,'s');for(const q of[[50,20],[650,20],[650,320],[50,320],[50,20]])ev(cv9(),'pointerdown',at(...q));key(d.body,'Escape');
  const SP=ST().sk.ents.find(e=>e.t==='spline');ok(SP&&SP.closed,'spline fechada para parametrizar');
  $('[data-tab="cotas"]').click();$('[data-r=ribbon] [data-cmd="hdim"]').click();ev($(`[data-ent="${SP.p[0]}"] .pe-hitf`),'pointerdown',at(50,20));ev($(`[data-ent="${SP.p[1]}"] .pe-hitf`),'pointerdown',at(650,20));ev(cv9(),'pointerdown',at(350,-40));
  const DH=ST().sk.dims.find(x=>x.t==='hdist');ok(DH&&DH.e.join()===SP.p.slice(0,2).join()&&!$('[data-r=modify]').hidden,'cota horizontal entre dois nós da spline');
  MI().value='= L';key(MI(),'Enter');ok(ST().sk.dims.find(x=>x.id===DH.id).expr==='L'&&Math.abs(pt(SP.p[1]).x-pt(SP.p[0]).x-600)<1e-6,'cota dirigida por L = 600');
  {const r0=JSON.stringify(ST().out.rings);$('[data-cmd="eq"]').click();const g=$$('[data-r=eqTable] input[data-kind=g][data-f=expr]').find(i=>i.dataset.id==='L');g.value='700';g.dispatchEvent(new w.Event('input',{bubbles:true}));$('[data-r=eqOk]').click();
   ok(Math.abs(pt(SP.p[1]).x-pt(SP.p[0]).x-700)<1e-6&&JSON.stringify(ST().out.rings)!==r0,'Equações: L = 700 move o nó e regenera o contorno')}
  {const r0=JSON.stringify(ST().out.rings);$('[data-ptab=cfg]').click();$('[data-r=pbody] [data-c=vadd]').click();const vi=$$('[data-vset]').find(i=>i.dataset.vp==='L');vi.value='500';chg9(vi);
   ev($(`[data-var="${ST().variants[0].id}"]`),'dblclick');ok(Math.abs(pt(SP.p[1]).x-pt(SP.p[0]).x-500)<1e-6&&JSON.stringify(ST().out.rings)!==r0,'variante L = 500 regenera o contorno da spline');
   const sl=$('[data-rvar]');sl.value='';chg9(sl)}
  key(d.body,'s',{ctrlKey:true});await sleep(30);
  {const sp=saved9[0]&&saved9[0].part;ok(sp&&sp.sketch.ents.some(e=>e.t==='spline'),'salvar grava o esboço com a spline: '+toastT());
   const pr=prod9();pr.params=saved9[0].params;const a=PE.rebuildPart(pr,sp,{L:'450'}),b=PE.rebuildPart(pr,sp,{L:'650'});
   ok(a&&b&&!a.err&&!b.err&&b.w-a.w>50&&JSON.stringify(a.rings)!==JSON.stringify(b.rings),`rebuildPart com outro conjunto devolve outro anel (w ${a&&r2t(a.w)} → ${b&&r2t(b.w)})`)}
  /* ---- padrão linear de esboço: grade 3 × 2, pulo e cota do passo ---- */
  PE.close();await PE.open(o9());view9();
  $('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="circle"]').click();ev(cv9(),'pointerdown',at(100,100));ev(cv9(),'pointerdown',at(110,100));key(d.body,'Escape');key(d.body,'Escape');
  const C0=ST().sk.ents.find(e=>e.t==='circle');ST().sk.cons.push({id:'kfx9',t:'fix',e:[C0.c]});   // semente fixa: a cota do passo só move as cópias
  ST().sel=new Set([C0.id]);$('[data-r=ribbon] [data-cmd="slpattern"]').click();
  ok(['n1','d1','ang1','n2','d2','ang2'].every(k=>$(`[data-r=pbody] [data-lp="${k}"]`))&&['lpdir1','lpdir2'].every(c=>$(`[data-r=pbody] [data-c="${c}"]`))&&['rev1','rev2','seedOnly','dim'].every(c=>$(`[data-r=pbody] [data-lpc="${c}"]`))&&!!$('[data-r=pbody] [data-lpm=total]'),'painel do padrão: 2 direções (quantidade, passo, ângulo, linha de direção, inverter), distância total, só a semente, cotar o passo');
  const setLp=(k,v)=>{const i=$(`[data-r=pbody] [data-lp="${k}"]`);i.value=v;i.dispatchEvent(new w.Event('input',{bubbles:true}));chg9(i)};
  setLp('n1','3');setLp('d1','50');setLp('n2','2');setLp('d2','40');
  ok($$('[data-r=cv] [data-inst]').length===5&&$$('[data-r=cv] .pe-prev').length===5,'prévia ao vivo: 5 marcas de instância e 5 cópias');
  ev($('[data-r=cv] [data-inst="2,1"] circle'),'pointerdown',{clientX:5,clientY:5});ok(ST().lp.skip.includes('2,1')&&$('[data-r=cv] [data-inst="2,1"]').classList.contains('pe-skip')&&$$('[data-r=cv] .pe-prev').length===4,'clicar na marca pula a instância (2,1)');
  {const c=$('[data-r=pbody] [data-lpc=seedOnly]');c.checked=true;chg9(c);ok($$('[data-r=cv] [data-inst]').length===3,'só a semente na direção 2: 3 marcas');const c2=$('[data-r=pbody] [data-lpc=seedOnly]');c2.checked=false;chg9(c2)}
  {const c=$('[data-r=pbody] [data-lpm=total]');c.checked=true;chg9(c);const xs=$$('[data-r=cv] [data-inst] circle').map(e=>+e.getAttribute('cx')).sort((a,b)=>b-a);ok(Math.abs(xs[0]-(pt(C0.c).x+50))<1e-6,'distância total: a última instância fica a 50 mm');const p=$('[data-r=pbody] [data-lpm=pitch]');p.checked=true;chg9(p)}
  {const c=$('[data-r=pbody] [data-lpc=dim]');c.checked=true;chg9(c)}
  const nc=ST().sk.ents.filter(e=>e.t==='circle').length,nd0=ST().sk.dims.length,hp=ST().hist.length;$('[data-r=pbody] [data-c=toolapply]').click();
  ok(ST().sk.ents.filter(e=>e.t==='circle').length===nc+4&&ST().hist.length===hp+1,`grade 3 × 2 com 1 pulada = 4 cópias, 1 passo de desfazer (${ST().sk.ents.filter(e=>e.t==='circle').length-nc} cópias, ${ST().hist.length-hp} passo) · `+toastT());
  const nd9=ST().sk.dims.slice(nd0);ok(nd9.length===2&&nd9.every(x=>x.t==='len')&&/Cota\(s\) do passo/.test(toastT()),'cotar o passo: '+nd9.map(x=>x.name+' = '+x.expr).join(', '));
  {const sd=pt(C0.c),cs=()=>ST().sk.ents.filter(e=>e.t==='circle').map(e=>pt(e.c));ev(dimEl(nd9[0].id),'dblclick');MI().value='= L / 10';key(MI(),'Enter');
   ok(cs().some(p=>Math.abs(p.x-sd.x-60)<0.05&&Math.abs(p.y-sd.y)<0.05)&&cs().some(p=>Math.abs(p.x-sd.x-120)<0.05&&Math.abs(p.y-sd.y)<0.05),'a cota do passo dirigida por L / 10 move o padrão (passo 60) · '+JSON.stringify(cs().map(p=>[r2t(p.x-sd.x),r2t(p.y-sd.y)]))+' '+toastT())}
  /* ---- padrão linear do recurso (Marcenaria) ---- */
  PE.close();await PE.open(o9(product()));
  $('[data-tab="marc"]').click();$('[data-cmd="f:hole"]').click();ev(cv9(),'pointerdown',at(100,100));$('[data-r=pbody] [data-pm=ok]').click();
  {const FH=ST().sk.feats.slice(-1)[0];ST().sel=new Set([FH.id]);$('[data-cmd="f:lpattern"]').click();const FL=ST().featEdit.f;
   ok(['n1','d1','ang1','n2','d2','ang2'].every(k=>$(`[data-r=pbody] [data-fp="${k}"]`))&&!!$('[data-r=pbody] [data-lpc=total]')&&!!$('[data-r=pbody] [data-c=lpdir1]')&&FL.names.n1==='D1','recurso Padrão linear: campos novos (nomes D1…)');
   const fp=(k,v)=>{const i=$(`[data-r=pbody] [data-fp="${k}"]`);i.value=v;i.dispatchEvent(new w.Event('input',{bubbles:true}))};fp('n1','3');fp('d1','30');fp('n2','2');fp('d2','25');
   ok(ST().out.rings.length===7&&$$('[data-r=cv] [data-inst]').length===5,'recurso 3 × 2: 6 furos e 5 marcas');
   ev($('[data-r=cv] [data-inst="1,1"] circle'),'pointerdown',{clientX:5,clientY:5});ok(ST().out.rings.length===6&&String(ST().featEdit.f.skip)==='1,1','pular instância do recurso (skip)');
   const rv=$('[data-r=pbody] [data-lpc=rev1]');rv.checked=true;chg9(rv);ok(ST().featEdit.f.p.d1==='-30'&&ST().out.rings.length===6,'inverter direção 1 = passo negativo');
   $('[data-r=pbody] [data-c=lpdir1]').click();ev($('[data-ent="l4"] .pe-hit'),'pointerdown',at(0,200));ok(String(ST().featEdit.f.dir)==='l4,','linha de direção escolhida clicando na linha');
   $('[data-r=pbody] [data-pm=ok]').click();ok(ST().sk.feats.some(f=>f.t==='lpattern'&&f.dir[0]==='l4'&&String(f.skip)==='1,1')&&ST().hist.length>0,'recurso gravado com dir e skip')}
  /* ---- espelho: modos H / V / Ponto; recurso com am ---- */
  PE.close();await PE.open(o9());view9();
  $('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="line"]').click();ev(cv9(),'pointerdown',at(100,50));ev(cv9(),'pointerdown',at(200,150));key(d.body,'Escape');key(d.body,'Escape');
  const ML=ST().sk.ents.filter(e=>e.t==='line').pop();
  const mir9=(mode,ref,o={})=>{ST().sel=new Set([ML.id]);$('[data-r=ribbon] [data-cmd="smirror"]').click();const r=$(`[data-r=pbody] [data-mirm="${mode}"]`);r.checked=true;chg9(r);
    if(ref){const q=$(`[data-r=pbody] [data-mira="${ref}"]`);q.checked=true;chg9(q)}for(const k in o){const c=$(`[data-r=pbody] [data-mirc="${k}"]`);c.checked=o[k];chg9(c)}};
  mir9('h','origin');ok(!!$('[data-r=pbody] [data-mirc=copy]')&&!!$('[data-r=pbody] [data-mirc=rel]'),'painel do espelho: modo, referência, manter original, relações');
  $('[data-r=pbody] [data-c=mirapply]').click();ok(hasPt(100,-50)&&hasPt(200,-150)&&ST().sk.cons.some(c=>c.t==='symmetric'),'espelho Horizontal pela origem, com simetria');
  mir9('v','origin');$('[data-r=pbody] [data-c=mirapply]').click();ok(hasPt(-100,50)&&hasPt(-200,150),'espelho Vertical pela origem');
  mir9('point','click');ok(!!$('[data-r=pbody] [data-mirc=rel]').disabled,'Ponto: sem relação de simetria');ev(cv9(),'pointerdown',at(300,0));ok(hasPt(500,-50)&&hasPt(400,-150),'espelho Ponto clicado (300; 0)');
  {const n=ST().sk.ents.filter(e=>e.t==='line').length;mir9('v','center',{copy:false});$('[data-r=pbody] [data-c=mirapply]').click();ok(ST().sk.ents.filter(e=>e.t==='line').length===n&&!hasPt(100,50),'sem Manter original: substitui (centro da peça)')}
  PE.close();await PE.open(o9(product()));
  {$('[data-tab="marc"]').click();$('[data-cmd="f:hole"]').click();ev(cv9(),'pointerdown',at(100,100));$('[data-r=pbody] [data-pm=ok]').click();const FH=ST().sk.feats.slice(-1)[0];ST().sel=new Set([FH.id]);
   $('[data-cmd="f:mirror"]').click();const am=$('[data-r=pbody] [data-fam]');am.value='2';chg9(am);const fp=(k,v)=>{const i=$(`[data-r=pbody] [data-fp="${k}"]`);i.value=v;i.dispatchEvent(new w.Event('input',{bubbles:true}))};fp('ax','300');
   ok(ST().featEdit.f.p.am==='2'&&ST().out.rings.length===3&&ST().out.rings.slice(1).some(r=>r.every(q=>q[0]>480&&q[0]<520)),'recurso Espelhar vertical por X = 300 (am, ax, ay)');$('[data-r=pbody] [data-pm=ok]').click()}
  /* ---- espelho dinâmico ---- */
  PE.close();await PE.open(o9());view9();
  $('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="dynmirror"]').click();ok(!$('[data-r=ask]').hidden&&/Espelho dinâmico/.test($('[data-r=askTitle]').textContent),'Espelho dinâmico pergunta o eixo');
  {const rv=$$('[data-r=ask] input[type=radio]').find(i=>i.value==='v:origin');rv.checked=true;$('[data-r=ask] [data-ask="0"]').click()}
  ok(!!ST().dyn&&!$('[data-r=dyn]').hidden&&/ligado/.test($('[data-r=dyn]').textContent)&&!!$('[data-r=cv] .pe-dynax')&&$('[data-r=ribbon] [data-cmd="dynmirror"]').classList.contains('pe-on'),'ligado: eixo tracejado, etiqueta e botão aceso');
  {const ne=ST().sk.ents.length,hh=ST().hist.length;$('[data-r=ribbon] [data-cmd="line"]').click();ev(cv9(),'pointerdown',at(50,50));ev(cv9(),'pointerdown',at(150,100));key(d.body,'Escape');
   ok(hasPt(-50,50)&&hasPt(-150,100)&&ST().sk.cons.some(c=>c.t==='symmetric')&&ST().hist.length===hh+1,'desenho ganha a cópia espelhada com simetria, numa única ação');
   ev(cv9(),'pointerdown',at(60,200));ev(cv9(),'pointerdown',at(160,250));key(d.body,'Escape');
   ok(hasPt(-60,200)&&ST().sk.ents.filter(e=>e.t==='line'&&e.aux).length===1,'o eixo de construção é reaproveitado no 2º desenho');
   key(d.body,'z',{ctrlKey:true});key(d.body,'z',{ctrlKey:true});ok(ST().sk.ents.length===ne,'desfazer tira desenho e cópia juntos (2 passos para 2 desenhos)')}
  $('[data-r=dyn]').click();ok(!ST().dyn&&$('[data-r=dyn]').hidden,'clicar na etiqueta desliga o espelho dinâmico');
  /* ---- reduzir nós: Exato numa peça importada ---- */
  {const pr=product(),P=[[0,0],[150,0],[300,0],[300,40],[300,80],[0,80]];   // como vem de um DXF: lado inferior e direito partidos em nós colineares
   pr.parts[1].sketch={v:1,name:'Esboço1',ents:[...P.map((q,i)=>({id:'q'+i,t:'pt',x:q[0],y:q[1]})),...P.map((q,i)=>({id:'m'+i,t:'line',a:'q'+i,b:'q'+(i+1)%P.length}))],cons:[],dims:[],feats:[],groups:[]};PE.close();await PE.open(o9(pr,2));
   $('[data-tab="esboco"]').click();$('[data-r=ribbon] .pe-car[data-fly="soffset,sfitarc,sreduce"]').click();$$('.pe-fly button')[2].click();
   ok(ST().tool==='sreduce'&&$('[data-r=pbody] [data-red=exact]').checked&&!$('[data-r=pbody] [data-tp=rtol]'),'Reduzir nós: Exato é o padrão e não pede tolerância');
   const r0=JSON.stringify(ST().out.rings.map(r=>r.length));$('[data-r=pbody] [data-c=toolapply]').click();const inf=$('[data-r=pbody] .pe-redinfo');
   ok(inf&&/7 → 5/.test(inf.textContent)&&/desvio 0 mm/.test(inf.textContent)&&ST().sk.ents.filter(e=>e.t==='line').length===4,'Exato: nós antes → depois e desvio 0 · '+(inf&&inf.textContent));
   const rm=$('[data-r=pbody] [data-red=max]');rm.checked=true;chg9(rm);ok(!!$('[data-r=pbody] [data-tp=rtol]'),'Máximo mostra a tolerância')}
  /* ---- configurações ---- */
  LS.clear();PE.close();await PE.open(o9());$('[data-r=qa] [data-cmd="options"]').click();ok(/Configurações/.test($('[data-r=pbody]').textContent)&&!!$('[data-r=pbody] [data-kcap="line"]'),'painel Configurações com a tabela de atalhos');
  const so=(k,v)=>{const i=$(`[data-r=pbody] [data-opt="${k}"]`);if(i.type==='checkbox')i.checked=v;else i.value=v;chg9(i)};
  so('grid','5');so('rtol','0.3');so('repeat',false);so('rmode','max');so('dynMirror','h:center');
  {const c=JSON.parse(LS.getItem('pe-cfg'));ok(c.v===1&&c.grid===5&&c.rtol===0.3&&c.repeat===false&&c.rmode==='max'&&c.dynMirror==='h:center','Configurações gravam em pe-cfg')}
  PE.close();await PE.open(o9());ok(ST().grid===5&&ST().tp.rtol==='0.3'&&ST().tp.rmode==='max'&&ST().cfg.repeat===false&&ST().cfg.dynMirror==='h:center','e voltam ao reabrir');
  LS.setItem('pe-cfg','{isto não é json');PE.close();await PE.open(o9());ok(ST().grid===10&&ST().cfg.rmode==='exact'&&ST().cfg.repeat===true&&ST().cfg.keys.line==='L','JSON inválido: tudo no padrão');
  LS.setItem('pe-cfg',JSON.stringify({v:1,grid:-3,dark:'sim',snap:{end:false,mid:3},keys:{line:'Ctrl+W',dim:'Q',fit:'Q'},rtol:0.5}));PE.close();await PE.open(o9());
  ok(ST().grid===10&&ST().dark===false&&ST().snap.end===false&&ST().snap.mid===true&&ST().cfg.keys.line==='L'&&ST().cfg.keys.dim==='Q'&&ST().cfg.keys.fit==='F4'&&ST().cfg.rtol===0.5,'cada chave inválida cai no padrão; as válidas ficam (reservada e duplicada recusadas)');
  LS.clear();PE.close();await PE.open(o9());$('[data-r=qa] [data-cmd="options"]').click();
  {const n=exported.length;$('[data-r=pbody] [data-c=cfgexp]').click();await sleep(20);const x=exported[n];ok(x&&/\.json$/.test(x.name)&&x.type==='application/json'&&JSON.parse(x.text).v===1&&JSON.parse(x.text).keys.line==='L','Exportar JSON pelo onExport ('+(x&&x.name)+')')}
  {const fi=$('[data-r=pbody] [data-cfgimp]'),txt=JSON.stringify({v:1,grid:7,evil:'<img src=x onerror=alert(1)>',keys:{line:'<script>alert(1)</script>',spline:'K','<b>x</b>':'J'},dynMirror:'<script>x</script>'});
   Object.defineProperty(fi,'files',{value:[new w.File([txt],'cfg.json',{type:'application/json'})],configurable:true});chg9(fi);await sleep(80);
   const c=JSON.parse(LS.getItem('pe-cfg'));ok(c.grid===7&&ST().grid===7&&!('evil' in c)&&c.keys.line==='L'&&c.keys.spline==='K'&&!('<b>x</b>' in c.keys)&&c.dynMirror==='v:origin','Importar: chave estranha descartada, valor inválido no padrão, válido aplicado');
   ok(!d.querySelector('#pe script, #pe img')&&!/<script|<img/i.test($('#pe').innerHTML),'Importar: nada do arquivo vira HTML');
   const fb=$('[data-r=pbody] [data-cfgimp]');Object.defineProperty(fb,'files',{value:[new w.File(['x'.repeat(70000)],'big.json')],configurable:true});chg9(fb);await sleep(40);ok(/64 KB/.test(toastT()),'Importar recusa arquivo acima de 64 KB')}
  /* ---- atalhos editáveis ---- */
  $('[data-r=qa] [data-cmd="options"]').click();$('[data-r=pbody] [data-kcap="line"]').click();ok(ST().capKey==='line'&&/pressione/.test($('[data-r=pbody] [data-kcap="line"]').textContent),'captura “pressione a tecla”');
  key(d.body,'d');ok(ST().capKey==='line'&&ST().cfg.keys.line==='L'&&/já é o atalho/.test(toastT()),'conflito recusado: '+toastT());
  key(d.body,'w',{ctrlKey:true});ok(ST().cfg.keys.line==='L'&&/reservada/.test(toastT()),'reservada recusada: '+toastT());
  key(d.body,'F5');ok(ST().cfg.keys.line==='L'&&/reservada/.test(toastT()),'F5 reservada');key(d.body,'Enter');ok(ST().cfg.keys.line==='L'&&/reservada/.test(toastT()),'Enter reservada');
  key(d.body,'j');ok(ST().cfg.keys.line==='J'&&!ST().capKey&&JSON.parse(LS.getItem('pe-cfg')).keys.line==='J','atalho de Linha remapeado para J e gravado');
  key(d.body,'Escape');key(d.body,'l');ok(ST().tool==='select','a tecla antiga (L) deixou de funcionar');key(d.body,'j');ok(ST().tool==='line','a tecla nova (J) abre Linha');key(d.body,'Escape');
  ok(/J linha/.test($('.pe-hint').textContent)&&(()=>{$$('[data-menu]').find(b=>/Inserir/.test(b.textContent)).click();const r=$$('.pe-fly button').find(b=>/^Linha/.test(b.textContent.trim()));const k=r&&r.querySelector('small');key(d.body,'Escape');return k&&k.textContent==='J'})(),'dica e menus leem o mapa de atalhos');
  $('[data-r=qa] [data-cmd="options"]').click();$('[data-r=pbody] [data-c=kdef]').click();ok(ST().cfg.keys.line==='L','Restaurar padrão');
  {const i=$('[data-r=srch]');i.focus();$('[data-r=qa] [data-cmd="options"]').click();key(i,'l');ok(ST().tool==='select','atalho com foco num campo não dispara')}
  /* ---- repetir último comando ---- */
  key(d.body,'Escape');$('[data-r=ribbon] [data-cmd="circle"]').click();key(d.body,'Escape');ok(ST().tool==='select','Selecionar ativo');
  key(d.body,'Enter');ok(ST().tool==='circle','Enter com Selecionar repete o último comando (Círculo)');key(d.body,'Escape');
  key(d.body,' ');ku(' ');ok(ST().tool==='circle','toque curto no espaço repete');key(d.body,'Escape');
  {view9();key(d.body,' ');const vx=ST().vb.x;ev(cv9(),'pointerdown',{clientX:300,clientY:300});d.dispatchEvent(new w.MouseEvent('pointermove',{bubbles:true,clientX:360,clientY:300}));up9();ku(' ');
   ok(ST().vb.x!==vx&&ST().tool==='select','espaço segurado + arrasto move a vista e não repete')}
  ST().cfg.repeat=false;key(d.body,'Enter');ok(ST().tool==='select','repeat desligado: Enter não repete');ST().cfg.repeat=true;
  {$('[data-r=ribbon] [data-cmd="line"]').click();ev(cv9(),'pointerdown',at(10,10));key(d.body,'Escape');ok(ST().tool==='line'&&!ST().draw.pts.length,'Esc com desenho em andamento só cancela o desenho');key(d.body,'Escape');
   ST().draw.pts=[{p:[1,1]}];key(d.body,'Enter');ok(ST().tool==='select','com algo em andamento, Enter não repete');ST().draw.pts=[]}
  /* ---- dblclick e contextmenu continuam respondendo ---- */
  PE.close();await PE.open(o9(product()));
  ev(dimEl('d1'),'dblclick');ok(!$('[data-r=modify]').hidden&&ST().modKey==='d1','dblclick numa cota ainda abre Modificar');key(MI(),'Escape');
  ev($('[data-ent="l1"] .pe-hit'),'contextmenu',{button:2,clientX:100,clientY:100});ok(!!$('.pe-fly')&&/Excluir/.test($('.pe-fly').textContent),'contextmenu ainda abre o menu da entidade');key(d.body,'Escape');
  /* ======== revisão 23/10: o esboço que o onSave recebe passa no store.validate_sketch real (C1), dir pendurado (A2), Enter em botão (M3), quantidade fracionária (B3), Shift+F (B6) ======== */
  const storeCheck=sk=>{const code='import sys,json;sys.path.insert(0,sys.argv[1]);import store;sys.stdout.write(json.dumps(store.validate_sketch(json.loads(sys.stdin.buffer.read().decode("utf-8")))))';
    const run=py=>spawnSync(py,[...(py==='py'?['-3']:[]),'-c',code,REPO],{input:JSON.stringify(sk),encoding:'utf8'});
    let r=run(process.env.PYTHON||(process.platform==='win32'?'py':'python3'));if(r.error&&r.error.code==='ENOENT')r=run('python');
    if(r.error||r.status!==0)return{err:String(r.error||r.stderr).trim().split('\n').pop()};return{out:JSON.parse(r.stdout)}};
  const canon=v=>Array.isArray(v)?v.map(canon):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).filter(k=>k[0]!=='_').sort().map(k=>[k,canon(v[k])])):v;
  const roundTrip=(sk,what)=>{const r=storeCheck(sk);ok(!r.err,`store.validate_sketch aceita ${what}${r.err?' · '+r.err:''}`);
    if(!r.err){const df=(x,y,p='')=>{if(JSON.stringify(x)===JSON.stringify(y))return'';if(x&&y&&typeof x==='object'&&typeof y==='object'){for(const k of new Set([...Object.keys(x),...Object.keys(y)])){const q=df(x[k],y[k],p+'.'+k);if(q)return q}}return`${p}: ${JSON.stringify(x)} ≠ ${JSON.stringify(y)}`};
      const q=df(canon(sk),canon(r.out));ok(!q,`${what}: volta igual do store${q?' · '+q:''}`)}};
  roundTrip(saved9[0].part.sketch,'esboço com spline');
  PE.close();saved9.length=0;await PE.open(o9(product()));
  {$('[data-tab="marc"]').click();const fp=(k,v)=>{const i=$(`[data-r=pbody] [data-fp="${k}"]`);i.value=v;i.dispatchEvent(new w.Event('input',{bubbles:true}))};
   const flag=(k,on)=>{const c=$(`[data-r=pbody] [data-lpc="${k}"]`);c.checked=on;chg9(c)};
   const hole=(x,y)=>{$('[data-cmd="f:hole"]').click();ev(cv9(),'pointerdown',at(x,y));$('[data-r=pbody] [data-pm=ok]').click();return ST().sk.feats.slice(-1)[0]};
   const lp=h=>{ST().sel=new Set([h.id]);$('[data-cmd="f:lpattern"]').click();return ST().featEdit.f};
   /* A: total e seed ligados, ang2, dir nas duas direções e skip */
   const FA=lp(hole(100,100));fp('n1','3');fp('d1','60');fp('n2','2');fp('d2','50');
   ok(!('ang2' in FA.names)&&!('total' in FA.names)&&!('seed' in FA.names),'recurso novo: names só das chaves de p ('+Object.keys(FA.names).join(',')+')');
   flag('total',true);flag('seed',true);fp('ang2','90');ok(FA.names.total==='D7'&&FA.names.seed==='D8'&&FA.names.ang2==='D6','ligar total/seed e preencher ang2 devolve D7/D8/D6');
   $('[data-r=pbody] [data-c=lpdir1]').click();ev($('[data-ent="l1"] .pe-hit'),'pointerdown',at(300,0));$('[data-r=pbody] [data-c=lpdir2]').click();ev($('[data-ent="l4"] .pe-hit'),'pointerdown',at(0,200));
   ok(String(FA.dir)==='l1,l4','linhas de direção 1 e 2');$('[data-r=pbody] [data-pm=ok]').click();
   /* B: total e seed ligados e depois desligados; nome renomeado volta como D-n livre */
   const FB=lp(hole(100,300));fp('n1','2');fp('d1','40');flag('total',true);flag('seed',true);flag('total',false);flag('seed',false);
   ok(!('total' in FB.p)&&!('total' in FB.names)&&!('seed' in FB.names),'desligar total/seed apaga p e names');
   FB.names.n1='D7';flag('total',true);ok(FB.names.total!=='D7'&&new Set(Object.values(FB.names).map(s=>s.toLowerCase())).size===Object.keys(FB.names).length,'nome que volta não repete um D-n já usado ('+FB.names.total+')');
   flag('total',false);ev($('[data-r=cv] [data-inst="1,0"] circle'),'pointerdown',{clientX:5,clientY:5});ok(String(FB.skip)==='1,0','skip no recurso B');$('[data-r=pbody] [data-pm=ok]').click();
   /* C: espelho com am */
   const H3=hole(400,100);ST().sel=new Set([H3.id]);$('[data-cmd="f:mirror"]').click();const am=$('[data-r=pbody] [data-fam]');am.value='2';chg9(am);fp('ax','300');$('[data-r=pbody] [data-pm=ok]').click();
   key(d.body,'s',{ctrlKey:true});await sleep(30);const sk=saved9[0]&&saved9[0].part.sketch;ok(!!sk,'Ctrl+S com padrões e espelho: '+toastT());
   if(sk){ok(sk.feats.some(f=>f.t==='lpattern'&&f.p.total==='1'&&f.p.seed==='1'&&f.p.ang2)&&sk.feats.some(f=>f.t==='mirror'&&f.p.am==='2'),'o esboço salvo leva total/seed/ang2 e am');roundTrip(sk,'esboço com padrão linear (flags, dir, skip) e espelho am')}
   /* A2: apagar a linha de direção 1 deixa dir[0] = null, sem id pendurado */
   ST().sel=new Set(['l1']);ST().selDim=null;ST().selCons=null;key(d.body,'Delete');const fa=ST().sk.feats.find(f=>f.id===FA.id);
   ok(fa&&fa.dir&&fa.dir[0]===null&&fa.dir[1]==='l4','apagar a linha de direção: dir = '+JSON.stringify(fa&&fa.dir));roundTrip(JSON.parse(JSON.stringify(ST().sk)),'esboço depois de apagar a linha de direção');
   key(d.body,'z',{ctrlKey:true})}
  /* A2: colar (inserir modelo) remapeia dir; id fora do modelo vira null */
  {const src=JSON.parse(JSON.stringify(product().parts[0].sketch));src.feats=[{id:'fh',name:'Furo1',t:'hole',on:true,p:{x:'100',y:'100',d:'8',z:'10'},ref:[]},{id:'fl',name:'Padrão linear1',t:'lpattern',on:true,p:{n1:'2',d1:'50',n2:'2',d2:'40'},names:{n1:'D1',d1:'D2',n2:'D4',d2:'D5'},ref:['fh'],dir:['l1','lfora']}];
   LIBM.set('mdir',{id:'mdir',name:'Com direção',part:{sketch:src}});ST().lib=null;$('[data-ptab=lib]').click();await sleep(30);const ne=ST().sk.ents.length;
   const b=$$('[data-libins]').find(x=>x.dataset.libins==='mdir');b&&b.click();const nf=ST().sk.feats.slice(-1)[0];
   ok(ST().sk.ents.length>ne&&nf.t==='lpattern'&&nf.dir&&nf.dir[0]!=='l1'&&ST().sk.ents.some(e=>e.id===nf.dir[0]&&e.t==='line')&&nf.dir[1]===null,'inserir modelo: dir remapeado para a linha nova, id desconhecido vira null ('+JSON.stringify(nf.dir)+')');
   roundTrip(JSON.parse(JSON.stringify(ST().sk)),'esboço com padrão colado');LIBM.delete('mdir')}
  /* M3: Enter num botão focado não repete o último comando */
  {$('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="circle"]').click();key(d.body,'Escape');key(d.body,'Escape');ok(ST().tool==='select','Selecionar ativo (M3)');
   const bt=$('[data-r=qa] [data-cmd="options"]');bt.focus();const e=new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true});bt.dispatchEvent(e);
   ok(ST().tool==='select'&&!e.defaultPrevented,'Enter num <button> focado não repete nem engole o Enter');key(d.body,'Enter');ok(ST().tool==='circle','Enter fora de botão ainda repete');key(d.body,'Escape')}
  /* B3: quantidade fracionária recusada com mensagem */
  PE.close();await PE.open(o9());view9();
  {$('[data-tab="esboco"]').click();$('[data-r=ribbon] [data-cmd="circle"]').click();ev(cv9(),'pointerdown',at(100,100));ev(cv9(),'pointerdown',at(110,100));key(d.body,'Escape');key(d.body,'Escape');
   const C=ST().sk.ents.find(e=>e.t==='circle');ST().sel=new Set([C.id]);$('[data-r=ribbon] [data-cmd="slpattern"]').click();
   const i=$('[data-r=pbody] [data-lp="n1"]');i.value='2.5';i.dispatchEvent(new w.Event('input',{bubbles:true}));chg9(i);
   const nc=ST().sk.ents.filter(e=>e.t==='circle').length;$('[data-r=pbody] [data-c=toolapply]').click();
   ok(ST().sk.ents.filter(e=>e.t==='circle').length===nc&&/inteiro/.test(toastT()),'quantidade 2,5 recusada: '+toastT());key(d.body,'Escape');key(d.body,'Escape')}
  /* B6: Shift+F4 e Shift+F10 valem como F4/F10; Shift+letra continua sem atalho */
  {ST().vb={x:-5000,y:-5000,w:100,h:60};key(d.body,'F4',{shiftKey:true});ok(ST().vb.w!==100,'Shift+F4 enquadra');
   key(d.body,'F10',{shiftKey:true});ok(ST().tool==='node','Shift+F10 = ferramenta Nó');key(d.body,'Escape');
   key(d.body,'L',{shiftKey:true});ok(ST().tool==='select','Shift+L não abre Linha')}
  /* B7: nó de spline com pointOn numa linha: o arrasto pega o nó (não a spline) e ele desliza na linha */
  {const pr=prod9();pr.parts[0].sketch={v:1,name:'Esboço1',ents:[{id:'o0',t:'pt',x:0,y:0},{id:'p2',t:'pt',x:600,y:0},{id:'p3',t:'pt',x:600,y:400},{id:'p4',t:'pt',x:0,y:400},
     {id:'l1',t:'line',a:'o0',b:'p2'},{id:'l2',t:'line',a:'p2',b:'p3'},{id:'l3',t:'line',a:'p3',b:'p4'},{id:'l4',t:'line',a:'p4',b:'o0'}],
     cons:[{id:'k1',t:'horizontal',e:['l1']},{id:'k2',t:'vertical',e:['l2']},{id:'k3',t:'horizontal',e:['l3']},{id:'k4',t:'vertical',e:['l4']},{id:'k5',t:'fix',e:['o0']}],dims:[],feats:[],groups:[]};
   PE.close();await PE.open(o9(pr));view9();key(d.body,'s');
   for(const q of[[150,100],[80,200],[0,300],[120,350]])ev(cv9(),'pointerdown',at(...q));key(d.body,'Enter');key(d.body,'Escape');
   const S=ST().sk.ents.find(e=>e.t==='spline'),nd=S&&S.p[2],po=nd&&ST().sk.cons.find(c=>c.t==='pointOn'&&c.e.includes(nd)&&c.e.includes('l4'));
   ok(S&&S.p.length===4&&po,'3º nó da spline sobre l4 ganha pointOn: '+JSON.stringify(ST().sk.cons.slice(5)));
   if(S&&po){const hn=ST().hist.length,n0=S.p.map(id=>[pt(id).x,pt(id).y]),l40=['p4','o0'].map(id=>[pt(id).x,pt(id).y]),x0=pt(nd).x,y0=pt(nd).y;
    /* press na geometria do nó, mas o alvo do DOM é a curva (no Chromium a ordem de pintura pode deixar a curva por cima) */
    ev($(`[data-ent="${S.id}"] .pe-hit`),'pointerdown',at(x0,y0));mv9(x0,y0+28);await sleep(60);up9();
    const n1=S.p.map(id=>[pt(id).x,pt(id).y]);
    ok(Math.abs(n1[2][0])<1e-6&&Math.abs(n1[2][1]-y0-28)<0.5,`arrastar o nó com pointOn: desliza em l4 (${r2t(n1[2][0])}, ${r2t(n1[2][1])})`);
    ok([0,1,3].every(i=>Math.abs(n1[i][0]-n0[i][0])<1e-6&&Math.abs(n1[i][1]-n0[i][1])<1e-6),'os outros nós não mudam');
    ok(['p4','o0'].every((id,i)=>Math.abs(pt(id).x-l40[i][0])<1e-6&&Math.abs(pt(id).y-l40[i][1])<1e-6),'l4 (retângulo) não deforma');
    ok(ST().hist.length===hn+1,'arrasto do nó = 1 ação de desfazer');key(d.body,'z',{ctrlKey:true});ok(Math.abs(pt(nd).y-y0)<1e-6,'desfazer volta o nó');
    ev($(`[data-ent="${nd}"] .pe-hitf`),'pointerdown',at(x0,y0));mv9(x0,y0-28);await sleep(60);up9();
    ok(Math.abs(pt(nd).x)<1e-6&&Math.abs(pt(nd).y-y0+28)<0.5&&[0,1,3].every(i=>Math.abs(pt(S.p[i]).y-n0[i][1])<1e-6),'press direto no círculo do nó: mesmo resultado');key(d.body,'z',{ctrlKey:true})}}
  /* ---- piques: linhas pq no esboço, ida e volta com o ln da peça (makeParts/partSig reais do app.js) ---- */
  {const app=fs.readFileSync(path.join(ED,'..','app.js'),'utf8'),A=new Function(app.slice(app.indexOf('const area='),app.indexOf('function addParts'))+'\nreturn {makeParts,partSig};')();
   const J=JSON.stringify,ln=[[[0,50],[5,50]],[[100,40],[110,40],[110,60]]],sq=[[0,0],[200,0],[200,100],[0,100]];
   const prq=part=>({id:'prq',rev:1,name:'Piques',params:[],variants:[],parts:[{id:1,name:'Lateral',qty:1,mat:'MDF',th:18,rot:'auto',rings:[sq],w:200,h:100,A:20000,holes:0,...part}]});
   const sv=[],toastQ=()=>$('[data-r=toast]').textContent,save=async()=>{key(d.body,'s',{ctrlKey:true});await sleep(30)};
   const oq=pr=>({product:pr,partId:1,calc:{makeParts:A.makeParts,partSig:A.partSig},onSave:async x=>{sv.push(x);return{rev:sv.length+1}},onClose:()=>{},library,onExport,nestInfo:[]});
   PE.close();await PE.open(oq(prq({ln})));
   /* rebuildPart (variantes, aplicar a todas) com o makeParts real: o ln vem do esboço */
   {const ln=[[[0,230],[5,230]]],withLn=()=>({...product().parts[0],ln,src:[['L',0,230,5,230]]});
   const novo=PE.rebuildPart(product(),withLn(),{L:'520'}),igual=PE.rebuildPart(product(),withLn(),{L:'600'});
   ok(novo&&!novo.err&&JSON.stringify(novo.ln)===JSON.stringify(ln)&&!('src' in novo),'esboço antigo sem pique + ln: reconstruída leva os piques (src sai com o contorno novo)');
   ok(igual&&!igual.err&&JSON.stringify(igual.ln)===JSON.stringify(ln)&&igual.src.length===1,'contorno igual: piques e src ficam');
   const sk=JSON.parse(JSON.stringify(product().parts[0].sketch));G.addPiques(sk,[[[0,100],[8,100]]]);
   const doEsb=PE.rebuildPart(product(),{...product().parts[0],sketch:sk,ln},{L:'520'});
   ok(doEsb&&JSON.stringify(doEsb.ln)===JSON.stringify([[[0,100],[8,100]]]),'esboço com pique: o ln vem do esboço, não do campo antigo');
   const sem=PE.rebuildPart(product(),product().parts[0],{L:'520'});ok(sem&&!sem.err&&!('ln' in sem),'sem pique no esboço nem na peça: sem ln')}
   const pq=()=>ST().sk.ents.filter(e=>e.pq);
   ok(pq().length===3&&$$('.pe-pq').length===3&&$$('.pe-pq title').every(t=>t.textContent==='Pique'),'peça importada abre com os piques como linhas pq desenhadas');
   ok($$('.pe-pq').every(p=>/--pe-pq/.test(p.getAttribute('style'))),'pique com cor própria');
   ok(ST().out&&ST().out.rings.length===1&&!ST().chk.errs.length,'pique não abre o contorno: '+J(ST().chk&&ST().chk.errs));
   await save();
   ok(sv.length===1&&J(sv[0].part.ln)===J(ln),'salvar devolve os piques iguais: '+J(sv[0]&&sv[0].part.ln)+' · '+toastQ());
   ok(sv[0]&&sv[0].part.sig===A.partSig(sv[0].part)&&/\|2$/.test(sv[0].part.sig),'assinatura conta os piques: '+(sv[0]&&sv[0].part.sig));
   const l1=pq().find(e=>{const a=pt(e.a),b=pt(e.b);return Math.min(a.x,b.x)===0&&Math.max(a.x,b.x)===5});
   ST().sel=new Set([l1.id]);key(d.body,'Delete');await save();
   ok(sv.length===2&&J(sv[1].part.ln)===J([ln[1]]),'apagar um pique: some do ln '+J(sv[1]&&sv[1].part.ln)+' · '+toastQ());
   const pa=ST().sk.ents.find(e=>e.t==='pt'&&e.x===100&&e.y===40);pa.x=103;ST().sel=new Set();await save();
   ok(sv.length===3&&J(sv[2].part.ln[0][0])===J([103,40]),'mover o ponto do pique: ln acompanha '+J(sv[2]&&sv[2].part.ln)+' · '+toastQ());
   // linha nova solta: abre o contorno; marcada como pique, salva como pique; pique fora da peça bloqueia
   $('[data-r=ribbon] [data-cmd="line"]').click();ev(cv9(),'pointerdown',at(150,20));ev(cv9(),'pointerdown',at(160,20));key(d.body,'Escape');key(d.body,'Escape');
   const nl=ST().sk.ents.filter(e=>e.t==='line'&&!e.pq).find(e=>Math.abs(pt(e.a).y-20)<1e-6&&Math.abs(pt(e.b).y-20)<1e-6);
   const n0=sv.length;await save();ok(nl&&sv.length===n0,'linha solta comum: não salva (contorno aberto) · '+toastQ());
   const props=()=>{ST().sel=new Set([nl.id]);ST().selDim=null;ST().featEdit=null;ST().pmMode=null;$('[data-ptab=pm]').click();return $('[data-r=pbody] [data-pf=pq]')};const cb=props();
   ok(!!cb&&!cb.checked,'propriedades da linha: caixa Pique');cb.checked=true;cb.dispatchEvent(new w.Event('change',{bubbles:true}));
   ok(nl.pq===true&&!nl.aux,'marcar como pique');await save();
   ok(sv.length===n0+1&&sv[n0].part.ln.length===2&&sv[n0].part.ln.some(l=>J(l)===J([[150,20],[160,20]])),'linha marcada como pique salva no ln: '+J(sv[n0]&&sv[n0].part.ln)+' · '+toastQ());
   const menu=lab=>{ev($(`[data-ent="${nl.id}"] .pe-hit`),'contextmenu',at(155,20));const b=[...d.querySelectorAll('.pe-fly button')].find(x=>lab.test(x.textContent));if(b)b.click();else key(d.body,'Escape');return!!b};
   ok(menu(/Desmarcar pique/)&&!nl.pq,'menu de contexto: Desmarcar pique');
   ok(menu(/Marcar como pique/)&&nl.pq===true,'menu de contexto: Marcar como pique');
   ok(menu(/Geometria de construção/)&&nl.aux===true&&!nl.pq,'virar construção tira o pique');
   ok(menu(/Marcar como pique/)&&nl.pq===true&&!nl.aux,'virar pique tira a construção');
   pt(nl.a).x=300;pt(nl.b).x=310;ST().sel=new Set();const n1=sv.length;await save();
   ok(sv.length===n1&&/1 pique\(s\) fora da peça/.test(toastQ()),'pique fora da peça bloqueia salvar: '+toastQ());
   // esboço salvo antes dos piques + ln: entram no referencial do contorno
   PE.close();const old=G.fromRings([sq.map(([x,y])=>[x+50,y+20])]);await PE.open(oq(prq({sketch:old,ln:[[[0,50],[5,50]]]})));
   const q=pq();ok(q.length===1&&J([pt(q[0].a).x,pt(q[0].a).y,pt(q[0].b).x,pt(q[0].b).y])===J([50,70,55,70]),'esboço antigo ganha os piques deslocados');
   const n2=sv.length;await save();ok(sv.length===n2+1&&J(sv[n2].part.ln)===J([[[0,50],[5,50]]]),'e salva no referencial da peça · '+toastQ());
   ST().sel=new Set([q[0].id]);key(d.body,'Delete');await save();ok(sv.length===n2+2&&!('ln' in sv[n2+1].part),'apagar todos os piques: a peça fica sem ln');
   PE.close();await PE.open(oq(prq({})));ok(!pq().length&&!$$('.pe-pq').length,'peça sem pique: nada de pique');
   LIBM.set('mpq',{id:'mpq',name:'Com pique',part:{rings:[sq],ln:[[[10,10],[20,10]]]}});ST().lib=null;$('[data-ptab=lib]').click();await sleep(30);
   const bi=$$('[data-libins]').find(x=>x.dataset.libins==='mpq');bi&&bi.click();ok(bi&&pq().length===1,'inserir modelo da biblioteca traz os piques');LIBM.delete('mpq')}
  PE.close();LS.clear();
  console.log(`\n${pass} ok, ${fail} falha(s)`);
})().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>process.exit());   // janela jsdom aberta não pode prender o processo
