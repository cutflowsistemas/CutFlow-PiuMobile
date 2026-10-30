const {JSDOM}=require('jsdom'),fs=require('fs'),path=require('path');
// Produção (local/producao/producao.js) sem servidor: cache das miniaturas por enc (data do arquivo do encaixe).
// rodar: NODE_PATH=<pasta com jsdom>/node_modules node tests/producao_check.js
const REPO=path.resolve(__dirname,'..');
let fails=0;const ok=(c,m)=>{if(c)console.log('ok   '+m);else{fails++;console.log('FAIL '+m)}};
(async()=>{
  const w=new JSDOM('<!doctype html><main></main>',{runScripts:'outside-only',pretendToBeVisual:true}).window;
  const pedidos=[];
  w.NestLocal={views:{}};w.toast=()=>{};
  w.api=async p=>{pedidos.push(p);return{nn:'01',pecas:[]}};
  w.eval(fs.readFileSync(path.join(REPO,'local/producao/producao.js'),'utf8')+';window.__pd={PD,pdChapa,pdChVelhas,pdSvg,pdPolo,pdDistMat,PD_FS};');
  const {PD,pdChapa,pdChVelhas,pdSvg,pdPolo,pdDistMat,PD_FS}=w.__pd;
  PD.doc={rev:1,ops:[{id:'op1',enc:111},{id:'op2',enc:222}],tarefas:[{id:'t1',op:'op1'},{id:'t2',op:'op2'}],eventos:[],tempo:{}};
  await pdChapa('t1');await pdChapa('t2');await pdChapa('t1');
  ok(pedidos.length===2,'mesma tarefa: um pedido só');
  ok(PD.ch.t1.enc===111,'a entrada guarda o enc da OP');
  pdChVelhas();
  ok(PD.ch.t1&&PD.ch.t2,'nada mudou: o cache fica');
  PD.doc={...PD.doc,ops:[{id:'op1',enc:999},{id:'op2',enc:222}]};
  pdChVelhas();
  ok(!PD.ch.t1&&PD.ch.t2,'OP reencaixada: só a miniatura dela sai');
  await pdChapa('t1');
  ok(pedidos.length===3&&PD.ch.t1.enc===999,'pede de novo com o enc novo');
  PD.doc={...PD.doc,tarefas:[{id:'t1',op:'op1'}]};
  pdChVelhas();
  ok(!PD.ch.t2,'tarefa que saiu da vista sai do cache');
  // número da peça: dentro do material (L, furo, peça no furo) e com tamanho único
  const rect=(x,y,a,b)=>[[x,y],[x+a,y],[x+a,y+b],[x,y+b]];
  const q=pdPolo([rect(0,0,100,100)]);
  ok(Math.abs(q.x-50)<1&&Math.abs(q.y-50)<1&&Math.abs(q.r-50)<1,'quadrado: ponto mais interno é o centro');
  const L=[[0,0],[300,0],[300,60],[60,60],[60,300],[0,300]],pl=pdPolo([L]);
  ok(pdDistMat([L],pl.x,pl.y)>0&&pl.r>25,'peça em L: ponto dentro do braço, r='+pl.r.toFixed(1));
  const furo=[rect(0,0,400,400),rect(60,60,280,280)],pf=pdPolo(furo);
  ok(pdDistMat(furo,pf.x,pf.y)>0&&pf.r>25&&(pf.x<60||pf.x>340||pf.y<60||pf.y>340),'peça com furo: ponto no material, fora do furo');
  const svg=pdSvg({w:1000,h:2000,mar:0,pecas:[
    {n:1,cor:'#38bdf8',rings:furo.map(r=>r.map(p=>[p[0]+100,p[1]+100]))},
    {n:2,cor:'#f59e0b',rings:[rect(260,260,80,80).map(p=>[p[0]+100,p[1]+100])]},
    {n:3,cor:'#a78bfa',rings:[L.map(p=>[p[0]+500,p[1]+100])]}]},false);
  const tx=[...svg.querySelectorAll('text.pd-n')];
  ok(tx.length===3&&tx.every(t=>+t.getAttribute('font-size')===2000*PD_FS),'três números com a mesma fonte ('+2000*PD_FS+')');
  const rings=[furo.map(r=>r.map(p=>[p[0]+100,p[1]+100])),[rect(260,260,80,80).map(p=>[p[0]+100,p[1]+100])],[L.map(p=>[p[0]+500,p[1]+100])]];
  ok(tx.every((t,i)=>pdDistMat(rings[i],+t.getAttribute('x'),2000-+t.getAttribute('y'))>0),'cada número cai dentro do material da própria peça');
  const thumb=pdSvg({w:1000,h:2000,mar:0,pecas:[{n:1,cor:'#38bdf8',rings:[rect(0,0,100,100)]}]},true);
  ok(!thumb.querySelector('text'),'miniatura continua sem número');
  console.log(fails?fails+' falha(s)':'tudo certo');process.exit(fails?1:0);
})().catch(e=>{console.log('FAIL '+e.stack);process.exit(1)});
