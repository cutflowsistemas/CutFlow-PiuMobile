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
  w.eval(fs.readFileSync(path.join(REPO,'local/producao/producao.js'),'utf8')+';window.__pd={PD,pdChapa,pdChVelhas};');
  const {PD,pdChapa,pdChVelhas}=w.__pd;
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
  console.log(fails?fails+' falha(s)':'tudo certo');process.exit(fails?1:0);
})().catch(e=>{console.log('FAIL '+e.stack);process.exit(1)});
