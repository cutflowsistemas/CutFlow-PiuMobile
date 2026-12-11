/* Editor de Peças paramétrico 2D — frente interface (docs/EDITOR-CONTRATO.md §6; consome §4 e §5).
   Regras: um único solver (E.solve / E.dof / E.autodim); expressões só por E.evaluate / E.check_expr;
   nada de eval/Function; todo texto dinâmico passa por esc() ou textContent. */
import init, * as E from './esboco.js';
import * as G from './sketch.js';

/* ---------- carga do solver ---------- */
const ST={ready:false,initErr:'',open:false};
// com tema do Piu Core (Sistema › Tema) o editor segue o tema do app: escuro nos temas escuros, claro no Claro e no Piu Core; sem tema vale o botão de modo escuro
const peDark=()=>{const t=document.documentElement.dataset.tema;return t?!/^(claro|piucore)$/.test(t):!!ST.dark};
document.addEventListener('cf-tema',()=>{if(ST.open&&ST.R)ST.R.root.classList.toggle('pe-dark',peDark())});
const ready=(async()=>{try{await init();ST.ready=true}catch(e){ST.initErr=String(e&&e.message||e)}})();

/* ---------- utilidades ---------- */
const LIM={ents:2000,cons:4000,dims:1000,feats:200,params:200,name:60,expr:240,vars:100};
const NAME_RE=/^[A-Za-z_][A-Za-z0-9_]*$/;
/* nomes: sem " @ ; (quebram a referência "Nome@Recurso" e o separador de argumentos); parâmetro não pode ser nome reservado do avaliador */
const RESERVED=new Set(['__proto__','constructor','prototype','pi','min','max','round','floor','ceil','abs','sqrt','sin','cos','tan','int','sgn','iif']);
function nameErr(n,kind,max=LIM.name){n=String(n??'').trim();if(!n)return 'Informe um nome.';
  if(/["@;]/.test(n))return 'O nome não pode ter aspas ("), arroba (@) nem ponto e vírgula (;).';
  if(n.length>max)return `Nome com até ${max} caracteres.`;
  if((kind==='param'||kind==='dim')&&!NAME_RE.test(n))return 'Use letras, números e _ (começando por letra).';
  if(kind==='param'&&RESERVED.has(n.toLowerCase()))return `“${n}” é reservado (função ou constante do avaliador): escolha outro nome.`;
  return ''}
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt=(v,d=2)=>Number.isFinite(v)?v.toLocaleString('pt-BR',{minimumFractionDigits:0,maximumFractionDigits:d}):'—';
const num=v=>String(+(+v).toFixed(6));
const isLit=e=>/^\s*-?\d+(?:[.,]\d+)?\s*$/.test(e??'');
const litVal=e=>+String(e).trim().replace(',','.');
const unEq=v=>String(v??'').replace(/^\s*=\s*/,'');   // "=" inicial é opcional em todo campo de valor/equação (como na caixa Modificar)
const rnd6=v=>{const r=Math.round(+v*1e6)/1e6;return Object.is(r,-0)?0:r};
const rring=r=>r.map(p=>[rnd6(p[0]),rnd6(p[1])]);
const clone=o=>JSON.parse(JSON.stringify(o));
const r2=v=>Math.round(v*100)/100;
const norm=s=>String(s).normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
const isField=el=>!!el&&(el.tagName==='INPUT'||el.tagName==='SELECT'||el.tagName==='TEXTAREA'||el.isContentEditable===true);
const errMsg=e=>String(e&&e.message||e);
/* O solver aceita objeto ou string JSON e devolve objeto; a 2ª tentativa cobre uma versão que só aceite string. */
function call(fn,arg){
  if(typeof fn!=='function')throw Error('Função do solver indisponível');
  let r;try{r=fn(arg)}catch(e){if(typeof arg==='string')throw e;r=fn(JSON.stringify(arg))}
  return typeof r==='string'?JSON.parse(r):r;
}
function exprIds(expr){try{const r=call(E.check_expr,String(expr));return r&&r.ok?(r.ids||[]).map(x=>String(x).toLowerCase()):[]}catch(e){return[]}}
function checkExpr(expr){try{return call(E.check_expr,String(expr))||{ok:false,err:'Expressão inválida'}}catch(e){return{ok:false,err:errMsg(e)}}}

/* ---------- vetores ---------- */
const V={sub:(a,b)=>[a[0]-b[0],a[1]-b[1]],add:(a,b)=>[a[0]+b[0],a[1]+b[1]],mul:(a,k)=>[a[0]*k,a[1]*k],
  len:a=>Math.hypot(a[0],a[1]),dist:(a,b)=>Math.hypot(a[0]-b[0],a[1]-b[1]),unit:a=>{const l=Math.hypot(a[0],a[1])||1;return[a[0]/l,a[1]/l]},
  perp:a=>[-a[1],a[0]],dot:(a,b)=>a[0]*b[0]+a[1]*b[1],cross:(a,b)=>a[0]*b[1]-a[1]*b[0],mid:(a,b)=>[(a[0]+b[0])/2,(a[1]+b[1])/2]};
function circum(a,b,c){const d=2*(a[0]*(b[1]-c[1])+b[0]*(c[1]-a[1])+c[0]*(a[1]-b[1]));if(Math.abs(d)<1e-9)return null;
  const A=a[0]**2+a[1]**2,B=b[0]**2+b[1]**2,C=c[0]**2+c[1]**2;
  return[(A*(b[1]-c[1])+B*(c[1]-a[1])+C*(a[1]-b[1]))/d,(A*(c[0]-b[0])+B*(a[0]-c[0])+C*(b[0]-a[0]))/d]}
const angOf=v=>Math.atan2(v[1],v[0]);
const ccw=(a0,a1)=>{let s=a1-a0;while(s<=1e-12)s+=2*Math.PI;while(s>2*Math.PI)s-=2*Math.PI;return s};

/* ---------- nomes ---------- */
const TN={pt:'Ponto',line:'Linha',arc:'Arco',circle:'Círculo',spline:'Spline'};
const RN={coincident:'Coincidente',horizontal:'Horizontal',vertical:'Vertical',parallel:'Paralela',perpendicular:'Perpendicular',tangent:'Tangente',
  concentric:'Concêntrica',equal:'Igual',symmetric:'Simétrica',midpoint:'Ponto médio',collinear:'Colinear',pointOn:'Ponto sobre entidade',fix:'Fixo'};
const RI={coincident:'co',horizontal:'hz',vertical:'vt',parallel:'par',perpendicular:'perp',tangent:'tg',concentric:'conc',equal:'eqr',symmetric:'sym',midpoint:'mid',collinear:'col',pointOn:'onent',fix:'fix'};
const DN={dist:'Distância',hdist:'Distância horizontal',vdist:'Distância vertical',len:'Comprimento',radius:'Raio',diameter:'Diâmetro',angle:'Ângulo',arclen:'Comprimento de arco',arcangle:'Ângulo do arco',slotlen:'Comprimento da ranhura'};
const dimUnit=d=>d.t==='angle'||d.t==='arcangle'?'deg':'mm';
/* Recursos de marcenaria: parâmetros (expressões) na ordem que dá o nome D1, D2… @Recurso. */
const FEAT={
  hole:{n:'Furo',ic:'hole',p:[['x','X do centro','pos'],['y','Y do centro','pos'],['d','Diâmetro','mm'],['depth','Profundidade (vazio = passante)','mm']],def:{x:'50',y:'50',d:'8'},pos:['x','y']},
  holeRow:{n:'Furação em linha',ic:'holerow',p:[['n','Quantidade de furos','un'],['pitch','Passo','mm'],['x','Afastamento X do 1º furo','pos'],['y','Afastamento Y','pos'],['d','Diâmetro','mm'],['depth','Profundidade','mm']],def:{n:'5',pitch:'32',x:'37',y:'37',d:'5',depth:'12'},pos:['x','y'],ref:'Linha ou ponto de referência (opcional: vira o eixo X local)'},
  holeCirc:{n:'Furação circular',ic:'holecirc',p:[['n','Quantidade de furos','un'],['cx','X do centro','pos'],['cy','Y do centro','pos'],['R','Raio do círculo de furos','mm'],['d','Diâmetro','mm'],['a0','Ângulo inicial','deg'],['ang','Ângulo total','deg'],['depth','Profundidade','mm']],def:{n:'6',cx:'100',cy:'100',R:'40',d:'5',a0:'90'},pos:['cx','cy'],ref:'Círculo, arco ou ponto de centro (opcional)'},
  slot:{n:'Rasgo',ic:'slot',p:[['x','X do centro','pos'],['y','Y do centro','pos'],['len','Comprimento total','mm'],['w','Largura','mm'],['ang','Ângulo','deg'],['depth','Profundidade (vazio = passante)','mm']],def:{x:'100',y:'100',len:'60',w:'10',ang:'180'},pos:['x','y']},
  pocket:{n:'Rebaixo',ic:'pocket',p:[['depth','Profundidade','mm']],def:{depth:'6'},ref:'Perfil fechado (selecione as entidades do contorno do rebaixo)'},
  blind:{n:'Furo cego',ic:'blind',p:[['x','X do centro','pos'],['y','Y do centro','pos'],['d','Diâmetro','mm'],['depth','Profundidade','mm']],def:{x:'50',y:'50',d:'35',depth:'12'},pos:['x','y']},
  fillet:{n:'Arredondamento',ic:'fillet',p:[['r','Raio','mm']],def:{r:'5'},ref:'Cantos (pontos); vazio = todos'},
  chamfer:{n:'Chanfro',ic:'chamfer',p:[['d','Distância','mm'],['d2','Distância 2 (vazio = igual)','mm']],def:{d:'5'},ref:'Cantos (pontos); vazio = todos'},
  offset:{n:'Offset de contorno',ic:'offset',p:[['d','Distância (+ fora, − dentro)','off']],def:{d:'2'},ref:'Entidades (vazio = contorno externo)'},
  /* lpattern: n/dx/dy antigos ficam nos índices D1–D3 (equações gravadas continuam valendo); os novos ganham nomes D1… em f.names ao criar */
  lpattern:{n:'Padrão linear',ic:'lpattern',p:[['n','Quantidade','un'],['dx','Passo X','pos'],['dy','Passo Y','pos'],['n1','Direção 1: instâncias','un'],['d1','Direção 1: espaçamento','pos'],['ang1','Direção 1: ângulo','ang0'],
    ['n2','Direção 2: instâncias','un'],['d2','Direção 2: espaçamento','pos'],['ang2','Direção 2: ângulo (vazio = perpendicular)','ang0'],['total','Distância total (0/1)','pos'],['seed','Só a semente na direção 2 (0/1)','pos']],
    def:{n1:'3',d1:'100',ang1:'0',n2:'1',d2:'100'},names:{n1:'D1',d1:'D2',ang1:'D3',n2:'D4',d2:'D5',ang2:'D6',total:'D7',seed:'D8'},ref:'Recursos a repetir'},
  cpattern:{n:'Padrão circular',ic:'cpattern',p:[['n','Quantidade','un'],['cx','X do centro','pos'],['cy','Y do centro','pos'],['ang','Ângulo total','deg']],def:{n:'4',cx:'100',cy:'100',ang:'360'},pos:['cx','cy'],ref:'Recursos a repetir'},
  mirror:{n:'Espelhar',ic:'mirror',p:[['am','Modo (0 linha, 1 horizontal, 2 vertical, 3 ponto)','pos'],['ax','X do eixo / centro','pos'],['ay','Y do eixo / centro','pos']],def:{},ref:'1º: linha de espelho; depois os recursos'}
};

/* ---------- modelo: contexto (o editor usa ST; rebuildPart usa um contexto próprio) ---------- */
/* Origem: ponto de construção fixo em (0, 0) em todo esboço, como no SolidWorks: dá snap, Coincidente e cotas até a origem */
const ORG='o0',noOrg=a=>a&&Array.isArray(a.ids)?{...a,ids:a.ids.filter(x=>x!==ORG)}:a;
function normSketch(s){s=s&&typeof s==='object'?s:{};s.v=1;s.name=String(s.name||'Esboço1').slice(0,LIM.name);
  for(const k of['ents','cons','dims','feats','groups','guides'])if(!Array.isArray(s[k]))s[k]=[];
  for(const f of s.feats){if(!f.p||typeof f.p!=='object')f.p={};if(!Array.isArray(f.ref))f.ref=[];syncNames(f)}
  if(!s.ents.some(e=>e.id===ORG))s.ents.unshift({id:ORG,t:'pt',x:0,y:0,aux:true});
  if(!s.cons.some(c=>c.t==='fix'&&c.e&&c.e[0]===ORG))s.cons.unshift({id:'k'+ORG,t:'fix',e:[ORG]});return s}
/* names só das chaves presentes em p (o store recusa nome órfão); a chave que volta recupera o nome padrão ou o próximo D-n livre */
function syncNames(f){if(!f.names||typeof f.names!=='object')return;const def=FEAT[f.t]&&FEAT[f.t].names||{},nm={};
  for(const k in f.names)if(Object.hasOwn(f.p,k))nm[k]=f.names[k];
  for(const k in f.p)if(!nm[k]&&def[k]){const used=new Set(Object.values(nm).map(v=>String(v).toLowerCase()));let v=def[k],i=1;while(used.has(v.toLowerCase()))v='D'+(i++);nm[k]=v}
  f.names=nm}
function reindex(C=ST){C.emap=new Map(C.sk.ents.map(e=>[e.id,e]));C.fmap=new Map(C.sk.feats.map(f=>[f.id,f]))}
const ent=(id,C=ST)=>C.emap.get(id);
const pos=(id,C=ST)=>{const e=C.emap.get(id);return e&&e.t==='pt'?[+e.x,+e.y]:null};
function arcG(e,C=ST){const c=pos(e.c,C),a=pos(e.a,C),b=pos(e.b,C);if(!c||!a||!b)return null;
  const r=V.dist(c,a),a0=angOf(V.sub(a,c)),a1=angOf(V.sub(b,c));return{c,a,b,r,a0,a1,sw:ccw(a0,a1)}}
function refPt(id,C=ST){const e=ent(id,C);if(!e)return null;if(e.t==='pt')return pos(id,C);
  if(e.t==='line'){const a=pos(e.a,C),b=pos(e.b,C);return a&&b?V.mid(a,b):null}
  if(e.t==='spline'){const q=e.p.map(id=>pos(id,C));return q.every(Boolean)?[q.reduce((t,v)=>t+v[0],0)/q.length,q.reduce((t,v)=>t+v[1],0)/q.length]:null}   // = alvo do drag.id no solver (média dos nós)
  return pos(e.c,C)}
function entMid(e,C=ST){try{switch(e.t){
  case 'pt':return pos(e.id,C);
  case 'line':return V.mid(pos(e.a,C),pos(e.b,C));
  case 'circle':{const c=pos(e.c,C);return[c[0]+e.r*.7071,c[1]+e.r*.7071]}
  case 'arc':{const g=arcG(e,C),m=g.a0+g.sw/2;return[g.c[0]+g.r*Math.cos(m),g.c[1]+g.r*Math.sin(m)]}
  case 'spline':{const q=G.shape(C.sk,null,e.id).pts;return q[Math.floor(q.length/2)]}}}catch(x){}return null}
const entPts=e=>e.t==='line'?[e.a,e.b]:e.t==='arc'?[e.c,e.a,e.b]:e.t==='circle'?[e.c]:e.t==='spline'?e.p:[];
const entOk=(e,C=ST)=>e.t==='pt'?Number.isFinite(+e.x)&&Number.isFinite(+e.y):entPts(e).every(p=>pos(p,C));
const lineDir=(e,C=ST)=>V.sub(pos(e.b,C),pos(e.a,C));
const skName=(C=ST)=>C.sk.name||'Esboço1';
const featName=(C=ST)=>id=>(C.fmap.get(id)||{}).name;

/* medida em JS só para exibição quando o solver não devolveu `meas` (nunca resolve nada) */
function measureDim(d,C=ST){
  try{const e0=ent(d.e[0],C),e1=d.e[1]!=null?ent(d.e[1],C):null;
    const pld=(p,l)=>{const a=pos(l.a,C),u=V.unit(lineDir(l,C));return Math.abs(V.cross(u,V.sub(p,a)))};
    const rad=e=>e.t==='circle'?+e.r:arcG(e,C).r;
    switch(d.t){
      case 'hdist':case 'vdist':{const ax=d.t==='hdist'?0:1;if(!e1&&e0.t==='line')return Math.abs(pos(e0.b,C)[ax]-pos(e0.a,C)[ax]);return Math.abs(refPt(e1.id,C)[ax]-refPt(e0.id,C)[ax])}
      case 'dist':if(!e1)return V.dist(pos(e0.a,C),pos(e0.b,C));
        if(e0.t==='line'&&e1.t==='line')return pld(pos(e1.a,C),e0);
        if(e0.t==='line')return pld(refPt(e1.id,C),e0);if(e1.t==='line')return pld(refPt(e0.id,C),e1);
        return V.dist(refPt(e0.id,C),refPt(e1.id,C));
      case 'len':return V.dist(pos(e0.a,C),pos(e0.b,C));
      case 'radius':return rad(e0);
      case 'diameter':return 2*rad(e0);
      case 'angle':{const u=lineDir(e0,C),v=lineDir(e1,C);return Math.abs(Math.atan2(V.cross(u,v),V.dot(u,v))*180/Math.PI)}
      case 'arclen':{const g=arcG(e0,C);return g.r*g.sw}
      case 'arcangle':return arcG(e0,C).sw*180/Math.PI;
      case 'slotlen':{const c0=pos(e0.c,C),c1=pos(e1.c,C);return V.dist(c0,c1)+rad(e0)+rad(e1)}
    }}catch(x){}
  return NaN}

/* Lista única de "cotas" para o avaliador: cotas do esboço + parâmetros dos recursos. */
function dimList(C=ST){
  const out=[];
  for(const d of C.sk.dims)out.push({key:d.id,name:d.name+'@'+skName(C),short:d.name,expr:String(d.expr??''),driven:!!d.driven,unit:dimUnit(d),src:'dim',d});
  for(const f of C.sk.feats){const def=FEAT[f.t];if(!def)continue;
    def.p.forEach(([k,l,u],i)=>{const ex=f.p[k];if(ex==null||String(ex).trim()==='')return;
      const sn=f.names&&typeof f.names[k]==='string'&&f.names[k]?f.names[k]:`D${i+1}`;out.push({key:`f:${f.id}:${k}`,name:`${sn}@${f.name}`,short:sn,expr:String(ex),driven:false,unit:u==='ang0'?'pos':u,du:u==='ang0'?'deg':u,src:'feat',f,pk:k,label:l})})}   // ang0: ângulo que aceita 0 (o avaliador só tem 'deg' em (0, 360])
  return out}
const dlBy=(k,C=ST)=>(C.dl||[]).find(x=>x.key===k);
function setExpr(k,expr,C=ST){const x=dlBy(k,C);if(!x)return;if(x.src==='dim')x.d.expr=expr;else x.f.p[x.pk]=expr;x.expr=expr}
const activeKey=x=>x.src!=='feat'||x.f.on!==false;

function effParams(C=ST){const v=C.variant&&(C.variants||[]).find(x=>x.id===C.variant);
  return C.params.map(p=>{const o=v&&v.set&&v.set[p.name];return{name:p.name,expr:o!=null&&String(o).trim()!==''?String(o):String(p.expr??'')}})}
function evalAll(C=ST){
  C.dl=dimList(C);let r;
  try{r=call(E.evaluate,{params:effParams(C),dims:C.dl.map(x=>({key:x.key,name:x.name,expr:x.expr,driven:x.driven,unit:x.unit})),ang:C.ang||'deg',meas:C.meas||{}})}
  catch(e){r={err:errMsg(e)}}
  r=r||{};C.ev={params:r.params||{},dims:r.dims||{},order:r.order||[],err:r.err||''};
}
const dv=(k,C=ST)=>{const r=C.ev&&C.ev.dims[k];return r&&Number.isFinite(r.v)?r.v:NaN};
const derr=(k,C=ST)=>{const r=C.ev&&C.ev.dims[k];return r&&r.err?String(r.err):''};
const gv=(n,C=ST)=>{const r=C.ev&&C.ev.params[n];return r&&Number.isFinite(r.v)?r.v:NaN};
const gerr=(n,C=ST)=>{const r=C.ev&&C.ev.params[n];return r&&r.err?String(r.err):''};
/* valor de cada cota acionadora; cota com erro usa o último valor válido (mantém a geometria) */
function curValues(C=ST){const o={};C.lastV=C.lastV||{};
  for(const d of C.sk.dims){if(d.driven)continue;const v=dv(d.id,C);if(Number.isFinite(v)){o[d.id]=v;C.lastV[d.id]=v}else if(Number.isFinite(C.lastV[d.id]))o[d.id]=C.lastV[d.id];else{const m=C.meas&&C.meas[d.id];if(Number.isFinite(m))o[d.id]=m}}
  return o}
function solveStep(C=ST,drag){
  let r;try{r=call(E.solve,{sketch:C.sk,values:curValues(C),...(drag?{drag}:{})})}catch(e){r={ok:false,err:errMsg(e)}}
  r=r||{ok:false};
  if(r.ok&&Array.isArray(r.ents)){
    for(const s of r.ents){const e=ent(s.id,C);if(!e)continue;
      if(e.t==='pt'&&Number.isFinite(s.x)&&Number.isFinite(s.y)){e.x=s.x;e.y=s.y}
      if(e.t==='circle'&&Number.isFinite(s.r))e.r=s.r}
    C.solveErr=''}
  else C.solveErr=String(r.err||'O solver não encontrou solução')+' · mantida a última solução válida.';
  const S=v=>new Set(Array.isArray(v)?v:[]);
  C.sol={state:r.state||(C.sol&&C.sol.state)||'under',dof:Number.isFinite(r.dof)?r.dof:(C.sol?C.sol.dof:0),free:S(r.free),
    cc:S(r.conflict&&r.conflict.cons),cd:S(r.conflict&&r.conflict.dims),rc:S(r.redundant&&r.redundant.cons),rd:S(r.redundant&&r.redundant.dims)};
  if(!r.ok&&!r.state)C.sol.state='over';
  C.smeas=r.ok&&r.meas&&typeof r.meas==='object'?r.meas:null;
  return r}
function measureAll(C=ST){const m={};for(const d of C.sk.dims){const s=C.smeas&&C.smeas[d.id];m[d.id]=Number.isFinite(s)?s:measureDim(d,C)}C.meas=m}
function fvals(C=ST){const o={};if(+C.th>0)o.th=+C.th;for(const x of C.dl||[])if(x.src==='feat')(o[x.f.id]=o[x.f.id]||{})[x.pk]=dv(x.key,C);return o}
const solMap=()=>null;   // posições do solver já ficam gravadas no esboço (solveStep); sketch.js usa as coordenadas gravadas
/* Contorno de saída: applyFeatures devolve o resultado completo {rings, pk, errs:[{id,msg,at?}], ok, open}. */
function outline(C=ST){
  C.out=null;C.chk={ok:false,errs:[]};C.props=null;C.ferr=[];
  try{const f=G.applyFeatures(C.sk,null,fvals(C))||{};
    C.out={rings:Array.isArray(f.rings)?f.rings:[],pk:Array.isArray(f.pk)?f.pk:[],open:Array.isArray(f.open)?f.open:[],ln:Array.isArray(f.ln)?f.ln:[]};
    const fe=(f.errs||[]).filter(e=>e&&e.id),ce=(f.errs||[]).filter(e=>e&&!e.id),ck=G.checkContour(C.out.rings)||{ok:true,errs:[]};C.ferr=fe;
    C.chk={ok:!!ck.ok&&!ce.length&&!fe.length,errs:[...ce,...(ck.errs||[]).filter(e=>!ce.some(x=>x.msg===e.msg)),...fe.map(e=>{const n=featName(C)(e.id)||e.id,m=String(e.msg);return{msg:m.startsWith(n+':')?m:`${n}: ${m}`,id:e.id}})]};
    C.props=C.out.rings.length?G.props(C.out.rings,C.out.pk):null;
  }catch(e){C.chk={ok:false,errs:[{msg:'Falha ao gerar o contorno: '+errMsg(e)}]}}
}
/* Reconstrução completa: avalia → resolve → mede → (2ª passada se cota acionada mudou) → contorno. */
function rebuild(C=ST,o={}){
  normSketch(C.sk);reindex(C);
  if(!ST.ready){C.dl=dimList(C);C.ev={params:{},dims:{},order:[],err:''};return}
  if(o.drag){solveStep(C,o.drag);measureAll(C);followDims(C);return}
  evalAll(C);solveStep(C);const old=C.meas||{};measureAll(C);
  if(C.sk.dims.some(d=>d.driven&&!(Math.abs(old[d.id]-C.meas[d.id])<=1e-9))){evalAll(C);solveStep(C);measureAll(C)}
  followDims(C);if(!o.light)outline(C);
}
/* a posição do texto da cota acompanha a geometria: desloca at pelo quanto a âncora (média dos pontos medidos) andou.
   A âncora fica na própria cota (_a): entra no desfazer junto com at; o servidor descarta o campo ao gravar. */
function followDims(C){
  for(const d of C.sk.dims){const g=(d.e||[]).map(id=>refPt(id,C)).filter(Boolean);if(!g.length)continue;
    const a=[g.reduce((t,q)=>t+q[0],0)/g.length,g.reduce((t,q)=>t+q[1],0)/g.length],pv=d._a;
    if(Array.isArray(pv)&&Array.isArray(d.at)){const dx=a[0]-pv[0],dy=a[1]-pv[1];if(Math.abs(dx)>1e-9||Math.abs(dy)>1e-9)d.at=[r2(+d.at[0]+dx),r2(+d.at[1]+dy)]}
    d._a=a}}
/* Esboço salvo antes dos piques (peça com ln, esboço sem linha pq): entram no referencial do contorno, onde o ln está. */
function withPiques(sk,part){if((part.ln||[]).length&&!sk.ents.some(e=>e.pq)){const r=G.tessellate(sk).rings[0];
  if(r)G.addPiques(sk,part.ln,Math.min(...r.map(q=>q[0])),Math.min(...r.map(q=>q[1])))}return sk}
function ctxFrom(params,sk,o={}){const C={th:o.th,params:clone(params||[]),sk:normSketch(clone(sk)),variants:o.variants||[],variant:o.variant||null,ang:o.ang||'deg',meas:{},lastV:{},ev:{params:{},dims:{},order:[]},sol:null};rebuild(C);return C}
function problems(C=ST){const out=[];
  if(!ST.ready)out.push('Solver não carregado'+(ST.initErr?': '+ST.initErr:''));
  for(const g of C.params||[])if(gerr(g.name,C))out.push(`Variável ${g.name}: ${gerr(g.name,C)}`);
  for(const x of C.dl||[])if(activeKey(x)&&!x.driven&&derr(x.key,C))out.push(`${x.name}: ${derr(x.key,C)}`);
  if(C.solveErr)out.push(C.solveErr);
  else if(C.sol&&(C.sol.state==='over'||C.sol.cc.size||C.sol.cd.size))out.push('Esboço sobredefinido');
  if(C.chk&&!C.chk.ok){const e=C.chk.errs||[];if(e.length)e.forEach(x=>out.push(String(x.msg)));else out.push('Contorno inválido')}
  if(!C.out||!C.out.rings.length)out.push('Nenhum contorno fechado');
  return out}
/* Peça gravável a partir do contorno: makeParts/partSig vêm do app (o editor não recalcula área/sig). */
function partFrom(C,part,calc){
  if(!calc||typeof calc.makeParts!=='function'||typeof calc.partSig!=='function')return{err:'Funções makeParts/partSig não informadas pelo app'};
  const rings=C.out.rings.map(rring);
  for(const k of C.out.pk||[]){if(!k||!Array.isArray(k.r))continue;const r=rring(k.r);r.lay=(k.k==='furo'?'FURO_':'REBAIXO_')+(+k.d||0);rings.push(r)}
  let mp;try{mp=calc.makeParts(rings,part.name,undefined,(C.out.ln||[]).map(rring))}catch(e){return{err:'makeParts falhou: '+errMsg(e)}}
  if(!Array.isArray(mp)||mp.length!==1)return{err:mp&&mp.length?`O desenho gera ${mp.length} peças separadas; deixe um único contorno externo.`:'Nenhum contorno fechado para gerar a peça.'};
  if(mp.loose)return{err:`${mp.loose} pique(s) fora da peça: um pique precisa ficar dentro do contorno (no perímetro ou no meio). Mova, apague ou desmarque como pique.`};
  const np={...clone(part),...mp[0]};if(!mp[0].pk)delete np.pk;if(!mp[0].ln)delete np.ln;   // piques vêm do esboço (linhas pq)
  np.rings=np.rings.map(rring);if(np.pk)np.pk=np.pk.map(k=>({...k,r:rring(k.r)}));for(const k of['w','h','A'])if(Number.isFinite(np[k]))np[k]=rnd6(np[k]);
  np.sketch=clone(C.sk);
  try{np.geo=G.geoHash(np.rings,np.pk||[])}catch(e){return{err:'geoHash falhou: '+errMsg(e)}}
  if(np.src!=null){let old=part.geo;try{if(!old&&Array.isArray(part.rings))old=G.geoHash(part.rings,part.pk||[])}catch(e){old=null}if(old!==np.geo)delete np.src}
  np.sig=calc.partSig(np);return np}

/* ---------- ícones (mesmo desenho do mockup) ---------- */
const I={
exit:'<rect class="k" x="3" y="4" width="13" height="16" rx="1"/><path class="b" d="M9 12h12M17 8l4 4-4 4"/>',
dim:'<path class="k" d="M4 21V9M20 21V9"/><path class="b" d="M5 14h14"/><path class="fb" d="M4 14l4-2.6v5.2zM20 14l-4-2.6v5.2z"/><path class="f" d="M12 2.5l3.5 3.5-3.5 3.5L8.5 6z"/>',
line:'<path class="k" d="M4 19L20 5"/><circle class="pt" cx="4" cy="19" r="2.2"/><circle class="pt" cx="20" cy="5" r="2.2"/>',
rect:'<rect class="k" x="4" y="6" width="16" height="12"/><circle class="pt" cx="4" cy="18" r="2.2"/><circle class="pt" cx="20" cy="6" r="2.2"/>',
slot:'<path class="k" d="M8 8h8a4 4 0 0 1 0 8H8a4 4 0 0 1 0-8z"/><path class="d" d="M8 12h8"/><circle class="pt" cx="8" cy="12" r="1.8"/><circle class="pt" cx="16" cy="12" r="1.8"/>',
circle:'<circle class="k" cx="12" cy="12" r="8"/><circle class="pt" cx="12" cy="12" r="1.8"/>',
arc3:'<path class="k" d="M4 18a8.6 8.6 0 0 1 16 0"/><circle class="pt" cx="4" cy="18" r="2"/><circle class="pt" cx="12" cy="9.5" r="2"/><circle class="pt" cx="20" cy="18" r="2"/>',
point:'<path class="k" d="M12 5v14M5 12h14" style="stroke-width:1"/><circle class="pt" cx="12" cy="12" r="3"/>',
cline:'<path class="d" d="M4 20L20 4"/><circle class="pt" cx="4" cy="20" r="2"/><circle class="pt" cx="20" cy="4" r="2"/>',
fillet:'<path class="k" d="M5 3v7M14 20h7"/><path class="b" d="M5 10a10 10 0 0 0 9 10"/>',
chamfer:'<path class="k" d="M5 3v10M11 20h10"/><path class="b" d="M5 13l7 7"/>',
construct:'<rect class="d" x="4" y="5" width="16" height="14"/><path class="b" d="M8 15l8-6"/>',
trim:'<path class="k" d="M3 14h18"/><path class="r" d="M12 3v8"/><circle class="k" cx="7" cy="19" r="2.2"/><circle class="k" cx="17" cy="19" r="2.2"/>',
convert:'<path class="k" d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path class="b" d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
offset:'<path class="k" d="M4 20V10a6 6 0 0 1 6-6h10"/><path class="b" d="M9 20v-8a3 3 0 0 1 3-3h8"/>',
mirror:'<path class="d" d="M12 2v20"/><path class="k" d="M9 6L3 18h6z"/><path class="b" d="M15 6l6 12h-6z"/>',
lpattern:'<rect class="k" x="3" y="4" width="5" height="5"/><rect class="b" x="10" y="4" width="5" height="5"/><rect class="b" x="17" y="4" width="4" height="5"/><rect class="b" x="3" y="14" width="5" height="5"/><rect class="b" x="10" y="14" width="5" height="5"/>',
cpattern:'<circle class="d" cx="12" cy="12" r="7"/><circle class="k" cx="12" cy="5" r="2.3"/><circle class="b" cx="19" cy="12" r="2.3"/><circle class="b" cx="12" cy="19" r="2.3"/><circle class="b" cx="5" cy="12" r="2.3"/>',
move:'<path class="k" d="M12 4v16M4 12h16"/><path class="b" d="M9 6l3-3 3 3M9 18l3 3 3-3M6 9l-3 3 3 3M18 9l3 3-3 3"/>',
rel:'<path class="k" d="M3 20L14 6"/><path class="k" d="M10 20h11"/><rect class="f" x="15" y="2" width="7" height="7"/><path class="g" d="M16.5 5.5l1.5 1.5 3-3"/>',
addrel:'<path class="k" d="M5 19h14M12 19V5"/><path class="g" d="M15 8h6M18 5v6"/>',
fully:'<rect class="k" x="3" y="5" width="13" height="13"/><circle class="fg" cx="17" cy="17" r="5"/><path class="w" d="M14.6 17l1.7 1.7 3-3.2"/>',
repair:'<path class="k" d="M14 6a4 4 0 0 0-5 5L3 17l3 3 6-6a4 4 0 0 0 5-5l-2.5 2.5-2.2-.6-.6-2.2z"/><circle class="fr" cx="19" cy="19" r="3"/>',
snap:'<path class="k" d="M6 4v8a6 6 0 0 0 12 0V4h-4v8a2 2 0 0 1-4 0V4z"/><path class="r" d="M6 4h4M14 4h4"/>',
eq:'<path class="k" d="M18 5H6l6 7-6 7h12"/>',
rebuild:'<path class="b" d="M19 12a7 7 0 1 1-2-5M19 4v4h-4"/>',
save:'<path class="k" d="M5 4h11l3 3v13H5z"/><path class="b" d="M8 4v5h7V4M8 20v-6h8v6"/>',
undo:'<path class="b" d="M9 7H4V2M4 7a8 8 0 1 1-1 7"/>',
redo:'<path class="b" d="M15 7h5V2M20 7a8 8 0 1 0 1 7"/>',
gear:'<circle class="k" cx="12" cy="12" r="3"/><path class="k" d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M5.6 18.4l2.1-2.1M16.3 7.7l2.1-2.1"/>',
hole:'<rect class="k" x="3" y="3" width="18" height="18"/><circle class="b" cx="12" cy="12" r="4.5"/><path class="d" d="M12 5v14M5 12h14"/>',
holerow:'<rect class="k" x="2" y="7" width="20" height="10"/><circle class="b" cx="6" cy="12" r="1.8"/><circle class="b" cx="12" cy="12" r="1.8"/><circle class="b" cx="18" cy="12" r="1.8"/>',
holecirc:'<rect class="k" x="3" y="3" width="18" height="18"/><circle class="b" cx="12" cy="6.5" r="1.7"/><circle class="b" cx="17.5" cy="12" r="1.7"/><circle class="b" cx="12" cy="17.5" r="1.7"/><circle class="b" cx="6.5" cy="12" r="1.7"/>',
pocket:'<rect class="k" x="3" y="5" width="18" height="14"/><rect class="b" x="7" y="9" width="10" height="6"/><path class="b" d="M7 9l-4-4M17 9l4-4"/>',
blind:'<path class="k" d="M3 7h18v10H3z"/><path class="b" d="M9 7v6h6V7"/><path class="b" d="M9 13l3 2 3-2"/>',
measure:'<path class="k" d="M3 15l12-12 6 6L9 21z"/><path class="b" d="M7 11l2 2M10 8l2 2M13 5l2 2"/>',
area:'<path class="k" d="M4 19V6l7-3 9 6v10z"/><path class="b" d="M4 12l16-3M4 16l16-3" style="stroke-width:1.1"/>',
check:'<path class="k" d="M4 18V6h10l6 6v6z"/><circle class="fg" cx="17" cy="17" r="5"/><path class="w" d="M14.6 17l1.7 1.7 3-3.2"/>',
variant:'<rect class="k" x="6" y="3" width="13" height="10"/><rect class="k bg" x="4" y="7" width="13" height="10"/><rect class="b bg" x="2" y="11" width="13" height="10"/>',
genv:'<rect class="k" x="3" y="4" width="10" height="8"/><path class="b" d="M13 8h4M17 4v16M17 4h4M17 12h4M17 20h4"/>',
updv:'<rect class="k" x="3" y="6" width="12" height="12"/><path class="b" d="M21 12a5 5 0 1 1-1.5-3.5M21 6v3h-3"/>',
tree:'<path class="k" d="M5 4v16M5 8h6M5 14h6M5 20h6"/><rect class="b" x="12" y="5" width="8" height="5"/><rect class="b" x="12" y="12" width="8" height="5"/>',
pm:'<rect class="k" x="4" y="3" width="16" height="18"/><path class="b" d="M7 8h10M7 12h10M7 16h6"/>',
cfg:'<rect class="k" x="4" y="4" width="7" height="7"/><rect class="b" x="13" y="4" width="7" height="7"/><rect class="b" x="4" y="13" width="7" height="7"/><rect class="b" x="13" y="13" width="7" height="7"/>',
folder:'<path class="f" d="M3 6h6l2 2h10v11H3z"/>',
sketch:'<rect class="k" x="4" y="4" width="16" height="16"/><path class="b" d="M7 16l4-8 5 5"/>',
plane:'<path class="k" d="M3 9l6-5h12l-6 5zM3 9v11h12V9M15 20l6-5V4"/>',
origin:'<path class="r" d="M5 19V6M5 19h13"/><path class="fr" d="M5 3l-2.5 4h5zM21 19l-4-2.5v5z"/>',
mat:'<path class="k" d="M3 8l9-4 9 4-9 4z"/><path class="b" d="M3 8v8l9 4 9-4V8M12 12v8"/>',
fit:'<path class="k" d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5"/><rect class="b" x="8" y="8" width="8" height="8"/>',
dark:'<path class="k" d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>',
zoomA:'<circle class="k" cx="10" cy="10" r="6"/><path class="k" d="M15 15l5 5"/><rect class="b" x="7" y="7" width="6" height="6"/>',
normal:'<path class="k" d="M3 8l6-4h12l-6 4zM3 8v12h12V8"/><path class="b" d="M9 14l6 6"/>',
showrel:'<rect class="f" x="4" y="7" width="10" height="9"/><path class="k" d="M6 11.5h6"/><path class="b" d="M16 12h5"/>',
showdim:'<path class="k" d="M4 18V8M20 18V8"/><path class="b" d="M4 12h16"/><text x="9" y="9" style="font-size:7px">25</text>',
dimname:'<path class="k" d="M4 18V8M20 18V8"/><path class="b" d="M4 12h16"/><text x="7" y="9" style="font-size:7px">D1</text>',
grid:'<path class="k" d="M4 4h16v16H4zM4 9.3h16M4 14.6h16M9.3 4v16M14.6 4v16" style="stroke-width:1"/>',
hz:'<path class="k" d="M4 12h16" style="stroke-width:2.4"/>',
vt:'<path class="k" d="M12 4v16" style="stroke-width:2.4"/>',
tg:'<circle class="k" cx="12" cy="15" r="5.5"/><path class="k" d="M3 9.5h18"/>',
co:'<circle class="k" cx="12" cy="12" r="6"/><circle class="pt" cx="12" cy="12" r="2.4"/>',
fix:'<path class="k" d="M12 4v15M6 14a6 6 0 0 0 12 0M8.5 7.5h7"/><circle class="k" cx="12" cy="4" r="1.5"/>',
mid:'<path class="k" d="M3 15h18M12 6v9"/><circle class="pt" cx="12" cy="15" r="2.4"/>',
eqr:'<path class="k" d="M5 9h14M5 15h14" style="stroke-width:2.2"/>',
par:'<path class="k" d="M9 4L6 20M18 4l-3 16" style="stroke-width:2"/>',
perp:'<path class="k" d="M4 19h16M12 19V5" style="stroke-width:2"/>',
conc:'<circle class="k" cx="12" cy="12" r="7.5"/><circle class="k" cx="12" cy="12" r="3.5"/>',
sym:'<path class="d" d="M12 3v18"/><path class="k" d="M4 9l4 3-4 3M20 9l-4 3 4 3"/>',
col:'<path class="k" d="M3 12h7M14 12h7"/><circle class="pt" cx="12" cy="12" r="1.6"/>',
onent:'<path class="k" d="M3 17c5-10 13-10 18 0"/><circle class="pt" cx="12" cy="9.5" r="2.6"/>',
okk:'<path class="g" d="M5 12l5 5 9-10"/>',
xx:'<path class="r" d="M6 6l12 12M18 6L6 18"/>',
select:'<path class="k" d="M5 3l13 8-6 1.5L9 19z"/>',
pan:'<path class="k" d="M8 11V5a1.5 1.5 0 0 1 3 0v5M11 10V4a1.5 1.5 0 0 1 3 0v6M14 10V6a1.5 1.5 0 0 1 3 0v8a6 6 0 0 1-6 6h-1a5 5 0 0 1-4-2l-3-4a1.5 1.5 0 0 1 2.3-2L8 14"/>',
zoomIn:'<circle class="k" cx="10" cy="10" r="6"/><path class="k" d="M15 15l5 5"/><path class="b" d="M7 10h6M10 7v6"/>',
zoomOut:'<circle class="k" cx="10" cy="10" r="6"/><path class="k" d="M15 15l5 5"/><path class="b" d="M7 10h6"/>',
del:'<path class="r" d="M5 7h14M9 7V4h6v3M7 7l1 13h8l1-13"/>',
midline:'<path class="k" d="M3 19L21 5"/><circle class="pt" cx="12" cy="12" r="2.4"/>',
search:'<circle class="k" cx="10" cy="10" r="6"/><path class="k" d="M15 15l5 5"/>',
spline:'<path class="k" d="M3 18C6 6 10 6 12 12s6 6 9-6"/><circle class="pt" cx="3" cy="18" r="2"/><circle class="pt" cx="12" cy="12" r="2"/><circle class="pt" cx="21" cy="6" r="2"/>',
spl2l:'<path class="d" d="M3 18C6 6 10 6 12 12s6 6 9-6"/><path class="k" d="M3 18L7 9l5 3 4 5 5-11"/><circle class="pt" cx="7" cy="9" r="1.6"/><circle class="pt" cx="16" cy="17" r="1.6"/>',
dynmirror:'<path class="d" d="M12 2v20"/><path class="k" d="M9 7L4 17h5z"/><path class="b" d="M15 7l5 10h-5z"/><path class="g" d="M18 1l-2.5 3.5h3L16 8"/>'
};
I.lib=I.folder;
const ic=(n,s)=>`<svg class="pe-ic" viewBox="0 0 24 24"${s?` style="width:${s}px;height:${s}px"`:''} aria-hidden="true">${I[n]||''}</svg>`;

/* ---------- comandos ---------- */
/* id: [rótulo, ícone, tipo]; tipo 'tool' = ferramenta de canvas; demais = ação imediata (RUN). */
const CMD={
  select:['Selecionar','select','tool'],pan:['Mover vista (mão)','pan','tool'],node:['Ferramenta Nó','point','tool'],copyc:['Copiar (área de transferência)','move'],pastec:['Colar','move'],exportdxf:['Exportar DXF de desenho','save'],'snap:guide':['Guias','grid'],'ptab:lib':['Biblioteca de peças-modelo','folder'],libsave:['Salvar peça como modelo','folder'],zoomarea:['Zoom por área','zoomA','tool'],
  exit:['Sair do esboço','exit'],dim:['Cota inteligente','dim','tool'],hdim:['Cota horizontal','dim','tool'],vdim:['Cota vertical','dim','tool'],arcdim:['Cota de comprimento de arco','dim','tool'],
  line:['Linha','line','tool'],cline:['Linha de centro','cline','tool'],midline:['Linha do ponto médio','midline','tool'],
  rect:['Retângulo de canto','rect','tool'],rectc:['Retângulo centralizado','rect','tool'],rect3:['Retângulo de 3 pontos','rect','tool'],parallelogram:['Paralelogramo','rect','tool'],
  slot:['Ranhura reta','slot','tool'],slotc:['Ranhura reta pelo centro','slot','tool'],slota:['Ranhura em arco de 3 pontos','slot','tool'],
  circle:['Círculo','circle','tool'],circlep:['Círculo perimetral','circle','tool'],
  arcc:['Arco por centro e pontos','arc3','tool'],arct:['Arco tangente','arc3','tool'],arc3:['Arco de 3 pontos','arc3','tool'],point:['Ponto','point','tool'],spline:['Spline','spline','tool'],spl2l:['Spline em linhas','spl2l','tool'],dynmirror:['Espelho dinâmico','dynmirror'],fit2:['Ajustar à tela (2º atalho)','fit'],
  sfillet:['Filete de esboço','fillet','tool'],schamfer:['Chanfro de esboço','chamfer','tool'],construct:['Geometria de construção','construct','tool'],
  trim:['Aparar inteligente','trim','tool'],trimn:['Aparar até o mais próximo','trim','tool'],extend:['Estender entidades','trim','tool'],
  convert:['Converter entidades','convert'],soffset:['Offset de entidades','offset','tool'],smirror:['Espelhar entidades','mirror','tool'],
  slpattern:['Padrão linear de esboço','lpattern','tool'],scpattern:['Padrão circular de esboço','cpattern','tool'],
  move:['Mover entidades','move','tool'],copy:['Copiar entidades','move','tool'],rotate:['Girar entidades','move','tool'],scale:['Escalar entidades','move','tool'],stretch:['Esticar entidades','move','tool'],
  split:['Dividir entidade','trim','tool'],insnode:['Inserir nó','point','tool'],delnode:['Excluir nó','point','tool'],l2a:['Converter linha em arco','arc3','tool'],a2l:['Converter arco em linha','line','tool'],
  sfitarc:['Converter em arco (ajuste)','arc3','tool'],sreduce:['Reduzir nós','point','tool'],chainsel:['Selecionar cadeia','select'],chaintan:['Selecionar cadeia tangente','select'],
  rel:['Exibir/excluir relações','rel'],addrel:['Adicionar relação','addrel'],repair:['Reparar esboço','repair'],fully:['Definir totalmente','fully'],eq:['Equações','eq'],
  snap:['Snaps rápidos','snap'],'snap:end':['Ponto final e ponto de esboço','snap'],'snap:mid':['Ponto médio','snap'],'snap:center':['Centro','snap'],'snap:inter':['Interseção','snap'],'snap:tan':['Tangente','snap'],'snap:grid':['Grade','grid'],
  showdim:['Exibir cotas','showdim'],dimname:['Exibir nomes de cotas','dimname'],showrel:['Exibir relações','showrel'],grid:['Grade / snaps','grid'],dark:['Modo escuro','dark'],
  fit:['Ajustar à tela','fit'],normal:['Normal a (em 2D: enquadrar)','normal'],zoomin:['Aproximar','zoomIn'],zoomout:['Afastar','zoomOut'],zoomsel:['Zoom na seleção','zoomA'],
  'f:hole':['Furo','hole'],'f:holeRow':['Furação em linha','holerow'],'f:holeCirc':['Furação circular','holecirc'],'f:slot':['Rasgo oblongo','slot'],'f:pocket':['Rebaixo','pocket'],'f:blind':['Furo cego','blind'],
  'f:fillet':['Arredondamento','fillet'],'f:chamfer':['Chanfro','chamfer'],'f:offset':['Offset de contorno','offset'],'f:lpattern':['Padrão linear','lpattern'],'f:cpattern':['Padrão circular','cpattern'],'f:mirror':['Espelhar','mirror'],
  measure:['Medir','measure','tool'],area:['Propriedades da peça','area'],check:['Verificar contorno','check'],recognize:['Reconhecer retas e arcos','convert'],
  variant:['Tabela de variantes','variant'],genv:['Gerar variantes','genv'],updv:['Atualizar variantes','updv'],save:['Salvar peça','save'],rebuild:['Reconstruir','rebuild'],
  undo:['Desfazer','undo'],redo:['Refazer','redo'],delete:['Excluir seleção','del'],selall:['Selecionar tudo','select'],dup:['Duplicar seleção','move'],
  discard:['Descartar alterações','xx'],close:['Fechar editor','xx'],options:['Configurações','gear'],
  'ptab:tree':['Árvore de recursos','tree'],'ptab:pm':['Propriedades','pm'],'ptab:cfg':['Configurações (variantes)','cfg'],toggleRight:['Painel do produto','pm'],
  'ang:deg':['Unidade angular: graus','gear'],'ang:rad':['Unidade angular: radianos','gear']
};
const TABS=[
 ['esboco','Esboço',[
   {big:['exit','dim']},
   {grid:[['line',['line','cline','midline']],['rect',['rect','rectc','rect3','parallelogram']],['slot',['slot','slotc','slota']],['circle',['circle','circlep']],['arc3',['arcc','arct','arc3']],['spline'],['point'],['cline'],['sfillet',['sfillet','schamfer']],['construct']]},
   {list:[['trim',['trim','trimn','extend']],['convert'],['soffset',['soffset','sfitarc','sreduce']]]},
   {list:[['smirror'],['dynmirror'],['slpattern',['slpattern','scpattern']],['move',['move','copy','rotate','scale','stretch']]]},
   {list:[['rel'],['repair'],['snap',['snap:end','snap:mid','snap:center','snap:inter','snap:tan','snap:grid','snap:guide']]]},
   {big:['fully','eq']}]],
 ['cotas','Cotas e relações',[
   {big:['dim']},{list:[['hdim'],['vdim'],['arcdim']]},{list:[['showdim'],['dimname'],['eq']]},{big:['addrel','rel','fully','repair']}]],
 ['marc','Marcenaria',[
   {big:['f:hole','f:holeRow','f:holeCirc']},{list:[['f:slot'],['f:pocket'],['f:blind']]},{list:[['f:fillet'],['f:chamfer'],['f:offset']]},{list:[['f:lpattern'],['f:cpattern'],['f:mirror']]}]],
 ['aval','Avaliar',[{big:['measure','area','check','exportdxf']}]],
 ['prod','Produto',[{big:['eq','variant','genv','updv']},{big:['save','rebuild','exportdxf']},{big:['ptab:lib','libsave']}]]
];
const MENUS=[
 ['Arquivo',['save','exportdxf','libsave','exit','discard','close']],
 ['Editar',['undo','redo','copyc','pastec','delete','selall','dup','construct','rebuild']],
 ['Exibir',['fit','normal','zoomin','zoomout','zoomsel','zoomarea','pan','showrel','showdim','dimname','grid','dark']],
 ['Inserir',['line','cline','midline','rect','rectc','rect3','parallelogram','slot','slotc','slota','circle','circlep','arcc','arct','arc3','spline','point','dim','f:hole','f:holeRow','f:holeCirc','f:slot','f:pocket','f:blind','f:fillet','f:chamfer','f:offset','f:lpattern','f:cpattern','f:mirror']],
 ['Ferramentas',['node','dim','hdim','vdim','arcdim','addrel','rel','fully','repair','trim','trimn','extend','sfillet','schamfer','soffset','smirror','dynmirror','slpattern','scpattern','move','copy','rotate','scale','stretch','split','insnode','delnode','l2a','a2l','spl2l','sfitarc','sreduce','chainsel','chaintan','convert','recognize','measure','area','check','eq','options']],
 ['Janela',['ptab:tree','ptab:pm','ptab:cfg','ptab:lib','toggleRight','variant']]
];
/* atalhos (§9.5): padrão = os de sempre; o mapa do usuário fica em ST.cfg.keys. Esc, Del, Enter, espaço, setas e Ctrl+Shift+Z são fixos */
const DEFKEYS={undo:'Ctrl+Z',redo:'Ctrl+Y',save:'Ctrl+S',rebuild:'Ctrl+B',selall:'Ctrl+A',dup:'Ctrl+D',smirror:'Ctrl+M',copyc:'Ctrl+C',pastec:'Ctrl+V',eq:'Ctrl+E',fit:'F4',fit2:'F',line:'L',dim:'D',spline:'S',node:'F10'};
const KEY_RE=/^(?:[A-Z0-9]|F(?:[1-9]|1[0-2])|Ctrl\+[A-Z])$/,KEY_RES=new Set(['Ctrl+W','Ctrl+T','Ctrl+N','Ctrl+R','Ctrl+L','Ctrl+P','F5','F11','F12']);
const KEY_FIX=new Set(['Escape','Delete','Backspace','Tab','Enter','Espaço','ArrowLeft','ArrowRight','ArrowUp','ArrowDown']);
function keyErr(k){if(typeof k!=='string')return 'Tecla inválida.';if(KEY_RES.has(k)||KEY_FIX.has(k)||/^Ctrl\+Shift\+/.test(k))return `${k} é reservada (navegador ou editor).`;return KEY_RE.test(k)?'':'Use letra, dígito, F1–F12 ou Ctrl+letra.'}
const keyMap=()=>ST.cfg?ST.cfg.keys:DEFKEYS;
const keyOf=id=>id==='delete'?'Del':keyMap()[id]||'';
const cmdByKey=k=>{const m=keyMap();return Object.keys(m).find(id=>m[id]===k)};
function evKey(e){const k=e.key||'';if(e.ctrlKey||e.metaKey)return(e.shiftKey?'Ctrl+Shift+':'Ctrl+')+(k.length===1?k.toUpperCase():k);
  if(k===' ')return 'Espaço';return k.length===1?k.toUpperCase():k}
function keyHint(){const k=id=>keyOf(id)||'—';return `${k('dim')} cota · ${k('line')} linha · ${k('spline')} spline · ${k('fit2')}/${k('fit')} enquadrar · ${k('node')} nó · setas 1 mm (Shift 10) · ${k('dup')} duplicar · ${k('smirror')} espelhar · ${k('copyc')}/${k('pastec')} · Del excluir · Esc seleção · ${k('undo')} / ${k('redo')} · ${k('rebuild')} · ${k('save')} · Enter/espaço repete o último comando`}
const PROMPT={
  line:'Linha: clique o ponto inicial e os seguintes; duplo clique, botão direito ou Esc encerra. Relações inferidas aparecem tracejadas.',
  cline:'Linha de centro: clique dois pontos.',midline:'Linha do ponto médio: clique o ponto médio e depois uma ponta.',
  rect:'Retângulo: clique um canto e depois o oposto.',rectc:'Retângulo centralizado: clique o centro e depois um canto.',rect3:'Retângulo de 3 pontos: dois pontos do 1º lado e depois a largura.',parallelogram:'Paralelogramo: três cantos.',
  slot:'Ranhura reta: centro do 1º arco, centro do 2º arco, largura.',slotc:'Ranhura pelo centro: centro, centro de uma ponta, largura.',slota:'Ranhura em arco: início, fim e um ponto do arco central; depois a largura.',
  circle:'Círculo: centro e um ponto do raio.',circlep:'Círculo perimetral: três pontos da circunferência.',
  arcc:'Arco por centro: centro, início e fim (anti-horário).',arct:'Arco tangente: clique a ponta de uma linha ou arco e depois o fim.',arc3:'Arco de 3 pontos: início, fim e um ponto do arco.',
  point:'Ponto: clique para posicionar.',sfillet:'Filete: clique no canto (ponto comum a duas entidades). Raio no painel.',schamfer:'Chanfro: clique no canto. Distância no painel.',
  construct:'Geometria de construção: clique entidades para alternar construção.',trim:'Aparar inteligente: arraste um traço sobre os trechos a remover (clique simples apara o trecho clicado).',trimn:'Aparar até o mais próximo: clique no trecho a remover.',extend:'Estender: clique perto da ponta a estender.',
  soffset:'Offset: selecione as entidades, informe a distância e clique Aplicar.',smirror:'Espelhar: selecione as entidades. Modo Linha: clique na linha de espelho; Horizontal/Vertical/Ponto: clique o ponto, ou escolha Origem/Centro e clique Aplicar.',
  slpattern:'Padrão linear: selecione as entidades (clique), ajuste as direções no painel; na prévia, clique na marca de uma instância para pulá-la; Aplicar.',scpattern:'Padrão circular: selecione as entidades e clique no centro.',
  move:'Mover: selecione as entidades, clique o ponto base e o destino.',copy:'Copiar: selecione, clique o ponto base e o destino.',rotate:'Girar: selecione e clique o centro; ângulo no painel.',scale:'Escalar: selecione e clique o centro; fator no painel.',stretch:'Esticar: selecione, clique o ponto base e o destino.',
  split:'Dividir: clique na entidade onde dividir.',insnode:'Inserir nó: clique na entidade.',delnode:'Excluir nó: clique no ponto.',l2a:'Linha em arco: clique na linha.',
  sfitarc:'Converter em arco: selecione os segmentos encadeados (botão direito › Selecionar cadeia tangente; Alt + duplo clique), informe o desvio máximo e clique Aplicar.',
  sreduce:'Reduzir nós: selecione as linhas encadeadas (nenhuma = peça toda), escolha o modo e clique Aplicar.',a2l:'Arco em linha: clique no arco.',
  dim:'Cota inteligente: clique uma ou duas entidades e depois onde pôr o texto. Se a geometria já estiver definida, a cota pode entrar como acionada.',
  hdim:'Cota horizontal: clique dois pontos (ou uma linha) e depois a posição.',vdim:'Cota vertical: clique dois pontos (ou uma linha) e depois a posição.',arcdim:'Cota de comprimento de arco: clique o arco e depois a posição.',
  spline:'Spline: clique os pontos; Enter, duplo clique ou botão direito termina; clique no 1º ponto fecha; Esc cancela.',spl2l:'Spline em linhas: clique na spline.',
  measure:'Medir: selecione uma ou duas entidades.',pan:'Mão: arraste para mover a vista.',node:'Ferramenta Nó: arraste nós livres; duplo clique numa linha/arco insere nó; Del exclui o nó selecionado.',zoomarea:'Zoom por área: arraste um retângulo.'
};
const IDLE='Selecione entidades ou cotas. Duplo clique numa cota abre Modificar: digite um número ou “=” e uma equação.';
const TOOLPM={sfillet:[['r','Raio','mm']],schamfer:[['cd','Distância','mm']],soffset:[['off','Distância (+ fora, − dentro)','mm']],sfitarc:[['ftol','Desvio máximo','mm']],sreduce:[],
  slpattern:[],scpattern:[['cn','Quantidade','un'],['ang','Ângulo total','graus']],
  rotate:[['rot','Ângulo','graus']],scale:[['k','Fator','×']],copy:[],move:[],stretch:[],smirror:[]};
const APPLY=['soffset','slpattern','sfitarc','sreduce'];   // ferramentas de seleção que terminam com o botão Aplicar
const NOREP=new Set(['select','pan','zoomarea','node','measure']);   // não entram no Repetir
const SELTOOLS=['sfitarc','sreduce','soffset','smirror','slpattern','scpattern','move','copy','rotate','scale','stretch'];

/* ---------- esqueleto da tela ---------- */
function skeleton(){return `<div id="pe" class="pe-app">
 <div class="pe-menubar">
  <div class="pe-brand"><i></i>Editor de Peças</div>
  <nav class="pe-menus" data-r="menus">${MENUS.map(([n],i)=>`<button type="button" data-menu="${i}" aria-haspopup="menu">${esc(n)}</button>`).join('')}</nav>
  <div class="pe-qa" data-r="qa">${[['save','Salvar'],['undo','Desfazer'],['redo','Refazer'],['rebuild','Reconstruir'],['eq','Equações'],['options','Configurações']].map(([c,t])=>(t+=keyOf(c)?` (${keyOf(c)})`:'',`<button type="button" data-cmd="${c}" title="${t}" aria-label="${t}">${ic(CMD[c][1],17)}</button>`)).join('')}</div>
  <div class="pe-doctitle" data-r="title"></div>
  <label class="pe-srch">${ic('search',14)}<input data-r="srch" placeholder="Pesquisar comandos" aria-label="Pesquisar comandos" autocomplete="off" spellcheck="false"></label>
  <button type="button" class="pe-closeb" data-cmd="close">Fechar editor</button>
 </div>
 <div class="pe-cmd"><div class="pe-ribbon" data-r="ribbon"></div><div class="pe-tabs" data-r="tabs" role="tablist"></div></div>
 <div class="pe-main" data-r="main">
  <aside class="pe-side"><div class="pe-ptabs" data-r="ptabs" role="tablist"></div><div class="pe-pbody" data-r="pbody"></div></aside>
  <section class="pe-gfx" data-r="gfx">
   <div class="pe-toast" data-r="toast" hidden role="status" aria-live="polite"></div>
   <svg class="pe-cv" data-r="cv" xmlns="http://www.w3.org/2000/svg" preserveAspectRatio="none"></svg>
   <div class="pe-rul pe-rulx" data-r="rulx" data-rul="h" title="Régua (mm): arraste para baixo para criar uma guia horizontal"></div><div class="pe-rul pe-ruly" data-r="ruly" data-rul="v" title="Régua (mm): arraste para a direita para criar uma guia vertical"></div><div class="pe-rulc" aria-hidden="true">mm</div>
   <div class="pe-crumb" data-r="crumb"></div>
   <button type="button" class="pe-dynchip" data-r="dyn" data-cmd="dynmirror" title="Desligar o espelho dinâmico" hidden></button>
   <div class="pe-hud" data-r="hud"></div>
   <div class="pe-corner">
    <button type="button" data-cmd="exit" title="Sair do esboço (salvar)" aria-label="Sair do esboço (salvar)"><svg class="pe-ic" viewBox="0 0 24 24"><rect class="k" x="3" y="6" width="12" height="13"/><path class="g" d="M11 12l4 4 7-9"/></svg></button>
    <button type="button" data-cmd="discard" title="Descartar alterações do esboço" aria-label="Descartar alterações do esboço">${ic('xx')}</button>
   </div>
   <svg class="pe-triad" width="54" height="54" viewBox="0 0 54 54" aria-hidden="true"><path class="tx" d="M10 44H44"/><path class="tfx" d="M44 44l-6-3v6z"/><path class="ty" d="M10 44V10"/><path class="tfy" d="M10 10l-3 6h6z"/><text class="tfx" x="46" y="40" font-size="10">X</text><text class="tfy" x="14" y="12" font-size="10">Y</text></svg>
   <div class="pe-ctx" data-r="ctx" hidden></div>
   <div class="pe-modify" data-r="modify" hidden>
    <div class="pe-mod-h" data-r="modHead">${ic('dim',14)}Modificar<span class="pe-sp"></span><button type="button" data-r="modClose" title="Fechar (restaura)" aria-label="Fechar (restaura)">✕</button></div>
    <div class="pe-mod-in"><span class="pe-sig" data-r="modSig"></span><input data-r="modIn" spellcheck="false" autocomplete="off" aria-label="Valor ou equação da cota" maxlength="241"><span class="pe-spin"><button type="button" data-r="spinUp" title="Aumentar (seta ↑ ou roda do mouse)" aria-label="Aumentar">▲</button><button type="button" data-r="spinDn" title="Diminuir (seta ↓)" aria-label="Diminuir">▼</button></span><span class="pe-note" data-r="modUnit">mm</span></div>
    <div class="pe-mod-btns">
     <button type="button" data-r="modOk" title="Salvar o valor atual e sair (Enter)" aria-label="OK">${ic('okk')}</button>
     <button type="button" data-r="modCancel" title="Restaurar valor e sair (Esc)" aria-label="Cancelar">${ic('xx')}</button>
     <button type="button" data-r="modRebuild" title="Reconstruir com o valor atual" aria-label="Reconstruir">${ic('rebuild')}</button>
     <button type="button" data-r="modEq" title="Abrir equações" aria-label="Equações">${ic('eq')}</button>
     <button type="button" data-r="modRef" title="Cota acionada (referência): só mede, não dirige" aria-label="Cota acionada"><svg class="pe-ic" viewBox="0 0 24 24"><path class="k" d="M4 13h16"/><text x="5" y="10" style="font-size:8px">( )</text></svg></button>
    </div>
    <div class="pe-mod-name"><input data-r="modName" spellcheck="false" aria-label="Nome da cota" title="Renomear a cota" maxlength="60"><span data-r="modFeat"></span><span class="pe-sp"></span><span data-r="modVal"></span></div>
    <div class="pe-mod-msg" data-r="modMsg" role="status"></div>
   </div>
   <div class="pe-ask" data-r="ask" hidden role="dialog" aria-modal="true" aria-labelledby="pe-ask-t">
    <div class="pe-dlg-title" id="pe-ask-t" data-r="askTitle"></div>
    <div class="pe-bd"><div data-r="askTxt"></div><div data-r="askOpts"></div><div class="pe-btnrow" data-r="askBtns"></div></div>
   </div>
   <div class="pe-modal" data-r="eqModal" hidden>
    <div class="pe-dlg" role="dialog" aria-modal="true" aria-label="Equações, variáveis globais e cotas">
     <div class="pe-dlg-title">${ic('eq')}Equações, variáveis globais e cotas<span class="pe-sp"></span><button type="button" data-r="eqX" title="Fechar sem aplicar" aria-label="Fechar sem aplicar">✕</button></div>
     <div class="pe-dlg-bar">
      <button type="button" class="pe-vb" data-view="eq" aria-pressed="true">${ic('eq',15)}Vista de equações</button>
      <button type="button" class="pe-vb" data-view="dims" aria-pressed="false">${ic('dim',15)}Vista de cotas</button>
      <button type="button" class="pe-vb" data-view="ord" aria-pressed="false"><svg class="pe-ic" viewBox="0 0 24 24" style="width:15px;height:15px"><path class="k" d="M9 6h11M9 12h11M9 18h11"/><text x="2" y="9" style="font-size:7px">1</text><text x="2" y="15" style="font-size:7px">2</text><text x="2" y="21" style="font-size:7px">3</text></svg>Vista ordenada</button>
      <span class="pe-sp"></span><input type="search" data-r="eqFilter" placeholder="Filtrar por nome" aria-label="Filtrar por nome">
     </div>
     <div class="pe-tblw"><table class="pe-eq" data-r="eqTable"></table></div>
     <div class="pe-dlg-foot">
      <label class="pe-chk"><input type="checkbox" data-r="autoRb" checked>Reconstrução automática</label>
      <label class="pe-chk">Unidade angular <select data-r="angU"><option value="deg">Graus</option><option value="rad">Radianos</option></select></label>
      <span class="pe-note" data-r="eqStat"></span><span class="pe-sp"></span>
      <button type="button" class="pe-btn pe-pri" data-r="eqOk">OK</button><button type="button" class="pe-btn" data-r="eqCancel">Cancelar</button>
     </div>
    </div>
   </div>
  </section>
  <aside class="pe-side pe-right" data-r="right"></aside>
 </div>
 <div class="pe-status">
  <div class="pe-prompt" data-r="prompt"></div>
  <div class="pe-xy" data-r="xy"><span>X 0 mm</span><span>Y 0 mm</span></div>
  <button type="button" class="pe-stchip" data-r="stchip" title="Abrir Reparar esboço"></button>
  <div data-r="editing"></div>
  <button type="button" class="pe-units" data-r="units" title="Unidades">MMGS ▾</button>
 </div>
</div>`}

/* ---------- vista (viewBox em coordenadas SVG: x, -y) ---------- */
function cvSize(){const c=ST.R.cv,r=c.getBoundingClientRect();return{l:r.left,t:r.top,w:r.width||c.clientWidth||1000,h:r.height||c.clientHeight||600}}
function toModel(cx,cy){const s=cvSize(),vb=ST.vb;return[vb.x+(cx-s.l)/s.w*vb.w,-(vb.y+(cy-s.t)/s.h*vb.h)]}
function toScreen(x,y){const s=cvSize(),vb=ST.vb;return[(x-vb.x)/vb.w*s.w,(-y-vb.y)/vb.h*s.h]}
const pxmm=()=>ST.vb?ST.vb.w/cvSize().w:1;
function bounds(ids){let x0=Infinity,y0=Infinity,x1=-Infinity,y1=-Infinity;const add=(x,y)=>{if(!Number.isFinite(x)||!Number.isFinite(y))return;x0=Math.min(x0,x);y0=Math.min(y0,y);x1=Math.max(x1,x);y1=Math.max(y1,y)};
  for(const e of ST.sk.ents){if(ids&&!ids.has(e.id))continue;
    if(e.t==='pt')add(+e.x,+e.y);else if(e.t==='circle'){const c=pos(e.c);if(c){add(c[0]-e.r,c[1]-e.r);add(c[0]+e.r,c[1]+e.r)}}
    else if(ids)entPts(e).forEach(p=>{const q=pos(p);if(q)add(q[0],q[1])})}
  if(!ids&&ST.out)for(const r of ST.out.rings)for(const p of r)add(+p[0],+p[1]);
  return x0===Infinity?null:{x0,y0,x1,y1}}
function setView(b,pad=0.12){const s=cvSize();let w=Math.max(b.x1-b.x0,10),h=Math.max(b.y1-b.y0,10);const px=w*pad+20,py=h*pad+20;
  let vb={x:b.x0-px,y:-(b.y1+py),w:w+2*px,h:h+2*py};const ar=s.w/s.h;
  if(vb.w/vb.h<ar){const nw=vb.h*ar;vb.x-=(nw-vb.w)/2;vb.w=nw}else{const nh=vb.w/ar;vb.y-=(nh-vb.h)/2;vb.h=nh}ST.vb=vb;ST.cvs=[s.w,s.h]}
function fit(){setView(bounds()||{x0:0,y0:0,x1:300,y1:200})}
function zoomBy(f,cx,cy){const vb=ST.vb,s=cvSize(),fx=cx==null?.5:(cx-s.l)/s.w,fy=cy==null?.5:(cy-s.t)/s.h,nw=vb.w*f,nh=vb.h*f;if(nw<0.5||nw>2e5)return;vb.x+=(vb.w-nw)*fx;vb.y+=(vb.h-nh)*fy;vb.w=nw;vb.h=nh;render()}
function zoomSel(){const ids=new Set();for(const id of ST.sel){const e=ent(id);if(e){ids.add(id);entPts(e).forEach(p=>ids.add(p))}}const b=ids.size&&bounds(ids);if(!b)return toast('Selecione entidades para o zoom.');setView(b,.4);render()}

/* ---------- desenho do canvas ---------- */
const Yf=y=>-y;
const polyD=(q,cl)=>q&&q.length?'M'+q.map(p=>`${+p[0]} ${-p[1]}`).join('L')+(cl?'Z':''):'';
function entD(e,P=pos,sk=ST.sk){
  if(e.t==='spline'){try{const s=G.shape(sk,null,e.id);return polyD(s.pts,s.closed)}catch(x){return ''}}
  if(e.t==='line'){const a=P(e.a),b=P(e.b);if(!a||!b)return '';return `M${a[0]} ${Yf(a[1])}L${b[0]} ${Yf(b[1])}`}
  if(P!==pos&&e.t==='arc'){const c=P(e.c),a=P(e.a),b=P(e.b);if(!c||!a||!b)return '';const r=V.dist(c,a),sw=ccw(angOf(V.sub(a,c)),angOf(V.sub(b,c)));return `M${a[0]} ${-a[1]}A${r} ${r} 0 ${sw>Math.PI?1:0} 0 ${b[0]} ${-b[1]}`}
  if(e.t==='circle'){const c=P(e.c),r=+e.r;if(!c)return '';return `M${c[0]+r} ${Yf(c[1])}A${r} ${r} 0 1 0 ${c[0]-r} ${Yf(c[1])}A${r} ${r} 0 1 0 ${c[0]+r} ${Yf(c[1])}`}
  if(e.t==='arc'){const g=arcG(e);return `M${g.a[0]} ${Yf(g.a[1])}A${g.r} ${g.r} 0 ${g.sw>Math.PI?1:0} 0 ${g.b[0]} ${Yf(g.b[1])}`}
  return ''}
const ringD=r=>Array.isArray(r)&&r.length?'M'+r.map(p=>`${+p[0]} ${-p[1]}`).join('L')+'Z':'';
function badEnts(){const b=new Set(),s=ST.sol;if(!s)return b;
  for(const c of ST.sk.cons)if(s.cc.has(c.id)||s.rc.has(c.id))(c.e||[]).forEach(x=>b.add(x));
  for(const d of ST.sk.dims)if(s.cd.has(d.id)||s.rd.has(d.id))(d.e||[]).forEach(x=>b.add(x));return b}
function isFree(e){const s=ST.sol;if(!s||!ST.ready)return true;return s.free.has(e.id)||entPts(e).some(p=>s.free.has(p))}
function entColor(e,bad){if(bad.has(e.id)||entPts(e).some(p=>bad.has(p))&&e.t!=='pt')return 'var(--pe-over)';if(e.pq)return 'var(--pe-pq)';return isFree(e)?'var(--pe-under)':'var(--pe-full)'}
function usedPts(){const u=new Set();for(const e of ST.sk.ents)entPts(e).forEach(p=>u.add(p));return u}
function gridSVG(k){const vb=ST.vb;let g=ST.grid||10;while(g/k<8)g*=5;let s='';const x0=Math.floor(vb.x/g)*g,y0=Math.floor(vb.y/g)*g;
  for(let x=x0,n=0;x<=vb.x+vb.w&&n<400;x+=g,n++)s+=`M${x} ${vb.y}V${vb.y+vb.h}`;for(let y=y0,n=0;y<=vb.y+vb.h&&n<400;y+=g,n++)s+=`M${vb.x} ${y}H${vb.x+vb.w}`;
  return `<path class="pe-grid" d="${s}"/>`}
function dimText(x){
  const d=x.src==='dim'?x.d:null,v=x.driven?ST.meas[x.key]:(Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key]);
  let t;if(ST.showNames)t=x.short;else if(d&&d.t==='radius')t='R'+fmt(v);else if(d&&d.t==='diameter')t='Ø'+fmt(v);
  else if(x.unit==='deg'||x.du==='deg')t=fmt(v)+'°';else if(x.unit==='un')t=fmt(v,0)+' ×';else t=fmt(v);
  if(x.driven)t='('+t+')';return{sig:!isLit(x.expr)&&!x.driven,txt:t}}
function dimGeom(d){
  const at=Array.isArray(d.at)&&Number.isFinite(+d.at[0])&&Number.isFinite(+d.at[1])?[+d.at[0],+d.at[1]]:null;
  const e0=ent((d.e||[])[0]),e1=(d.e||[])[1]!=null?ent(d.e[1]):null;
  if(!e0||!entOk(e0)||(d.e[1]!=null&&(!e1||!entOk(e1))))return null;
  const aligned=(p1,p2)=>{const n=V.unit(V.perp(V.sub(p2,p1)));const off=at?V.dot(V.sub(at,p1),n):25;return{kind:'lin',p1,p2,a:V.add(p1,V.mul(n,off)),b:V.add(p2,V.mul(n,off))}};
  const proj=(p,l)=>{const a=pos(l.a),u=V.unit(lineDir(l));return V.add(a,V.mul(u,V.dot(V.sub(p,a),u)))};
  switch(d.t){
    case 'hdist':case 'vdist':{let p1,p2;if(!e1&&e0.t==='line'){p1=pos(e0.a);p2=pos(e0.b)}else{p1=refPt(e0.id);p2=refPt(e1.id)}
      if(!p1||!p2)return null;const A=at||[Math.max(p1[0],p2[0])+25,Math.max(p1[1],p2[1])+25];
      return d.t==='hdist'?{kind:'lin',p1,p2,a:[p1[0],A[1]],b:[p2[0],A[1]]}:{kind:'lin',p1,p2,a:[A[0],p1[1]],b:[A[0],p2[1]]}}
    case 'len':return e0.t==='line'?aligned(pos(e0.a),pos(e0.b)):null;
    case 'dist':{if(!e1)return e0.t==='line'?aligned(pos(e0.a),pos(e0.b)):null;
      if(e0.t==='line'&&e1.t==='line'){const p=pos(e1.a);return aligned(p,proj(p,e0))}
      if(e0.t==='line'){const p=refPt(e1.id);return aligned(p,proj(p,e0))}if(e1.t==='line'){const p=refPt(e0.id);return aligned(p,proj(p,e1))}
      return aligned(refPt(e0.id),refPt(e1.id))}
    case 'slotlen':{if(!e1)return null;const c0=pos(e0.c),c1=pos(e1.c);const r0=e0.t==='circle'?+e0.r:arcG(e0).r,r1=e1.t==='circle'?+e1.r:arcG(e1).r;const u=V.unit(V.sub(c1,c0));
      return aligned(V.sub(c0,V.mul(u,r0)),V.add(c1,V.mul(u,r1)))}
    case 'radius':case 'diameter':case 'arclen':case 'arcangle':{const c=pos(e0.c);if(!c)return null;const r=e0.t==='circle'?+e0.r:arcG(e0).r;
      let dir;if(at&&V.dist(at,c)>1e-6)dir=V.unit(V.sub(at,c));else{const m=entMid(e0);dir=V.unit(V.sub(m,c))}
      const from=d.t==='arclen'||d.t==='arcangle'?entMid(e0):V.add(c,V.mul(dir,r));return{kind:'lead',from,to:at||V.add(from,V.mul(dir,30))}}
    case 'angle':{if(!e1||e0.t!=='line'||e1.t!=='line')return null;const a1=pos(e0.a),u=lineDir(e0),a2=pos(e1.a),w=lineDir(e1),den=V.cross(u,w);
      if(Math.abs(den)<1e-9)return{kind:'lead',from:entMid(e0),to:at||V.add(entMid(e0),[20,20])};
      const t=V.cross(V.sub(a2,a1),w)/den,v=V.add(a1,V.mul(u,t));
      const far=l=>{const p=pos(l.a),q=pos(l.b);return V.unit(V.sub(V.dist(p,v)>V.dist(q,v)?p:q,v))};
      return{kind:'ang',v,R:at?Math.max(V.dist(at,v),5):40,u1:far(e0),u2:far(e1),at}}
  }return null}
function dimSVG(x,k){
  const d=x.d,sp=dimGeom(d);if(!sp)return '';
  const fs=12.5*k,ah=7*k,gap=2.5*k,ov=5*k,err=!!derr(x.key)&&!x.driven||ST.sol&&(ST.sol.cd.has(d.id)||ST.sol.rd.has(d.id));
  const cls=['pe-dimg',err?'pe-red':'',x.driven?'pe-drv':'',ST.selDim===x.key?'pe-dsel':'',ST.modKey===x.key?'pe-act':''].join(' ');
  const t=dimText(x),label=`${t.sig?'<tspan class="pe-sigt">Σ </tspan>':''}${esc(t.txt)}`,tw=(t.txt.length+(t.sig?2:0))*fs*0.56+6*k;
  const P=q=>[q[0],-q[1]];let body='';
  const arr=(tp,dx,dy)=>`M${tp[0]} ${tp[1]}L${tp[0]+dx*ah-dy*ah/3.2} ${tp[1]+dy*ah+dx*ah/3.2}L${tp[0]+dx*ah+dy*ah/3.2} ${tp[1]+dy*ah-dx*ah/3.2}Z`;
  if(sp.kind==='lin'){
    const A=P(sp.a),B=P(sp.b),P1=P(sp.p1),P2=P(sp.p2);
    const ext=(f,to)=>{const dx=to[0]-f[0],dy=to[1]-f[1],l=Math.hypot(dx,dy);if(l<gap*2)return '';const ux=dx/l,uy=dy/l;return `M${f[0]+ux*gap} ${f[1]+uy*gap}L${to[0]+ux*ov} ${to[1]+uy*ov}`};
    const dl=Math.hypot(B[0]-A[0],B[1]-A[1])||1,ux=(B[0]-A[0])/dl,uy=(B[1]-A[1])/dl;
    let ang=Math.atan2(uy,ux)*180/Math.PI;if(ang>90)ang-=180;if(ang<=-90)ang+=180;
    const M=[(A[0]+B[0])/2,(A[1]+B[1])/2];ST.anch[x.key]=M;
    body=`<path class="pe-hit" d="M${A[0]} ${A[1]}L${B[0]} ${B[1]}"/><path class="pe-dl" d="${ext(P1,A)}${ext(P2,B)}M${A[0]} ${A[1]}L${B[0]} ${B[1]}"/><path class="pe-ah" d="${arr(A,ux,uy)}${arr(B,-ux,-uy)}"/>
      <g transform="translate(${M[0]} ${M[1]}) rotate(${ang})"><rect class="pe-bg" x="${-tw/2}" y="${-fs*1.25}" width="${tw}" height="${fs*1.35}" rx="${2*k}"/><text class="pe-dt" x="0" y="${-4*k}" font-size="${fs}" text-anchor="middle">${label}</text></g>`;
  }else if(sp.kind==='ang'){
    const a0=angOf(sp.u1),a1=angOf(sp.u2);let s0=a0,sw=ccw(a0,a1);if(sw>Math.PI){s0=a1;sw=ccw(a1,a0)}
    const pt=a=>P(V.add(sp.v,[sp.R*Math.cos(a),sp.R*Math.sin(a)])),A=pt(s0),B=pt(s0+sw),Mm=sp.at?P(sp.at):pt(s0+sw/2);ST.anch[x.key]=Mm;
    body=`<path class="pe-hit" d="M${A[0]} ${A[1]}A${sp.R} ${sp.R} 0 0 0 ${B[0]} ${B[1]}"/><path class="pe-dl" d="M${A[0]} ${A[1]}A${sp.R} ${sp.R} 0 0 0 ${B[0]} ${B[1]}"/>
      <rect class="pe-bg" x="${Mm[0]-tw/2}" y="${Mm[1]-fs*1.25}" width="${tw}" height="${fs*1.35}" rx="${2*k}"/><text class="pe-dt" x="${Mm[0]}" y="${Mm[1]-4*k}" font-size="${fs}" text-anchor="middle">${label}</text>`;
  }else{
    const F=P(sp.from),Q=P(sp.to),E2=[Q[0]+tw+4*k,Q[1]];
    const dx=F[0]-Q[0],dy=F[1]-Q[1],l=Math.hypot(dx,dy)||1,ux=-dx/l,uy=-dy/l;ST.anch[x.key]=[Q[0]+tw/2,Q[1]];
    body=`<path class="pe-hit" d="M${F[0]} ${F[1]}L${Q[0]} ${Q[1]}H${E2[0]}"/><path class="pe-dl" d="M${F[0]} ${F[1]}L${Q[0]} ${Q[1]}H${E2[0]}"/>
      <path class="pe-ah" d="M${F[0]} ${F[1]}L${F[0]+ux*ah-uy*ah/3.2} ${F[1]+uy*ah+ux*ah/3.2}L${F[0]+ux*ah+uy*ah/3.2} ${F[1]+uy*ah-ux*ah/3.2}Z"/>
      <rect class="pe-bg" x="${Q[0]+2*k}" y="${Q[1]-fs*1.25}" width="${tw}" height="${fs*1.35}" rx="${2*k}"/><text class="pe-dt" x="${Q[0]+4*k}" y="${Q[1]-4*k}" font-size="${fs}">${label}</text>`;
  }
  return `<g class="${cls}" data-dim="${esc(x.key)}">${body}</g>`}
/* recursos: marca na posição e os parâmetros (clicáveis como cotas) */
function featAnnSVG(k){let s='';const fs=11*k;
  for(const f of ST.sk.feats){if(f.on===false)continue;const def=FEAT[f.t];if(!def)continue;const at=featAt(f);
    if(!at)continue;const X=at[0],Yy=-at[1],sel=ST.sel.has(f.id);
    s+=`<g class="pe-fmark${sel?' pe-fsel':''}" data-feat="${esc(f.id)}"><path class="pe-dl" d="M${X-6*k} ${Yy}h${12*k}M${X} ${Yy-6*k}v${12*k}"/><text class="pe-ft" x="${X+8*k}" y="${Yy-6*k}" font-size="${fs}">${esc(f.name)}</text></g>`;
    (ST.dl||[]).filter(x=>x.src==='feat'&&x.f===f).forEach((x,i)=>{const t=dimText(x),lbl=`${t.sig?'<tspan class="pe-sigt">Σ </tspan>':''}${esc(x.short)} ${esc(x.label)}: ${esc(t.txt)}`;
      const ty=Yy+(i+1)*fs*1.35,tw=(x.short.length+x.label.length+t.txt.length+(t.sig?4:2))*fs*0.55;ST.anch[x.key]=[X+8*k+tw/2,ty];
      const err=!!derr(x.key);s+=`<g class="pe-dimg pe-fann${err?' pe-red':''}${ST.selDim===x.key?' pe-dsel':''}${ST.modKey===x.key?' pe-act':''}" data-dim="${esc(x.key)}"><rect class="pe-bg" x="${X+6*k}" y="${ty-fs*1.05}" width="${tw}" height="${fs*1.3}" rx="${2*k}"/><text class="pe-dt" x="${X+8*k}" y="${ty}" font-size="${fs}">${lbl}</text></g>`})}
  return s}
/* posição do recurso: os parâmetros de posição (espelho em H/V/ponto: ax, ay) ou o meio da 1ª entidade de referência */
const fpos=f=>FEAT[f.t].pos||(f.t==='mirror'&&dv(`f:${f.id}:am`)>0?['ax','ay']:null);
function featAt(f){const P=fpos(f);if(P){const x=dv(`f:${f.id}:${P[0]}`),y=dv(`f:${f.id}:${P[1]}`);if(Number.isFinite(x)&&Number.isFinite(y))return[x,y]}
  const e=(f.ref||[]).map(id=>ent(id)).find(Boolean);return e?entMid(e):null}
/* espelho dinâmico ligado: eixo tracejado na tela inteira */
function dynSVG(){const D=ST.dyn,vb=ST.vb;if(!D)return '';const l=D.axis&&ent(D.axis);let d='';
  if(l&&l.t==='line'&&entOk(l)){const a=pos(l.a),u=V.unit(lineDir(l)),L=(vb.w+vb.h)*2;d=`M${a[0]-u[0]*L} ${-(a[1]-u[1]*L)}L${a[0]+u[0]*L} ${-(a[1]+u[1]*L)}`}
  else if(D.mode==='h')d=`M${vb.x} ${-D.at[1]}H${vb.x+vb.w}`;else if(D.mode==='v')d=`M${D.at[0]} ${vb.y}V${vb.y+vb.h}`;
  return d?`<path class="pe-dynax" d="${d}"/>`:''}
function consSVG(k){let s='';const cnt=new Map(),sz=14*k;
  for(const c of ST.sk.cons){const ids=(c.e||[]).filter(id=>ent(id));if(!ids.length)continue;
    const anchor=ids.map(id=>ent(id)).find(e=>e.t!=='pt')||ent(ids[0]);const m=entMid(anchor);if(!m)continue;
    const n=cnt.get(anchor.id)||0;cnt.set(anchor.id,n+1);const X=m[0]+8*k+n*(sz+2*k),YY=-m[1]+6*k;
    const bad=ST.sol&&(ST.sol.cc.has(c.id)||ST.sol.rc.has(c.id));
    s+=`<g class="pe-mk${bad?' pe-bad':''}${ST.selCons===c.id?' pe-msel':''}" data-con="${esc(c.id)}"><title>${esc(RN[c.t]||c.t)} ${esc(c.id)}</title><rect x="${X}" y="${YY}" width="${sz}" height="${sz}"/><g class="pe-ic" transform="translate(${X+sz*.1} ${YY+sz*.1}) scale(${sz*.8/24})">${I[RI[c.t]]||''}</g></g>`}
  return s}
function render(){
  if(!ST.open)return;const cv=ST.R.cv;if(!ST.vb)fit();
  const k=pxmm(),bad=badEnts();let s='';ST.anch={};
  if(ST.showGrid)s+=gridSVG(k);
  const fx=ST.out;
  if(fx){s+=`<path class="pe-fx" d="${fx.rings.map(ringD).join('')}"/>`;for(const p of fx.pk)if(p&&p.r)s+=`<path class="pe-pk" d="${ringD(p.r)}"><title>${p.k==='furo'?'Furo cego':'Rebaixo'} ${fmt(+p.d)} mm</title></path>`}
  for(const e of ST.sk.ents){if(e.t==='pt'||!entOk(e))continue;const d=entD(e);
    s+=`<g data-ent="${esc(e.id)}"><path class="pe-hit" d="${d}"/><path class="pe-ent${e.aux?' pe-aux':''}${e.pq?' pe-pq':''}${ST.sel.has(e.id)?' pe-sel':''}" d="${d}" style="stroke:${entColor(e,bad)}">${e.pq?'<title>Pique</title>':''}</path></g>`}
  const used=usedPts();
  for(const e of ST.sk.ents){if(e.t!=='pt'||!entOk(e))continue;const lone=!used.has(e.id),x=+e.x,y=-e.y;
    s+=`<g data-ent="${esc(e.id)}"><circle class="pe-hitf" cx="${x}" cy="${y}" r="${6*k}"/><circle class="pe-vx${ST.sel.has(e.id)?' pe-sel':''}" cx="${x}" cy="${y}" r="${(lone?3.4:2.4)*k}" fill="${entColor(e,bad)}"/></g>`}
  const o=34*k;s+=`<path class="pe-ori" d="M0 0H${o}M0 0V${-o}"/><path class="pe-orif" d="M${o} 0l${-6*k} ${-3*k}v${6*k}zM0 ${-o}l${-3*k} ${6*k}h${6*k}z"/>`;
  for(const g of ST.sk.guides||[]){const vb=ST.vb,d=g.o==='h'?`M${vb.x} ${-g.at}H${vb.x+vb.w}`:`M${g.at} ${vb.y}V${vb.y+vb.h}`;
    s+=`<g data-guide="${esc(g.id)}"><path class="pe-hit" d="${d}"/><path class="pe-guide" d="${d}"/></g>`}
  if(ST.gdrag&&ST.gdrag.isNew){const vb=ST.vb,g=ST.gdrag;s+=`<path class="pe-guide" d="${g.o==='h'?`M${vb.x} ${-g.at}H${vb.x+vb.w}`:`M${g.at} ${vb.y}V${vb.y+vb.h}`}"/>`}
  if(ST.showRel)s+=consSVG(k);
  if(ST.showDim){s+=(ST.dl||[]).filter(x=>x.src==='dim').map(x=>dimSVG(x,k)).join('');s+=featAnnSVG(k)}
  s+=dynSVG();s+=previewSVG(k);s+=instSVG(k);s+=handlesSVG(k);
  if(ST.box){const a=ST.box.a,b=ST.box.b;s+=`<rect class="pe-box" x="${Math.min(a[0],b[0])}" y="${-Math.max(a[1],b[1])}" width="${Math.abs(a[0]-b[0])}" height="${Math.abs(a[1]-b[1])}"/>`}
  for(const m of ST.marks||[])s+=`<circle class="pe-errmk" cx="${m[0]}" cy="${-m[1]}" r="${7*k}"><title>${esc(m[2])}</title></circle>`;
  const vb=ST.vb;cv.setAttribute('viewBox',`${vb.x} ${vb.y} ${vb.w} ${vb.h}`);cv.innerHTML=s;placeOverlays();renderRulers();
  const dc=ST.R.dyn;if(dc){dc.hidden=!ST.dyn;dc.textContent=ST.dyn?`Espelho dinâmico ligado · ${ST.dyn.label} ✕`:''}
}

/* ---------- ferramentas de desenho ---------- */
const SHAPE={line:2,cline:2,midline:2,rect:2,rectc:2,rect3:3,parallelogram:3,slot:3,slotc:3,slota:4,circle:2,circlep:3,arcc:3,arct:2,arc3:3,point:1};
const DRAW={parallelogram:'para',circlep:'circle3',arcc:'arc',slota:'slotarc',midline:'linemid'};
/* argumentos de ops.draw (sketch.js): ponto já existente (snap) vai pelo id, o resto por coordenada */
function drawArgs(t,clicks){const P=clicks.map(c=>c.id&&ent(c.id)&&ent(c.id).t==='pt'?c.id:c.p);
  return{shape:DRAW[t]||t,pts:P,...(t==='arct'&&ST.draw.tan?{tan:ST.draw.tan}:{}),...(t==='spline'?{closed:!!ST.draw.closed}:{})}}
function tangentAt(sn){if(!sn.id||!ent(sn.id)||ent(sn.id).t!=='pt')return null;
  const l=ST.sk.ents.find(e=>(e.t==='line'||e.t==='arc')&&!e.aux&&(e.a===sn.id||e.b===sn.id));return l?l.id:null}
function nid(p){const all=new Set();for(const k of['ents','cons','dims','feats','groups','guides'])for(const x of ST.sk[k])all.add(x.id);
  ST.idn=ST.idn||{};let i=ST.idn[p]||1;while(all.has(p+i))i++;ST.idn[p]=i+1;return p+i}
function commitDraw(t,clicks){settle();
  const f=G.ops&&G.ops.draw;if(typeof f!=='function'){toast('Desenho: ops.draw indisponível no módulo de geometria.');return null}
  let r;try{r=f(ST.sk,drawArgs(t,clicks))}catch(e){r={err:errMsg(e)}}
  if(!r||r.err||!r.sketch){toast(r&&r.err||'Não foi possível desenhar.');return null}
  const n=normSketch(r.sketch);if(n.ents.length>LIM.ents){toast(`Limite de ${LIM.ents} entidades atingido.`);return null}
  const b=snap();ST.sk=n;reindex();const created=(r.created||[]).filter(id=>ent(id)),cs=created.map(id=>ent(id));
  const cpt=q=>cs.find(e=>e.t==='pt'&&V.dist([+e.x,+e.y],q)<1e-6)||ST.sk.ents.find(e=>e.t==='pt'&&V.dist([+e.x,+e.y],q)<1e-6);
  const K=(t,e)=>ST.sk.cons.push({id:nid('k'),t,e});const line=cs.find(e=>e.t==='line');
  for(const c of clicks){const on=c.on&&ent(c.on),p=on&&cpt(c.p);if(!p)continue;
    if(c.kind==='mid'&&on.t==='line')K('midpoint',[p.id,on.id]);else if(c.kind==='near'||c.kind==='tan')K('pointOn',[p.id,on.id])}
  /* relações inferidas (linhas de 2 cliques) */
  if((t==='line'||t==='cline')&&line&&typeof G.infer==='function'){
    try{const own=new Set(created),q=G.infer(ST.sk,null,clicks[0].p,clicks[1].p,{ignore:[...own]}),end=cpt(clicks[1].p);
      for(const x of Array.isArray(q)?q:[]){const tt=x&&x.t,rf=x.id&&ent(x.id)&&!own.has(x.id)?x.id:null;
        if(tt==='horizontal'||tt==='vertical')K(tt,[line.id]);
        else if((tt==='parallel'||tt==='perpendicular'||tt==='tangent')&&rf)K(tt,[line.id,rf]);
        else if(tt==='pointOn'&&rf&&end&&x.end==='b'&&ent(rf).t!=='pt'&&!(clicks[1].id||clicks[1].on))K('pointOn',[end.id,rf])}}catch(e){}}
  reindex();const ret={created,end:cpt(clicks[clicks.length-1].p)};if(ST.dyn)dynApply(created);
  rebuild();commit(b);refresh();return ret}
/* espelho dinâmico (§9.3): o que o ops.draw criou é espelhado no mesmo passo de desfazer. H/V criam o eixo de construção
   no 1º desenho; depois ele é reaproveitado (modo linha), senão cada desenho ganharia um eixo próprio. */
function dynApply(created){const D=ST.dyn,cs=created.filter(id=>ent(id)),cur=cs.filter(id=>ent(id).t!=='pt'),ids=cur.length?cur:cs;if(!ids.length)return;
  const ax=D.axis&&ent(D.axis)&&ent(D.axis).t==='line'?D.axis:null;
  let r;try{r=G.ops.mirror(ST.sk,ax?{ids,mode:'line',axis:ax,copy:true,rel:true}:{ids,mode:D.mode,at:D.at,copy:true,rel:true})}catch(e){r={err:errMsg(e)}}
  if(!r||r.err||!r.sketch){toast('Espelho dinâmico: '+(r&&r.err||'não foi possível espelhar'));return}
  const n=normSketch(r.sketch);if(n.ents.length>LIM.ents){toast(`Espelho dinâmico: limite de ${LIM.ents} entidades.`);return}
  ST.sk=n;reindex();if(!ax&&D.mode!=='point'){const l=ent((r.created||[])[0]);if(l&&l.t==='line')D.axis=l.id}}
function finishSpline(closed){const D=ST.draw;if(D.pts.length<(closed?3:2)){D.pts=[];render();return}ST.draw.closed=closed;const r=commitDraw('spline',D.pts);ST.draw.closed=false;
  if(r){D.pts=[];setPrompt(PROMPT.spline)}render()}
function snapAt(p,tgt){
  const el=tgt&&tgt.entEl,te=el&&ent(el.dataset.ent);
  if(te&&te.t==='pt')return{p:pos(te.id),id:te.id,kind:'end'};
  if(!ST.snapOn)return{p};
  const kinds=Object.keys(ST.snap).filter(k=>ST.snap[k]).map(k=>k==='inter'?'int':k);if(ST.snap.end)kinds.push('near');
  let list=[];try{const from=ST.draw.pts.length?ST.draw.pts[ST.draw.pts.length-1].p:undefined,r=G.snapCandidates(ST.sk,null,p,{r:10*pxmm(),grid:ST.snap.grid?ST.grid:0,kinds,from});list=Array.isArray(r)?r:[]}catch(e){}
  const key=k=>/mid/.test(k)?'mid':/cent/.test(k)?'center':/^int/.test(k)?'inter':/tan/.test(k)?'tan':/grid/.test(k)?'grid':/near/.test(k)?'near':'end';
  const resolve=(kk,id,q)=>{const e=id&&ent(id);if(!e)return{};if(e.t==='pt')return{id};if(kk==='center')return{id:e.c};
    if(kk==='end'){const pid=entPts(e).find(x=>x!==e.c&&pos(x)&&V.dist(pos(x),q)<1e-6);return pid?{id:pid}:{}}return{on:id}};
  let best=null,bd=Infinity;const tol=10*pxmm();
  for(const s of list){const q=Array.isArray(s.p)?s.p:[+s.x,+s.y];if(!Number.isFinite(q[0])||!Number.isFinite(q[1]))continue;
    const kk=key(String(s.kind||'end'));const d=V.dist(q,p);if(kk!=='grid'&&d>tol)continue;
    const sc=d+(kk==='grid'?tol:kk==='near'?tol/2:0);if(sc<bd){bd=sc;best={p:q,kind:kk,...resolve(kk,s.id,q)}}}
  /* guias: projeção na guia (e cruzamento de duas) com prioridade abaixo dos nós */
  if(ST.snap.guide!==false&&(ST.sk.guides||[]).length&&(!best||best.kind==='grid'||best.kind==='near')){const gs=ST.sk.guides,hs=gs.filter(g=>g.o==='h'&&Math.abs(p[1]-g.at)<=tol),vs=gs.filter(g=>g.o==='v'&&Math.abs(p[0]-g.at)<=tol);
    const q=[vs.length?vs[0].at:(best?best.p[0]:p[0]),hs.length?hs[0].at:(best?best.p[1]:p[1])];if(hs.length||vs.length)best={p:q,kind:'guide'}}
  return best||{p}}
function nearPt(p,tgt){const el=tgt&&tgt.entEl,te=el&&ent(el.dataset.ent);if(te&&te.t==='pt')return te.id;
  let best=null,bd=10*pxmm();for(const e of ST.sk.ents)if(e.t==='pt'){const d=V.dist([+e.x,+e.y],p);if(d<bd){bd=d;best=e.id}}return best}
/* hit-test do clique: ponto/nó dentro do raio do círculo de pega (6 px) vence a curva sob o cursor; empate = o desenhado por último (topo do SVG) */
function pickPt(p,id){const e=ent(id);if(!e||e.t==='pt')return id;let best=id,bd=6*pxmm();
  for(const q of ST.sk.ents)if(q.t==='pt'&&entOk(q)){const d=V.dist([+q.x,+q.y],p);if(d<=bd){bd=d;best=q.id}}return best}
function previewSVG(k){
  const t=ST.tool,D=ST.draw,m=ST.mouse;let s='';
  if(ST.stroke&&ST.stroke.pts.length>1)s+=`<path class="pe-stroke" d="M${ST.stroke.pts.map(q=>q[0]+' '+(-q[1])).join('L')}"/>`;
  if(!m)return s;
  if(m.kind)s+=`<rect class="pe-snapmk" x="${m.p[0]-4*k}" y="${-m.p[1]-4*k}" width="${8*k}" height="${8*k}"/>`;
  if(SHAPE[t]&&D.pts.length){const cl=[...D.pts,{p:m.p}];let drawn=false;
    /* prévia = o próprio ops.draw numa cópia (nada é gravado) */
    if(cl.length>=SHAPE[t]&&G.ops&&G.ops.draw){try{const r=G.ops.draw(ST.sk,drawArgs(t,cl));if(r&&!r.err&&r.sketch){const M=new Map(r.sketch.ents.map(e=>[e.id,e])),P=id=>{const e=M.get(id);return e?[+e.x,+e.y]:null};
      for(const id of r.created||[]){const e=M.get(id);if(!e||e.t==='pt')continue;const d=entD(e,P,r.sketch);if(d){drawn=true;s+=`<path class="pe-prev${e.aux?' pe-aux':''}" d="${d}"/>`}}}}catch(e){}}
    if(!drawn){const a=D.pts[D.pts.length-1].p;s+=`<path class="pe-prev pe-aux" d="M${a[0]} ${-a[1]}L${m.p[0]} ${-m.p[1]}"/>`}
    for(const x of ST.inf||[]){if(x==='horizontal')s+=`<path class="pe-inf" d="M${ST.vb.x} ${-m.p[1]}H${ST.vb.x+ST.vb.w}"/>`;if(x==='vertical')s+=`<path class="pe-inf" d="M${m.p[0]} ${ST.vb.y}V${ST.vb.y+ST.vb.h}"/>`}
    (ST.inf||[]).forEach((x,i)=>{if(!RI[x])return;const sz=14*k,X=m.p[0]+12*k+i*(sz+2*k),YY=-m.p[1]+10*k;s+=`<g class="pe-mk pe-infmk"><rect x="${X}" y="${YY}" width="${sz}" height="${sz}"/><g class="pe-ic" transform="translate(${X+sz*.1} ${YY+sz*.1}) scale(${sz*.8/24})">${I[RI[x]]}</g></g>`})}
  if(t==='spline'&&D.pts.length){const n=D.pts.length,close=n>=3&&V.dist(m.p,D.pts[0].p)<8*k,pts=[...D.pts.map(c=>c.id&&ent(c.id)&&ent(c.id).t==='pt'?c.id:c.p),...(close?[]:[m.p])];let d='';
    /* prévia = ops.draw numa cópia + shape (curva tesselada pelo sketch.js) */
    if(pts.length>=2)try{const r=G.ops.draw(ST.sk,{shape:'spline',pts,closed:close});if(r&&!r.err&&r.sketch){const sid=(r.created||[]).find(id=>(r.sketch.ents.find(e=>e.id===id)||{}).t==='spline');const sh=sid&&G.shape(r.sketch,null,sid);if(sh)d=polyD(sh.pts,sh.closed)}}catch(e){}
    s+=d?`<path class="pe-prev" d="${d}"/>`:`<path class="pe-prev pe-aux" d="${polyD([...D.pts.map(c=>c.p),m.p])}"/>`;
    s+=D.pts.map((c,i)=>`<circle class="pe-sppt${i===0&&close?' pe-spc':''}" cx="${c.p[0]}" cy="${-c.p[1]}" r="${(i===0&&close?5:3)*k}"/>`).join('')}
  if(D.base)s+=`<path class="pe-prev pe-aux" d="M${D.base[0]} ${-D.base[1]}L${m.p[0]} ${-m.p[1]}"/>`;
  return s}
function updInfer(){ST.inf=[];const t=ST.tool,D=ST.draw;if(!['line','cline'].includes(t)||D.pts.length!==1||!ST.mouse||typeof G.infer!=='function')return;
  try{const r=G.infer(ST.sk,null,D.pts[0].p,ST.mouse.p);ST.inf=[...new Set((Array.isArray(r)?r:[]).map(x=>x&&x.t).filter(x=>RN[x]&&x!=='coincident'))]}catch(e){}}

/* ---------- operações da geometria (sketch.js ops) ---------- */
const OPN={splineToLines:'Spline em linhas',smartTrim:'Aparar inteligente',draw:'Desenho',trim:'Aparar',extend:'Estender',offset:'Offset',fillet:'Filete',chamfer:'Chanfro',mirror:'Espelhar',lpattern:'Padrão linear',cpattern:'Padrão circular',
  move:'Mover',copy:'Copiar',rotate:'Girar',scale:'Escalar',stretch:'Esticar',convert:'Converter entidades',split:'Dividir',insertNode:'Inserir nó',deleteNode:'Excluir nó',lineToArc:'Linha em arco',fitArc:'Converter em arco',reduceNodes:'Reduzir nós',arcToLine:'Arco em linha'};
function runOp(name,args,okMsg){settle();
  const f=G.ops&&G.ops[name];if(typeof f!=='function'){toast(`${OPN[name]||name}: operação indisponível no módulo de geometria.`);return false}
  let r;try{r=f(clone(ST.sk),noOrg(args))}catch(e){r={err:errMsg(e)}}
  if(!r||r.err||!r.sketch){toast(`${OPN[name]||name}: ${r&&r.err||'não foi possível aplicar'}`);return false}
  if(typeof okMsg==='function')okMsg=okMsg(r);
  const dr=r.dropped||{},nd=(dr.cons||[]).length+(dr.dims||[]).length;if(nd||(dr.feats||[]).length)okMsg=(okMsg||`${OPN[name]||name} aplicado.`)+(nd?` ${nd} relação(ões)/cota(s) deixaram de valer e saíram.`:'')+((dr.feats||[]).length?` Recursos a revisar: ${dr.feats.join(', ')}.`:'');
  const n=normSketch(r.sketch);if(n.ents.length>LIM.ents||n.cons.length>LIM.cons){toast('A operação passaria dos limites do esboço.');return false}
  const b=snap();ST.sk=n;ST.sel=new Set([...ST.sel].filter(id=>n.ents.some(e=>e.id===id)));rebuild();commit(b);refresh();toast(okMsg||`${OPN[name]||name} aplicado.`);return true}
function tp(k){const v=ST.tp[k];try{return evalNum(v)}catch(e){toast(`${k}: ${errMsg(e)}`);return NaN}}
const selEnts=()=>[...ST.sel].filter(id=>ent(id));
function toolClick(p0,tgt){
  const t=ST.tool,D=ST.draw,entId=tgt.entEl?tgt.entEl.dataset.ent:null;
  if(t==='spline'){const sn=snapAt(p0,tgt),n=D.pts.length;
    if(n>=3&&(sn.id&&sn.id===D.pts[0].id||V.dist(sn.p,D.pts[0].p)<8*pxmm())){finishSpline(true);return}
    if(n&&V.dist(D.pts[n-1].p,sn.p)<Math.max(1e-6,3*pxmm())){finishSpline(false);return}   // 2º clique do duplo clique termina
    D.pts.push(sn);setPrompt(`Spline: ${D.pts.length} ponto(s) · Enter ou duplo clique termina · clique no 1º ponto fecha · Esc cancela.`);render();return}
  if(SHAPE[t]){const sn=snapAt(p0,tgt);
    if(t==='arct'&&!D.pts.length){const tan=tangentAt(sn);if(!tan)return toast('Arco tangente: clique na ponta de uma linha ou arco existente.');D.tan=tan}
    if(t==='line'&&D.pts.length&&V.dist(D.pts[D.pts.length-1].p,sn.p)<1e-6){endChain();return}   // 2º clique do duplo clique encerra a cadeia
    D.pts.push(sn);
    if(D.pts.length>=SHAPE[t]){const r=commitDraw(t,D.pts);if(!r){D.pts.pop();render();return}
      if(t==='line'&&r.end){const last=r.end.id,first=D.start;D.pts=[{p:pos(last),id:last,kind:'end'}];if(first&&last===first){D.pts=[];D.start=null}else if(!first){const p0=r.created.map(id=>ent(id)).find(e=>e.t==='line');D.start=p0?p0.a:null}}
      else{D.pts=[];D.tan=null}}
    else setPrompt(PROMPT[t]+` (${D.pts.length}/${SHAPE[t]})`);
    render();return}
  switch(t){
    case 'construct':if(!entId)return;toggleAux([entId]);return;
    case 'trimn':case 'extend':case 'split':case 'insnode':case 'l2a':case 'a2l':{
      const e=entId&&ent(entId);if(!e||e.t==='pt')return toast('Clique numa linha, arco ou círculo.');
      if(t==='l2a'&&e.t!=='line')return toast('Escolha uma linha.');if(t==='a2l'&&e.t!=='arc')return toast('Escolha um arco.');
      const op={trimn:'trim',extend:'extend',split:'split',insnode:'insertNode',l2a:'lineToArc',a2l:'arcToLine'}[t];
      runOp(op,op==='lineToArc'?{id:entId,h:V.dist(pos(e.a),pos(e.b))*0.15}:op==='arcToLine'?{id:entId}:{id:entId,at:p0});return}
    case 'spl2l':{const e=entId&&ent(entId);if(!e||e.t!=='spline')return toast('Clique numa spline.');runOp('splineToLines',{id:entId},r=>`Spline convertida em ${(r.created||[]).filter(id=>(r.sketch.ents.find(x=>x.id===id)||{}).t==='line').length} linha(s).`);return}
    case 'delnode':{const id=nearPt(p0,tgt);if(!id)return toast('Clique num ponto.');runOp('deleteNode',{pt:id});return}
    case 'sfillet':case 'schamfer':{const id=nearPt(p0,tgt);if(!id)return toast('Clique no canto (ponto comum a duas entidades).');
      const v=tp(t==='sfillet'?'r':'cd');if(!(v>0))return toast('Informe um valor positivo no painel.');runOp(t==='sfillet'?'fillet':'chamfer',t==='sfillet'?{pt:id,r:v}:{pt:id,d:v});return}
    case 'dim':case 'hdim':case 'vdim':case 'arcdim':dimClick(p0,tgt);return;
  }
  if(SELTOOLS.includes(t)){
    if(D.step==='sel'||APPLY.includes(t)){if(entId){ST.sel.has(entId)?ST.sel.delete(entId):ST.sel.add(entId);renderPM({force:true});render()}return}
    const ents=selEnts();if(!ents.length){D.step='sel';renderPM({force:true});return toast('Selecione as entidades primeiro.')}
    const p=snapAt(p0,tgt).p;
    if(t==='smirror'){const M=ST.mir;let a;
      if(M.mode==='line'){const e=entId&&ent(entId);if(!e||e.t!=='line')return toast('Clique na linha de espelho.');a={...mirArgs(ents.filter(x=>x!==entId)),axis:entId}}
      else{if(M.at!=='click')return toast('Referência Origem/Centro: clique Aplicar no painel.');a=mirArgs(ents,p)}
      if(runOp('mirror',a))setTool('select');return}
    if(t==='rotate'){const a=tp('rot');if(Number.isFinite(a)&&runOp('rotate',{ids:ents,cx:p[0],cy:p[1],ang:a}))setTool('select');return}
    if(t==='scale'){const f=tp('k');if(!(f>0))return toast('Fator deve ser positivo.');if(runOp('scale',{ids:ents,cx:p[0],cy:p[1],k:f}))setTool('select');return}
    if(t==='scpattern'){const n=tp('cn'),a=tp('ang');if(!(n>=2))return toast('Quantidade mínima 2.');if(runOp('cpattern',{ids:ents,cx:p[0],cy:p[1],n:Math.round(n),ang:a}))setTool('select');return}
    if(['move','copy','stretch'].includes(t)){if(!D.base){D.base=p;setPrompt('Clique o ponto de destino.');return}
      const dx=p[0]-D.base[0],dy=p[1]-D.base[1];D.base=null;const pts=[...new Set(ents.flatMap(id=>{const e=ent(id);return e.t==='pt'?[id]:entPts(e)}))];
      if(runOp(t,t==='stretch'?{pts,dx,dy}:{ids:ents,dx,dy}))setTool('select');return}
    return}
  if(ST.featEdit){const f=ST.featEdit.f,P=fpos(f);if(P){const s=snapAt(p0,tgt).p;f.p[P[0]]=num(r2(s[0]));f.p[P[1]]=num(r2(s[1]));rebuild();refresh({force:true})}}
}
function toggleAux(ids){act(()=>{for(const id of ids){const e=ent(id);if(!e||e.t==='pt')continue;if(e.aux)delete e.aux;else{e.aux=true;delete e.pq}}})}
/* Pique: linha aberta de referência (marcação/rebaixo no Aspire), fora do contorno; pique e construção não se misturam. */
function togglePq(ids){act(()=>{for(const id of ids){const e=ent(id);if(!e||e.t==='pt')continue;if(e.pq)delete e.pq;else{e.pq=true;delete e.aux}}})}
function endChain(){if(ST.tool==='spline'&&ST.draw.pts.length)return finishSpline(false);if(ST.tool==='line'||ST.draw.pts.length){ST.draw={pts:[],step:ST.draw.step};ST.inf=[];setPrompt(PROMPT[ST.tool]||IDLE);render()}}

/* ---------- cotas: criação ---------- */
const ptOf=id=>{const e=ent(id);return!e?null:e.t==='pt'?id:e.t==='circle'||e.t==='arc'?e.c:null};
function dimSpecFor(picks,at,force){
  const es=picks.map(id=>ent(id));if(es.some(e=>!e))return null;
  if(force==='arclen')return es.length===1&&es[0].t==='arc'?{t:'arclen',e:[es[0].id]}:null;
  if(es.length===1){const e=es[0];
    if(e.t==='line')return force?{t:force,e:[e.id]}:{t:'len',e:[e.id]};
    if(e.t==='circle')return force?null:{t:'diameter',e:[e.id]};if(e.t==='arc')return force?null:{t:'radius',e:[e.id]};return null}
  const[a,b]=es;
  if(a.t==='line'&&b.t==='line'){if(force)return null;const par=Math.abs(V.cross(V.unit(lineDir(a)),V.unit(lineDir(b))))<1e-6;return{t:par?'dist':'angle',e:[a.id,b.id]}}
  if(a.t==='line'||b.t==='line'){const l=a.t==='line'?a:b,o=a.t==='line'?b:a,p=ptOf(o.id);if(!p)return null;
    if(force){const q=refPt(l.id);return force==='hdist'||force==='vdist'?{t:force,e:[p,l.a]}:null}return{t:'dist',e:[p,l.id]}}
  if(!force&&a.t==='arc'&&b.t==='arc'&&ST.sk.groups.some(g=>g.t==='slot'&&g.e.includes(a.id)&&g.e.includes(b.id)))return{t:'slotlen',e:[a.id,b.id]};
  const p=ptOf(a.id),q=ptOf(b.id);if(!p||!q||p===q)return null;if(force)return{t:force,e:[p,q]};
  const P=pos(p),Q=pos(q),inX=at[0]>Math.min(P[0],Q[0])&&at[0]<Math.max(P[0],Q[0]),inY=at[1]>Math.min(P[1],Q[1])&&at[1]<Math.max(P[1],Q[1]);
  return{t:inX&&!inY?'hdist':inY&&!inX?'vdist':'dist',e:[p,q]}}
function dimClick(p0,tgt){
  const D=ST.draw,id=tgt.entEl?tgt.entEl.dataset.ent:null,force={hdim:'hdist',vdim:'vdist',arcdim:'arclen'}[ST.tool];
  D.picks=D.picks||[];
  if(id&&D.picks.length<2&&!D.picks.includes(id)){D.picks.push(id);ST.sel=new Set(D.picks);render();setPrompt('Clique onde pôr a cota, ou em outra entidade.');return}
  if(!D.picks.length)return toast('Clique numa entidade primeiro.');
  const spec=dimSpecFor(D.picks,p0,force);D.picks=[];ST.sel=new Set();
  if(!spec){render();setPrompt(PROMPT[ST.tool]);return toast('Essa combinação de entidades não aceita esta cota.')}
  addDim(spec,p0);setPrompt(PROMPT[ST.tool])}
function nextDimName(){let mx=0;for(const d of ST.sk.dims){const m=/^D(\d+)$/i.exec(d.name||'');if(m)mx=Math.max(mx,+m[1])}let n='D'+(mx+1);while(ST.sk.dims.some(d=>String(d.name).toLowerCase()===n.toLowerCase()))n='D'+(++mx+1);return n}
function addDim(spec,at){
  if(ST.sk.dims.length>=LIM.dims)return toast(`Limite de ${LIM.dims} cotas atingido.`);
  const b=snap(),d={id:nid('d'),name:nextDimName(),t:spec.t,e:spec.e,expr:'0',driven:false,at:[r2(at[0]),r2(at[1])]};
  const m=measureDim(d);if(!(m>0))return toast('Medida nula: escolha entidades diferentes.');
  d.expr=num(r2(m));ST.sk.dims.push(d);reindex();
  let over=false;try{const r=call(E.dof,{sketch:ST.sk,values:{...curValues(),[d.id]:m}});over=!!r&&(r.state==='over'||(r.redundant&&(r.redundant.dims||[]).includes(d.id))||(r.conflict&&(r.conflict.dims||[]).includes(d.id)))}catch(e){}
  if(over){
    askDialog({title:'Tornar cota acionada?',text:`Adicionar a cota ${d.name} vai sobredefinir o esboço: a geometria já está definida por outras cotas ou relações.`,
      radios:[['drv','Tornar esta cota acionada (referência)',true],['drive','Deixar esta cota acionadora (sobredefine)']],
      buttons:[['OK',true,v=>{d.driven=v==='drv';rebuild();commit(b);ST.selDim=d.id;refresh();
        toast(d.driven?`${d.name} adicionada como cota acionada: mede e acompanha a geometria.`:`${d.name} deixada acionadora: o esboço ficou sobredefinido. Use Reparar esboço.`)}],
        ['Cancelar',false,()=>{restore(b);rebuild();refresh()}]]});return}
  rebuild();commit(b);ST.selDim=d.id;refresh();openModify(d.id);setPrompt(`Cota ${d.name} adicionada.`)}

/* ---------- histórico (≥ 50 passos; aqui 200) ---------- */
const snap=()=>JSON.stringify({p:ST.params,s:ST.sk,v:ST.variants,a:ST.variant});
function restore(s){const o=JSON.parse(s);ST.params=o.p;ST.sk=normSketch(o.s);ST.variants=o.v;ST.variant=o.a;reindex();ST.dl=dimList()}
function commit(before){if(before===snap())return false;ST.hist.push(before);if(ST.hist.length>200)ST.hist.shift();ST.fut=[];return true}
function settle(){if(ST.noSettle)return;
  if(ST.modKey){commitModify(true);if(ST.modKey)closeModify(false)}
  if(ST.featEdit&&!featOk())featCancel()}
function act(fn){settle();const b=snap();const r=fn();rebuild();commit(b);refresh();return r}
function afterHist(){if(ST.modKey&&!dlBy(ST.modKey)){ST.R.modify.hidden=true;ST.modKey=null}
  if(ST.selDim&&!dlBy(ST.selDim))ST.selDim=null;if(ST.selCons&&!consBy(ST.selCons))ST.selCons=null;
  ST.sel=new Set([...ST.sel].filter(id=>ent(id)||ST.fmap.get(id)));ST.featEdit=null;
  rebuild();if(ST.modKey){ST.modSnap=snap();fillModify()}refresh({force:true})}
function undo(){if(!ST.hist.length)return toast('Nada para desfazer');ST.fut.push(snap());restore(ST.hist.pop());afterHist();toast('Desfeito')}
function redo(){if(!ST.fut.length)return toast('Nada para refazer');ST.hist.push(snap());restore(ST.fut.pop());afterHist();toast('Refeito')}
const consBy=id=>ST.sk.cons.find(c=>c.id===id);
const dirty=()=>ST.open&&snap()!==ST.saved;

/* ---------- utilidades de tela ---------- */
let toastT=0;
function toast(t){const el=ST.R&&ST.R.toast;if(!el)return;el.textContent=String(t);el.hidden=false;clearTimeout(toastT);toastT=setTimeout(()=>{el.hidden=true},4200)}
function setPrompt(t){if(ST.R&&ST.R.prompt)ST.R.prompt.textContent=t}
function stateDot(c){return `<span class="pe-dot" style="background:var(--pe-${c})"></span>`}
function stateText(){const s=ST.sol;
  if(!ST.ready)return{c:'over',t:'Solver não carregado',d:ST.initErr||''};
  if(ST.solveErr||s&&(s.state==='over'||s.cc.size||s.cd.size)){const who=[...ST.sk.dims.filter(d=>s.cd.has(d.id)||s.rd.has(d.id)).map(d=>d.name),...ST.sk.cons.filter(c=>s.cc.has(c.id)||s.rc.has(c.id)).map(c=>(RN[c.t]||c.t)+' '+c.id)];
    return{c:'over',t:'Sobredefinido',d:(who.length?'Conflito em '+who.slice(0,6).join(', ')+(who.length>6?'…':'')+'. ':'')+(ST.solveErr||'Clique para abrir o Reparar esboço.')}}
  if(s&&s.state==='under')return{c:'under',t:`Subdefinido · ${s.dof} GL`,d:`Faltam ${s.dof} grau(s) de liberdade em ${s.free.size} entidade(s). A geometria azul pode ser arrastada.`};
  return{c:'full',t:'Totalmente definido',d:'Todas as medidas vêm de cotas e relações. Mude as cotas ou as equações e a peça segue.'}}
const inum=v=>Number.isFinite(v)?String(+(+v).toFixed(6)).replace('.',','):'';
function evalNum(s){if(String(s).length>LIM.expr)throw Error('Expressão longa demais');
  const r=call(E.evaluate,{params:effParams(),dims:[{key:'_',name:'_',expr:String(s),driven:false,unit:'pos'}],ang:ST.ang,meas:{}}),x=r&&r.dims&&r.dims._;
  if(x&&Number.isFinite(x.v))return x.v;throw Error(x&&x.err||'Valor inválido')}
function clearSel(){ST.sel=new Set();ST.selDim=null;ST.selCons=null;ST.featEdit=null}
function setAng(a){ST.ang=a==='rad'?'rad':'deg';if(ST.R.angU)ST.R.angU.value=ST.ang;rebuild();refresh({keepEq:false});toast(`Unidade angular das funções trigonométricas: ${ST.ang==='rad'?'radianos':'graus'}.`)}

/* ---------- menus suspensos ---------- */
function closeFly(){if(ST.fly){ST.fly.remove();ST.fly=null}}
function openFly(x,y,items,o={}){closeFly();const f=document.createElement('div');f.className='pe-fly';f.setAttribute('role','menu');
  f.innerHTML=items.map((it,i)=>it==='-'?'<div class="pe-flysep"></div>':`<button type="button" role="menuitem" data-i="${i}"${it.dis?' disabled':''}>${it.icon?ic(it.icon,16):''}<span>${esc(it.label)}</span>${it.on?'<b class="pe-chkm">✓</b>':''}${it.key?`<small>${esc(it.key)}</small>`:''}</button>`).join('');
  f.style.left=Math.max(4,x)+'px';f.style.top=y+'px';ST.R.root.appendChild(f);ST.fly=f;
  f.addEventListener('click',e=>{const b=e.target.closest('button[data-i]');if(!b)return;e.stopPropagation();closeFly();const it=items[+b.dataset.i];it.run&&it.run()});
  f.addEventListener('keydown',e=>{const bs=[...f.querySelectorAll('button:not([disabled])')],i=bs.indexOf(document.activeElement);
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();bs[(i+(e.key==='ArrowDown'?1:-1)+bs.length)%bs.length].focus()}
    else if(e.key==='Escape'){e.preventDefault();closeFly();o.back&&o.back.focus()}});
  if(o.focus){const b=f.querySelector('button:not([disabled])');b&&b.focus()}return f}
const cmdItem=id=>({label:CMD[id][0],icon:CMD[id][1],on:isOn(id),run:()=>runCmd(id),key:keyOf(id)});
function isOn(id){return ST.tool===id||id==='showdim'&&ST.showDim||id==='dimname'&&ST.showNames||id==='showrel'&&ST.showRel||id==='grid'&&ST.showGrid||id==='snap'&&ST.snapOn
  ||id.startsWith('snap:')&&!!ST.snap[id.slice(5)]||id==='ang:'+ST.ang||id==='ptab:'+ST.ptab||id==='toggleRight'&&ST.rightOn||id==='dark'&&ST.dark||id==='dynmirror'&&!!ST.dyn}

/* ---------- CommandManager ---------- */
function renderTabs(){const R=ST.R;
  R.tabs.innerHTML=TABS.filter(([id])=>!(ST.sheet&&id==='prod')).map(([id,n])=>`<button type="button" role="tab" aria-selected="${ST.tab===id}" data-tab="${id}">${esc(n)}</button>`).join('')+`<span class="pe-spacer"></span><span class="pe-hint" title="${esc(keyHint())}">${esc(keyHint())}</span>`;
  const tab=TABS.find(t=>t[0]===ST.tab)[2];
  const btn=(it,mode)=>{const[first,fly]=Array.isArray(it)?it:[it];const id=fly&&ST.face[first]||first,c=CMD[id],on=isOn(id)?' pe-on':'';
    const car=fly?`<button type="button" class="pe-car" data-fly="${esc(fly.join(','))}" data-face="${esc(first)}" aria-label="Mais opções de ${esc(CMD[first][0])}" title="Mais opções">▼</button>`:'';
    if(mode==='big')return `<button type="button" class="pe-big${on}" data-cmd="${esc(id)}">${ic(c[1])}<span>${esc(c[0])}</span></button>`;
    if(mode==='grid')return `<span class="pe-wrapbtn"><button type="button" class="pe-ico${on}" data-cmd="${esc(id)}" title="${esc(c[0])}" aria-label="${esc(c[0])}">${ic(c[1])}</button>${car}</span>`;
    return `<span class="pe-wrapbtn"><button type="button" class="pe-sm${on}" data-cmd="${esc(id)}">${ic(c[1],16)}${esc(c[0])}</button>${car}</span>`};
  R.ribbon.innerHTML=tab.map(g=>g.big?`<div class="pe-grp">${g.big.map(i=>btn(i,'big')).join('')}</div>`:g.grid?`<div class="pe-grp"><div class="pe-icogrid">${g.grid.map(i=>btn(i,'grid')).join('')}</div></div>`:`<div class="pe-grp"><div class="pe-stack">${g.list.map(i=>btn(i,'sm')).join('')}</div></div>`).join('')}
function renderHud(){ST.R.hud.innerHTML=[['fit','Ajustar à tela (F)'],['zoomarea','Zoom por área'],0,['normal','Normal a: em 2D a vista já é normal ao plano, então enquadra a peça'],0,['showrel','Exibir relações'],['showdim','Exibir cotas'],['dimname','Exibir nomes de cotas'],['grid','Grade / snaps'],0,['dark','Modo escuro']]
  .map(x=>x?`<button type="button" data-cmd="${x[0]}" title="${x[1]}" aria-label="${x[1]}" aria-pressed="${isOn(x[0])}" class="${isOn(x[0])?'pe-on':''}">${ic(CMD[x[0]][1],18)}</button>`:'<span class="pe-hsep"></span>').join('')}
function setTool(id){
  if(ST.featEdit&&id!=='select')featCancel();
  ST.prevTool=ST.tool!=='select'?ST.tool:ST.prevTool;ST.tool=id;ST.mouse=null;ST.inf=[];ST.lpPick=0;ST.lpv=null;if(id==='sreduce')ST.redInfo=null;if(!NOREP.has(id)&&CMD[id]&&CMD[id][2]==='tool')ST.lastTool=id;
  ST.draw={pts:[],step:SELTOOLS.includes(id)&&!selEnts().length?'sel':'base'};
  if(['dim','hdim','vdim','arcdim'].includes(id))ST.sel=new Set();
  if(TOOLPM[id]||SELTOOLS.includes(id))ST.pmMode='tool';else if(id==='measure')ST.pmMode='measure';else if(ST.pmMode==='tool'||ST.pmMode==='measure')ST.pmMode=null;
  const cv=ST.R.cv;cv.classList.toggle('pe-cross',!['select','node','dim','hdim','vdim','arcdim','pan','measure'].includes(id));cv.classList.toggle('pe-dimtool',['dim','hdim','vdim','arcdim'].includes(id));cv.classList.toggle('pe-pan',id==='pan');
  setPrompt(id==='select'?IDLE:PROMPT[id]||CMD[id][0]);renderTabs();renderHud();renderPM({force:true});render()}
const RUN={
  exit:()=>exitSketch(),eq:()=>openEq(),save:()=>save(),
  rebuild:()=>{rebuild();refresh({force:true});const p=problems();toast(p.length?'Reconstruído com erro: '+p[0]:'Reconstruído')},
  fully:()=>fullyDefine(),
  repair:()=>{ST.ptab='pm';clearSel();ST.pmMode='repair';refresh({force:true})},
  rel:()=>{ST.ptab='pm';clearSel();ST.pmMode='rels';refresh({force:true})},
  addrel:()=>{ST.ptab='pm';ST.pmMode=null;ST.selDim=null;ST.selCons=null;refresh({force:true});if(!selEnts().length)toast('Selecione uma ou mais entidades para ver as relações possíveis.')},
  dark:()=>{ST.dark=!ST.dark;saveCfg();ST.R.root.classList.toggle('pe-dark',peDark());refresh();toast(ST.dark?'Modo escuro ligado.':'Modo escuro desligado.')},
  dynmirror:()=>dynMirror(),
  showdim:()=>{ST.showDim=!ST.showDim;refresh()},dimname:()=>{ST.showNames=!ST.showNames;refresh()},showrel:()=>{ST.showRel=!ST.showRel;refresh()},
  grid:()=>{ST.showGrid=!ST.showGrid;ST.snap.grid=ST.showGrid;saveCfg();refresh();toast(ST.showGrid?`Grade de ${fmt(ST.grid)} mm visível; snap na grade ligado.`:'Grade oculta; snap na grade desligado.')},
  snap:()=>{ST.snapOn=!ST.snapOn;saveCfg();refresh();toast(ST.snapOn?'Snaps ligados.':'Snaps desligados.')},
  fit:()=>{fit();render()},fit2:()=>{fit();render()},normal:()=>{fit();render()},zoomin:()=>zoomBy(1/1.25),zoomout:()=>zoomBy(1.25),zoomsel:()=>zoomSel(),
  convert:()=>{const p=ST.part||{};runOp('convert',{rings:p.rings||[]},'Entidades da peça convertidas para o esboço.')},
  recognize:()=>recognize(),chainsel:()=>selChain(false),chaintan:()=>selChain(true),
  area:()=>{ST.ptab='pm';clearSel();ST.pmMode='props';refresh({force:true})},
  check:()=>checkContour(),
  variant:()=>{ST.ptab='cfg';renderPM({force:true})},genv:()=>genVariants(false),updv:()=>genVariants(true),
  undo,redo,delete:()=>delSel(),selall:()=>{ST.sel=new Set(ST.sk.ents.filter(e=>e.id!==ORG).map(e=>e.id));ST.selDim=null;ST.selCons=null;refresh({force:true})},
  dup:()=>{const ents=selEnts();if(!ents.length)return toast('Selecione entidades para duplicar.');runOp('copy',{ids:ents,dx:10,dy:-10},'Seleção duplicada (+10, −10 mm).')},
  discard:()=>discard(),close:()=>requestClose(),
  options:()=>{ST.ptab='pm';clearSel();ST.pmMode='options';refresh({force:true})},
  node:()=>setTool('node'),copyc:()=>copySel(),pastec:()=>pasteClip(),exportdxf:()=>exportDXF(),libsave:()=>{ST.ptab='lib';renderPM({force:true});const i=ST.R.pbody.querySelector('[data-libname]');i&&i.focus()},
  toggleRight:()=>{ST.rightOn=!ST.rightOn;ST.R.main.classList.toggle('pe-noright',!ST.rightOn);ST.vb=null;refresh()}
};
/* modo chapa (encaixe): sem produto, variantes, biblioteca nem rebaixo */
const SHEET_OFF=new Set(['variant','genv','updv','applyall','ptab:cfg','ptab:lib','libsave','f:pocket','f:blind']),cmdOk=id=>!(ST.sheet&&SHEET_OFF.has(id));
function runCmd(id){closeFly();const c=CMD[id];if(!c||!cmdOk(id))return;
  if(c[2]==='tool')return setTool(id);
  if(id.startsWith('f:'))return newFeature(id.slice(2));
  if(id.startsWith('snap:')){const k=id.slice(5);ST.snap[k]=!ST.snap[k];if(k==='grid')ST.showGrid=ST.snap.grid;ST.snapOn=true;saveCfg();refresh();return toast(`Snap “${c[0]}” ${ST.snap[k]?'ligado':'desligado'}.`)}
  if(id.startsWith('ptab:')){ST.ptab=id.slice(5);if(ST.ptab==='lib')loadLib();return renderPM({force:true})}
  if(id.startsWith('ang:'))return setAng(id.slice(4));
  if(RUN[id])return RUN[id]()}
/* pesquisa de comandos */
function searchCmds(){const R=ST.R,q=norm(R.srch.value.trim());if(!q){closeFly();return}
  const ids=Object.keys(CMD).filter(id=>norm(CMD[id][0]).includes(q)).slice(0,14);
  const r=R.srch.getBoundingClientRect();if(!ids.length){openFly(r.left,r.bottom+2,[{label:'Nenhum comando encontrado',dis:true}]);return}
  openFly(r.left,r.bottom+2,ids.map(id=>({...cmdItem(id),run:()=>{R.srch.value='';runCmd(id)}})))}

/* ---------- canvas: eventos ---------- */
function onDown(e){
  if(!ST.vb)return;closeFly();const p=toModel(e.clientX,e.clientY),t=e.target;
  if(e.button===1||(e.button===0&&(ST.space||ST.tool==='pan'))){e.preventDefault();ST.pan={x:e.clientX,y:e.clientY,vx:ST.vb.x,vy:ST.vb.y};ST.spaceUsed=true;return}
  if(e.button!==0)return;
  const tgt={entEl:t.closest&&t.closest('[data-ent]'),dimEl:t.closest&&t.closest('[data-dim]'),conEl:t.closest&&t.closest('[data-con]'),featEl:t.closest&&t.closest('[data-feat]')};
  /* Alt + duplo clique = cadeia tangente; detectado aqui porque o SVG refeito no 1º clique engole o dblclick nativo */
  if(e.altKey&&tgt.entEl&&['select','node'].includes(ST.tool)){const now=Date.now(),lc=lastClick;
    if(lc.k==='alt'&&now-lc.t<450&&Math.hypot(e.clientX-lc.x,e.clientY-lc.y)<8){lastClick={};e.preventDefault();selChain(true,tgt.entEl.dataset.ent,p);return}
    lastClick={k:'alt',t:now,x:e.clientX,y:e.clientY}}
  try{ST.R.cv.setPointerCapture&&e.pointerId!=null&&ST.R.cv.setPointerCapture(e.pointerId)}catch(x){}
  if(ST.tool==='zoomarea'){ST.box={a:p,b:p,zoom:true};return}
  if(ST.tool==='trim'){ST.stroke={pts:[p],ent:tgt.entEl?tgt.entEl.dataset.ent:null};return}
  const hd=t.closest&&t.closest('[data-h]');if(hd&&ST.tool==='select'){const ids=selEnts(),box=selBox(ids);if(box){ST.hdrag={h:hd.dataset.h,mode:ST.hmode||'scale',box,start:p,ids,b:snap()};return}}
  if(t.closest&&t.closest('[data-guide]')&&['select','node'].includes(ST.tool)){const g=(ST.sk.guides||[]).find(x=>x.id===t.closest('[data-guide]').dataset.guide);if(g){ST.gdrag={id:g.id,o:g.o,at:g.at,b:snap()};return}}
  if(ST.lpPick){const en=tgt.entEl&&ent(tgt.entEl.dataset.ent);if(!en||en.t!=='line')return toast('Clique numa linha para a direção (Esc cancela).');lpSetDir(ST.lpPick,en.id);return}
  {const ie=t.closest&&t.closest('[data-inst]');if(ie){toggleSkip(ie.dataset.inst);return}}
  if(ST.featEdit&&fpos(ST.featEdit.f)&&!tgt.dimEl){toolClick(p,tgt);return}
  if(ST.tool==='select'||ST.tool==='node'||ST.tool==='measure'||ST.featEdit&&!fpos(ST.featEdit.f)){
    if(tgt.dimEl){ST.press={kind:'dim',key:tgt.dimEl.dataset.dim,p,x:e.clientX,y:e.clientY};return}
    if(tgt.conEl){ST.press={kind:'con',id:tgt.conEl.dataset.con,p,x:e.clientX,y:e.clientY};return}
    if(tgt.featEl){ST.press={kind:'feat',id:tgt.featEl.dataset.feat,p,x:e.clientX,y:e.clientY};return}
    if(tgt.entEl){const pid=pickPt(p,tgt.entEl.dataset.ent);ST.press={kind:'ent',id:pid,p,x:e.clientX,y:e.clientY,add:e.ctrlKey||e.shiftKey||e.metaKey};return}
    ST.box={a:p,b:p,add:e.ctrlKey||e.shiftKey||e.metaKey,touch:e.altKey};return}
  if(tgt.dimEl&&ST.modKey&&ST.R.modIn.value.trim().startsWith('=')){clickDim(tgt.dimEl.dataset.dim);return}
  toolClick(p,tgt)}
function onMove(e){
  if(!ST.open||!ST.vb)return;const m=toModel(e.clientX,e.clientY);
  const xy=ST.R.xy.children;if(xy.length===2){xy[0].textContent=`X ${fmt(m[0])} mm`;xy[1].textContent=`Y ${fmt(m[1])} mm`}
  if(ST.pan){const s=pxmm();ST.vb.x=ST.pan.vx-(e.clientX-ST.pan.x)*s;ST.vb.y=ST.pan.vy-(e.clientY-ST.pan.y)*s;render();return}
  if(ST.box){ST.box.b=m;render();return}
  if(ST.stroke){ST.stroke.pts.push(m);render();return}
  if(ST.hdrag){ST.hdrag.m=m;ST.hdrag.shift=e.shiftKey;if(!ST.mraf)ST.mraf=requestAnimationFrame(()=>{ST.mraf=0;handlePreview();render()});return}
  if(ST.gdrag){ST.gdrag.at=r2(ST.gdrag.o==='h'?m[1]:m[0]);const g=(ST.sk.guides||[]).find(x=>x.id===ST.gdrag.id);if(g)g.at=ST.gdrag.at;render();return}
  const pr=ST.press;
  if(pr){
    if(!pr.drag&&Math.hypot(e.clientX-pr.x,e.clientY-pr.y)>4){
      if(pr.kind==='ent'&&(ST.tool==='select'||ST.tool==='node')){const en=ent(pr.id);if(!en)return;
        if(!isFree(en)){setPrompt(`${TN[en.t]} ${en.id} está totalmente definida: nenhum grau de liberdade para arrastar. Torne uma cota acionada para liberar.`);ST.press=null;return}
        settle();pr.ref=refPt(pr.id);pr.b=snap();pr.drag=true;ST.R.cv.classList.add('pe-dragging')}
      else if(pr.kind==='dim'&&dlBy(pr.key)&&dlBy(pr.key).src==='dim'){pr.b=snap();pr.drag=true}
      else return}
    if(pr.drag&&pr.kind==='ent'){ST.dragQ={id:pr.id,x:pr.ref[0]+m[0]-pr.p[0],y:pr.ref[1]+m[1]-pr.p[1]};if(!ST.raf)ST.raf=requestAnimationFrame(dragFrame)}
    else if(pr.drag&&pr.kind==='dim'){const d=dlBy(pr.key).d;d.at=[r2(m[0]),r2(m[1])];render()}
    return}
  if(!['select','node','pan','zoomarea','trim'].includes(ST.tool)){const tg=e.target&&e.target.closest?{entEl:e.target.closest('[data-ent]')}:{};
    ST.mouse=snapAt(m,tg);updInfer();if(!ST.mraf)ST.mraf=requestAnimationFrame(()=>{ST.mraf=0;render()})}}
/* arrasto: um solve por quadro com o alvo mais recente (quadros atrasados são descartados) */
function dragFrame(){ST.raf=0;const q=ST.dragQ;if(!q||!ST.open)return;rebuild(ST,{drag:q});render();renderStatus();
  const e=ent(q.id);if(e)setPrompt(`Arrastando ${TN[e.t]} ${e.id}: só os graus de liberdade livres (azul) se movem.`)}
function onUp(e){
  if(ST.pan){ST.pan=null;return}
  if(ST.hdrag){settle();const hd=ST.hdrag;ST.hdrag=null;ST.hprev=null;if(!hd.m||V.dist(hd.m,hd.start)<2*pxmm()){render();return}
    const x=handleOps(hd);if(!x||!x.list.length){render();return}const r=runChain(x.list);if(r.err){toast(r.err);render();return}
    ST.sk=normSketch(r.sketch);rebuild();commit(hd.b);refresh();toast(x.label);return}
  if(ST.stroke){const s0=ST.stroke;ST.stroke=null;const L=s0.pts.reduce((a,q,i)=>i?a+V.dist(q,s0.pts[i-1]):0,0);
    if(L<3*pxmm()){if(s0.ent&&ent(s0.ent)&&ent(s0.ent).t!=='pt')runOp('trim',{id:s0.ent,at:s0.pts[0]});else render();return}
    runOp('smartTrim',{path:s0.pts});return}
  if(ST.gdrag){const gd=ST.gdrag;ST.gdrag=null;const c=ST.R.cv.getBoundingClientRect(),out=e&&e.clientX!=null&&c.width&&(e.clientX<c.left||e.clientY<c.top||e.clientX>c.right||e.clientY>c.bottom);
    if(gd.isNew){if(out){render();return}const b=gd.b;ST.sk.guides.push({id:nid('u'),o:gd.o,at:gd.at});commit(b);refresh();toast(`Guia ${gd.o==='h'?'horizontal':'vertical'} em ${fmt(gd.at)} mm. Arraste de volta à régua para excluir.`);return}
    if(out){ST.sk.guides=ST.sk.guides.filter(x=>x.id!==gd.id);commit(gd.b);refresh();toast('Guia excluída.');return}
    if(commit(gd.b))refresh();return}
  if(ST.box){const{a,b,zoom,add,touch}=ST.box;ST.box=null;const big=V.dist(a,b)>3*pxmm();
    if(zoom){if(big){setView({x0:Math.min(a[0],b[0]),y0:Math.min(a[1],b[1]),x1:Math.max(a[0],b[0]),y1:Math.max(a[1],b[1])},0);setTool('select')}else render();return}
    if(!add)clearSel();
    if(big){const x0=Math.min(a[0],b[0]),x1=Math.max(a[0],b[0]),y0=Math.min(a[1],b[1]),y1=Math.max(a[1],b[1]),inn=p=>p&&p[0]>=x0&&p[0]<=x1&&p[1]>=y0&&p[1]<=y1;
      for(const en of ST.sk.ents){const ps=en.t==='pt'?[pos(en.id)]:en.t==='circle'?[V.add(pos(en.c),[en.r,en.r]),V.sub(pos(en.c),[en.r,en.r])]:en.t==='arc'?[pos(en.a),pos(en.b),entMid(en)]:entPts(en).map(x=>pos(x));if(touch?ps.some(inn):ps.every(inn))ST.sel.add(en.id)}}
    if(ST.pmMode!=='measure'&&ST.pmMode!=='tool')ST.pmMode=null;refresh({force:true});return}
  const pr=ST.press;ST.press=null;if(!pr)return;
  if(pr.drag){if(ST.raf){cancelAnimationFrame(ST.raf);ST.raf=0;if(ST.dragQ)rebuild(ST,{drag:ST.dragQ})}ST.dragQ=null;
    ST.R.cv.classList.remove('pe-dragging');rebuild();commit(pr.b);refresh();setPrompt(IDLE);return}
  if(pr.kind==='dim')return clickDim(pr.key);
  if(pr.kind==='con'){clearSel();ST.selCons=pr.id;ST.ptab='pm';refresh({force:true});return}
  if(pr.kind==='feat'){const now=Date.now();if(lastClick.k==='F'+pr.id&&now-lastClick.t<450){lastClick={};editFeature(pr.id);return}lastClick={k:'F'+pr.id,t:now};clearSel();ST.sel=new Set([pr.id]);ST.ptab='pm';refresh({force:true});return}
  if(pr.kind==='ent'){if(ST.tool==='measure'){if(ST.sel.has(pr.id))ST.sel.delete(pr.id);else{ST.sel.add(pr.id);while(ST.sel.size>2)ST.sel.delete(ST.sel.values().next().value)}}
    else if(pr.add){ST.sel.has(pr.id)?ST.sel.delete(pr.id):ST.sel.add(pr.id)}
    else if(ST.tool==='select'&&ST.sel.has(pr.id)&&ent(pr.id)&&ent(pr.id).t!=='pt'){ST.hmode=ST.hmode==='rot'?'scale':'rot';render();setPrompt(ST.hmode==='rot'?'Alças de rotação (cantos) e inclinação (lados): arraste. Clique de novo para voltar à escala.':'Alças de escala: cantos = proporcional, lados = um eixo (Shift = proporcional).');return}
    else{ST.sel=new Set([pr.id]);ST.hmode='scale'}
    ST.selDim=null;ST.selCons=null;ST.featEdit=null;if(ST.pmMode==='rels'||ST.pmMode==='repair'||ST.pmMode==='props'||ST.pmMode==='options')ST.pmMode=null;ST.ptab='pm';refresh({force:true})}}
/* o SVG é redesenhado a cada clique, então o duplo clique nativo se perde: detecta pelo tempo, como o mockup */
let lastClick={};
function clickDim(k){
  if(ST.modKey&&k!==ST.modKey&&ST.R.modIn.value.trim().startsWith('=')){insertDimName(dlBy(k));return}
  const now=Date.now();if(lastClick.k===k&&now-lastClick.t<450){lastClick={};openModify(k);return}lastClick={k,t:now};
  clearSel();ST.selDim=k;ST.ptab='pm';ST.pmMode=null;refresh({force:true})}
function onDbl(e){const t=e.target,d=t.closest&&t.closest('[data-dim]'),f=t.closest&&t.closest('[data-feat]');
  if(d){e.preventDefault();openModify(d.dataset.dim);return}
  if(f){editFeature(f.dataset.feat);return}
  const en=t.closest&&t.closest('[data-ent]');if(e.altKey&&en&&ent(en.dataset.ent)){e.preventDefault();selChain(true,en.dataset.ent,toModel(e.clientX,e.clientY));return}
  if(ST.tool==='node'&&en&&ent(en.dataset.ent)&&ent(en.dataset.ent).t!=='pt'){runOp('insertNode',{id:en.dataset.ent,at:toModel(e.clientX,e.clientY)},'Nó inserido.');return}
  if(ST.tool==='line'||ST.tool==='spline')endChain()}
function onCtx(e){e.preventDefault();const t=e.target;
  if(ST.draw.pts.length){endChain();return}
  const r=ST.R.root.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top,d=t.closest&&t.closest('[data-dim]'),en=t.closest&&t.closest('[data-ent]');
  if(d){const k=d.dataset.dim,xx=dlBy(k);if(!xx)return;clickDim(k);
    openFly(x,y,[{label:'Modificar…',icon:'dim',run:()=>openModify(k)},...(xx.src==='dim'?[{label:xx.driven?'Tornar acionadora':'Tornar acionada (referência)',icon:'dim',run:()=>setDriven(k,!xx.driven)},{label:'Excluir cota',icon:'del',run:()=>deleteDim(k)}]:[]),{label:'Equações…',icon:'eq',run:openEq}]);return}
  if(en){const id=en.dataset.ent,o=ent(id);if(!o)return;
    const inSel=ST.sel.has(id)||o.t==='pt'&&ST.sk.ents.some(c=>ST.sel.has(c.id)&&(c.a===id||c.b===id));   // dentro da seleção: mantém e mostra o menu dela
    if(!inSel){ST.sel=new Set([id]);ST.selDim=null;ST.selCons=null;refresh({force:true})}
    const ids=selEnts(),items=relOptions(ids).map(t=>({label:RN[t],icon:RI[t],run:()=>addRel(t)}));
    items.push('-',{label:'Cota inteligente',icon:'dim',run:()=>{setTool('dim');ST.draw.picks=ids.slice(0,2);ST.sel=new Set(ST.draw.picks);setPrompt('Clique onde pôr a cota.');render()}});
    if(o.t!=='pt')items.push({label:o.aux?'Geometria normal':'Geometria de construção',icon:'construct',run:()=>toggleAux(ids)},{label:o.pq?'Desmarcar pique':'Marcar como pique',icon:'construct',run:()=>togglePq(ids)});
    if(o.t==='spline')items.push({label:'Inserir nó aqui',icon:'point',run:()=>runOp('insertNode',{id,at:toModel(e.clientX,e.clientY)},'Nó inserido na spline.')},{label:'Spline em linhas',icon:'spl2l',run:()=>runOp('splineToLines',{id})});
    else if(o.t!=='pt')items.push({label:'Dividir aqui',icon:'trim',run:()=>runOp('split',{id,at:toModel(e.clientX,e.clientY)})},{label:'Inserir nó aqui',icon:'point',run:()=>runOp('insertNode',{id,at:toModel(e.clientX,e.clientY)})});
    if(o.t==='pt')items.push({label:'Excluir nó',icon:'point',run:()=>runOp('deleteNode',{pt:id})});
    if(o.t==='line')items.push({label:'Converter em arco',icon:'arc3',run:()=>runOp('lineToArc',{id,h:V.dist(pos(o.a),pos(o.b))*0.15})});
    if(o.t==='arc')items.push({label:'Converter em linha',icon:'line',run:()=>runOp('arcToLine',{id})});
    const at=toModel(e.clientX,e.clientY);if(curveAt(id,at))items.push('-',{label:'Selecionar cadeia',icon:'select',run:()=>selChain(false,id,at)},{label:'Selecionar cadeia tangente',icon:'select',key:'Alt+duplo clique',run:()=>selChain(true,id,at)});
    const nl=ids.filter(x=>(ent(x)||{}).t==='line').length;
    if(nl>=2)items.push({label:'Converter em arco (ajuste)',icon:'arc3',run:()=>fitArc(ids)},{label:'Reduzir nós',icon:'point',run:()=>reduceNodes(ids)});
    items.push('-',{label:'Zoom na seleção',icon:'zoomA',run:zoomSel},{label:'Excluir',icon:'del',key:'Del',run:delSel});openFly(x,y,items);return}
  openFly(x,y,['select','fit','zoomarea','selall','dim','line','rect','circle','eq','rebuild'].map(cmdItem))}

/* ---------- relações ---------- */
function kinds(ids){const k={pt:0,line:0,arc:0,circle:0,spline:0,n:ids.length};for(const id of ids){const e=ent(id);if(e)k[e.t]++}return k}
function relOptions(ids){const k=kinds(ids),c=k.arc+k.circle,o=[];if(k.spline)return o;   // o solver recusa relação na spline (§9.1): só nos pontos
  if(k.n===1&&k.line===1)o.push('horizontal','vertical');
  if(k.n===2&&k.pt===2)o.push('horizontal','vertical','coincident');
  if(k.n===2&&k.line===2)o.push('parallel','perpendicular','collinear','equal');
  if(k.n===2&&k.line===1&&c===1)o.push('tangent');
  if(k.n===2&&c===2)o.push('tangent','concentric','equal');
  if(k.n===2&&k.pt===1&&k.line===1)o.push('midpoint','coincident');
  if(k.n===2&&k.pt===1&&c===1)o.push('coincident');
  if(k.n===3&&k.pt===2&&k.line===1)o.push('symmetric');
  if(k.n>=1)o.push('fix');return o}
function orderRel(t,ids){const es=ids.map(id=>ent(id));if(es.some(e=>!e))return null;const by=ty=>es.filter(e=>e.t===ty).map(e=>e.id),curves=es.filter(e=>e.t==='arc'||e.t==='circle').map(e=>e.id);
  if(t==='coincident'&&by('pt').length===1)return{t:'pointOn',e:[by('pt')[0],es.find(e=>e.t!=='pt').id]};
  if(t==='midpoint')return{t,e:[by('pt')[0],by('line')[0]]};
  if(t==='symmetric')return{t,e:[...by('pt'),by('line')[0]]};
  if(t==='tangent'&&by('line').length)return{t,e:[by('line')[0],curves[0]]};
  return{t,e:ids}}
function addRel(t,ids=selEnts()){if(!relOptions(ids).includes(t))return toast(`${RN[t]} não se aplica a esta seleção.`);
  if(ST.sk.cons.length>=LIM.cons)return toast(`Limite de ${LIM.cons} relações atingido.`);
  act(()=>{if(t==='fix')for(const id of ids)ST.sk.cons.push({id:nid('k'),t,e:[id]});else{const c=orderRel(t,ids);ST.sk.cons.push({id:nid('k'),...c})}});
  toast(stateText().c==='over'?`${RN[t]} deixou o esboço sobredefinido: use Reparar esboço ou exclua a relação.`:`Relação ${RN[t]} adicionada.`)}
function delCons(id){act(()=>{ST.sk.cons=ST.sk.cons.filter(c=>c.id!==id);if(ST.selCons===id)ST.selCons=null});toast('Relação excluída.')}
function delSel(){
  if(ST.selDim)return deleteDim(ST.selDim);if(ST.selCons)return delCons(ST.selCons);ST.sel.delete(ORG);
  if(ST.sel.size===1){const e=ent([...ST.sel][0]);if(e&&e.t==='pt'&&(ST.tool==='node'||ST.sk.ents.some(s=>s.t==='spline'&&s.p.includes(e.id)))){if(runOp('deleteNode',{pt:e.id},'Nó excluído.'))ST.sel=new Set();return}}   // nó de spline: sai da curva, não apaga a spline
  const ids=[...ST.sel];if(!ids.length)return toast('Nada selecionado.');
  act(()=>{const kill=new Set(ids.filter(id=>ent(id))),fk=new Set(ids.filter(id=>ST.fmap.get(id)));
    let grew=true;while(grew){grew=false;for(const e of ST.sk.ents)if(!kill.has(e.id)&&e.t!=='pt'&&entPts(e).some(p=>kill.has(p))){kill.add(e.id);grew=true}}
    const used=new Set();for(const e of ST.sk.ents)if(!kill.has(e.id)&&e.t!=='pt')entPts(e).forEach(p=>used.add(p));
    for(const e of ST.sk.ents)if(kill.has(e.id)&&e.t!=='pt')entPts(e).forEach(p=>{if(!used.has(p))kill.add(p)});
    const sk=ST.sk;sk.ents=sk.ents.filter(e=>!kill.has(e.id));sk.cons=sk.cons.filter(c=>!(c.e||[]).some(x=>kill.has(x)));
    sk.dims=sk.dims.filter(d=>!(d.e||[]).some(x=>kill.has(x)));sk.groups=sk.groups.filter(g=>!(g.e||[]).some(x=>kill.has(x)));
    sk.feats=sk.feats.filter(f=>!fk.has(f.id));for(const f of sk.feats){f.ref=f.ref.filter(x=>!kill.has(x)&&!fk.has(x));if(f.dir){f.dir=f.dir.map(x=>kill.has(x)?null:x);if(!f.dir.some(Boolean))delete f.dir}}
    clearSel()});toast('Seleção excluída.')}

/* ---------- cotas: edição ---------- */
function usersOf(name){const n=String(name).toLowerCase(),u=[];
  for(const g of ST.params)if(exprIds(g.expr).includes(n))u.push(g.name);
  for(const x of ST.dl||[])if(!x.driven&&x.name.toLowerCase()!==n&&exprIds(x.expr).includes(n))u.push(x.name);return u}
function replaceOutsideQuotes(expr,fn){return String(expr).split(/("[^"]*")/).map((part,i)=>i%2?part:fn(part)).join('')}
function renameRefs(oldN,newN,isDim){
  const e=oldN.replace(/[.*+?^${}()|[\]\\]/g,'\\$&'),rq=new RegExp(`"${e}"`,'giu'),ru=new RegExp(`(?<![\\p{L}\\p{N}_@])${e}(?![\\p{L}\\p{N}_@(])`,'giu');
  const rep=isDim?`"${newN}"`:newN,fix=x=>replaceOutsideQuotes(String(x).replace(rq,rep),part=>part.replace(ru,rep));
  for(const g of ST.params)g.expr=fix(g.expr);for(const d of ST.sk.dims)d.expr=fix(d.expr);
  for(const f of ST.sk.feats)for(const k in f.p)f.p[k]=fix(f.p[k]);
  for(const v of ST.variants)for(const k in v.set||{})v.set[k]=fix(v.set[k])}
function renameDim(k,short){const x=dlBy(k);if(!x)return 'Cota não encontrada.';
  short=String(short).trim();const ne=nameErr(short,'dim');if(ne)return ne;
  if(x.src==='feat'){if(short===x.short)return null;
    if((ST.dl||[]).some(o=>o.src==='feat'&&o.f===x.f&&o!==x&&o.short.toLowerCase()===short.toLowerCase()))return 'Já existe um parâmetro com esse nome neste recurso.';
    const b=snap();renameRefs(x.name,short+'@'+x.f.name,true);x.f.names={...(x.f.names||{}),[x.pk]:short};rebuild();commit(b);refresh();return null}
  if(short===x.d.name)return null;if(ST.sk.dims.some(d=>d!==x.d&&String(d.name).toLowerCase()===short.toLowerCase()))return 'Já existe uma cota com esse nome.';
  const b=snap();renameRefs(x.name,short+'@'+skName(),true);x.d.name=short;rebuild();commit(b);refresh();return null}
function deleteDim(k){const x=dlBy(k);if(!x)return;if(x.src!=='dim')return toast('Parâmetro de recurso: edite o valor ou exclua o recurso.');
  const users=usersOf(x.name);act(()=>{ST.sk.dims=ST.sk.dims.filter(d=>d.id!==k);if(ST.selDim===k)ST.selDim=null;if(ST.modKey===k){ST.R.modify.hidden=true;ST.modKey=null}});
  toast(`${x.name} excluída.${users.length?` Atenção: ${users.join(', ')} usava esta cota.`:''}`)}
function setDriven(k,on){const x=dlBy(k);if(!x||x.src!=='dim'||x.driven===on)return;
  act(()=>{if(on)x.d.driven=true;else{x.d.driven=false;x.d.expr=num(r2(ST.meas[k]))}});
  if(!on&&stateText().c==='over')toast(`${x.name} voltou a ser acionadora e sobredefine o esboço.`)}
function linkedGlobal(x){if(!x||isLit(x.expr))return null;const id=x.expr.trim();return ST.params.find(g=>g.name.toLowerCase()===id.toLowerCase())||null}

/* ---------- caixa Modificar ---------- */
let modPinned=null;
function openModify(k){const x=dlBy(k);if(!x)return;
  if(ST.modKey&&ST.modKey!==k)closeModify(false);
  ST.modKey=k;ST.selDim=k;ST.modSnap=snap();modPinned=null;ST.R.modify.hidden=false;
  fillModify();render();renderPM({force:true});const i=ST.R.modIn;if(!i.disabled){i.focus();i.select()}}
function fillModify(){const x=dlBy(ST.modKey),R=ST.R;if(!x)return;const i=R.modIn;
  i.classList.remove('pe-err');i.disabled=x.driven;
  i.value=x.driven?inum(ST.meas[x.key]):!isLit(x.expr)?'= '+x.expr:inum(litVal(x.expr));
  R.modSig.textContent=!isLit(x.expr)&&!x.driven?'Σ':'';R.modUnit.textContent=x.unit==='un'?'un':x.unit==='deg'||x.du==='deg'?'°':'mm';
  R.modName.value=x.short;R.modName.readOnly=false;R.modName.title='Renomear (as equações que usam o nome são atualizadas)';
  R.modFeat.textContent='@'+(x.src==='dim'?skName():x.f.name);R.modRef.classList.toggle('pe-on',x.driven);R.modRef.disabled=x.src!=='dim';
  R.modVal.textContent=fmt(Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key]);modInfo()}
function setMsg(t,err){const m=ST.R.modMsg;m.textContent=t;m.classList.toggle('pe-err',!!err)}
function modInfo(){const x=dlBy(ST.modKey);if(!x)return;
  if(x.driven)return setMsg('Cota acionada (referência): mostra o valor medido e acompanha a geometria. Desligue ( ) para voltar a dirigir.');
  if(ST.sol&&(ST.sol.cd.has(x.key)||ST.sol.rd.has(x.key)))return setMsg('Esta cota sobredefine o esboço. Torne-a acionada ( ) ou exclua-a.',true);
  if(derr(x.key))return setMsg(derr(x.key)+' · mantida a última solução válida.',true);
  const g=linkedGlobal(x);
  if(g)return setMsg(isLit(g.expr)?`Vinculada à variável global ${g.name}. Digitar um número altera ${g.name} em todas as peças. Digite “=” para trocar a equação.`:`Vinculada a ${g.name} = ${g.expr}. Digitar um número remove a equação desta cota.`);
  if(!isLit(x.expr))return setMsg('Equação. Digite outra fórmula, clique em outra cota no desenho para inserir o nome dela, ou um número para remover a equação.');
  setMsg('Digite um número ou uma equação começando com “=”. Ex.: = L - 2 * esp. Com “=” ativo, clique em outra cota para inserir o nome dela.')}
function applyModify(k,raw){const x=dlBy(k);if(!x)return 'Cota não encontrada';raw=String(raw).trim();if(!raw)return 'Informe um valor';
  if(raw.length>LIM.expr+1)return 'Expressão longa demais (máx. 240)';
  if(raw.startsWith('=')){const ex=raw.slice(1).trim();if(!ex)return 'Escreva a equação depois do “=”';const c=checkExpr(ex);if(!c.ok)return c.err||'Equação inválida';
    if(exprIds(ex).includes(x.name.toLowerCase()))return 'Referência circular';setExpr(k,ex)}
  else{const c=checkExpr(raw);if(!c.ok)return c.err||'Valor inválido';if((c.ids||[]).length)return 'Para usar nomes de variáveis ou cotas, comece com “=”';
    let v;try{v=evalNum(raw)}catch(e){return errMsg(e)}
    const g=linkedGlobal(x);if(g&&isLit(g.expr))g.expr=num(v);else setExpr(k,num(v))}
  rebuild();return derr(k)||(ST.sol&&(ST.sol.cd.has(k)||ST.sol.rd.has(k))?'Sobredefine o esboço':null)}
function previewModify(){const k=ST.modKey;if(!k)return;restore(ST.modSnap);const err=applyModify(k,ST.R.modIn.value);
  if(err&&/^Escreva|^Informe|^Para usar/.test(err)){restore(ST.modSnap);rebuild()}
  ST.R.modIn.classList.toggle('pe-err',!!err);ST.R.modSig.textContent=ST.R.modIn.value.trim().startsWith('=')?'Σ':'';
  ST.R.modVal.textContent=fmt(Number.isFinite(dv(k))?dv(k):ST.meas[k]);if(err)setMsg(err+' · mantida a última solução válida.',true);else modInfo();
  render();renderRight();renderStatus();renderPM()}
function commitModify(close){const k=ST.modKey;if(!k)return;const x=dlBy(k);if(x&&x.driven){closeModify(true);return}
  restore(ST.modSnap);const err=applyModify(k,ST.R.modIn.value);
  if(err){restore(ST.modSnap);rebuild();ST.R.modIn.classList.add('pe-err');setMsg(err+' · nada foi alterado.',true);render();return}
  if(commit(ST.modSnap))ST.modSnap=snap();
  if(close){closeModify(true);setPrompt(`${x.name} = ${fmt(dv(k))} · reconstruído`)}else{fillModify();refresh()}}
function closeModify(keep){if(!ST.modKey)return;if(!keep){restore(ST.modSnap);rebuild()}ST.R.modify.hidden=true;ST.modKey=null;closeTA();refresh()}
function insertDimName(x){if(!x)return;const i=ST.R.modIn,ins=`"${x.name}"`,s=i.selectionStart??i.value.length,e=i.selectionEnd??s;
  i.value=i.value.slice(0,s)+ins+i.value.slice(e);i.focus();try{i.setSelectionRange(s+ins.length,s+ins.length)}catch(z){}previewModify()}
function spin(dir,mult){const i=ST.R.modIn;if(i.disabled)return;const x=dlBy(ST.modKey);if(!x)return;let cur;
  if(i.value.trim().startsWith('='))cur=Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key];else{try{cur=evalNum(i.value)}catch(e){cur=ST.meas[x.key]}}
  if(!Number.isFinite(cur))cur=0;const step=x.unit==='un'?1:mult*(ST.step||1);i.value=inum(Math.max(x.unit==='un'?1:0.1,+(cur+dir*step).toFixed(6)));previewModify()}

/* ---------- sugestões ao digitar ---------- */
const FNDESC={iif:'iif(condição; se sim; se não)',min:'min(a; b; …)',max:'max(a; b; …)',round:'arredondar',floor:'arredondar p/ baixo',ceil:'arredondar p/ cima',int:'parte inteira',abs:'valor absoluto',sqrt:'raiz quadrada',sin:'seno',cos:'cosseno',tan:'tangente',sgn:'sinal'};
function closeTA(){if(ST.ta){ST.ta.remove();ST.ta=null;ST.taFor=null}}
function showTA(inp,opt={}){closeTA();const p=inp.selectionStart??inp.value.length,before=inp.value.slice(0,p);
  const q=before.match(/"([^"]*)$/),w=before.match(/[\p{L}_][\p{L}\p{N}_@]*$/u);let pre,quoted=false;
  if(q){pre=q[1];quoted=true;ST.taPre=q[0]}else if(w){pre=w[0];ST.taPre=pre}else return;
  if(!quoted&&opt.needEq&&!before.trim().startsWith('='))return;
  const lp=pre.toLowerCase(),out=[];
  if(!opt.dimsOnly){const gs=ST.params.filter(g=>g.name!==opt.self&&g.name.toLowerCase().startsWith(lp)).map(g=>[quoted?`"${g.name}"`:g.name,'global · '+(gerr(g.name)?'erro':fmt(gv(g.name)))]);if(gs.length)out.push(['Variáveis globais',gs])}
  const ds=(ST.dl||[]).filter(x=>x.name!==opt.self&&(opt.dimsOnly?!x.driven:true)&&x.name.toLowerCase().includes(lp)).map(x=>[`"${x.name}"`,(x.driven?'acionada · ':'')+fmt(Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key])]);
  if(ds.length&&(quoted||lp.length>=1))out.push(['Cotas',ds]);
  if(!quoted&&!opt.dimsOnly){const fs=Object.keys(FNDESC).filter(n=>n.startsWith(lp)).map(n=>[n+'(',FNDESC[n]]);if(fs.length)out.push(['Funções',fs])}
  const flat=out.flatMap(x=>x[1]);if(!flat.length||flat.length===1&&flat[0][0]===pre)return;
  const t=document.createElement('div');t.className='pe-ta';t.setAttribute('role','listbox');
  t.innerHTML=out.map(([gn,l])=>`<div class="pe-grpn">${esc(gn)}</div>`+l.map(o=>`<button type="button" role="option" data-v="${esc(o[0])}">${esc(o[0])}<span>${esc(o[1])}</span></button>`).join('')).join('');
  t.querySelector('button').classList.add('pe-hi');ST.R.root.appendChild(t);const r=inp.getBoundingClientRect();t.style.left=r.left+'px';t.style.top=r.bottom+2+'px';
  ST.ta=t;ST.taFor=inp;t.addEventListener('mousedown',e=>{e.preventDefault();const b=e.target.closest('button');if(b)pickTA(b.dataset.v)})}
function pickTA(v){const i=ST.taFor;if(!i)return;const p=i.selectionStart??i.value.length,before=i.value.slice(0,p-ST.taPre.length),after=i.value.slice(p);
  i.value=before+v+after;const np=(before+v).length;try{i.setSelectionRange(np,np)}catch(z){}closeTA();i.dispatchEvent(new Event('input',{bubbles:true}));closeTA()}
function taKey(e){const t=ST.ta;if(!t)return false;const bs=[...t.querySelectorAll('button')],cur=bs.findIndex(b=>b.classList.contains('pe-hi'));
  if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();bs[cur]&&bs[cur].classList.remove('pe-hi');const n=bs[(cur+(e.key==='ArrowDown'?1:-1)+bs.length)%bs.length];n.classList.add('pe-hi');n.scrollIntoView&&n.scrollIntoView({block:'nearest'});return true}
  if(e.key==='Enter'||e.key==='Tab'){e.preventDefault();pickTA(bs[Math.max(0,cur)].dataset.v);return true}
  if(e.key==='Escape'){e.preventDefault();closeTA();return true}return false}

/* ---------- diálogo genérico (Tornar cota acionada?, fechar, salvar antes) ---------- */
function askDialog(o){const R=ST.R;R.askTitle.textContent=o.title;R.askTxt.textContent=o.text||'';
  R.askOpts.innerHTML=(o.radios||[]).map(([v,l,c])=>`<label class="pe-chk"><input type="radio" name="pe-askopt" value="${esc(v)}"${c?' checked':''}>${esc(l)}</label>`).join('');
  R.askBtns.innerHTML=o.buttons.map(([l,pri],i)=>`<button type="button" class="pe-btn${pri?' pe-pri':''}" data-ask="${i}">${esc(l)}</button>`).join('');
  ST.askCb=o.buttons;R.ask.hidden=false;const b=R.askBtns.querySelector('button');b&&b.focus()}
function askAnswer(i){const R=ST.R,cb=ST.askCb&&ST.askCb[i];if(!cb)return;const v=(R.askOpts.querySelector('input:checked')||{}).value;R.ask.hidden=true;ST.askCb=null;cb[2]&&cb[2](v)}

/* ---------- Definir totalmente / Reparar / Avaliar ---------- */
function fullyDefine(){if(!ST.ready)return toast('Solver não carregado.');
  let r;try{r=call(E.autodim,{sketch:ST.sk,values:curValues()})}catch(e){return toast('Definir totalmente: '+errMsg(e))}
  if(!r||r.ok===false&&r.err)return toast('Definir totalmente: '+(r&&r.err||'falhou'));
  const cs=Array.isArray(r.cons)?r.cons:[],ds=Array.isArray(r.dims)?r.dims:[];
  if(!cs.length&&!ds.length)return toast(stateText().c==='over'?'Nada a adicionar, mas há conflitos: use Reparar esboço.':'O esboço já está totalmente definido.');
  act(()=>{for(const c of cs)if(c&&RN[c.t]&&Array.isArray(c.e))ST.sk.cons.push({id:nid('k'),t:c.t,e:c.e});
    for(const d of ds){if(!d||!DN[d.t]||!Array.isArray(d.e))continue;const o={id:nid('d'),name:nextDimName(),t:d.t,e:d.e,expr:'0',driven:false};reindex();
      const m=Number.isFinite(+d.v)?+d.v:measureDim(o);o.expr=d.expr!=null?String(d.expr):num(r2(m));
      if(Array.isArray(d.at))o.at=d.at;else{const g=o.e.map(id=>refPt(id)).filter(Boolean);const c=g.length?g.reduce((a,b)=>V.add(a,b),[0,0]).map(v=>v/g.length):[0,0];o.at=[r2(c[0]+15),r2(c[1]+15)]}
      ST.sk.dims.push(o)}});
  toast(`Definir totalmente: ${ds.length} cota(s) e ${cs.length} relação(ões) adicionadas.${stateText().c==='over'?' Ainda há conflitos: use Reparar esboço.':''}`)}
function checkContour(){rebuild();const c=ST.chk||{ok:false,errs:[]};ST.marks=(c.errs||[]).filter(e=>Array.isArray(e.at)).map(e=>[+e.at[0],+e.at[1],e.msg]);refresh();
  toast(c.ok?'Contorno fechado · sem autointerseções · recortes internos ao contorno · peça válida.':'Contorno inválido: '+((c.errs||[]).map(e=>e.msg).join(' · ')||'verifique o desenho'))}
function recognize(){const p=ST.part||{};if(!Array.isArray(p.rings)||!p.rings.length)return toast('A peça não tem contorno para reconhecer.');
  let r;try{r=call(E.recognize,{rings:p.rings,tol:0.05,angTol:1})}catch(e){return toast('Reconhecer: '+errMsg(e))}
  if(!r||!r.sketch)return toast('Reconhecer: '+(r&&r.err||'nada reconhecido'));
  askDialog({title:'Reconhecer retas e arcos',text:`O esboço atual será substituído pelo reconhecido (desvio máximo ${fmt(+r.maxDev,3)} mm). Ctrl+Z desfaz.`,
    buttons:[['Substituir',true,()=>{act(()=>{const keep=ST.sk;ST.sk=normSketch(r.sketch);ST.sk.name=keep.name;ST.sk.feats=keep.feats;clearSel()});fit();render();toast('Esboço reconhecido.')}],['Cancelar',false]]})}

/* ---------- recursos de marcenaria ---------- */
function newFeature(t){const def=FEAT[t];if(!def)return;if(ST.sk.feats.length>=LIM.feats)return toast(`Limite de ${LIM.feats} recursos atingido.`);
  if(ST.featEdit)featCancel();if(ST.modKey)closeModify(true);
  const b=snap();let k=1;while(ST.sk.feats.some(f=>f.name===def.n+k))k++;
  const p={...def.def};if(t==='holeRow'&&ST.params.some(g=>g.name.toLowerCase()==='nfuros'))p.n=ST.params.find(g=>g.name.toLowerCase()==='nfuros').name;
  const ref=[...ST.sel].filter(id=>ent(id)||ST.fmap.get(id));
  const f={id:nid('f'),name:def.n+k,t,on:true,p,ref,...(def.names?{names:{...def.names}}:{})};ST.sk.feats.push(f);ST.tool='select';
  ST.featEdit={f,b,isNew:true};ST.ptab='pm';ST.pmMode=null;rebuild();refresh({force:true});
  setPrompt(def.pos?`${def.n}: ajuste os valores no painel ou clique no desenho para posicionar.`:`${def.n}: ajuste os valores e a referência no painel.`)}
function editFeature(id){const f=ST.fmap.get(id);if(!f)return;if(ST.featEdit&&ST.featEdit.f.id!==id)featOk();if(ST.modKey)closeModify(true);
  ST.featEdit={f,b:snap(),isNew:false};clearSel();ST.featEdit={f,b:snap(),isNew:false};ST.sel=new Set([id]);ST.ptab='pm';refresh({force:true})}
/* Offset de contorno vira geometria de esboço (como Offset de entidades); o contorno original fica como construção */
function featToSketch(){const fe=ST.featEdit;if(!fe||fe.f.t!=='offset')return;const fid=fe.f.id,d=dv(`f:${fid}:d`);
  if(!Number.isFinite(d)||!d)return toast('Converter em esboço: distância inválida.');
  ST.featEdit=null;restore(fe.b);let ids=(fe.f.ref||[]).filter(id=>ent(id));
  if(!ids.length){const P=new Map(ST.sk.ents.filter(e=>e.t==='pt').map(e=>[e.id,e]));let lo=null;   // o ponto mais baixo é do contorno externo
    for(const e of ST.sk.ents)if(!e.aux&&(e.t==='line'||e.t==='arc'||e.t==='circle'))for(const k of e.t==='circle'?['c']:['a','b']){const q=P.get(e[k]);const y=q&&q.y-(e.t==='circle'?+e.r:0);if(q&&(!lo||y<lo.y))lo={y,id:e.id}}
    ids=lo?G.chainOf(ST.sk,null,lo.id,{}):[]}
  if(!ids.length)return toast('Converter em esboço: contorno não encontrado.');
  let r;try{r=G.ops.offset(clone(ST.sk),{ids,d})}catch(e){r={err:errMsg(e)}}
  if(!r||r.err||!r.sketch)return toast('Converter em esboço: '+(r&&r.err||'não foi possível aplicar'));
  act(()=>{ST.sk=normSketch(r.sketch);for(const e of ST.sk.ents)if(ids.includes(e.id))e.aux=true;
    ST.sk.feats=ST.sk.feats.filter(f=>f.id!==fid);for(const f of ST.sk.feats)f.ref=f.ref.filter(x=>x!==fid);clearSel()});
  toast(`${fe.f.name} convertido em esboço: ${ids.length} entidade(s) de offset; o contorno original virou construção.`)}
function featOk(){const fe=ST.featEdit;if(!fe)return;const errs=(ST.dl||[]).filter(x=>x.src==='feat'&&x.f.id===fe.f.id&&derr(x.key));
  if(errs.length&&fe.f.on!==false){toast(`${errs[0].name}: ${derr(errs[0].key)}`);return false}
  ST.featEdit=null;commit(fe.b);refresh({force:true});toast(`${fe.f.name} ${fe.isNew?'criado':'atualizado'}.`);return true}
function featCancel(){const fe=ST.featEdit;if(!fe)return;ST.featEdit=null;restore(fe.b);clearSel();rebuild();refresh({force:true})}
function toggleFeat(id){const f=ST.fmap.get(id);if(!f)return;act(()=>{f.on=f.on===false});toast(`${f.name} ${f.on===false?'suprimido':'ativado'}.`)}

/* ---------- painel esquerdo (PropertyManager) ---------- */
function renderPM(o={}){const R=ST.R;if(!R)return;const b=R.pbody;
  R.ptabs.innerHTML=[['tree','Árvore de recursos'],['pm','Propriedades'],['cfg','Configurações (variantes)'],['lib','Biblioteca de peças-modelo']].filter(([i])=>cmdOk('ptab:'+i)).map(([i,t])=>`<button type="button" role="tab" aria-selected="${ST.ptab===i}" data-ptab="${i}" title="${t}" aria-label="${t}">${ic(i,18)}</button>`).join('');
  if(!o.force&&b.contains(document.activeElement)&&isField(document.activeElement))return;
  if(ST.ptab==='tree')return renderTree(b);if(ST.ptab==='cfg')return renderCfg(b);if(ST.ptab==='lib')return renderLib(b);
  if(ST.featEdit)return renderFeatPM(b);
  if(ST.pmMode==='options')return renderOptions(b);
  if(ST.pmMode==='tool'&&(TOOLPM[ST.tool]||SELTOOLS.includes(ST.tool)))return renderToolPM(b);
  if(ST.pmMode==='measure'||ST.tool==='measure')return renderMeasure(b);
  if(ST.pmMode==='props')return renderProps(b);
  if(ST.selDim&&dlBy(ST.selDim))return renderDimPM(b);
  if(ST.selCons&&consBy(ST.selCons))return renderConPM(b);
  if(ST.pmMode==='repair')return renderRepair(b);
  const f=[...ST.sel].map(id=>ST.fmap.get(id)).find(Boolean);if(f&&ST.sel.size===1){ST.featEdit={f,b:snap(),isNew:false};return renderFeatPM(b)}
  if(!selEnts().length||ST.pmMode==='rels')return renderRels(b);
  renderEntPM(b)}
const head=(icn,t,ok)=>`<div class="pe-pm-head">${ic(icn)}<span>${esc(t)}</span><span class="pe-sp"></span>${ok?`<span class="pe-okx"><button type="button" data-pm="ok" title="OK" aria-label="OK">${ic('okk',16)}</button>${ok==='x'?`<button type="button" data-pm="cancel" title="Cancelar" aria-label="Cancelar">${ic('xx',16)}</button>`:''}</span>`:''}</div>`;
const roll=(t,body,open=true)=>`<details class="pe-roll"${open?' open':''}><summary>${t}</summary><div class="pe-rb">${body}</div></details>`;
function dimListHTML(list=(ST.dl||[]).filter(x=>x.src==='dim'||x.f.on!==false)){
  return roll(`Cotas <span class="pe-note">· ${list.length}</span>`,`<div class="pe-dimlist">${list.map(x=>{const v=Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key],red=!x.driven&&derr(x.key)||ST.sol&&ST.sol.cd.has(x.key);
    return `<button type="button" data-dk="${esc(x.key)}" class="${ST.selDim===x.key?'pe-dsel':''} ${red?'pe-red':''} ${x.driven?'pe-drv':''}" title="${esc(isLit(x.expr)?x.name:x.name+' = '+x.expr)}"><span>${!isLit(x.expr)&&!x.driven?'<span class="pe-s">Σ</span> ':''}${esc(x.name)}</span><span>${x.driven?'('+fmt(v)+')':fmt(v)}</span></button>`}).join('')||'<span class="pe-note">Nenhuma cota.</span>'}</div>
    <div class="pe-note">Clique para selecionar · duplo clique para modificar.</div>`)}
function relLine(c){const bad=ST.sol&&(ST.sol.cc.has(c.id)||ST.sol.rc.has(c.id));
  return `<div class="${bad?'pe-bad':''} ${ST.selCons===c.id?'pe-act':''}" data-cid="${esc(c.id)}">${ic(RI[c.t]||'rel',15)}${esc(RN[c.t]||c.t)} <small class="pe-note">· ${esc((c.e||[]).join(', '))}${bad?' · em conflito':''}</small><button type="button" class="pe-x" data-xr="${esc(c.id)}" title="Excluir relação" aria-label="Excluir relação">✕</button></div>`}
function renderRels(b){const st=stateText();
  b.innerHTML=head('rel','Exibir/excluir relações')+roll('Relações',`<div class="pe-lst">${ST.sk.cons.map(relLine).join('')||'<div class="pe-note">Nenhuma relação.</div>'}</div>
    <div class="pe-info">${stateDot(st.c)}${esc(st.t)}</div><div class="pe-note">Selecione entidades no desenho para adicionar relações. ✕ exclui.</div>`)+dimListHTML()}
function renderConPM(b){const c=consBy(ST.selCons);
  b.innerHTML=head(RI[c.t]||'rel',`Relação · ${RN[c.t]||c.t}`,true)+roll('Entidades',`<div class="pe-lst">${(c.e||[]).map(id=>{const e=ent(id);return `<div data-sel="${esc(id)}">${ic(e?e.t==='pt'?'point':e.t==='line'?'line':e.t==='arc'?'arc3':'circle':'xx',15)}${esc(e?TN[e.t]:'?')} ${esc(id)}</div>`}).join('')}</div>
    ${ST.sol&&(ST.sol.cc.has(c.id)||ST.sol.rc.has(c.id))?'<div class="pe-bad-box">Esta relação está em conflito ou é redundante.</div>':''}<div class="pe-btnrow"><button type="button" class="pe-btn" data-xr="${esc(c.id)}">Excluir relação</button></div>`)}
function renderRepair(b){const s=ST.sol||{cc:new Set(),cd:new Set(),rc:new Set(),rd:new Set(),free:new Set()},st=stateText();
  const cd=(ST.dl||[]).filter(x=>x.src==='dim'&&(s.cd.has(x.key)||s.rd.has(x.key))),cc=ST.sk.cons.filter(c=>s.cc.has(c.id)||s.rc.has(c.id));
  const errs=(ST.dl||[]).filter(x=>activeKey(x)&&!x.driven&&derr(x.key)&&!cd.includes(x)),perr=ST.params.filter(g=>gerr(g.name)),cerr=ST.chk&&!ST.chk.ok?ST.chk.errs||[]:[];
  const nfree=s.free.size;
  b.innerHTML=head('repair','Reparar esboço')+`<div class="pe-rb"><div class="pe-state pe-${st.c}">${stateDot(st.c)}<b>${esc(st.t)}</b></div>
    ${ST.solveErr?`<div class="pe-bad-box">${esc(ST.solveErr)}</div>`:''}
    ${cd.map(x=>`<div class="pe-repl"><b class="pe-overt">${esc(x.name)} ${s.cd.has(x.key)?'em conflito':'redundante'}</b><span class="pe-note">${esc(DN[x.d.t]||x.d.t)} de ${esc((x.d.e||[]).join(', '))}.</span><div class="pe-btnrow"><button type="button" class="pe-btn pe-bsm" data-drv="${esc(x.key)}">Tornar acionada</button><button type="button" class="pe-btn pe-bsm" data-del="${esc(x.key)}">Excluir cota</button><button type="button" class="pe-btn pe-bsm" data-mod="${esc(x.key)}">Modificar…</button></div></div>`).join('')}
    ${cc.map(c=>`<div class="pe-repl"><b class="pe-overt">${esc(RN[c.t]||c.t)} ${s.cc.has(c.id)?'em conflito':'redundante'}</b><span class="pe-note">Entidades: ${esc((c.e||[]).join(', '))}</span><div class="pe-btnrow"><button type="button" class="pe-btn pe-bsm" data-xr="${esc(c.id)}">Excluir relação</button></div></div>`).join('')}
    ${errs.map(x=>`<div class="pe-repl"><b class="pe-overt">${esc(x.name)}</b><span class="pe-errtxt">${esc(derr(x.key))}</span><div class="pe-btnrow"><button type="button" class="pe-btn pe-bsm" data-mod="${esc(x.key)}">Modificar…</button><button type="button" class="pe-btn pe-bsm" data-c="eq">Equações…</button></div></div>`).join('')}
    ${perr.map(g=>`<div class="pe-repl"><b class="pe-overt">Variável ${esc(g.name)}</b><span class="pe-errtxt">${esc(gerr(g.name))}</span><div class="pe-btnrow"><button type="button" class="pe-btn pe-bsm" data-c="eq">Equações…</button></div></div>`).join('')}
    ${cerr.map(e=>`<div class="pe-repl"><b class="pe-overt">Contorno</b><span class="pe-errtxt">${esc(e.msg)}</span>${Array.isArray(e.at)?`<div class="pe-btnrow"><button type="button" class="pe-btn pe-bsm" data-goto="${esc(e.at.join(','))}">Mostrar</button></div>`:''}</div>`).join('')}
    ${nfree?`<div class="pe-repl"><b class="pe-undert">Livre: ${nfree} entidade(s)</b><span class="pe-note">Sem cota ou relação que as defina. Podem ser arrastadas.</span></div><button type="button" class="pe-btn" data-c="fully">Definir totalmente (${s.dof} GL)</button>`:''}
    ${!cd.length&&!cc.length&&!errs.length&&!perr.length&&!cerr.length&&!nfree&&!ST.solveErr?'<div class="pe-note">Nenhum problema encontrado.</div>':''}</div>`}
function renderDimPM(b){const x=dlBy(ST.selDim),v=Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key],err=!x.driven&&derr(x.key)||(ST.sol&&ST.sol.cd.has(x.key)?'Sobredefine o esboço':''),users=usersOf(x.name);
  const ctl=x.src==='dim'?`${esc(DN[x.d.t]||x.d.t)} · ${esc((x.d.e||[]).join(', '))}`:`Parâmetro “${esc(x.label)}” de ${esc(x.f.name)}`;
  b.innerHTML=head('dim',x.src==='dim'?'Cota':'Parâmetro de recurso',true)+roll('Valor principal',`
    <div class="pe-pv"><label for="pe-pmName">Nome</label><div class="pe-row"><input id="pe-pmName" data-pf="name" value="${esc(x.short)}" maxlength="60"><span class="pe-suf">@${esc(x.src==='dim'?skName():x.f.name)}</span></div></div>
    <div class="pe-pv"><label for="pe-pmVal">Valor ou equação</label><div class="pe-row"><input id="pe-pmVal" data-pf="val" class="${err?'pe-err':''}" value="${esc(x.driven?inum(ST.meas[x.key]):!isLit(x.expr)?'= '+x.expr:inum(litVal(x.expr)))}"${x.driven?' disabled':''} spellcheck="false" autocomplete="off" maxlength="241"><span class="pe-suf">${x.unit==='un'?'un':x.unit==='deg'?'°':'mm'}</span></div></div>
    <div class="pe-info">${!isLit(x.expr)&&!x.driven?'<b class="pe-s">Σ</b>':''}Avalia para <b class="pe-code">${fmt(v,3)}</b></div>
    ${err?`<div class="pe-bad-box">${esc(err)}</div>`:''}
    ${x.src==='dim'?`<label class="pe-chk"><input type="checkbox" data-pf="drv"${x.driven?' checked':''}>Cota acionada (referência)</label>`:''}
    <div class="pe-note">${ctl}</div><div class="pe-note">Use em equações como <span class="pe-code">"${esc(x.name)}"</span></div>
    ${users.length?`<div class="pe-note">Usada por: ${users.map(u=>`<span class="pe-code">${esc(u)}</span>`).join(' ')}</div>`:''}
    <div class="pe-btnrow"><button type="button" class="pe-btn" data-mod="${esc(x.key)}">Modificar…</button><button type="button" class="pe-btn" data-c="eq">Equações…</button>${x.src==='dim'?`<button type="button" class="pe-btn" data-del="${esc(x.key)}">Excluir</button>`:`<button type="button" class="pe-btn" data-feat-edit="${esc(x.f.id)}">Editar recurso…</button>`}</div>`)
    +(x.src==='dim'?roll('Comentário',`<div class="pe-pv"><input data-pf="desc" value="${esc(x.d.desc||'')}" placeholder="Descrição da cota" maxlength="200" aria-label="Comentário"></div>`,false):'')+dimListHTML()}
function entInfo(e){const row=(n,v,u='mm',key)=>`<label class="pe-fld"><span class="pe-lbl pe-note">${n}</span><input value="${esc(inum(v))}"${key?` data-coord="${key}"`:' disabled'}><span class="pe-u">${u}</span></label>`;
  if(e.t==='pt'){const p=pos(e.id),fr=isFree(e);return row('X',p[0],'mm',fr?'x':'')+row('Y',p[1],'mm',fr?'y':'')+(fr?'<div class="pe-note">Ponto livre: digite X/Y para movê-lo (o solver respeita as relações).</div>':'')}
  if(e.t==='line'){const a=pos(e.a),c=pos(e.b),d=V.sub(c,a);let ang=angOf(d)*180/Math.PI;if(ang<0)ang+=180;return row('Comp.',V.len(d))+row('∠',ang,'graus')+row('X₁',a[0])+row('Y₁',a[1])+row('X₂',c[0])+row('Y₂',c[1])}
  if(e.t==='circle'){const c=pos(e.c);return row('Xc',c[0])+row('Yc',c[1])+row('R',+e.r)}
  if(e.t==='arc'){const g=arcG(e);return row('Xc',g.c[0])+row('Yc',g.c[1])+row('R',g.r)+row('∠',g.sw*180/Math.PI,'graus')}
  if(e.t==='spline'){let L=NaN;try{L=G.measure(G.shape(ST.sk,null,e.id)).len}catch(x){}return row('Nós',e.p.length,'')+row('Comp.',L)+`<div class="pe-note">${e.closed?'Fechada':'Aberta'} · arraste os nós para editar; botão direito insere nó; Del num nó o exclui. Cotas e relações vão nos pontos (nós).</div>`}return ''}
function renderEntPM(b){const ids=selEnts(),one=ids.length===1?ent(ids[0]):null,bad=badEnts();
  const rels=ST.sk.cons.filter(c=>(c.e||[]).some(x=>ids.includes(x)));const ctrl=(ST.dl||[]).filter(x=>x.src==='dim'&&(x.d.e||[]).some(id=>ids.includes(id)||one&&entPts(one).includes(id)));
  const st=one?(bad.has(one.id)?['over','Sobredefinida']:isFree(one)?['under','Subdefinida (pode arrastar)']:['full','Totalmente definida']):null;
  const opts=relOptions(ids);
  b.innerHTML=head(one?one.t==='pt'?'point':one.t==='line'?(one.aux?'cline':'line'):one.t==='arc'?'arc3':one.t==='spline'?'spline':'circle':'select',one?`${TN[one.t]} · ${one.id}`:`${ids.length} entidades`,true)
    +roll('Relações existentes',`<div class="pe-lst">${rels.map(relLine).join('')||'<div class="pe-note">Nenhuma.</div>'}</div>${st?`<div class="pe-info">${stateDot(st[0])}${st[1]}</div>`:''}`)
    +roll('Adicionar relações',opts.length?`<div class="pe-relbtns">${opts.map(r=>`<button type="button" data-rel="${r}">${ic(RI[r],15)}${esc(RN[r])}</button>`).join('')}</div>`:'<div class="pe-note">Nenhuma relação se aplica a esta seleção.</div>')
    +roll('Cotas que controlam',`<div class="pe-dimlist">${ctrl.map(x=>`<button type="button" data-dk="${esc(x.key)}" class="${derr(x.key)?'pe-red':''} ${x.driven?'pe-drv':''}"><span>${!isLit(x.expr)&&!x.driven?'<span class="pe-s">Σ</span> ':''}${esc(x.name)}</span><span>${fmt(Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key])}</span></button>`).join('')||'<span class="pe-note">Nenhuma.</span>'}</div>
      <button type="button" class="pe-btn" data-c="adddim">Adicionar cota nesta seleção</button>`)
    +roll('Propriedades',(one&&one.t==='spline'?entInfo(one):propBar(ids,one))+(one&&one.t!=='pt'?`<label class="pe-chk"><input type="checkbox" data-pf="aux"${one.aux?' checked':''}>Geometria de construção</label><label class="pe-chk"><input type="checkbox" data-pf="pq"${one.pq?' checked':''}>Pique (referência no Aspire)</label>`:''))
    +`<div class="pe-rb"><div class="pe-btnrow"><button type="button" class="pe-btn" data-c="delete">Excluir seleção</button></div></div>`}
function renderToolPM(b){const t=ST.tool,f=TOOLPM[t]||[],D=ST.draw,n=selEnts().length,sel=SELTOOLS.includes(t);
  if(t==='slpattern')return renderLpPM(b);if(t==='smirror')return renderMirPM(b);if(t==='sreduce')return renderRedPM(b);
  b.innerHTML=head(CMD[t][1],CMD[t][0],'x')+`<div class="pe-rb"><div class="pe-note">${esc(PROMPT[t]||'')}</div>
    ${f.map(([k,l,u])=>`<div class="pe-pv"><label for="pe-tp-${k}">${esc(l)}</label><div class="pe-row"><input id="pe-tp-${k}" data-tp="${k}" value="${esc(ST.tp[k])}" spellcheck="false" maxlength="240"><span class="pe-suf">${esc(u)}</span></div></div>`).join('')}
    ${sel?`<div class="pe-info">${n} entidade(s) selecionada(s)${D.step==='sel'?' · clique entidades para selecionar':''}</div>
      <div class="pe-btnrow">${D.step==='sel'&&!APPLY.includes(t)?'<button type="button" class="pe-btn pe-pri" data-c="toolnext">Próximo (Enter)</button>':''}${APPLY.includes(t)?'<button type="button" class="pe-btn pe-pri" data-c="toolapply">Aplicar</button>':''}</div>`:''}</div>`}
function toolApply(){const t=ST.tool,ents=selEnts();
  if(t==='sreduce')return reduceNodes(ents);
  if(!ents.length)return toast('Selecione as entidades primeiro.');
  if(t==='sfitarc')return fitArc(ents);
  if(t==='soffset'){const d=tp('off');if(Number.isFinite(d)&&d!==0&&runOp('offset',{ids:ents,d}))setTool('select')}
  if(t==='slpattern'){const a=lpArgs(ents);if(a.err)return toast(a.err);if(a.n1*a.n2<2)return toast('O padrão precisa de 2 instâncias ou mais.');
    if(runOp('lpattern',a,r=>`Padrão linear ${a.n1} × ${a.n2}${a.skip.length?` (${a.skip.length} pulada(s))`:''} aplicado.${(r.dims||[]).length?` Cota(s) do passo: ${r.dims.map(id=>(r.sketch.dims.find(d=>d.id===id)||{}).name).join(', ')}.`:''}`))setTool('select')}}
/* ---------- padrão linear (PropertyManager do SolidWorks): direções, passo/distância total, pular instâncias, cotar o passo ---------- */
const LPN={n1:'Direção 1: instâncias',d1:'Direção 1: espaçamento',ang1:'Direção 1: ângulo',n2:'Direção 2: instâncias',d2:'Direção 2: espaçamento',ang2:'Direção 2: ângulo'};
function lpArgs(ids){const L=ST.lp,o={ids,mode:L.mode==='total'?'total':'pitch',seedOnly:!!L.seedOnly,dim:!!L.dim,rev1:!!L.rev1,rev2:!!L.rev2};
  for(const k of Object.keys(LPN)){if(k==='ang2'&&!String(L.ang2??'').trim())continue;let v;try{v=evalNum(L[k])}catch(e){return{err:`${LPN[k]}: ${errMsg(e)}`}}if(k[0]==='n'&&!Number.isInteger(v))return{err:`${LPN[k]}: use um número inteiro (${fmt(v,3)}).`};o[k]=v}
  if(!(o.n1>=1&&o.n2>=1))return{err:'Instâncias: mínimo 1 em cada direção.'};
  for(const n of[1,2]){const id=L['dir'+n];if(id&&ent(id)&&ent(id).t==='line')o['dir'+n]=id}
  o.skip=L.skip.map(k=>k.split(',').map(Number)).filter(([i,j])=>i<o.n1&&j<o.n2&&(i||j)&&!(o.seedOnly&&i&&j));return o}
/* vetores do passo só para desenhar as marcas das instâncias (a geometria vem do ops.lpattern) */
function lpDirs(a){const dv=(id,ang)=>{const l=id&&ent(id);if(l&&l.t==='line')return V.unit(lineDir(l));const r=(+ang||0)*Math.PI/180;return[Math.cos(r),Math.sin(r)]};
  let u1=dv(a.dir1,a.ang1),u2=a.dir2?dv(a.dir2):Number.isFinite(a.ang2)?dv(null,a.ang2):V.perp(u1);if(a.rev1)u1=V.mul(u1,-1);if(a.rev2)u2=V.mul(u2,-1);
  const st=(d,n)=>n>1&&Number.isFinite(d)?(a.mode==='total'?d/(n-1):d):0;return{v1:V.mul(u1,st(a.d1,a.n1)),v2:V.mul(u2,st(a.d2,a.n2))}}
function lpMarks(a,seed,skip){const o=[];if(!seed||!(a.n1*a.n2<=500))return o;const sk=new Set(skip.map(String)),{v1,v2}=lpDirs(a);
  for(let j=0;j<a.n2;j++)for(let i=0;i<a.n1;i++){if(!i&&!j||a.seedOnly&&i&&j)continue;const q=V.add(seed,V.add(V.mul(v1,i),V.mul(v2,j)));if(Number.isFinite(q[0])&&Number.isFinite(q[1]))o.push([i,j,q,sk.has(i+','+j)])}return o}
function lpPreview(){ST.lpv=null;if(ST.tool!=='slpattern')return;const ids=selEnts().filter(id=>id!==ORG);if(!ids.length)return;const a=lpArgs(ids);if(a.err){ST.lpv={err:a.err,marks:[],paths:[]};return}
  const b=selBox(ids),marks=lpMarks(a,b?[(b.x0+b.x1)/2,(b.y0+b.y1)/2]:null,ST.lp.skip);let paths=[],err='';
  try{const r=G.ops.lpattern(ST.sk,{...a,dim:false});if(!r||r.err)err=r&&r.err||'';else{const M=new Map(r.sketch.ents.map(e=>[e.id,e])),P=id=>{const e=M.get(id);return e?[+e.x,+e.y]:null};
    paths=(r.created||[]).map(id=>M.get(id)).filter(e=>e&&e.t!=='pt').map(e=>entD(e,P,r.sketch)).filter(Boolean)}}catch(e){err=errMsg(e)}
  ST.lpv={paths,marks,err}}
/* recurso lpattern: marcas a partir do 1º recurso de referência; inverter = passo negativo (o recurso não tem rev) */
function featLpv(f){if(!String(f.p.n1??'').trim())return null;const g=k=>dv(`f:${f.id}:${k}`),dir=f.dir||[];
  const a={n1:g('n1'),n2:String(f.p.n2??'').trim()?g('n2'):1,d1:g('d1'),d2:g('d2'),ang1:g('ang1')||0,ang2:g('ang2'),dir1:dir[0]||null,dir2:dir[1]||null,mode:+g('total')?'total':'pitch',seedOnly:!!+g('seed')};
  if(!(a.n1>=1&&a.n2>=1))return null;const r=(f.ref||[]).map(id=>ST.fmap.get(id)).find(Boolean);return{marks:lpMarks(a,r&&featAt(r),f.skip||[]),paths:[]}}
const lpvNow=()=>ST.featEdit&&ST.featEdit.f.t==='lpattern'?featLpv(ST.featEdit.f):ST.tool==='slpattern'?ST.lpv:null;
function instSVG(k){const L=lpvNow();if(!L)return '';let s=(L.paths||[]).map(d=>`<path class="pe-prev" d="${d}"/>`).join('');
  for(const[i,j,p,sk]of L.marks||[])s+=`<g class="pe-inst${sk?' pe-skip':''}" data-inst="${i},${j}"><title>Instância (${i+1}, ${j+1}): clique para ${sk?'voltar':'pular'}</title><circle cx="${p[0]}" cy="${-p[1]}" r="${6*k}"/>${sk?`<path d="M${p[0]-4*k} ${-p[1]-4*k}l${8*k} ${8*k}M${p[0]+4*k} ${-p[1]-4*k}l${-8*k} ${8*k}"/>`:''}</g>`;
  return s}
function toggleSkip(key){const[i,j]=key.split(',').map(Number);if(!(i||j))return;const fe=ST.featEdit;
  if(fe&&fe.f.t==='lpattern'){const f=fe.f,sk=(f.skip||[]).filter(q=>String(q)!==key);if(sk.length===(f.skip||[]).length)sk.push([i,j]);if(sk.length)f.skip=sk;else delete f.skip;rebuild();refresh({force:true});return}
  const L=ST.lp,n=L.skip.indexOf(key);if(n<0)L.skip.push(key);else L.skip.splice(n,1);lpPreview();render();renderPM({force:true})}
function lpSetDir(n,id){const fe=ST.featEdit;ST.lpPick=0;
  if(fe&&fe.f.t==='lpattern'){const d=(fe.f.dir||[null,null]).slice(0,2);d[n-1]=id;if(d.some(Boolean))fe.f.dir=d;else delete fe.f.dir;rebuild()}
  else{ST.lp['dir'+n]=id;lpPreview()}refresh({force:true});setPrompt(id?`Direção ${n}: linha ${id}.`:`Direção ${n} pelo ângulo.`)}
const negExpr=e=>{const x=String(e??'').trim();if(!x)return x;if(isLit(x))return num(-litVal(x));const m=/^-\((.*)\)$/.exec(x);return m?m[1]:`-(${x})`};
function lpFlag(k,on){const fe=ST.featEdit;
  if(fe&&fe.f.t==='lpattern'){const f=fe.f;if(k==='total'||k==='seed'){if(on)f.p[k]='1';else{delete f.p[k];if(f.names)delete f.names[k]}}else if(k==='rev1'||k==='rev2'){const d=k==='rev1'?'d1':'d2';if(on!==dv(`f:${f.id}:${d}`)<0)f.p[d]=negExpr(f.p[d])}rebuild();refresh({force:true});return}
  ST.lp[k]=on;lpPreview();refresh({force:true})}
const chk=(attr,k,on,l,dis)=>`<label class="pe-chk"><input type="checkbox" ${attr}="${k}"${on?' checked':''}${dis?' disabled':''}>${esc(l)}</label>`;
const dirRow=(n,id)=>`<div class="pe-pv"><label>Linha de direção ${n}</label><div class="pe-row"><span class="pe-note">${id?'linha '+esc(id):'pelo ângulo'}</span><span class="pe-sp"></span><button type="button" class="pe-btn pe-bsm${ST.lpPick===n?' pe-on':''}" data-c="lpdir${n}">${ST.lpPick===n?'Clique numa linha…':'Escolher linha'}</button>${id?`<button type="button" class="pe-x" data-c="lpdirx${n}" title="Voltar ao ângulo" aria-label="Voltar ao ângulo">✕</button>`:''}</div></div>`;
const skipRow=n=>`<div class="pe-info">${n?`${n} instância(s) pulada(s)`:'Nenhuma instância pulada'}${n?'<span class="pe-sp"></span><button type="button" class="pe-btn pe-bsm" data-c="lpskipclr">Limpar</button>':''}</div><div class="pe-note">Clique na marca de uma instância (círculo) na prévia para pulá-la ou trazê-la de volta.</div>`;
function renderLpPM(b){const L=ST.lp,n=selEnts().length,tot=L.mode==='total';lpPreview();
  const fld=(k,l,u,ph)=>`<div class="pe-pv"><label for="pe-lp-${k}">${esc(l)}</label><div class="pe-row"><input id="pe-lp-${k}" data-lp="${k}" value="${esc(L[k]??'')}"${ph?` placeholder="${esc(ph)}"`:''} spellcheck="false" maxlength="240"><span class="pe-suf">${esc(u)}</span></div></div>`;
  b.innerHTML=head('lpattern','Padrão linear de esboço','x')+`<div class="pe-rb"><div class="pe-note">${esc(PROMPT.slpattern)}</div><div class="pe-info">${n} entidade(s) selecionada(s)</div></div>`
    +roll('Direção 1',fld('n1','Instâncias','un')+fld('d1',tot?'Distância total':'Espaçamento','mm')+(L.dir1?'':fld('ang1','Ângulo','°'))+dirRow(1,L.dir1)+chk('data-lpc','rev1',L.rev1,'Inverter direção'))
    +roll('Direção 2',fld('n2','Instâncias','un')+fld('d2',tot?'Distância total':'Espaçamento','mm')+(L.dir2?'':fld('ang2','Ângulo','°','perpendicular à direção 1'))+dirRow(2,L.dir2)+chk('data-lpc','rev2',L.rev2,'Inverter direção')+chk('data-lpc','seedOnly',L.seedOnly,'Só a semente na direção 2'))
    +roll('Opções',`<label class="pe-chk"><input type="radio" name="pe-lpm" data-lpm="pitch"${tot?'':' checked'}>Espaçamento (entre instâncias)</label><label class="pe-chk"><input type="radio" name="pe-lpm" data-lpm="total"${tot?' checked':''}>Distância total (da semente à última)</label>
      ${chk('data-lpc','dim',L.dim,'Cotar o passo (cota que dirige o padrão)')}${skipRow(L.skip.length)}`)
    +`<div class="pe-rb">${ST.lpv&&ST.lpv.err?`<div class="pe-bad-box">${esc(ST.lpv.err)}</div>`:''}<div class="pe-btnrow"><button type="button" class="pe-btn pe-pri" data-c="toolapply">Aplicar</button></div></div>`}
/* ---------- espelho de esboço: linha, horizontal, vertical ou ponto ---------- */
const mirArgs=(ids,at)=>{const M=ST.mir;return{ids,mode:M.mode,...(M.mode==='line'?{}:{at}),copy:M.copy,rel:M.mode!=='point'&&M.rel}};
function mirApply(){const ents=selEnts();if(!ents.length)return toast('Selecione as entidades primeiro.');if(runOp('mirror',mirArgs(ents,ST.mir.at)))setTool('select')}
function renderMirPM(b){const M=ST.mir,n=selEnts().length,D=ST.draw,rad=(nm,attr,v,l,on)=>`<label class="pe-chk"><input type="radio" name="${nm}" ${attr}="${v}"${on?' checked':''}>${esc(l)}</label>`;
  b.innerHTML=head('mirror','Espelhar entidades','x')+`<div class="pe-rb"><div class="pe-note">${esc(PROMPT.smirror)}</div><div class="pe-info">${n} entidade(s) selecionada(s)${D.step==='sel'?' · clique entidades para selecionar':''}</div></div>`
    +roll('Espelhar em',[['line','Linha (clique na linha de espelho)'],['h','Horizontal'],['v','Vertical'],['point','Ponto (simetria central)']].map(([v,l])=>rad('pe-mirm','data-mirm',v,l,M.mode===v)).join(''))
    +(M.mode==='line'?'':roll('Referência',[['click','Ponto clicado'],['origin','Origem'],['center','Centro da peça']].map(([v,l])=>rad('pe-mira','data-mira',v,l,M.at===v)).join('')))
    +roll('Opções',chk('data-mirc','copy',M.copy,'Manter original')+chk('data-mirc','rel',M.rel&&M.mode!=='point','Adicionar relações de simetria',M.mode==='point'))
    +`<div class="pe-rb"><div class="pe-btnrow">${D.step==='sel'?'<button type="button" class="pe-btn pe-pri" data-c="toolnext">Próximo (Enter)</button>':''}${M.mode!=='line'&&M.at!=='click'?'<button type="button" class="pe-btn pe-pri" data-c="mirapply">Aplicar</button>':''}</div></div>`}
/* ---------- reduzir nós: exato (sem deformar) ou máximo dentro da tolerância ---------- */
function renderRedPM(b){const mx=ST.tp.rmode==='max',n=selEnts().length,i=ST.redInfo;
  b.innerHTML=head('point','Reduzir nós','x')+`<div class="pe-rb"><div class="pe-note">${esc(PROMPT.sreduce)}</div>
    <label class="pe-chk"><input type="radio" name="pe-red" data-red="exact"${mx?'':' checked'}>Exato (sem deformar)</label><label class="pe-chk"><input type="radio" name="pe-red" data-red="max"${mx?' checked':''}>Máximo dentro da tolerância</label>
    ${mx?`<div class="pe-pv"><label for="pe-tp-rtol">Tolerância</label><div class="pe-row"><input id="pe-tp-rtol" data-tp="rtol" value="${esc(ST.tp.rtol)}" spellcheck="false" maxlength="240"><span class="pe-suf">mm</span></div></div>`:''}
    <div class="pe-info">${n?n+' entidade(s) selecionada(s)':'Nada selecionado: peça toda'}</div>
    ${i?`<div class="pe-info pe-redinfo">Nós ${fmt(i.before,0)} → ${fmt(i.after,0)} · desvio ${fmt(i.dev,6)} mm</div>`:''}
    <div class="pe-btnrow"><button type="button" class="pe-btn pe-pri" data-c="toolapply">Aplicar</button></div></div>`}
/* cadeia (SolidWorks “Selecionar cadeia”), ajuste de arco e reduzir nós (CorelDRAW) */
/* nó: a linha/arco ligado a ele mais perto do cursor (nos segmentos curtos o nó cobre a linha) */
function curveAt(id,p){const e=ent(id);if(!e||e.t!=='pt')return id;p=p||pos(id);let best=null,bd=Infinity;
  for(const c of ST.sk.ents){if((c.t!=='line'&&c.t!=='arc')||(c.a!==id&&c.b!==id))continue;const A=pos(c.a),B=pos(c.b);if(!A||!B)continue;let d;
    if(c.t==='line'){const dx=B[0]-A[0],dy=B[1]-A[1],t=Math.max(0,Math.min(1,((p[0]-A[0])*dx+(p[1]-A[1])*dy)/(dx*dx+dy*dy||1)));d=Math.hypot(p[0]-A[0]-dx*t,p[1]-A[1]-dy*t)}
    else{const C=pos(c.c);d=C?Math.abs(Math.hypot(p[0]-C[0],p[1]-C[1])-Math.hypot(A[0]-C[0],A[1]-C[1])):Infinity}
    if(d<bd){bd=d;best=c.id}}return best}
function selChain(tan,id,p){id=id?curveAt(id,p):selEnts().map(x=>curveAt(x)).find(Boolean);if(!id)return toast('Selecione uma linha, arco ou nó ligado a eles.');
  let ids;try{ids=G.chainOf(ST.sk,null,id,{tangent:tan})}catch(e){return toast('Cadeia: '+errMsg(e))}
  ST.sel=new Set(ids);ST.selDim=null;ST.selCons=null;refresh({force:true});toast(`${ids.length} entidade(s) na cadeia${tan?' tangente':''}.`)}
function fitArc(ids){const tol=tp('ftol');if(!(tol>0))return toast('Informe o desvio máximo (mm).');
  if(runOp('fitArc',{ids,tol},r=>`Segmentos convertidos em arco R ${fmt(G.shape(r.sketch,null,r.created[0]).r)} mm.`)&&ST.tool==='sfitarc')setTool('select')}
/* o modo vai sempre explícito: sem ele o sketch.js decide pelo tol (§9.4) */
function reduceNodes(ids){const mode=ST.tp.rmode==='max'?'max':'exact',tol=mode==='max'?tp('rtol'):0;if(mode==='max'&&!(tol>0))return toast('Informe a tolerância (mm).');
  const ls=ids.filter(x=>{const t=(ent(x)||{}).t;return t==='line'||t==='arc'});
  if(runOp('reduceNodes',{ids:ls,mode,...(mode==='max'?{tol}:{})},r=>{const i=r.info||{before:0,after:0,dev:0};ST.redInfo=i;
    return `Reduzir nós (${mode==='max'?'máximo':'exato'}): ${fmt(i.before-i.after,0)} nó(s) removido(s)${ls.length?'':' (peça toda)'} · nós ${fmt(i.before,0)} → ${fmt(i.after,0)} · desvio ${fmt(i.dev,6)} mm.`}))renderPM({force:true})}
function renderMeasure(b){const ids=selEnts().slice(0,2);let res='';
  if(ids.length){let m=null;try{const sh=id=>G.shape(ST.sk,null,id);m=G.measure(sh(ids[0]),ids[1]?sh(ids[1]):undefined)}catch(e){m={err:errMsg(e)}}
    if(typeof m==='number')res=`<div class="pe-kv"><span>Distância</span><span>${fmt(m,3)} mm</span></div>`;
    else if(m&&typeof m==='object')res=`<div class="pe-kv">${Object.entries(m).filter(([k,v])=>typeof v==='number'||k==='err').map(([k,v])=>`<span>${esc({d:'Distância mínima',dx:'ΔX',dy:'ΔY',ang:'Ângulo (°)',len:'Comprimento',r:'Raio',x:'X',y:'Y',dl:'Entre retas paralelas',dc:'Entre centros',err:'Erro'}[k]||k)}</span><span>${typeof v==='number'?fmt(v,3):esc(v)}</span>`).join('')}</div>`;
    res+=ids.map(id=>roll(`${TN[ent(id).t]} ${esc(id)}`,entInfo(ent(id)),ids.length===1)).join('')}
  b.innerHTML=head('measure','Medir','x')+`<div class="pe-rb"><div class="pe-note">${esc(PROMPT.measure)}</div>${res||'<div class="pe-note">Nada selecionado.</div>'}</div>`}
function renderProps(b){const p=ST.props,o=ST.out;
  b.innerHTML=head('area','Propriedades da peça',true)+`<div class="pe-rb">${p?`<div class="pe-kv"><span>Área</span><span>${fmt(p.A/1e6,4)} m²</span><span>Área</span><span>${fmt(p.A,0)} mm²</span><span>Largura × altura</span><span>${fmt(p.w)} × ${fmt(p.h)} mm</span>
    <span>Perímetro</span><span>${fmt(p.perim)} mm</span><span>Recortes internos</span><span>${fmt(p.holes,0)}</span><span>Centroide</span><span>${fmt(p.cx)} ; ${fmt(p.cy)}</span><span>Rebaixos/furos cegos</span><span>${o?o.pk.length:0}</span>${Number.isFinite(p.pockets)?`<span>Área rebaixada</span><span>${fmt(p.pockets,0)} mm²</span>`:''}</div>`:'<div class="pe-note">Sem contorno fechado.</div>'}</div>`}
/* ---------- Configurações (§9.5): localStorage pe-cfg; cada chave é validada na leitura e cai no padrão se inválida ---------- */
const DYNAX={'v:origin':'Vertical pela origem','h:origin':'Horizontal pela origem','v:center':'Vertical pelo centro da peça','h:center':'Horizontal pelo centro da peça'};
const CFG0=()=>({v:1,grid:10,nudge:1,step:1,snapOn:true,snap:{end:true,mid:true,center:true,inter:true,tan:true,grid:false,guide:true},ang:'deg',dark:false,rtol:0.1,ftol:0.1,rmode:'exact',repeat:true,dynMirror:'v:origin',keys:{...DEFKEYS}});
function cfgRead(o){const c=CFG0();if(!o||typeof o!=='object'||Array.isArray(o))return c;
  const nm=(k,lo,hi)=>{const v=o[k];if(typeof v==='number'&&Number.isFinite(v)&&v>=lo&&v<=hi)c[k]=v};
  nm('grid',0.01,1000);nm('nudge',0.001,1000);nm('step',0.001,1000);nm('rtol',1e-4,100);nm('ftol',1e-4,100);
  for(const k of['snapOn','dark','repeat'])if(typeof o[k]==='boolean')c[k]=o[k];
  if(o.snap&&typeof o.snap==='object')for(const k in c.snap)if(typeof o.snap[k]==='boolean')c.snap[k]=o.snap[k];
  if(o.ang==='deg'||o.ang==='rad')c.ang=o.ang;if(o.rmode==='exact'||o.rmode==='max')c.rmode=o.rmode;if(typeof o.dynMirror==='string'&&Object.hasOwn(DYNAX,o.dynMirror))c.dynMirror=o.dynMirror;
  if(o.keys&&typeof o.keys==='object'&&!Array.isArray(o.keys)){const user={},used=new Set();
    for(const[id,k]of Object.entries(o.keys))if(Object.hasOwn(CMD,id)&&id!=='close'&&(k===''||!keyErr(k)&&!used.has(k))){user[id]=k;if(k)used.add(k)}
    for(const id in c.keys)if(!(id in user)&&used.has(c.keys[id]))c.keys[id]='';   // padrão cuja tecla o usuário deu a outro comando fica sem atalho
    Object.assign(c.keys,user)}
  return c}
function loadCfg(){let raw=null,old=null;try{raw=localStorage.getItem('pe-cfg');old=localStorage.getItem('pe-dark')}catch(e){}
  let o=null;if(raw!=null)try{o=JSON.parse(raw)}catch(e){o=null}
  const c=cfgRead(o);if(raw==null&&old!=null)c.dark=old==='1';
  if(old!=null)try{localStorage.removeItem('pe-dark');if(raw==null)localStorage.setItem('pe-cfg',JSON.stringify(c))}catch(e){}   // migração do pe-dark antigo
  return c}
function saveCfg(){const c=ST.cfg;if(!c)return;Object.assign(c,{grid:ST.grid,nudge:ST.nudge,step:ST.step,snapOn:ST.snapOn,snap:{...ST.snap},dark:!!ST.dark});try{localStorage.setItem('pe-cfg',JSON.stringify(c))}catch(e){}}
function applyCfg(){const c=ST.cfg;Object.assign(ST,{grid:c.grid,nudge:c.nudge,step:c.step,snapOn:c.snapOn,snap:{...c.snap},showGrid:c.snap.grid,dark:c.dark,ang:c.ang});
  Object.assign(ST.tp,{rtol:String(c.rtol),ftol:String(c.ftol),rmode:c.rmode});if(ST.open&&ST.R)ST.R.root.classList.toggle('pe-dark',peDark())}
function setOpt(o,t){const c=ST.cfg,v=+t.value,pos=(lo,hi)=>Number.isFinite(v)&&v>=lo&&v<=hi;
  if(o==='grid'||o==='step'||o==='nudge'){if(pos(o==='grid'?0.01:0.001,1000))ST[o]=v;else{toast('Valor fora da faixa.');t.value=ST[o]}}
  else if(o==='rtol'||o==='ftol'){if(pos(1e-4,100)){c[o]=v;ST.tp[o]=String(v)}else{toast('Tolerância entre 0,0001 e 100 mm.');t.value=c[o]}}
  else if(o==='snapOn')ST.snapOn=t.checked;else if(o==='dark'){ST.dark=t.checked;ST.R.root.classList.toggle('pe-dark',peDark())}
  else if(o==='repeat')c.repeat=t.checked;else if(o==='rmode'){if(t.value==='exact'||t.value==='max')c.rmode=ST.tp.rmode=t.value}
  else if(o==='dynMirror'){if(Object.hasOwn(DYNAX,t.value))c.dynMirror=t.value}
  else if(o==='ang'){c.ang=t.value==='rad'?'rad':'deg';saveCfg();return setAng(c.ang)}
  saveCfg();render()}
function exportCfg(){const fn=ST.opts&&ST.opts.onExport;if(typeof fn!=='function')return toast('O app não permite exportar aqui.');saveCfg();
  /* o app aceita dxf/svg/txt/json (§6): o JSON sai como .json */
  Promise.resolve().then(()=>fn({name:'configuracoes-editor.json',text:JSON.stringify(ST.cfg,null,1),type:'application/json'})).then(n=>toast(`Configurações exportadas${n?': '+n:''}.`),e=>toast('Exportar: '+errMsg(e)))}
async function importCfg(f){if(!f)return;if(f.size>65536)return toast('Importar: arquivo acima de 64 KB.');
  let txt;try{txt=typeof f.text==='function'?await f.text():await new Promise((ok,no)=>{const r=new FileReader();r.onload=()=>ok(String(r.result));r.onerror=()=>no(r.error);r.readAsText(f)})}catch(e){return toast('Importar: '+errMsg(e))}
  if(txt.length>65536)return toast('Importar: arquivo acima de 64 KB.');let o;try{o=JSON.parse(txt)}catch(e){return toast('Importar: o arquivo não é JSON válido.')}
  if(!o||typeof o!=='object'||Array.isArray(o))return toast('Importar: formato inválido.');
  if(!ST.open)return;ST.cfg=cfgRead(o);applyCfg();saveCfg();rebuild();refresh({force:true});toast('Configurações importadas; o que era inválido ficou no padrão.')}
function renderOptions(b){const c=ST.cfg,km=c.keys,num0=(k,l,v,st)=>`<div class="pe-pv"><label for="pe-o-${k}">${esc(l)}</label><input id="pe-o-${k}" data-opt="${k}" type="number" step="${st}" value="${esc(v)}"></div>`;
  const sel=(k,l,opts,v)=>`<label class="pe-chk">${esc(l)} <select data-opt="${k}">${opts.map(([x,y])=>`<option value="${esc(x)}"${x===v?' selected':''}>${esc(y)}</option>`).join('')}</select></label>`;
  b.innerHTML=head('gear','Configurações',true)+`<div class="pe-rb"><div class="pe-note">Gravadas neste navegador; valem para todas as peças.</div></div>`
  +roll('Desenho',num0('grid','Grade (mm)',ST.grid,0.1)+num0('nudge','Setas no desenho: passo (mm; Shift ×10)',ST.nudge,0.1)+num0('step','Passo das setas na caixa Modificar (mm; Shift ×10, Alt ×0,1)',ST.step,0.1)
    +chk('data-opt','snapOn',ST.snapOn,'Snaps ligados')+['end','mid','center','inter','tan','grid','guide'].map(k=>chk('data-snapk',k,ST.snap[k],CMD['snap:'+k][0])).join(''))
  +roll('Unidades e aparência',sel('ang','Unidade angular',[['deg','Graus'],['rad','Radianos']],c.ang)+chk('data-opt','dark',ST.dark,'Modo escuro'))
  +roll('Ferramentas',sel('rmode','Reduzir nós: modo padrão',[['exact','Exato (sem deformar)'],['max','Máximo dentro da tolerância']],c.rmode)+num0('rtol','Reduzir nós: tolerância padrão (mm)',c.rtol,0.01)
    +num0('ftol','Converter em arco: desvio padrão (mm)',c.ftol,0.01)+sel('dynMirror','Espelho dinâmico: eixo padrão',Object.entries(DYNAX),c.dynMirror)
    +chk('data-opt','repeat',c.repeat,'Enter/espaço repete o último comando (com Selecionar ativo)'))
  +roll('Atalhos',`<div class="pe-ktw"><table class="pe-kt">${Object.keys(CMD).filter(id=>id!=='close').map(id=>`<tr><td>${esc(CMD[id][0])}</td><td><button type="button" class="pe-kcap${ST.capKey===id?' pe-on':''}" data-kcap="${esc(id)}" title="Clique e pressione a tecla" aria-label="Atalho de ${esc(CMD[id][0])}">${ST.capKey===id?'pressione a tecla… (Esc cancela)':esc(km[id]||'—')}</button>${km[id]?`<button type="button" class="pe-x" data-kclr="${esc(id)}" title="Remover atalho" aria-label="Remover atalho de ${esc(CMD[id][0])}">✕</button>`:''}</td></tr>`).join('')}</table></div>
    <div class="pe-btnrow"><button type="button" class="pe-btn" data-c="kdef">Restaurar padrão</button><button type="button" class="pe-btn" data-c="cfgexp">Exportar…</button><button type="button" class="pe-btn" data-c="cfgimp">Importar…</button><input type="file" data-cfgimp accept=".json,.txt,application/json,text/plain" hidden></div>
    <div class="pe-note">Letra, dígito, F1–F12 ou Ctrl+letra. Fixos: Esc, Del, Enter, espaço, setas, Ctrl+Shift+Z. Reservadas: Ctrl+W/T/N/R/L/P, F5, F11, F12.</div>`)
  +`<div class="pe-rb"><div class="pe-note">Atalhos: ${esc(keyHint())} · Espaço: segurar e arrastar move a vista; tocar repete o último comando ou alterna seleção/ferramenta.</div></div>`}
/* espelho dinâmico (comando): escolhe o eixo; desligar = clicar de novo */
function skCenter(){const ids=new Set();for(const e of ST.sk.ents)if(e.t!=='pt'&&!e.aux){ids.add(e.id);entPts(e).forEach(p=>ids.add(p))}const b=ids.size&&bounds(ids);return b?[r2((b.x0+b.x1)/2),r2((b.y0+b.y1)/2)]:[0,0]}
function dynMirror(){if(ST.dyn){ST.dyn=null;refresh();return toast('Espelho dinâmico desligado.')}
  const ln=selEnts().map(id=>ent(id)).find(e=>e.t==='line'),def=ln?'line':ST.cfg.dynMirror;
  askDialog({title:'Espelho dinâmico',text:'Cada entidade desenhada ganha a cópia espelhada, com relação de simetria, no mesmo passo de desfazer. Escolha o eixo:',
    radios:[...(ln?[['line',`Linha selecionada (${ln.id})`,true]]:[]),...Object.entries(DYNAX).map(([v,l])=>[v,l,v===def])],
    buttons:[['Ligar',true,v=>dynOn(v||def,ln&&ln.id)],['Cancelar',false]]})}
function dynOn(v,lineId){if(v==='line'){if(!lineId||!ent(lineId))return;ST.dyn={mode:'line',axis:lineId,label:`linha ${lineId}`}}
  else{if(!Object.hasOwn(DYNAX,v))return;const[o,w]=v.split(':');ST.dyn={mode:o,at:w==='center'?skCenter():[0,0],label:DYNAX[v]}}
  refresh();toast(`Espelho dinâmico ligado · ${ST.dyn.label}. Clique de novo no comando para desligar.`)}
/* campos visíveis: padrão linear antigo (n/dx/dy) ou novo (direções); espelho mostra ax/ay só fora do modo linha; total/seed/am viram caixas */
function featRows(f){const has=k=>String(f.p[k]??'').trim()!=='';
  if(f.t==='lpattern')return!has('n1')&&has('n')?['n','dx','dy']:['n1','d1','ang1','n2','d2','ang2'];
  if(f.t==='mirror')return dv(`f:${f.id}:am`)>0?['ax','ay']:[];return FEAT[f.t].p.map(x=>x[0])}
function featExtras(f){
  if(f.t==='mirror'){const am=Math.round(dv(`f:${f.id}:am`))||0;return `<div class="pe-pv"><label for="pe-fam">Espelhar em</label><select id="pe-fam" data-fam>${['Linha (1ª referência)','Horizontal por (X, Y)','Vertical por (X, Y)','Ponto (X, Y)'].map((l,i)=>`<option value="${i}"${am===i?' selected':''}>${esc(l)}</option>`).join('')}</select></div>`}
  if(f.t!=='lpattern'||featRows(f)[0]==='n')return '';const dir=f.dir||[],neg=k=>dv(`f:${f.id}:${k}`)<0;
  return roll('Direções e opções',dirRow(1,dir[0])+chk('data-lpc','rev1',neg('d1'),'Inverter direção 1')+dirRow(2,dir[1])+chk('data-lpc','rev2',neg('d2'),'Inverter direção 2')
    +chk('data-lpc','total',dv(`f:${f.id}:total`)>0,'Distância total (da semente à última)')+chk('data-lpc','seed',dv(`f:${f.id}:seed`)>0,'Só a semente na direção 2')+skipRow((f.skip||[]).length))}
function renderFeatPM(b){const fe=ST.featEdit,f=fe.f,def=FEAT[f.t],vis=new Set(featRows(f));
  const rows=def.p.map(([k,l,u],i)=>{if(!vis.has(k))return '';const key=`f:${f.id}:${k}`,er=f.p[k]!=null&&String(f.p[k]).trim()!==''?derr(key):'',v=dv(key);
    return `<div class="pe-pv"><label for="pe-fp-${k}">${esc(f.names&&f.names[k]||FEAT[f.t].names&&FEAT[f.t].names[k]||'D'+(i+1))} · ${esc(l)}</label><div class="pe-row"><input id="pe-fp-${k}" data-fp="${k}" class="${er?'pe-err':''}" value="${esc(f.p[k]??'')}" spellcheck="false" autocomplete="off" maxlength="240"><span class="pe-suf">${u==='un'?'un':u==='deg'||u==='ang0'?'°':'mm'}</span></div><span class="pe-note">${er?`<span class="pe-errtxt">${esc(er)}</span>`:Number.isFinite(v)?'= '+fmt(v,3):''}</span></div>`}).join('');
  b.innerHTML=head(def.ic,`${def.n} · ${f.name}`,'x')+`<div class="pe-rb">
    <div class="pe-pv"><label for="pe-fName">Nome</label><input id="pe-fName" data-fname value="${esc(f.name)}" maxlength="60"></div>${f.t==='mirror'?featExtras(f):''}${rows}${f.t==='lpattern'?featExtras(f):''}
    ${def.ref?`<div class="pe-pv"><label>${esc(f.t==='mirror'&&dv(`f:${f.id}:am`)>0?'Recursos a espelhar':def.ref)}</label><div class="pe-lst">${f.ref.map(id=>`<div>${esc((ent(id)?TN[ent(id).t]:ST.fmap.get(id)?'Recurso':'?'))} ${esc(ST.fmap.get(id)?ST.fmap.get(id).name:id)}</div>`).join('')||'<div class="pe-note">Nenhuma.</div>'}</div><button type="button" class="pe-btn" data-c="featref">Usar seleção atual</button></div>`:''}
    <label class="pe-chk"><input type="checkbox" data-fon${f.on===false?' checked':''}>Suprimido</label>
    <div class="pe-note">Valores aceitam número ou fórmula (ex.: L / 2, "D1@${esc(skName())}" - 37).${fpos(f)?' Clique no desenho para posicionar.':''}</div>
    <div class="pe-btnrow"><button type="button" class="pe-btn pe-pri" data-pm="ok">OK</button><button type="button" class="pe-btn" data-pm="cancel">Cancelar</button>${fe.isNew?'':'<button type="button" class="pe-btn" data-c="featdel">Excluir recurso</button>'}</div>
    ${f.t==='offset'?'<div class="pe-btnrow"><button type="button" class="pe-btn" data-c="featsk" title="Troca o recurso por linhas e arcos de esboço; o contorno original vira geometria de construção">Converter em esboço</button></div>':''}</div>`}
function renderTree(b){const st=ST.sol?ST.sol.state:'',pre=st==='under'?'(-) ':st==='over'?'(+) ':'',p=ST.part||{};
  b.innerHTML=`<div class="pe-tree">
    <div>${ic('mat')}<b>${esc(p.name||'Peça')}</b> <small>(${esc(ST.variant?(ST.variants.find(v=>v.id===ST.variant)||{}).name||ST.variant:'Base')}) · rev ${esc(ST.product.rev??'—')}</small></div>
    <div class="pe-t1" data-teq title="Duplo clique abre as equações">${ic('folder')}Equações <small>· ${ST.params.length} globais · ${(ST.dl||[]).filter(x=>!isLit(x.expr)&&!x.driven).length} equações</small></div>
    ${ST.params.map(g=>`<div class="pe-t2" data-teq>${ic('eq',14)}${esc(g.name)} = ${esc(g.expr)} ${gerr(g.name)?'<small class="pe-overt">erro</small>':''}</div>`).join('')}
    <div class="pe-t1">${ic('mat')}${esc(p.mat||'Material')} · ${esc(p.th??'—')} mm</div><div class="pe-t1">${ic('plane')}Plano da peça</div><div class="pe-t1">${ic('origin')}Origem</div>
    <div class="pe-t1 pe-tact" data-tsk>${ic('sketch')}${pre}${esc(skName())} <small>${st==='over'?'· sobredefinido':st==='under'?`· ${ST.sol.dof} GL`:''} · ${ST.sk.ents.length} entidades</small></div>
    ${ST.sk.feats.map(f=>`<div class="pe-t1 ${f.on===false?'pe-tsup':''} ${ST.sel.has(f.id)?'pe-tact':''}" data-tfeat="${esc(f.id)}" title="Clique edita · duplo clique alterna suprimir">${ic(FEAT[f.t]?FEAT[f.t].ic:'gear')}${esc(f.name)} <small>· ${f.on===false?'suprimido':esc(FEAT[f.t]?FEAT[f.t].n:f.t)}</small></div>`).join('')}
  </div>`}
function renderCfg(b){const P=ST.params,lits=P.filter(g=>isLit(g.expr)||ST.variants.some(v=>v.set&&v.set[g.name]!=null));
  b.innerHTML=head('cfg','Variantes do produto')+`<div class="pe-cfg">
    <div class="${!ST.variant?'pe-act':''}" data-var="">${ic('variant',16)}<span>${esc(ST.product.name||'Produto')} (base)<br><small class="pe-note">${esc(P.filter(g=>isLit(g.expr)).slice(0,4).map(g=>g.name+' '+g.expr).join(' · '))}</small></span></div>
    ${ST.variants.map(v=>`<div class="${ST.variant===v.id?'pe-act':''}" data-var="${esc(v.id)}">${ic('variant',16)}<span>${esc(v.name)}<br><small class="pe-note">${esc(Object.entries(v.set||{}).slice(0,4).map(([k,x])=>k+' '+x).join(' · ')||'sem alterações')}</small></span></div>`).join('')}</div>
    <div class="pe-rb"><div class="pe-note">Duplo clique ativa a variante: os valores mudam e toda cota com equação acompanha.</div>
    ${roll('Tabela de variantes',`<div class="pe-vtw"><table class="pe-vt"><tr><th>Nome</th>${lits.map(g=>`<th title="${esc(g.desc||'')}">${esc(g.name)}</th>`).join('')}<th></th></tr>
      ${ST.variants.map(v=>`<tr><td><input data-vname="${esc(v.id)}" value="${esc(v.name)}" maxlength="120" aria-label="Nome da variante"></td>${lits.map(g=>`<td><input data-vset="${esc(v.id)}" data-vp="${esc(g.name)}" value="${esc(v.set&&v.set[g.name]!=null?v.set[g.name]:'')}" placeholder="${esc(g.expr)}" maxlength="240" aria-label="${esc(g.name)} em ${esc(v.name)}"></td>`).join('')}<td><button type="button" class="pe-x" data-vdel="${esc(v.id)}" title="Excluir variante" aria-label="Excluir variante">✕</button></td></tr>`).join('')}</table></div>
      <div class="pe-btnrow"><button type="button" class="pe-btn" data-c="vadd">Nova variante</button></div><div class="pe-note">Vazio = valor da base. Aceita número ou fórmula.</div>`,true)}
    <div class="pe-btnrow"><button type="button" class="pe-btn" data-c="genv">Gerar variantes</button><button type="button" class="pe-btn" data-c="updv">Atualizar variantes</button></div></div>`}
function setVariant(id){act(()=>{ST.variant=id||null});fit();render();const v=ST.variants.find(x=>x.id===id);toast(v?`Variante ${v.name} ativa · cotas com equação recalculadas`:'Base ativa')}
async function genVariants(upd){{const pe=paramErrs();if(pe.length)return toast(`Corrija as variáveis com erro antes: ${pe.join('; ')}.`)}const fn=ST.opts&&ST.opts.onGenerateVariants;if(typeof fn!=='function')return toast('O app não permite gerar variantes aqui.');
  if(!ST.variants.length){ST.ptab='cfg';renderPM({force:true});return toast('Crie variantes na tabela primeiro.')}
  for(const v of ST.variants)for(const[k,x]of Object.entries(v.set||{})){const c=checkExpr(x);if(!c.ok)return toast(`${v.name}, ${k}: ${c.err}`)}
  const go=async()=>{try{const r=await fn(clone(ST.variants.map(({id,name,set})=>({id,name,set:set||{}}))));if(r&&Number.isInteger(r.rev)){ST.product.rev=r.rev;renderTitle();renderTree&&ST.ptab==='tree'&&renderPM({force:true})}toast(Array.isArray(r)&&r.length?`${upd?'Atualizadas':'Geradas'}: ${r.length} variante(s).`:'Nenhuma variante gravada.')}catch(e){toast((upd?'Atualizar':'Gerar')+' variantes: '+errMsg(e))}};
  if(dirty())askDialog({title:'Salvar antes?',text:'As variantes são geradas a partir da peça gravada. Salvar as alterações desta peça antes?',buttons:[['Salvar e continuar',true,async()=>{if(await save())go()}],['Cancelar',false]]});else go()}

/* ---------- painel direito ---------- */
function renderRight(o={}){const R=ST.R;if(!R||!ST.rightOn)return;const r=R.right;if(!o.force&&r.contains(document.activeElement)&&isField(document.activeElement))return;
  const st=stateText(),pr=ST.props,p=ST.part||{},nErr=ST.params.filter(g=>gerr(g.name)).length+(ST.dl||[]).filter(x=>activeKey(x)&&!x.driven&&derr(x.key)).length;
  const uses=ST.paramUse||{},nUse=new Set(Object.values(uses).flat()).size;
  r.innerHTML=`<div class="pe-pbody">
   <div class="pe-sec"><h4>Estado do esboço</h4><div class="pe-state pe-${st.c}">${stateDot(st.c)}<b>${esc(st.t)}</b></div><div class="pe-note">${esc(st.d)}</div>
     ${ST.chk&&!ST.chk.ok?`<div class="pe-bad-box">${(ST.chk.errs||[]).map(e=>esc(e.msg)).join('<br>')||'Contorno inválido'}</div>`:''}</div>
   <div class="pe-sec"><h4>Variáveis globais <span><button type="button" class="pe-btn pe-bsm" data-c="eq">Σ Equações</button></span></h4>
     ${ST.sheet?'':`<div class="pe-selrow"><span class="pe-note">Variante</span><select data-rvar aria-label="Variante ativa"><option value="">Base</option>${ST.variants.map(v=>`<option value="${esc(v.id)}"${ST.variant===v.id?' selected':''}>${esc(v.name)}</option>`).join('')}</select></div>`}
     <table class="pe-ptab">${ST.params.map(g=>{const lit=isLit(g.expr),e=gerr(g.name);return `<tr><td>${esc(g.name)}</td><td>${lit&&!ST.variant?`<input data-g="${esc(g.name)}" value="${esc(inum(litVal(g.expr)))}" aria-label="${esc(g.name)}">`:e?`<span class="pe-e" title="${esc(e)}">erro</span>`:`<span class="pe-xv" title="= ${esc(g.expr)}">${lit?'':'= '}${fmt(gv(g.name),2)}</span>`}</td><td class="pe-d">${esc(g.desc||'')}</td></tr>`}).join('')||'<tr><td colspan="3" class="pe-note">Nenhuma. Crie em Equações.</td></tr>'}</table>
     <div class="pe-note">${nErr?`<span class="pe-overt">${nErr} item(ns) com erro</span> · `:''}${ST.sheet?'Variáveis desta chapa.':nUse?`Usadas em ${nUse} outra(s) peça(s) do produto.`:'Variáveis do produto: valem para todas as peças.'}</div>
     ${ST.sheet?'':'<div class="pe-btnrow"><button type="button" class="pe-btn pe-bsm" data-c="applyall" title="Reconstrói as outras peças do produto com estes valores e grava tudo">Aplicar a todas as peças</button></div>'}</div>
   ${ST.sheet?'':`<div class="pe-sec"><h4>Peça</h4><div class="pe-kv"><span>Material</span><span>${esc(p.mat||'—')}</span><span>Espessura</span><span>${esc(p.th??'—')} mm</span><span>Quantidade</span><span>${esc(p.qty??1)}</span><span>Giro</span><span>${esc(p.rot??'auto')}</span><span>Espelho</span><span>${p.mirror?'sim':'não'}</span><span>Espaço entre peças</span><span>${p.gap==null?'global':esc(p.gap)+' mm'}</span><span>Margem da chapa</span><span>${p.mar==null?'global':esc(p.mar)+' mm'}</span></div></div>
`}<div class="pe-sec"><h4>${ST.sheet?'Chapa':'Saída para o encaixe'}</h4><div class="pe-kv"><span>w × h</span><span>${pr?fmt(pr.w)+' × '+fmt(pr.h):'—'}</span><span>Área</span><span>${pr?fmt(pr.A/1e6,4)+' m²':'—'}</span><span>Recortes internos</span><span>${pr?fmt(pr.holes,0):'—'}</span><span>Rebaixos / furos cegos</span><span>${ST.out?ST.out.pk.length:0}</span><span>Erro de corda</span><span>≤ ${fmt(G.TOL??0.05)} mm</span></div>
     ${ST.sheet?'':nestHTML()}</div></div>`}
function nestHTML(){const ni=ST.opts&&Array.isArray(ST.opts.nestInfo)?ST.opts.nestInfo:null;
  if(!ni)return '<div class="pe-note">O app não informou os encaixes deste produto.</div>';
  if(!ni.length)return '<div class="pe-note">Nenhum encaixe ou planejamento usa este produto: salvar não afeta encaixes.</div>';
  const dt=v=>{const d=new Date(v);return v&&!isNaN(d)?' · '+d.toLocaleDateString('pt-BR'):''};
  return `<div class="pe-warn">${ni.length} encaixe(s)/planejamento(s) usam este produto. Ao salvar, serão marcados para reencaixe:<ul class="pe-nest">${ni.slice(0,8).map(x=>`<li>${esc(x.name||x.plan||'—')}${esc(dt(x.at))}</li>`).join('')}${ni.length>8?`<li>… e mais ${ni.length-8}</li>`:''}</ul></div>`}
function renderStatus(){const R=ST.R;if(!R)return;const st=stateText(),n=problems().length;R.stchip.innerHTML=`${stateDot(st.c)}${esc(st.t)}${n?' ⚠':''}`;R.stchip.setAttribute('aria-label','Estado: '+st.t+(n?`, ${n} problema(s)`:''));
  R.editing.textContent='Editando: '+skName()+(dirty()?' · alterado':'');R.units.textContent=`MMGS · ${ST.ang==='rad'?'rad':'graus'} ▾`}
function renderTitle(){const R=ST.R,p=ST.part||{},v=ST.variant&&ST.variants.find(x=>x.id===ST.variant);
  R.title.innerHTML=`${esc(p.name||'Peça')} <em>· ${esc(ST.product.name||'')} · ${esc(skName())} · rev ${esc(ST.product.rev??'—')}${dirty()?' · *':''}</em>`;
  R.crumb.innerHTML=`${ic('sketch',14)}${esc(p.name||'Peça')} (${esc(v?v.name:'Base')}) › ${esc(skName())}`}
function placeOverlays(){const R=ST.R,c=R.ctx,ids=selEnts();
  if(ids.length&&ST.tool==='select'&&!ST.press){const m=entMid(ent(ids[0]));if(m){const[x,y]=toScreen(m[0],m[1]);c.hidden=false;c.style.left=x+'px';c.style.top=y+'px';
    c.innerHTML=relOptions(ids).slice(0,5).map(r=>`<button type="button" data-rel="${r}" title="${esc(RN[r])}" aria-label="${esc(RN[r])}">${ic(RI[r],16)}</button>`).join('')+`<button type="button" data-c="adddim" title="Adicionar cota" aria-label="Adicionar cota">${ic('dim',16)}</button><button type="button" data-c="delete" title="Excluir (Del)" aria-label="Excluir">${ic('del',16)}</button>`}else c.hidden=true}
  else c.hidden=true;
  const md=R.modify;if(!md.hidden&&ST.modKey){if(modPinned){md.style.left=modPinned[0]+'px';md.style.top=modPinned[1]+'px';return}
    const a=ST.anch[ST.modKey];if(!a)return;const s=cvSize(),vb=ST.vb,x=(a[0]-vb.x)/vb.w*s.w,y=(a[1]-vb.y)/vb.h*s.h,g=R.gfx;
    md.style.left=Math.max(6,Math.min((g.clientWidth||s.w)-240,x+14))+'px';md.style.top=Math.max(44,Math.min((g.clientHeight||s.h)-200,y+14))+'px'}}
function refresh(o={}){if(!ST.open)return;render();renderPM(o);renderRight(o);renderStatus();renderTitle();renderTabs();renderHud();if(!o.keepEq&&!ST.R.eqModal.hidden)renderEq()}

/* ---------- diálogo de equações ---------- */
let eqSnap=null;
function openEq(){if(ST.modKey)commitModify(true);if(ST.modKey)return;if(ST.featEdit&&!featOk())return;eqSnap=snap();ST.R.eqModal.hidden=false;ST.R.angU.value=ST.ang;renderEq();
  setTimeout(()=>{const i=ST.R.eqTable.querySelector('input[data-f="expr"]');i&&i.focus()},0)}
function closeEq(){ST.R.eqModal.hidden=true;closeTA()}
function eqCancel(){restore(eqSnap);rebuild();closeEq();refresh({force:true})}
function eqOk(){rebuild();commit(eqSnap);closeEq();refresh({force:true});const pe=paramErrs();
  toast(pe.length?`Equações aplicadas, mas com erro em: ${pe.join('; ')}. Salvar fica bloqueado até corrigir.`:'Equações aplicadas · modelo reconstruído')}
const paramErrs=()=>ST.params.filter(g=>gerr(g.name)).map(g=>`${g.name} (${gerr(g.name)})`);
const evTxt=(v,u)=>!Number.isFinite(v)?'—':u==='un'?fmt(v,3):u==='deg'?fmt(v,3)+'°':fmt(v,3)+' mm';
const isEqRow=x=>!x.driven&&(!isLit(x.expr)||ST.eqForce.has(x.key));
function renderEq(){const R=ST.R,f=R.eqFilter.value.trim().toLowerCase(),ok=n=>!f||n.toLowerCase().includes(f),ord=ST.view==='ord',cols=ord?6:5;
  R.ptabs&&R.root.querySelectorAll('.pe-vb[data-view]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.view===ST.view)));
  const NO=i=>ord?`<td class="pe-no">${i??''}</td>`:'';
  const gRow=(g,i)=>{const e=gerr(g.name);return `<tr class="${e?'pe-bad':''}" data-row="g:${esc(g.name)}">${NO(i)}<td class="pe-nm"><input data-kind="g" data-f="name" data-id="${esc(g.name)}" value="&quot;${esc(g.name)}&quot;" aria-label="Nome da variável" maxlength="62"></td>
    <td class="pe-vl"><div class="pe-vlw"><b>=</b><input data-kind="g" data-f="expr" data-id="${esc(g.name)}" value="${esc(g.expr)}" spellcheck="false" autocomplete="off" maxlength="240" aria-label="Valor ou equação de ${esc(g.name)}"></div></td>
    <td class="pe-ev">${e?esc(e):evTxt(gv(g.name),'')}</td><td><input data-kind="g" data-f="desc" data-id="${esc(g.name)}" value="${esc(g.desc||'')}" maxlength="200" aria-label="Comentário"></td><td class="pe-del"><button type="button" data-delg="${esc(g.name)}" title="Excluir variável" aria-label="Excluir variável ${esc(g.name)}">✕</button></td></tr>`};
  const er=x=>!x.driven&&derr(x.key)||(ST.sol&&ST.sol.cd.has(x.key)?'Sobredefine o esboço':'');
  const dRow=(x,i)=>{const e=er(x);return `<tr class="${e?'pe-bad':''}" data-row="d:${esc(x.key)}">${NO(i)}<td class="pe-nm pe-nmt">"${esc(x.name)}"</td>
    <td class="pe-vl"><div class="pe-vlw"><b>=</b><input data-kind="d" data-f="expr" data-id="${esc(x.key)}" value="${esc(x.expr)}" spellcheck="false" autocomplete="off" maxlength="240" aria-label="Equação de ${esc(x.name)}"></div></td>
    <td class="pe-ev">${e?esc(e):evTxt(dv(x.key),x.du||x.unit)}</td><td>${x.src==='dim'?`<input data-kind="d" data-f="desc" data-id="${esc(x.key)}" value="${esc(x.d.desc||'')}" maxlength="200" aria-label="Comentário">`:`<span class="pe-nmt pe-note">${esc(x.label)}</span>`}</td><td class="pe-del"><button type="button" data-deld="${esc(x.key)}" title="Remover equação (mantém o valor)" aria-label="Remover equação de ${esc(x.name)}">✕</button></td></tr>`};
  const pRow=x=>{const e=er(x),v=Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key];return `<tr class="${e?'pe-bad':''} ${x.driven?'pe-drvr':''}" data-row="d:${esc(x.key)}">${NO()}<td class="pe-nm pe-nmt">"${esc(x.name)}"</td>
    <td class="pe-vl">${x.driven?`<span class="pe-nmt">(${fmt(v,3)}) acionada</span>`:`<input data-kind="d" data-f="lit" data-id="${esc(x.key)}" value="${esc(inum(litVal(x.expr)))}" aria-label="Valor de ${esc(x.name)}">`}</td>
    <td class="pe-ev">${e?esc(e):evTxt(v,x.du||x.unit)}</td><td>${x.src==='dim'?`<input data-kind="d" data-f="desc" data-id="${esc(x.key)}" value="${esc(x.d.desc||'')}" maxlength="200" aria-label="Comentário">`:`<span class="pe-nmt pe-note">${esc(x.label)}</span>`}</td><td class="pe-del">${x.driven?'':`<button type="button" data-mkeq="${esc(x.key)}" title="Criar equação para esta cota" aria-label="Criar equação para ${esc(x.name)}">Σ</button>`}</td></tr>`};
  const add=(t,kind)=>`<tr class="pe-add">${NO()}<td class="pe-nm"><input data-kind="${kind}" placeholder="${t}" aria-label="${t}" autocomplete="off" maxlength="${kind==='newg'?60:130}"></td><td></td><td></td><td></td><td></td></tr>`;
  const hd=t=>`<tr class="pe-hd"><td colspan="${cols}">${t}</td></tr>`;
  let h=`<tr>${ord?'<th>#</th>':''}<th>Nome</th><th>Valor / Equação</th><th>Avalia para</th><th>Comentários</th><th></th></tr>`;
  const eqs=(ST.dl||[]).filter(isEqRow);
  if(ord){const o=ST.ev.order.map(n=>String(n).toLowerCase()),ix=n=>{const i=o.indexOf(n.toLowerCase());return i<0?1e9:i};
    const rows=[...ST.params.filter(g=>ok(g.name)).map(g=>({n:g.name,h:i=>gRow(g,i)})),...eqs.filter(x=>ok(x.name)).map(x=>({n:x.name,h:i=>dRow(x,i)}))].sort((a,b)=>ix(a.n)-ix(b.n));
    h+=rows.map((r,i)=>r.h(i+1)).join('')}
  else{h+=hd('Variáveis globais')+ST.params.filter(g=>ok(g.name)).map(g=>gRow(g)).join('')+add('Adicionar variável global','newg');
    h+=hd('Recursos')+ST.sk.feats.filter(x=>ok(x.name)).map(x=>`<tr data-row="f">${NO()}<td class="pe-nm pe-nmt">"${esc(x.name)}"</td><td class="pe-vl"><div class="pe-vlw"><b>=</b><select data-feat="${esc(x.id)}" aria-label="Estado de ${esc(x.name)}"><option value="on"${x.on!==false?' selected':''}>Ativo</option><option value="off"${x.on===false?' selected':''}>Suprimido</option></select></div></td><td class="pe-ev">${x.on===false?'Suprimido':'Ativo'}</td><td></td><td></td></tr>`).join('');
    h+=hd('Equações')+eqs.filter(x=>ok(x.name)).map(x=>dRow(x)).join('')+add('Adicionar equação: digite o nome da cota','newd');
    if(ST.view==='dims')h+=hd('Cotas sem equação')+(ST.dl||[]).filter(x=>!isEqRow(x)&&ok(x.name)).map(pRow).join('')}
  R.eqTable.innerHTML=h;eqStat()}
function eqStat(){const n=ST.params.filter(g=>gerr(g.name)).length+(ST.dl||[]).filter(x=>activeKey(x)&&!x.driven&&derr(x.key)).length+(ST.sol?ST.sol.cd.size:0);
  ST.R.eqStat.innerHTML=n?`<span class="pe-overt">${n} item(ns) com erro (em vermelho)</span>`:'Sem erros'}
function updateEvals(){ST.R.eqTable.querySelectorAll('tr[data-row]').forEach(tr=>{const[t,id]=tr.dataset.row.split(/:(.*)/s),ev=tr.querySelector('.pe-ev');if(!ev)return;
  if(t==='g'){const g=ST.params.find(x=>x.name===id);if(!g)return;const e=gerr(id);tr.classList.toggle('pe-bad',!!e);ev.textContent=e||evTxt(gv(id),'')}
  else if(t==='d'){const x=dlBy(id);if(!x)return;const e=!x.driven&&derr(id)||(ST.sol&&ST.sol.cd.has(id)?'Sobredefine o esboço':'');tr.classList.toggle('pe-bad',!!e);ev.textContent=e||evTxt(Number.isFinite(dv(id))?dv(id):ST.meas[id],x.du||x.unit)}});eqStat()}
function eqInput(e){const i=e.target,k=i.dataset.kind,f=i.dataset.f,id=i.dataset.id;if(!k)return;
  if(k==='newd'){showTA(i,{dimsOnly:true});return}if(k==='newg')return;
  if(k==='g'){const g=ST.params.find(x=>x.name===id);if(!g)return;if(f==='expr')g.expr=unEq(i.value).slice(0,LIM.expr);else{if(f==='desc')g.desc=i.value;return}}
  if(k==='d'){const x=dlBy(id);if(!x)return;if(f==='expr')setExpr(id,unEq(i.value).slice(0,LIM.expr));else if(f==='lit'){const lv=unEq(i.value);if(!isLit(lv))return;setExpr(id,num(litVal(lv)))}else{if(x.src==='dim')x.d.desc=i.value;return}}
  if(ST.R.autoRb.checked){rebuild();refresh({keepEq:true})}else evalAll();updateEvals();
  if(f==='expr')showTA(i,{self:k==='g'?id:dlBy(id).name})}
function eqChange(e){const i=e.target;
  if(i.dataset.feat){const f=ST.fmap.get(i.dataset.feat);if(f){f.on=i.value!=='off';rebuild();renderEq();refresh({keepEq:true})}return}
  if(i.dataset.kind==='g'&&i.dataset.f==='name'){const nn=i.value.replace(/"/g,'').trim(),g=ST.params.find(x=>x.name===i.dataset.id);if(!g||nn===g.name)return;
    const ne=nameErr(nn,'param')||(ST.params.some(x=>x!==g&&x.name.toLowerCase()===nn.toLowerCase())?'Já existe uma variável com esse nome.':'');if(ne){toast(ne);renderEq();return}
    renameRefs(g.name,nn,false);for(const v of ST.variants)if(v.set&&g.name in v.set){v.set[nn]=v.set[g.name];delete v.set[g.name]}g.name=nn;rebuild();renderEq();refresh({keepEq:true});return}
  if(i.dataset.kind==='newg'){const nn=i.value.replace(/"/g,'').trim();if(!nn)return;
    if(ST.params.length>=LIM.params){toast(`Limite de ${LIM.params} variáveis.`);return}
    const ne=nameErr(nn,'param')||(ST.params.some(x=>x.name.toLowerCase()===nn.toLowerCase())?'Já existe uma variável com esse nome.':'');if(ne){toast(ne);i.value='';return}
    ST.params.push({name:nn,expr:'1',desc:''});rebuild();renderEq();refresh({keepEq:true});
    const ni=[...ST.R.eqTable.querySelectorAll('input[data-f="expr"][data-kind="g"]')].find(x=>x.dataset.id===nn);ni&&(ni.focus(),ni.select());return}
  if(i.dataset.kind==='newd'){closeTA();const nn=i.value.replace(/"/g,'').trim().toLowerCase();if(!nn)return;
    const x=(ST.dl||[]).find(d=>d.name.toLowerCase()===nn||d.name.toLowerCase().split('@')[0]===nn&&d.src==='dim');
    if(!x){toast(`Cota não encontrada. Digite o nome completo, ex.: "D1@${skName()}"`);return}
    if(x.driven){toast('Cotas acionadas não recebem equação; só podem ser usadas do lado direito.');return}
    ST.eqForce.add(x.key);renderEq();const ni=[...ST.R.eqTable.querySelectorAll('input[data-f="expr"]')].find(q=>q.dataset.id===x.key);ni&&(ni.focus(),ni.select());return}}
function eqClick(e){const b=e.target.closest('button');if(!b)return;
  if(b.dataset.delg){const n=b.dataset.delg,u=usersOf(n);ST.params=ST.params.filter(g=>g.name!==n);for(const v of ST.variants)if(v.set)delete v.set[n];rebuild();renderEq();refresh({keepEq:true});
    toast(`Variável ${n} excluída.${u.length?' Itens que a usavam agora mostram erro: '+u.join(', '):''}`)}
  if(b.dataset.deld){const x=dlBy(b.dataset.deld);if(!x)return;const v=Number.isFinite(dv(x.key))?dv(x.key):ST.meas[x.key];if(!Number.isFinite(v))return toast('Sem valor válido para manter: corrija a equação antes.');
    setExpr(x.key,num(Math.round(v*1000)/1000));ST.eqForce.delete(x.key);rebuild();renderEq();refresh({keepEq:true});toast(`Equação de ${x.name} removida; valor ${fmt(v,3)} mantido.`)}
  if(b.dataset.mkeq){const x=dlBy(b.dataset.mkeq);if(!x)return;ST.eqForce.add(x.key);ST.view='eq';renderEq();const ni=[...ST.R.eqTable.querySelectorAll('input[data-f="expr"]')].find(q=>q.dataset.id===x.key);ni&&(ni.focus(),ni.select())}}

/* ---------- salvar, sair, descartar, fechar ---------- */
async function save(o={}){
  if(ST.modKey)commitModify(true);if(ST.modKey)return false;if(ST.featEdit&&!featOk())return false;
  rebuild();let C=ST;if(ST.variant)C=ctxFrom(ST.params,ST.sk,{ang:ST.ang,th:ST.th});
  const pr=problems(C);if(pr.length){ST.ptab='pm';clearSel();ST.pmMode='repair';refresh({force:true});toast('Não foi possível salvar: '+pr[0]);return false}
  const np=partFrom(C,ST.part,ST.opts.calc);if(np.err){toast('Não foi possível salvar: '+np.err);return false}
  if(ST.ang==='rad')toast('Atenção: a unidade angular em radianos vale só nesta sessão; variantes são recalculadas em graus.');
  const fn=ST.opts.onSave;if(typeof fn!=='function'){toast('O app não informou onSave.');return false}
  let res;ST.saving=true;try{res=await fn({part:np,params:clone(ST.params),variants:clone(ST.variants),...(o.rebuilt?{rebuilt:clone(o.rebuilt)}:{})})}catch(e){ST.saving=false;toast('Falha ao salvar: '+errMsg(e));return false}
  const rev0=ST.product.rev,rev=res&&Number.isInteger(res.rev)?res.rev:null;
  ST.saving=false;if(!ST.open)return true;ST.part=np;ST.saved=snap();
  if(rev!=null&&Number.isInteger(rev0)&&rev===rev0){refresh();toast('Nada mudou desde a última gravação: nada foi gravado.');return true}
  if(rev!=null)ST.product.rev=rev;
  if(o.rebuilt)for(const q of o.rebuilt){const p=(ST.product.parts||[]).find(x=>String(x.id)===String(q.id));if(p)Object.assign(p,clone(q))}
  ST.product.params=clone(ST.params);refresh();const ni=Array.isArray(ST.opts.nestInfo)?ST.opts.nestInfo.length:-1;
  toast((ST.sheet?'Chapa salva':'Peça salva')+(rev!=null?` (rev ${rev})`:'')+' · área e furação recalculadas'+(o.rebuilt?` · ${o.rebuilt.length} outra(s) peça(s) reconstruída(s)`+(o.bad&&o.bad.length?` · fora (erro): ${o.bad.map(x=>x[0]).join(', ')}`:''):'')+(ni>0?` · ${ni} encaixe(s) marcados para reencaixe.`:'.'));return true}
async function exitSketch(){const pr=problems();if(pr.length){ST.ptab='pm';clearSel();ST.pmMode='repair';refresh({force:true});return toast('Não é possível sair: '+pr[0])}
  if(!dirty())return closeEditor();if(await save())closeEditor()}
function discard(){if(snap()===ST.base)return toast('Nada para descartar');const b=snap();if(ST.modKey){ST.R.modify.hidden=true;ST.modKey=null}ST.featEdit=null;
  restore(ST.base);clearSel();rebuild();commit(b);fit();refresh({force:true});toast('Alterações do esboço descartadas (Ctrl+Z desfaz).')}
function requestClose(){if(!dirty())return closeEditor();
  askDialog({title:'Fechar editor',text:'Há alterações não salvas nesta peça.',buttons:[['Salvar e fechar',true,async()=>{if(await save())closeEditor()}],['Descartar e fechar',false,()=>closeEditor()],['Cancelar',false]]})}

/* ---------- teclado ---------- */
function onKey(e){if(!ST.open)return;const tg=e.target,R=ST.R;
  if(ST.capKey){if(!['Control','Shift','Alt','Meta'].includes(e.key)){e.preventDefault();e.stopPropagation();capture(e)}return}
  if(isField(tg)){if(e.key==='Escape'&&!R.eqModal.hidden&&!ST.ta&&R.eqModal.contains(tg)){e.preventDefault();eqCancel()}return}
  if(!R.ask.hidden){if(e.key==='Escape'){e.preventDefault();askAnswer(ST.askCb.length-1)}else if(e.key==='Enter'&&!(tg.closest&&tg.closest('[data-ask]'))){e.preventDefault();askAnswer(0)}return}
  if(ST.fly&&ST.fly.contains(tg))return;
  const k=e.key.toLowerCase();
  if(e.ctrlKey||e.metaKey){const m=e.shiftKey?(k==='z'?'redo':null):cmdByKey(evKey(e));if(m){e.preventDefault();runCmd(m)}return}
  if(!R.eqModal.hidden){if(k==='escape'){e.preventDefault();eqCancel()}return}
  if(e.key===' '){e.preventDefault();if(!ST.space){ST.space=true;ST.spaceUsed=false}return}
  if(e.altKey)return;
  if(k==='escape'){e.preventDefault();if(ST.fly){closeFly();return}if(ST.modKey){closeModify(false);return}if(ST.lpPick){ST.lpPick=0;renderPM({force:true});return}if(ST.featEdit){featCancel();return}
    if(ST.draw.pts.length||ST.draw.picks&&ST.draw.picks.length||ST.draw.base){ST.draw={pts:[],step:ST.draw.step};ST.sel=new Set();render();return}
    clearSel();ST.pmMode=null;setTool('select');return}
  if(k==='delete'||k==='backspace'){e.preventDefault();delSel();return}
  if(k==='enter'){if(ST.selDim&&!ST.modKey){e.preventDefault();openModify(ST.selDim)}else if(SELTOOLS.includes(ST.tool)&&ST.draw.step==='sel'){e.preventDefault();toolNext()}else if(ST.tool==='line'||ST.tool==='spline')endChain();else if(!(tg.closest&&tg.closest('button,a,[role=button],select,summary'))&&repeatLast())e.preventDefault();return}
  if(k.startsWith('arrow')&&selEnts().length){e.preventDefault();const st=(ST.nudge||1)*(e.shiftKey?10:1),d={arrowleft:[-st,0],arrowright:[st,0],arrowup:[0,st],arrowdown:[0,-st]}[k];nudge(d[0],d[1]);return}
  if(e.shiftKey&&!/^F\d+$/.test(e.key))return;   // Shift+letra é digitação; Shift+F4/F10 seguem como F4/F10
  const m=cmdByKey(evKey(e));if(m){e.preventDefault();runCmd(m)}}
/* repetir (§9.5): Enter/espaço com Selecionar e nada em andamento volta à última ferramenta de desenho ou modificação */
const idle=()=>ST.tool==='select'&&!ST.draw.pts.length&&!ST.modKey&&!ST.featEdit&&!ST.press&&!ST.hdrag&&!ST.box;
function repeatLast(){if(!ST.cfg||!ST.cfg.repeat||!ST.lastTool||!idle())return false;setTool(ST.lastTool);toast(`Repetir: ${CMD[ST.lastTool][0]}.`);return true}
function capture(e){const id=ST.capKey,k=evKey(e);
  if(e.key==='Escape'){ST.capKey=null;renderPM({force:true});return}
  const er=keyErr(k),who=!er&&cmdByKey(k);
  if(er||who&&who!==id){toast(er||`${k} já é o atalho de “${CMD[who][0]}”: escolha outra tecla ou limpe aquele antes.`);return}
  ST.capKey=null;ST.cfg.keys[id]=k;saveCfg();refresh({force:true});toast(`Atalho de “${CMD[id][0]}”: ${k}.`)}
/* setas: uma entidade = arrasto pelo solver (respeita restrições); várias = ops.move */
function nudge(dx,dy){settle();const ids=selEnts();if(ids.length===1){const e=ent(ids[0]);if(!isFree(e))return toast(`${TN[e.t]} ${e.id} está totalmente definida: nada a mover.`);
    const r=refPt(e.id),b=snap();rebuild(ST,{drag:{id:e.id,x:r[0]+dx,y:r[1]+dy}});rebuild();commit(b);refresh();return}
  runOp('move',{ids,dx,dy},`Seleção movida ${fmt(dx)} ; ${fmt(dy)} mm.`)}
/* espaço: segurar e arrastar = mover a vista; toque curto = repetir (repeat ligado) ou alternar seleção/ferramenta */
function onKeyUp(e){if(!ST.open)return;if(e.key===' '&&ST.space){ST.space=false;if(!ST.spaceUsed&&!isField(e.target)){if(ST.tool==='select'&&repeatLast())return;setTool(ST.tool==='select'?(ST.prevTool||'select'):'select')}}}
function toolNext(){if(!selEnts().length)return toast('Selecione as entidades primeiro.');ST.draw.step='base';
  setPrompt(APPLY.includes(ST.tool)?'Informe os valores e clique Aplicar.':ST.tool==='smirror'?'Clique na linha de espelho.':['rotate','scale','scpattern'].includes(ST.tool)?'Clique o centro.':'Clique o ponto base.');renderPM({force:true})}

/* ---------- ligações ---------- */
function bindAll(){const R=ST.R,root=R.root;
  root.addEventListener('click',e=>{const t=e.target;
    if(ST.fly&&!ST.fly.contains(t)&&!t.closest('[data-menu],.pe-car'))closeFly();
    const kc=t.closest('[data-kcap]');if(kc){ST.capKey=ST.capKey===kc.dataset.kcap?null:kc.dataset.kcap;renderPM({force:true});const nb=ST.R.pbody.querySelector(`[data-kcap="${kc.dataset.kcap}"]`);nb&&nb.focus();return}
    if(ST.capKey){ST.capKey=null;renderPM({force:true})}
    const kx=t.closest('[data-kclr]');if(kx){ST.cfg.keys[kx.dataset.kclr]='';saveCfg();refresh({force:true});toast(`Atalho de “${CMD[kx.dataset.kclr][0]}” removido.`);return}
    const car=t.closest('.pe-car');if(car){const r=car.getBoundingClientRect(),face=car.dataset.face;openFly(r.left-20,r.bottom+2,car.dataset.fly.split(',').map(id=>({...cmdItem(id),run:()=>{if(!id.startsWith('snap:'))ST.face[face]=id;runCmd(id)}})),{back:car,focus:e.detail===0});return}
    const mb=t.closest('[data-menu]');if(mb){const r=mb.getBoundingClientRect();openFly(r.left,r.bottom+2,MENUS[+mb.dataset.menu][1].filter(cmdOk).map(cmdItem),{back:mb,focus:e.detail===0});return}
    const tb=t.closest('[data-tab]');if(tb){ST.tab=tb.dataset.tab;renderTabs();return}
    const pt=t.closest('[data-ptab]');if(pt){ST.ptab=pt.dataset.ptab;if(ST.ptab==='lib')loadLib();renderPM({force:true});return}
    const li=t.closest('[data-libins]');if(li){libInsert(li.dataset.libins);return}
    const lr=t.closest('[data-librm]');if(lr){libRemove(lr.dataset.librm);return}
    const rl=t.closest('[data-rul]');if(rl)return;
    const cb=t.closest('[data-cmd]');if(cb){runCmd(cb.dataset.cmd);return}
    const ab=t.closest('[data-ask]');if(ab){askAnswer(+ab.dataset.ask);return}
    const rel=t.closest('[data-rel]');if(rel){addRel(rel.dataset.rel);return}
    const xr=t.closest('[data-xr]');if(xr){delCons(xr.dataset.xr);return}
    const pm=t.closest('[data-pm]');if(pm){const a=pm.dataset.pm;if(ST.featEdit){a==='ok'?featOk():featCancel();return}
      if(ST.pmMode==='tool'&&a==='cancel'){setTool('select');return}if(ST.pmMode==='measure'&&a==='cancel'){setTool('select');return}
      clearSel();ST.pmMode=null;refresh({force:true});return}
    const dk=t.closest('[data-dk]');if(dk){clickDim(dk.dataset.dk);return}
    const sl=t.closest('[data-sel]');if(sl&&ent(sl.dataset.sel)){clearSel();ST.sel=new Set([sl.dataset.sel]);refresh({force:true});return}
    const cid=t.closest('[data-cid]');if(cid&&!t.closest('[data-xr]')){clearSel();ST.selCons=cid.dataset.cid;refresh({force:true});return}
    const mod=t.closest('[data-mod]');if(mod){openModify(mod.dataset.mod);return}
    const del=t.closest('[data-del]');if(del){deleteDim(del.dataset.del);return}
    const drv=t.closest('[data-drv]');if(drv){setDriven(drv.dataset.drv,true);return}
    const go=t.closest('[data-goto]');if(go){const[x,y]=go.dataset.goto.split(',').map(Number);setView({x0:x-40,y0:y-40,x1:x+40,y1:y+40},0);ST.marks=[[x,y,'']];render();return}
    const fe=t.closest('[data-feat-edit]');if(fe){editFeature(fe.dataset.featEdit);return}
    const tf=t.closest('[data-tfeat]');if(tf){editFeature(tf.dataset.tfeat);return}
    const ts=t.closest('[data-tsk]');if(ts){ST.ptab='pm';clearSel();ST.pmMode='rels';refresh({force:true});return}
    const vd=t.closest('[data-vdel]');if(vd){act(()=>{ST.variants=ST.variants.filter(v=>v.id!==vd.dataset.vdel);if(ST.variant===vd.dataset.vdel)ST.variant=null});return}
    const c=t.closest('[data-c]');if(c)return pmCmd(c.dataset.c)});
  root.addEventListener('dblclick',e=>{const t=e.target,v=t.closest('[data-var]');if(v){setVariant(v.dataset.var);return}
    const tf=t.closest('[data-tfeat]');if(tf){toggleFeat(tf.dataset.tfeat);return}
    if(t.closest('[data-teq]')){openEq();return}const dk=t.closest('[data-dk]');if(dk){openModify(dk.dataset.dk)}});
  root.addEventListener('change',e=>{const t=e.target;
    if(t.dataset.pf==='name'&&ST.selDim){const er=renameDim(ST.selDim,t.value);if(er){toast(er);renderPM({force:true})}else toast('Cota renomeada; equações que a usavam foram atualizadas.');return}
    if(t.dataset.pf==='val'&&ST.selDim){closeTA();const b=snap(),er=applyModify(ST.selDim,t.value);if(er){restore(b);rebuild();toast(er);refresh({force:true});return}commit(b);refresh({force:true});return}
    if(t.dataset.pf==='drv'&&ST.selDim){setDriven(ST.selDim,t.checked);return}
    if(t.dataset.pf==='desc'&&ST.selDim){const x=dlBy(ST.selDim);if(x&&x.src==='dim'){const b=snap();x.d.desc=t.value.slice(0,200);commit(b)}return}
    if(t.dataset.pf==='aux'){toggleAux(selEnts());return}
    if(t.dataset.pf==='pq'){togglePq(selEnts());return}
    if(t.dataset.prop){applyProp(t.dataset.prop,t.value);return}
    if(t.dataset.coord){const id=selEnts()[0],e0=ent(id);let v;try{v=evalNum(t.value)}catch(x){toast(errMsg(x));renderPM({force:true});return}
      const p=pos(id),tg={id,x:t.dataset.coord==='x'?v:p[0],y:t.dataset.coord==='y'?v:p[1]};const b=snap();rebuild(ST,{drag:tg});rebuild();commit(b);refresh({force:true});return}
    if(t.dataset.lpc){lpFlag(t.dataset.lpc,t.checked);return}
    if(t.dataset.lpm){ST.lp.mode=t.dataset.lpm;lpPreview();refresh({force:true});return}
    if(t.dataset.lp){try{evalNum(ST.lp[t.dataset.lp]);t.classList.remove('pe-err')}catch(x){if(!(t.dataset.lp==='ang2'&&!t.value.trim())){t.classList.add('pe-err');toast(`${LPN[t.dataset.lp]}: ${errMsg(x)}`)}}return}
    if(t.dataset.mirm){ST.mir.mode=t.dataset.mirm;renderPM({force:true});return}
    if(t.dataset.mira){ST.mir.at=t.dataset.mira;renderPM({force:true});return}
    if(t.dataset.mirc){ST.mir[t.dataset.mirc]=t.checked;return}
    if(t.dataset.red){ST.tp.rmode=t.dataset.red;ST.redInfo=null;renderPM({force:true});return}
    if(t.hasAttribute('data-fam')&&ST.featEdit){const f=ST.featEdit.f,v=+t.value;if(v>0){f.p.am=String(v);if(!String(f.p.ax??'').trim())f.p.ax='0';if(!String(f.p.ay??'').trim())f.p.ay='0'}else{for(const q of['am','ax','ay']){delete f.p[q];if(f.names)delete f.names[q]}}rebuild();refresh({force:true});return}
    if(t.hasAttribute('data-cfgimp')){importCfg(t.files&&t.files[0]);t.value='';return}
    if(t.dataset.tp){ST.tp[t.dataset.tp]=unEq(t.value).slice(0,LIM.expr);try{evalNum(ST.tp[t.dataset.tp]);t.classList.remove('pe-err')}catch(x){t.classList.add('pe-err');toast(errMsg(x))}return}
    if(t.dataset.opt){setOpt(t.dataset.opt,t);return}
    if(t.dataset.snapk){ST.snap[t.dataset.snapk]=t.checked;if(t.dataset.snapk==='grid')ST.showGrid=t.checked;saveCfg();render();return}
    if(t.hasAttribute('data-fname')&&ST.featEdit){const n=t.value.trim(),ne=nameErr(n,'feat')||(ST.sk.feats.some(f=>f!==ST.featEdit.f&&f.name.toLowerCase()===n.toLowerCase())?'Já existe um recurso com esse nome.':'');if(ne){toast(ne);t.value=ST.featEdit.f.name;return}
      const old=ST.featEdit.f.name;(ST.dl||[]).filter(x=>x.src==='feat'&&x.f===ST.featEdit.f).forEach(x=>renameRefs(x.name,x.short+'@'+n,true));ST.featEdit.f.name=n;rebuild();refresh({force:true});return}
    if(t.hasAttribute('data-fon')&&ST.featEdit){ST.featEdit.f.on=!t.checked;rebuild();refresh({force:true});return}
    if(t.dataset.g){const g=ST.params.find(x=>x.name===t.dataset.g);if(!g)return;let v;try{const tv=unEq(t.value),c=checkExpr(tv);if(!c.ok||(c.ids||[]).length)throw Error('Somente número aqui; fórmulas vão no diálogo de equações');v=evalNum(tv)}catch(x){t.classList.add('pe-err');toast(`${g.name}: ${errMsg(x)}`);return}
      act(()=>{g.expr=num(v)});return}
    if(t.hasAttribute('data-rvar')){setVariant(t.value);return}
    if(t.dataset.vname){const v=ST.variants.find(x=>x.id===t.dataset.vname);if(!v)return;const ne=nameErr(t.value,'variant',120);if(ne){toast(ne);t.value=v.name;return}act(()=>{v.name=t.value.trim()});return}
    if(t.dataset.vset){const v=ST.variants.find(x=>x.id===t.dataset.vset);if(!v)return;const val=unEq(t.value).trim();if(val){const c=checkExpr(val);if(!c.ok){t.classList.add('pe-err');toast(`${t.dataset.vp}: ${c.err}`);return}}
      act(()=>{v.set=v.set||{};if(val)v.set[t.dataset.vp]=val.slice(0,LIM.expr);else delete v.set[t.dataset.vp]});return}});
  root.addEventListener('input',e=>{const t=e.target;
    if(t===R.srch){searchCmds();return}
    if(t.dataset.lp){ST.lp[t.dataset.lp]=unEq(t.value).slice(0,LIM.expr);lpPreview();render();return}
    if(t.dataset.fp&&ST.featEdit){ST.featEdit.f.p[t.dataset.fp]=unEq(t.value).slice(0,LIM.expr);rebuild();render();renderRight();renderStatus();
      const key=`f:${ST.featEdit.f.id}:${t.dataset.fp}`,er=derr(key),n=t.closest('.pe-pv').querySelector('.pe-note');t.classList.toggle('pe-err',!!er);if(n)n.textContent=er||(Number.isFinite(dv(key))?'= '+fmt(dv(key),3):'');showTA(t,{});return}
    if(t.dataset.pf==='val'){showTA(t,{needEq:true,self:dlBy(ST.selDim)&&dlBy(ST.selDim).name});return}});
  root.addEventListener('keydown',e=>{const t=e.target;
    if(t===R.srch){if(e.key==='ArrowDown'&&ST.fly){e.preventDefault();const b=ST.fly.querySelector('button:not([disabled])');b&&b.focus()}else if(e.key==='Enter'&&ST.fly){e.preventDefault();const b=ST.fly.querySelector('button:not([disabled])');b&&b.click()}else if(e.key==='Escape'){t.value='';closeFly()}return}
    if((t.dataset.pf==='val'||t.dataset.fp)&&taKey(e))return;
    if(t.dataset.pf==='val'&&e.key==='Enter'){e.preventDefault();t.dispatchEvent(new Event('change',{bubbles:true}))}
    if(t.dataset.g&&(e.key==='ArrowUp'||e.key==='ArrowDown')){e.preventDefault();const v=litVal(t.value)||0;t.value=inum(v+(e.key==='ArrowUp'?1:-1)*(e.shiftKey?10:1));t.dispatchEvent(new Event('change',{bubbles:true}))}
    if(t.dataset.g&&e.key==='Enter'){e.preventDefault();t.dispatchEvent(new Event('change',{bubbles:true}))}});
  root.addEventListener('focusout',()=>setTimeout(()=>{if(ST.taFor&&document.activeElement!==ST.taFor)closeTA()},150));
  /* canvas */
  const cv=R.cv;cv.addEventListener('wheel',e=>{e.preventDefault();const dy=e.deltaY*(e.deltaMode===1?33:e.deltaMode===2?400:1);zoomBy(Math.min(4,Math.max(.25,Math.pow(1.0025,dy))),e.clientX,e.clientY)},{passive:false});
  cv.addEventListener('pointerdown',onDown);
  for(const r of[R.rulx,R.ruly])r.addEventListener('pointerdown',e=>{if(e.button!==0)return;e.preventDefault();const m=toModel(e.clientX,e.clientY),o=r.dataset.rul;ST.gdrag={isNew:true,o,at:r2(o==='h'?m[1]:m[0]),b:snap()};render()});cv.addEventListener('dblclick',onDbl);cv.addEventListener('contextmenu',onCtx);
  cv.addEventListener('pointerleave',()=>{if(ST.mouse&&!ST.press){ST.mouse=null;render()}});
  /* Modificar */
  const mi=R.modIn;mi.addEventListener('input',()=>{previewModify();showTA(mi,{needEq:true,self:dlBy(ST.modKey)&&dlBy(ST.modKey).name})});
  mi.addEventListener('keydown',e=>{if(taKey(e))return;if(e.key==='Enter'){e.preventDefault();commitModify(true)}else if(e.key==='Escape'){e.preventDefault();closeModify(false)}
    else if(e.key==='ArrowUp'||e.key==='ArrowDown'){e.preventDefault();spin(e.key==='ArrowUp'?1:-1,e.shiftKey?10:e.altKey?0.1:1)}});
  mi.addEventListener('wheel',e=>{if(document.activeElement!==mi)return;e.preventDefault();spin(e.deltaY<0?1:-1,e.shiftKey?10:1)},{passive:false});
  R.spinUp.onclick=()=>spin(1,1);R.spinDn.onclick=()=>spin(-1,1);R.modOk.onclick=()=>commitModify(true);R.modRebuild.onclick=()=>commitModify(false);
  R.modCancel.onclick=()=>closeModify(false);R.modClose.onclick=()=>closeModify(false);R.modEq.onclick=()=>{commitModify(true);if(!ST.modKey)openEq()};
  R.modRef.onclick=()=>{const k=ST.modKey,x=dlBy(k);if(!x||x.src!=='dim')return;restore(ST.modSnap);rebuild();ST.noSettle=true;try{setDriven(k,!x.driven)}finally{ST.noSettle=false}ST.modSnap=snap();fillModify();render()};
  R.modName.addEventListener('change',e=>{const er=renameDim(ST.modKey,e.target.value);if(er){toast(er);fillModify()}else{ST.modSnap=snap();fillModify();toast('Cota renomeada; equações que a usavam foram atualizadas.')}});
  R.modName.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();e.target.blur()}});
  R.modHead.addEventListener('pointerdown',e=>{if(e.target.closest('button'))return;const md=R.modify,sx=e.clientX-md.offsetLeft,sy=e.clientY-md.offsetTop;
    const mv=ev=>{modPinned=[ev.clientX-sx,ev.clientY-sy];md.style.left=modPinned[0]+'px';md.style.top=modPinned[1]+'px'};
    const up=()=>{document.removeEventListener('pointermove',mv);document.removeEventListener('pointerup',up)};document.addEventListener('pointermove',mv);document.addEventListener('pointerup',up)});
  /* Equações */
  R.eqX.onclick=eqCancel;R.eqCancel.onclick=eqCancel;R.eqOk.onclick=eqOk;R.eqFilter.oninput=renderEq;R.angU.onchange=e=>{setAng(e.target.value);renderEq()};
  root.querySelectorAll('.pe-vb[data-view]').forEach(b=>b.onclick=()=>{ST.view=b.dataset.view;renderEq()});
  R.eqTable.addEventListener('input',eqInput);R.eqTable.addEventListener('change',eqChange);R.eqTable.addEventListener('click',eqClick);
  R.eqTable.addEventListener('keydown',e=>{if(taKey(e))return;if(e.key==='Enter'&&e.target.matches('input')){e.preventDefault();e.target.dispatchEvent(new Event('change',{bubbles:true}))}});
  R.stchip.onclick=()=>runCmd('repair');
  R.units.onclick=()=>{const r=R.units.getBoundingClientRect();openFly(r.left,r.top-80,[cmdItem('ang:deg'),cmdItem('ang:rad'),'-',cmdItem('options')],{back:R.units})};
  /* documento: movimento/soltura do arrasto, teclado, redimensionamento */
  ST.docH=[['pointermove',onMove],['pointerup',onUp],['keydown',onKey],['keyup',onKeyUp]];for(const[t,f]of ST.docH)document.addEventListener(t,f);
  /* mantém centro e escala ao redimensionar; tamanho anterior inválido (tela ainda montando) = reenquadra */
  ST.onResize=()=>{if(!ST.open||!ST.vb)return;const s=cvSize(),o=ST.cvs;if(!o||o[0]<50||o[1]<50){fit();render();return}
    const k=ST.vb.w/o[0],cx=ST.vb.x+ST.vb.w/2,cy=ST.vb.y+ST.vb.h/2;ST.vb={x:cx-s.w*k/2,y:cy-s.h*k/2,w:s.w*k,h:s.h*k};ST.cvs=[s.w,s.h];render()};window.addEventListener('resize',ST.onResize);
  if(typeof ResizeObserver==='function'){ST.ro=new ResizeObserver(ST.onResize);ST.ro.observe(R.cv)}}
function pmCmd(c){
  if(c==='adddim'){const ids=selEnts().slice(0,2);if(!ids.length)return toast('Selecione uma ou duas entidades.');setTool('dim');ST.draw.picks=ids;ST.sel=new Set(ids);render();setPrompt('Clique onde pôr a cota.');return}
  if(c==='toolnext')return toolNext();if(c==='applyall')return applyAll();if(c==='libadd')return libAdd();if(c==='libreload'){ST.lib=null;loadLib();return}if(c==='toolapply')return toolApply();
  if(c==='featref'){if(!ST.featEdit)return;ST.featEdit.f.ref=[...ST.sel].filter(id=>(ent(id)||ST.fmap.get(id))&&id!==ST.featEdit.f.id);rebuild();refresh({force:true});return}
  if(c==='featsk'){featToSketch();return}
  if(c==='lpdir1'||c==='lpdir2'){const n=+c.slice(-1);ST.lpPick=ST.lpPick===n?0:n;renderPM({force:true});setPrompt(ST.lpPick?`Clique na linha que dá a direção ${n} (Esc cancela).`:PROMPT[ST.tool]||IDLE);return}
  if(c==='lpdirx1'||c==='lpdirx2')return lpSetDir(+c.slice(-1),null);
  if(c==='lpskipclr'){if(ST.featEdit&&ST.featEdit.f.t==='lpattern'){delete ST.featEdit.f.skip;rebuild()}else{ST.lp.skip=[];lpPreview()}refresh({force:true});return}
  if(c==='mirapply')return mirApply();
  if(c==='kdef'){ST.cfg.keys={...DEFKEYS};saveCfg();refresh({force:true});return toast('Atalhos restaurados ao padrão.')}
  if(c==='cfgexp')return exportCfg();
  if(c==='cfgimp'){const i=ST.R.pbody.querySelector('[data-cfgimp]');i&&i.click();return}
  if(c==='featdel'){const fe=ST.featEdit;if(!fe)return;ST.featEdit=null;restore(fe.b);act(()=>{ST.sk.feats=ST.sk.feats.filter(f=>f.id!==fe.f.id);for(const f of ST.sk.feats)f.ref=f.ref.filter(x=>x!==fe.f.id);clearSel()});toast(`${fe.f.name} excluído.`);return}
  if(c==='vadd'){if(ST.variants.length>=LIM.vars)return toast('Limite de variantes atingido.');let n=1;while(ST.variants.some(v=>v.id==='V'+n))n++;act(()=>ST.variants.push({id:'V'+n,name:`${ST.product.name||'Produto'} V${n}`,set:{}}));return}
  runCmd(c)}

/* ---------- alças de seleção (escala / rotação / inclinação) ---------- */
function selBox(ids){const set=new Set();for(const id of ids){if(id===ORG)continue;const e=ent(id);if(!e)continue;set.add(id);entPts(e).forEach(p=>set.add(p))}
  const b=set.size&&bounds(set);if(!b)return null;for(const id of ids){const e=ent(id);if(e&&e.t==='arc'){const g=arcG(e);if(!g)continue;
    for(let a=0;a<4;a++){const t=a*Math.PI/2;if(ccw(g.a0,t)<=g.sw){const q=[g.c[0]+g.r*Math.cos(t),g.c[1]+g.r*Math.sin(t)];b.x0=Math.min(b.x0,q[0]);b.x1=Math.max(b.x1,q[0]);b.y0=Math.min(b.y0,q[1]);b.y1=Math.max(b.y1,q[1])}}}}
  return b}
const HPOS={nw:[0,1],n:[.5,1],ne:[1,1],e:[1,.5],se:[1,0],s:[.5,0],sw:[0,0],w:[0,.5]};
const curvesIn=ids=>ids.some(id=>{const e=ent(id);return e&&(e.t==='arc'||e.t==='circle')});
function handlesSVG(k){const ids=selEnts().filter(id=>ent(id).t!=='pt');if(ST.tool!=='select'||!ids.length||ST.press&&ST.press.drag)return '';
  const b=ST.hdrag?ST.hdrag.box:selBox(ids);if(!b)return '';const mode=ST.hmode||'scale',sk=!curvesIn(ids),z=7*k,pad=4*k;
  const X=f=>b.x0-pad+f*(b.x1-b.x0+2*pad),Y=f=>-(b.y0-pad+f*(b.y1-b.y0+2*pad));
  let s=`<rect class="pe-hbox" x="${X(0)}" y="${Y(1)}" width="${X(1)-X(0)}" height="${Y(0)-Y(1)}"/>`;
  for(const[h,[fx,fy]]of Object.entries(HPOS)){const side=h.length===1;if(mode==='rot'&&side&&!sk)continue;const cx=X(fx),cy=Y(fy);
    s+=mode==='scale'?`<rect class="pe-hnd" data-h="${h}" x="${cx-z/2}" y="${cy-z/2}" width="${z}" height="${z}"><title>Escala</title></rect>`
      :side?`<path class="pe-hnd pe-hskew" data-h="${h}" d="M${cx-z} ${cy}L${cx} ${cy-z/2}L${cx+z} ${cy}L${cx} ${cy+z/2}Z"><title>Inclinação</title></path>`
      :`<circle class="pe-hnd pe-hrot" data-h="${h}" cx="${cx}" cy="${cy}" r="${z/1.6}"><title>Rotação</title></circle>`}
  if(mode==='rot'){const cx=(b.x0+b.x1)/2,cy=-(b.y0+b.y1)/2;s+=`<path class="pe-hbox" d="M${cx-z} ${cy}h${2*z}M${cx} ${cy-z}v${2*z}"/>`}
  if(ST.hprev)s+=ST.hprev.map(d=>`<path class="pe-prev" d="${d}"/>`).join('');
  return s}
/* operações da geometria para o arrasto de uma alça; ponto a ponto (stretch) quando a escala/inclinação não é uniforme */
function handleOps(hd){const{h,mode,box:b,start,m,ids}=hd;if(!m)return null;const cx=(b.x0+b.x1)/2,cy=(b.y0+b.y1)/2,curves=curvesIn(ids);
  const pts=[...new Set(ids.flatMap(id=>{const e=ent(id);return e.t==='pt'?[id]:entPts(e)}))];
  const pmap=fn=>pts.map(id=>{const q=pos(id),n=fn(q);return['stretch',{pts:[id],dx:n[0]-q[0],dy:n[1]-q[1]}]}).filter(x=>Math.abs(x[1].dx)>1e-9||Math.abs(x[1].dy)>1e-9);
  const hx=h.includes('e')?b.x1:h.includes('w')?b.x0:null,hy=h.includes('n')?b.y1:h.includes('s')?b.y0:null;
  const ax=h.includes('e')?b.x0:h.includes('w')?b.x1:cx,ay=h.includes('n')?b.y0:h.includes('s')?b.y1:cy;
  if(mode==='scale'){const sx=hx!=null&&Math.abs(hx-ax)>1e-9?(m[0]-ax)/(hx-ax):null,sy=hy!=null&&Math.abs(hy-ay)>1e-9?(m[1]-ay)/(hy-ay):null;
    if(sx!=null&&sy!=null||hd.shift||curves&&(sx==null||sy==null)){const k=Math.max(Math.abs(sx??0),Math.abs(sy??0));if(!(k>0.001))return null;
      return{list:[['scale',{ids,cx:ax,cy:ay,k:+k.toFixed(6)}]],label:`Escala ${fmt(k*100,1)} %`}}
    if(sx!=null){if(Math.abs(sx)<0.001)return null;return{list:pmap(q=>[ax+(q[0]-ax)*sx,q[1]]),label:`Largura × ${fmt(sx,3)}`}}
    if(Math.abs(sy)<0.001)return null;return{list:pmap(q=>[q[0],ay+(q[1]-ay)*sy]),label:`Altura × ${fmt(sy,3)}`}}
  if(hx!=null&&hy!=null){let a=(angOf(V.sub(m,[cx,cy]))-angOf(V.sub(start,[cx,cy])))*180/Math.PI;if(a>180)a-=360;if(a<-180)a+=360;if(hd.shift)a=Math.round(a/15)*15;
    return{list:[['rotate',{ids,cx,cy,ang:+a.toFixed(4)}]],label:`Girado ${fmt(a,2)}°`}}
  if(curves)return null;
  /* inclinação com o lado oposto parado: a alça acompanha o mouse */
  if(hy!=null){const t=(m[0]-start[0])/((hy-ay)||1);return{list:pmap(q=>[q[0]+t*(q[1]-ay),q[1]]),label:`Inclinação horizontal ${fmt(Math.atan(t)*180/Math.PI,2)}°`}}
  const t=(m[1]-start[1])/((hx-ax)||1);return{list:pmap(q=>[q[0],q[1]+t*(q[0]-ax)]),label:`Inclinação vertical ${fmt(Math.atan(t)*180/Math.PI,2)}°`}}
/* várias ops seguidas numa cópia; nada muda se alguma falhar (o histórico recebe um passo só) */
function runChain(list){let sk=ST.sk;for(const[name,args]of list){const f=G.ops&&G.ops[name];if(typeof f!=='function')return{err:`${OPN[name]||name}: indisponível no módulo de geometria`};
    let r;try{r=f(sk,noOrg(args))}catch(e){r={err:errMsg(e)}}if(!r||r.err||!r.sketch)return{err:`${OPN[name]||name}: ${r&&r.err||'falhou'}`};sk=r.sketch}
  if(sk.ents.length>LIM.ents)return{err:'A operação passaria dos limites do esboço.'};return{sketch:sk}}
function handlePreview(){const hd=ST.hdrag;ST.hprev=null;if(!hd)return;const x=handleOps(hd);if(!x||!x.list.length)return;const r=runChain(x.list);if(r.err)return;
  const M=new Map(r.sketch.ents.map(e=>[e.id,e])),P=id=>{const e=M.get(id);return e?[+e.x,+e.y]:null};
  ST.hprev=hd.ids.map(id=>M.get(id)).filter(e=>e&&e.t!=='pt').map(e=>entD(e,P,r.sketch)).filter(Boolean);setPrompt(x.label)}

/* ---------- 2) barra de propriedades ---------- */
function propBar(ids,one){const b=selBox(ids);if(!b)return '';
  const row=(k,n,v,u='mm')=>`<label class="pe-fld"><span class="pe-lbl pe-note">${n}</span><input data-prop="${k}" value="${esc(inum(r2(v*1000)/1000))}" spellcheck="false" maxlength="240" aria-label="${n}"><span class="pe-u">${u}</span></label>`;
  let h='';
  if(one&&one.t==='pt'){const p=pos(one.id);return row('px','X',p[0])+row('py','Y',p[1])+'<div class="pe-note">Ponto: o solver respeita as relações ao mover.</div>'}
  h+=row('x','X',b.x0)+row('y','Y',b.y0)+row('w','Largura',b.x1-b.x0)+row('h','Altura',b.y1-b.y0);
  if(one&&one.t==='line'){const a=pos(one.a),c=pos(one.b),d=V.sub(c,a);let ang=angOf(d)*180/Math.PI;if(ang<0)ang+=360;h+=row('len','Comp.',V.len(d))+row('ang','Ângulo',ang,'°')}
  if(one&&one.t==='circle')h+=row('r','Raio',+one.r);
  if(one&&one.t==='arc'){const g=arcG(one);h+=row('r','Raio',g.r)+row('sweep','Abertura',g.sw*180/Math.PI,'°')}
  return h+'<div class="pe-note">Aceita número ou fórmula (ex.: L / 2). Comprimento, raio e abertura viram cota (com a fórmula); posição, tamanho e ângulo aplicam a operação.</div>'}
function applyProp(k,raw){settle();const ids=selEnts(),txt=String(raw).trim().replace(/^=\s*/,'');if(!txt||!ids.length)return renderPM({force:true});
  const c=checkExpr(txt);if(!c.ok){toast(c.err||'Valor inválido');return renderPM({force:true})}const isEq=(c.ids||[]).length>0;
  let v;try{v=evalNum(txt)}catch(e){toast(errMsg(e));return renderPM({force:true})}
  const one=ids.length===1?ent(ids[0]):null;
  if(one&&one.t==='pt'&&(k==='px'||k==='py')){const p=pos(one.id),b=snap();rebuild(ST,{drag:{id:one.id,x:k==='px'?v:p[0],y:k==='py'?v:p[1]}});rebuild();commit(b);return refresh({force:true})}
  /* comprimento / raio / abertura: ajusta a cota existente ou cria uma (fórmula fica na cota) */
  if(one&&(k==='len'&&one.t==='line'||k==='r'&&(one.t==='circle'||one.t==='arc')||k==='sweep'&&one.t==='arc')){
    const types=k==='len'?['len','dist']:k==='r'?['radius','diameter']:['arcangle'];
    let d=ST.sk.dims.find(x=>types.includes(x.t)&&x.e.length===1&&x.e[0]===one.id);const b=snap();
    const exprFor=t=>t==='diameter'?(isEq?`2 * (${txt})`:num(2*v)):(isEq?txt:num(v));
    if(d){if(d.driven){toast(`${d.name} é acionada (referência): torne-a acionadora para editar.`);return renderPM({force:true})}d.expr=exprFor(d.t)}
    else{const m=entMid(one)||[0,0];d={id:nid('d'),name:nextDimName(),t:k==='len'?'len':k==='r'?'radius':'arcangle',e:[one.id],expr:'',driven:false,at:[r2(m[0]+20),r2(m[1]+20)]};d.expr=exprFor(d.t);ST.sk.dims.push(d)}
    rebuild();if(stateText().c==='over'||derr(d.id)){const er=derr(d.id)||'sobredefiniria o esboço';restore(b);rebuild();toast(`Não aplicado: ${er}. Ajuste a cota que controla esta medida.`);return refresh({force:true})}
    commit(b);refresh({force:true});return toast(`${d.name}@${skName()} = ${d.expr}`)}
  const b=selBox(ids);if(!b)return;let list=[];
  if(k==='x')list=[['move',{ids,dx:v-b.x0,dy:0}]];else if(k==='y')list=[['move',{ids,dx:0,dy:v-b.y0}]];
  else if(k==='w'||k==='h'){const cur=k==='w'?b.x1-b.x0:b.y1-b.y0;if(!(v>0)||!(cur>1e-9)){toast('Tamanho deve ser positivo.');return renderPM({force:true})}
    const hd={h:k==='w'?'e':'n',mode:'scale',box:b,start:[0,0],ids,m:k==='w'?[b.x0+v,0]:[0,b.y0+v]};const x=handleOps(hd);list=x?x.list:[]}
  else if(k==='ang'&&one&&one.t==='line'){const a=pos(one.a),c=pos(one.b);let cur=angOf(V.sub(c,a))*180/Math.PI;if(cur<0)cur+=360;const m=V.mid(a,c);list=[['rotate',{ids,cx:m[0],cy:m[1],ang:v-cur}]]}
  if(!list.length)return renderPM({force:true});const r=runChain(list);if(r.err){toast(r.err);return renderPM({force:true})}
  const bb=snap();ST.sk=normSketch(r.sketch);rebuild();commit(bb);refresh({force:true})}

/* ---------- 3) aplicar a todas as peças ---------- */
function applyAll(){{const pe=paramErrs();if(pe.length)return toast(`Corrija as variáveis com erro antes: ${pe.join('; ')}.`)}const others=(ST.product.parts||[]).filter(p=>String(p.id)!==String(ST.part.id)&&p.sketch);
  if(!others.length)return toast('Nenhuma outra peça paramétrica (com esboço) neste produto.');
  const prod={...ST.product,params:clone(ST.params)},ok=[],bad=[];
  for(const p of others){let r;try{r=rebuildPart(prod,p,null)}catch(e){r={err:errMsg(e)}}
    if(!r||r.err)bad.push([p.name||String(p.id),r&&r.err||'falhou']);else ok.push({id:p.id,rings:r.rings,w:r.w,h:r.h,A:r.A,holes:r.holes,pk:r.pk||[],geo:r.geo})}
  ST.applyBad=bad;
  askDialog({title:'Aplicar a todas as peças',text:`${ok.length} outra(s) peça(s) serão reconstruídas com os parâmetros atuais e gravadas junto com esta.`+(bad.length?` Ficam de fora, com erro: ${bad.map(([n,e])=>n+' — '+e).join('; ')}.`:''),
    buttons:[['Salvar tudo',true,()=>save({rebuilt:ok,bad})],['Cancelar',false]]})}

/* ---------- réguas (mm) ---------- */
function niceStep(mmPerPx){const want=mmPerPx*70,p=10**Math.floor(Math.log10(want));for(const m of[1,2,5,10])if(p*m>=want)return p*m;return p*10}
function renderRulers(){const R=ST.R;if(!R||!R.rulx||!ST.vb)return;const s=cvSize(),vb=ST.vb,g=niceStep(vb.w/s.w),sub=g/5;
  const tick=(len,from,to,map,lab)=>{let p='',t='';const i0=Math.ceil(from/sub),i1=Math.floor(to/sub);if(i1-i0>2000)return['',''];
    for(let i=i0;i<=i1;i++){const v=i*sub,c=map(v),major=Math.abs(v/g-Math.round(v/g))<1e-6;p+=lab(c,major?len:len*0.35);if(major)t+=`<text ${lab===hx?`x="${c+2}" y="9"`:`x="9" y="${c-2}" transform="rotate(-90 9 ${c-2})"`}>${esc(fmt(Math.abs(v)<1e-9?0:v,2))}</text>`}return[p,t]};
  const hx=(c,l)=>`M${c} 18V${18-l}`,hy=(c,l)=>`M18 ${c}H${18-l}`;
  const[px,tx]=tick(10,vb.x,vb.x+vb.w,v=>(v-vb.x)/vb.w*s.w,hx);
  const[py,ty]=tick(10,-(vb.y+vb.h),-vb.y,v=>(-v-vb.y)/vb.h*s.h,hy);
  R.rulx.innerHTML=`<svg width="${s.w}" height="18" aria-hidden="true"><path d="${px}"/>${tx}</svg>`;R.ruly.innerHTML=`<svg width="18" height="${s.h}" aria-hidden="true"><path d="${py}"/>${ty}</svg>`}

/* ---------- copiar / colar (área de transferência interna, vale entre aberturas do editor) ---------- */
let CLIP=null;
function copySel(){const ids=new Set(selEnts());ids.delete(ORG);if(!ids.size)return toast('Selecione entidades para copiar.');
  for(const id of[...ids]){const e=ent(id);entPts(e).forEach(p=>ids.add(p))}
  const inside=x=>(x.e||[]).length&&x.e.every(id=>ids.has(id));
  CLIP={ents:clone(ST.sk.ents.filter(e=>ids.has(e.id))),cons:clone(ST.sk.cons.filter(inside)),groups:clone(ST.sk.groups.filter(inside)),
    dims:ST.sk.dims.filter(inside).map(d=>({...clone(d),full:d.name+'@'+skName()})),feats:[]};
  toast(`Copiado: ${CLIP.ents.filter(e=>e.t!=='pt').length} entidade(s), ${CLIP.cons.length} relação(ões), ${CLIP.dims.length} cota(s). Ctrl+V cola (também em outra peça).`)}
/* junta um esboço em outro com ids e nomes novos; cotas e recursos que se referem entre si continuam ligados */
function mergeSketch(src,dx,dy){const m=new Map(),sk=ST.sk,pre={pt:'p',line:'l',arc:'a',circle:'c',spline:'s'};
  if(sk.ents.length+src.ents.length>LIM.ents)throw Error(`O esboço passaria de ${LIM.ents} entidades`);
  for(const e of src.ents){if(e.id===ORG){m.set(ORG,ORG);continue}const id=nid(pre[e.t]||'e');m.set(e.id,id)}
  for(const g of src.groups||[])m.set(g.id,nid('g'));
  const mp=id=>m.get(id)||id,added=[];
  for(const e of src.ents){if(e.id===ORG)continue;const o={...clone(e),id:mp(e.id)};if(o.t==='pt'){o.x=+(+e.x+dx).toFixed(4);o.y=+(+e.y+dy).toFixed(4)}for(const k of['a','b','c'])if(o[k]!=null)o[k]=mp(o[k]);if(Array.isArray(o.p))o.p=o.p.map(mp);sk.ents.push(o);if(o.t!=='pt')added.push(o.id)}
  for(const g of src.groups||[])sk.groups.push({...clone(g),id:mp(g.id),e:g.e.map(mp)});
  for(const c of src.cons||[])if(!(c.t==='fix'&&c.e[0]===ORG))sk.cons.push({...clone(c),id:nid('k'),e:c.e.map(mp)});
  const ren=[];reindex();
  for(const d of src.dims||[]){const nn=nextDimName(),o={...clone(d),id:nid('d'),name:nn,e:d.e.map(mp)};delete o.full;delete o._a;if(Array.isArray(d.at))o.at=[r2(d.at[0]+dx),r2(d.at[1]+dy)];sk.dims.push(o);ren.push([d.full||d.name+'@'+(src.name||'Esboço1'),nn+'@'+skName(),o])}
  for(const[,,o]of ren)for(const[a,b]of ren)o.expr=String(o.expr).split('"'+a+'"').join('"'+b+'"');
  const fm=new Map();for(const f of src.feats||[]){let nm=f.name,k=2;while(sk.feats.some(x=>x.name.toLowerCase()===nm.toLowerCase()))nm=f.name+' ('+(k++)+')';const id=nid('f');fm.set(f.id,id);
    const o={...clone(f),id,name:nm};const P=FEAT[f.t]&&FEAT[f.t].pos;if(P)for(const[q,dd]of[[P[0],dx],[P[1],dy]])if(isLit(o.p[q]))o.p[q]=num(litVal(o.p[q])+dd);sk.feats.push(o)}
  for(const f of sk.feats)if(fm.has(f.id)||[...fm.values()].includes(f.id)){f.ref=(f.ref||[]).map(x=>fm.get(x)||mp(x));if(Array.isArray(f.dir)){f.dir=f.dir.map(x=>x&&m.has(x)?m.get(x):null);if(!f.dir.some(Boolean))delete f.dir}}
  return added}
function pasteClip(){if(!CLIP)return toast('Nada copiado. Selecione entidades e use Ctrl+C (vale também entre peças).');
  const pts=CLIP.ents.filter(e=>e.t==='pt');const x0=Math.min(...pts.map(e=>+e.x)),y0=Math.min(...pts.map(e=>+e.y));
  let dx=20,dy=-20;if(ST.mouse&&ST.mouse.p){dx=ST.mouse.p[0]-x0;dy=ST.mouse.p[1]-y0}
  try{act(()=>{const added=mergeSketch({ents:CLIP.ents,cons:CLIP.cons,dims:CLIP.dims,groups:CLIP.groups,feats:[]},dx,dy);ST.sel=new Set(added);ST.selDim=null;ST.selCons=null})}catch(e){return toast('Colar: '+errMsg(e))}
  toast(`Colado com ${CLIP.cons.length} relação(ões) e ${CLIP.dims.length} cota(s) entre as entidades copiadas.`)}

/* ---------- biblioteca de peças-modelo (library do app) ---------- */
function libApi(){const l=ST.opts&&ST.opts.library;return l&&typeof l.list==='function'?l:null}
async function loadLib(){const l=libApi();if(!l||ST.libBusy)return;ST.libBusy=true;ST.libErr='';
  try{const r=await l.list();ST.lib=Array.isArray(r)?r:[]}catch(e){ST.libErr=errMsg(e);ST.lib=[]}ST.libBusy=false;if(ST.open&&ST.ptab==='lib')renderPM({force:true})}
function libThumb(p){const rs=p&&Array.isArray(p.rings)?p.rings:[];const pts=rs.flat();if(!pts.length)return '';const xs=pts.map(q=>+q[0]),ys=pts.map(q=>+q[1]),x0=Math.min(...xs),y0=Math.min(...ys),w=Math.max(...xs)-x0||1,h=Math.max(...ys)-y0||1;
  return `<svg class="pe-libth" viewBox="${x0-w*.05} ${-(y0+h*1.05)} ${w*1.1} ${h*1.1}" aria-hidden="true"><path d="${rs.map(ringD).join('')}"/></svg>`}
function renderLib(b){const l=libApi();
  if(!l){b.innerHTML=head('folder','Biblioteca de peças-modelo')+'<div class="pe-rb"><div class="pe-note">O app não abriu a biblioteca nesta tela.</div></div>';return}
  const list=ST.lib;
  b.innerHTML=head('folder','Biblioteca de peças-modelo')+`<div class="pe-rb">
    <div class="pe-pv"><label for="pe-libname">Salvar a peça atual como modelo</label><div class="pe-row"><input id="pe-libname" data-libname maxlength="120" value="${esc((ST.part&&ST.part.name)||'')}"><button type="button" class="pe-btn pe-pri" data-c="libadd">Salvar</button></div></div>
    ${ST.libErr?`<div class="pe-bad-box">${esc(ST.libErr)}</div>`:''}
    ${list==null||ST.libBusy?'<div class="pe-note">Carregando…</div>':list.length?`<div class="pe-lib">${list.map(it=>`<div class="pe-libit">${libThumb(it.part)}<span>${esc(it.name)}</span><button type="button" class="pe-btn pe-bsm" data-libins="${esc(it.id)}">Inserir</button><button type="button" class="pe-x" data-librm="${esc(it.id)}" title="Remover da biblioteca" aria-label="Remover ${esc(it.name)} da biblioteca">✕</button></div>`).join('')}</div>`:'<div class="pe-note">Nenhum modelo salvo ainda.</div>'}
    <div class="pe-note">Inserir copia a geometria do modelo (com relações, cotas e recursos) para dentro desta peça, ao lado do desenho atual.</div>
    <div class="pe-btnrow"><button type="button" class="pe-btn" data-c="libreload">Atualizar lista</button></div></div>`}
async function libAdd(){const l=libApi();if(!l)return;const i=ST.R.pbody.querySelector('[data-libname]'),name=(i&&i.value||'').trim().slice(0,120);if(!name)return toast('Dê um nome ao modelo.');
  rebuild();let C=ST;if(ST.variant)C=ctxFrom(ST.params,ST.sk,{ang:ST.ang,th:ST.th});const pr=problems(C);if(pr.length)return toast('Não dá para salvar como modelo: '+pr[0]);
  const np=partFrom(C,ST.part,ST.opts.calc);if(np.err)return toast('Não dá para salvar como modelo: '+np.err);
  try{const r=await l.add({name,part:np});toast(`Modelo “${(r&&r.name)||name}” salvo na biblioteca.`)}catch(e){return toast('Biblioteca: '+errMsg(e))}ST.lib=null;loadLib()}
function libInsert(id){const it=(ST.lib||[]).find(x=>String(x.id)===String(id));if(!it||!it.part)return;
  let src;try{src=it.part.sketch?normSketch(clone(it.part.sketch)):normSketch(G.fromRings(it.part.rings||[],it.part.pk||[],it.part.ln))}catch(e){return toast('Inserir modelo: '+errMsg(e))}
  const bs=src.ents.filter(e=>e.t==='pt');if(!bs.length)return toast('O modelo não tem geometria.');
  const cur=bounds(),x0=Math.min(...bs.map(e=>+e.x)),y0=Math.min(...bs.map(e=>+e.y)),dx=cur?cur.x1+50-x0:-x0,dy=cur?cur.y0-y0:-y0;
  src.dims=src.dims.map(d=>({...d,full:d.name+'@'+src.name}));
  try{act(()=>{const added=mergeSketch(src,dx,dy);ST.sel=new Set(added)})}catch(e){return toast('Inserir modelo: '+errMsg(e))}
  fit();render();toast(`Modelo “${it.name}” inserido como nova geometria.`)}
function libRemove(id){const l=libApi(),it=(ST.lib||[]).find(x=>String(x.id)===String(id));if(!l||!it)return;
  askDialog({title:'Remover modelo',text:`Remover “${it.name}” da biblioteca? As peças que já usaram o modelo não mudam.`,buttons:[['Remover',true,async()=>{try{await l.remove(it.id);toast('Modelo removido.')}catch(e){toast('Biblioteca: '+errMsg(e))}ST.lib=null;loadLib()}],['Cancelar',false]]})}

/* ---------- DXF de desenho (documentação; nunca o arquivo de corte) ---------- */
function exportDXF(){const fn=ST.opts&&ST.opts.onExport;if(typeof fn!=='function')return toast('O app não permite exportar aqui.');
  if(typeof G.drawingDXF!=='function')return toast('Exportar: drawingDXF indisponível no módulo de geometria.');
  const was=ST.showNames;ST.showNames=false;
  const dims=(ST.dl||[]).filter(x=>x.src==='dim').map(x=>({id:x.d.id,name:x.name,t:x.d.t,e:x.d.e,at:x.d.at,txt:dimText(x).txt}));ST.showNames=was;
  let text;try{text=G.drawingDXF(ST.sk,null,{dims,rels:ST.showRel,vals:fvals()})}catch(e){return toast('Exportar: '+errMsg(e))}
  Promise.resolve().then(()=>fn({name:`${(ST.part&&ST.part.name)||'peca'} - desenho.dxf`,text,type:'dxf'}))
    .then(n=>toast(`DXF de desenho exportado${n?': '+n:''}. Só documentação: não vai para o corte.`),e=>toast('Exportar: '+errMsg(e)))}

/* ---------- API pública (§6) ---------- */
function paramUse(){const out={},parts=(ST.product.parts||[]).filter(p=>p.id!==ST.part.id&&p.sketch);
  for(const p of parts){const ids=new Set();for(const d of p.sketch.dims||[])exprIds(d.expr).forEach(x=>ids.add(x));for(const f of p.sketch.feats||[])for(const v of Object.values(f.p||{}))exprIds(v).forEach(x=>ids.add(x));
    for(const g of ST.params)if(ids.has(g.name.toLowerCase()))(out[g.name]=out[g.name]||[]).push(p.name)}return out}
let lastCalc=null;
async function open(o){
  if(ST.open)closeEditor();await ready;
  if(!ST.ready)throw Error('Não foi possível carregar o solver do editor: '+ST.initErr);
  if(!o||!o.product||!Array.isArray(o.product.parts))throw Error('PartEditor.open: produto inválido');
  const product=clone(o.product),part=product.parts.find(p=>String(p.id)===String(o.partId));if(!part)throw Error('Peça não encontrada no produto');
  let sk;if(part.sketch)sk=normSketch(clone(part.sketch));else{try{sk=normSketch(G.fromRings(part.rings||[],part.pk||[],part.ln))}catch(e){throw Error('Não foi possível converter a peça em esboço: '+errMsg(e))}}
  if(part.sketch)withPiques(sk,part);
  if(o.calc)lastCalc=o.calc;
  Object.assign(ST,{sheet:!!o.sheet,opts:o,product,part,params:clone(product.params||[]),variants:clone(product.variants||[]),variant:null,sk,ang:'deg',meas:{},lastV:{},sol:null,solveErr:'',hist:[],fut:[],hmode:'scale',hdrag:null,hprev:null,
    sel:new Set(),selDim:null,selCons:null,modKey:null,featEdit:null,tool:'select',prevTool:null,draw:{pts:[]},ptab:'pm',pmMode:null,tab:'esboco',view:'eq',
    showRel:true,showDim:true,showNames:false,showGrid:false,snapOn:true,snap:{end:true,mid:true,center:true,inter:true,tan:true,grid:false,guide:true},grid:10,step:1,
    tp:{ftol:'0.1',rtol:'0.1',rmode:'exact',r:'10',cd:'5',off:'10',cn:'4',ang:'360',rot:'90',k:'2'},nudge:1,dyn:null,lastTool:null,capKey:null,lpPick:0,lpv:null,redInfo:null,
    lp:{n1:'3',d1:'100',ang1:'0',n2:'1',d2:'100',ang2:'',dir1:null,dir2:null,rev1:false,rev2:false,mode:'pitch',skip:[],seedOnly:false,dim:false},mir:{mode:'line',at:'click',copy:true,rel:true},lib:null,libErr:'',libBusy:false,stroke:null,gdrag:null,eqForce:new Set(),face:{},vb:null,marks:[],idn:{},rightOn:true,anch:{},press:null,box:null,pan:null,mouse:null,inf:[],fly:null,ta:null,askCb:null});
  ST.cfg=loadCfg();applyCfg();ST.th=+part.th||0;rebuild();ST.base=ST.saved=snap();ST.paramUse=paramUse();
  let host=document.getElementById('partEditor');if(!host){host=document.createElement('div');host.id='partEditor';host.className='part-editor';document.body.appendChild(host)}
  ST.host=host;ST.prevFocus=document.activeElement;host.innerHTML=skeleton();host.hidden=false;
  ST.R={root:host.querySelector('#pe')};host.querySelectorAll('[data-r]').forEach(el=>{ST.R[el.dataset.r]=el});ST.open=true;
  ST.R.root.classList.toggle('pe-dark',peDark());
  bindAll();fit();refresh({force:true});setPrompt(IDLE);ST.R.root.setAttribute('tabindex','-1');try{ST.R.root.focus()}catch(e){}
  if(part.sketch==null)toast('Peça sem esboço: o contorno foi convertido em linhas livres. Use Reconhecer retas e arcos (Ferramentas) ou cote as entidades.');
  return true}
function closeEditor(){if(!ST.open)return;ST.open=false;
  for(const[t,f]of ST.docH||[])document.removeEventListener(t,f);window.removeEventListener('resize',ST.onResize);if(ST.ro)ST.ro.disconnect();
  if(ST.raf)cancelAnimationFrame(ST.raf);clearTimeout(toastT);closeTA();closeFly();ST.host.innerHTML='';ST.host.hidden=true;
  const f=ST.prevFocus;try{f&&f.focus&&f.focus()}catch(e){}const cb=ST.opts&&ST.opts.onClose;if(typeof cb==='function')try{cb()}catch(e){}}
function rebuildPart(product,part,set){
  if(!ST.ready)return{err:'Solver do editor não carregado'+(ST.initErr?': '+ST.initErr:'')};
  if(!part||!part.sketch)return{err:'Peça sem esboço paramétrico'};
  const s=set||{},params=(product&&product.params||[]).map(p=>{const k=Object.keys(s).find(n=>n.toLowerCase()===String(p.name).toLowerCase());return{...p,expr:k!=null&&String(s[k]).trim()!==''?String(s[k]):p.expr}});
  let C;try{C=ctxFrom(params,withPiques(normSketch(clone(part.sketch)),part),{th:+part.th||0})}catch(e){return{err:errMsg(e)}}
  const pr=problems(C);if(pr.length)return{err:pr[0]};
  const calc=lastCalc||(typeof window!=='undefined'&&window.makeParts&&window.partSig?{makeParts:window.makeParts,partSig:window.partSig}:null);
  if(!calc)return{err:'Funções makeParts/partSig indisponíveis (abra o editor uma vez)'};
  return partFrom(C,part,calc)}
const API={open,close:closeEditor,rebuildPart,_state:()=>ST};
if(typeof window!=='undefined')window.PartEditor=API;
export default API;



