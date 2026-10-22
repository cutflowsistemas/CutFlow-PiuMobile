// Teste da interface do Editor de Peças (editor/editor.js) em jsdom, com o solver WASM e a geometria reais.
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/editor_ui_check.js
// jsdom não carrega ES modules: o teste importa esboco.js/sketch.js no Node e injeta no lugar dos dois `import` do editor.
const {JSDOM}=require('jsdom'),fs=require('fs'),path=require('path'),{pathToFileURL}=require('url');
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
  const dom=new JSDOM('<!doctype html><html><body><button id="opener">abrir</button><div id="partEditor" class="part-editor" hidden></div></body></html>',{runScripts:'outside-only',pretendToBeVisual:true});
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
  console.log(`\n${pass} ok, ${fail} falha(s)`);
})().catch(e=>{console.error(e);process.exitCode=1});
