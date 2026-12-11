const $=s=>document.querySelector(s);
// módulos de local/<nome> (fora do Git): registram a tela <nome> com {open, hold, held, rev, refresh}
const NestLocal=window.NestLocal={views:{}};
// blocos de material recolhidos (só nesta sessão)
const GOPEN=new Set();
// destaca por um instante o item que acabou de ser salvo
const flash=sel=>{const el=document.querySelector(sel);if(!el)return;el.classList.remove('flash');void el.offsetWidth;el.classList.add('flash');setTimeout(()=>el.classList.remove('flash'),800)};
const PALETTE=['#ff6a1a','#4cc9f0','#7dce4a','#f7d154','#c792ea','#ff5d8f','#2dd4bf','#60a5fa','#fb923c','#f472b6','#a3e635','#e879f9'];
const STORE='nest-presets-v1';
const S={xOff:new Set(),parts:[],groups:{},res:null,tab:null,file:'peças',uid:0,sets:[],forbid:[],presetId:null,activePreset:null,snap:null,pdf:null,sheetMemory:{},prodStale:[]};

/* ---------- geometria ---------- */
const area=p=>{let a=0;for(let i=0,n=p.length;i<n;i++){const q=p[(i+1)%n];a+=p[i][0]*q[1]-q[0]*p[i][1]}return a/2};
const bbox=rs=>{let x0=1e18,y0=1e18,x1=-1e18,y1=-1e18;for(const r of rs)for(const[x,y]of r){if(x<x0)x0=x;if(x>x1)x1=x;if(y<y0)y0=y;if(y>y1)y1=y}return{x0,y0,x1,y1,w:x1-x0,h:y1-y0}};
function pip(pt,poly){let c=false;const[x,y]=pt;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>y)!=(b[1]>y)&&x<(b[0]-a[0])*(y-a[1])/(b[1]-a[1])+a[0])c=!c}return c}
/* SPLINE do DXF (NURBS): avalia pelos pontos de controle (de Boor); sem eles, liga os pontos de ajuste. */
function splinePts(e){const p=+((e.find(x=>x[0]===71)||[0,3])[1]),K=[],C=[],W=[],F=[];let c1=null,f1=null;
  for(const[c,v]of e){if(c===40)K.push(+v);else if(c===41)W.push(+v);else if(c===10){c1=[+v,0];C.push(c1)}else if(c===20&&c1)c1[1]=+v;else if(c===11){f1=[+v,0];F.push(f1)}else if(c===21&&f1)f1[1]=+v}
  if(!(p>=1&&C.length>p&&K.length===C.length+p+1))return F;
  const w=W.length===C.length?W:C.map(()=>1),a=K[p],b=K[C.length],N=Math.max(64,C.length*16),out=[];
  for(let s=0;s<=N;s++){const u=Math.min(b-1e-12*Math.max(1,Math.abs(b)),a+(b-a)*s/N);let k=p;while(k<C.length-1&&u>=K[k+1])k++;
    const d=[];for(let j=0;j<=p;j++){const q=C[k-p+j],ww=w[k-p+j];d.push([q[0]*ww,q[1]*ww,ww])}
    for(let r=1;r<=p;r++)for(let j=p;j>=r;j--){const i=k-p+j,den=K[i+p-r+1]-K[i],al=den?(u-K[i])/den:0;d[j]=d[j].map((x,m)=>(1-al)*d[j-1][m]+al*x)}
    out.push([d[p][0]/d[p][2],d[p][1]/d[p][2]])}
  return out}
function ellipsePts(g){const cx=g(10),cy=g(20),mx=g(11),my=g(21),ra=g(40,1);let t0=g(41,0),t1=g(42,Math.PI*2);if(t1<=t0)t1+=Math.PI*2;
  const n=Math.max(24,Math.ceil((t1-t0)/(Math.PI*2)*96)),out=[];
  for(let k=0;k<=n;k++){const t=t0+(t1-t0)*k/n,c=Math.cos(t),s=Math.sin(t);out.push([cx+c*mx-s*ra*my,cy+c*my+s*ra*mx])}
  return out}
function arcPts(cx,cy,r,a0,a1,ccw=true){let d=a1-a0;if(ccw){while(d<=0)d+=360}else{while(d>=0)d-=360}
  const n=Math.max(4,Math.ceil(Math.abs(d)/(r>200?2:5)));const o=[];for(let i=0;i<=n;i++){const a=(a0+d*i/n)*Math.PI/180;o.push([cx+r*Math.cos(a),cy+r*Math.sin(a)])}return o}
function bulgePts(a,b,bu){const dx=b[0]-a[0],dy=b[1]-a[1],d=Math.hypot(dx,dy);if(!d||!bu)return[a,b];
  const th=4*Math.atan(bu),r=d/2/Math.sin(th/2),mx=(a[0]+b[0])/2,my=(a[1]+b[1])/2,h=r*Math.cos(th/2),cx=mx-dy/d*h,cy=my+dx/d*h;
  const a0=Math.atan2(a[1]-cy,a[0]-cx),n=Math.max(2,Math.ceil(Math.abs(th)/0.1)),o=[];for(let i=0;i<=n;i++){const t=a0+th*i/n;o.push([cx+Math.abs(r)*Math.cos(t),cy+Math.abs(r)*Math.sin(t)])}return o}

/* ---------- leitura ---------- */
function parseDXF(txt,unitSel){
  const L=txt.split(/\r?\n/),G=[];for(let i=0;i+1<L.length;i+=2)G.push([+L[i],L[i+1].trim()]);
  let scale=1,u=null;for(let i=0;i<G.length;i++)if(G[i][1]==='$INSUNITS'){u=+G[i+1][1];break}
  const UN={1:25.4,2:304.8,4:1,5:10,6:1000,3:1609344},unitKnown=unitSel!=='auto'||!!UN[u];scale=unitSel!=='auto'?+unitSel:(UN[u]||1);
  let i=G.findIndex((g,k)=>g[0]===2&&g[1]==='ENTITIES');if(i<0)i=0;
  const segs=[],closed=[],lay={},geo={},src=[],texts=[];let skipped=0;
  // entidade de origem (Fase 3, formato em docs/EDITOR-CONTRATO.md §3): unidades do arquivo aqui, mm e referencial da peça em makeParts
  const keep=(e,pts,ly)=>{if(ly&&ly!=='0')e.push(ly);src.push({e,pts})};
  while(i<G.length){
    if(G[i][0]!==0){i++;continue}
    const t=G[i][1];if(t==='ENDSEC'||t==='EOF')break;let j=i+1;const e=[];while(j<G.length&&G[j][0]!==0)e.push(G[j++]);i=j;
    const g=(c,d=0)=>{const f=e.find(x=>x[0]===c);return f?+f[1]:d},lay_=(e.find(x=>x[0]===8)||[0,'0'])[1];
    const sg=(a,b)=>{const q=[a,b];q.lay=lay_;segs.push(q)},add=(pts)=>{lay[lay_]=(lay[lay_]||0)+1;for(let k=0;k<pts.length-1;k++)sg(pts[k],pts[k+1])};
    if(t==='LINE'){lay[lay_]=(lay[lay_]||0)+1;sg([g(10),g(20)],[g(11),g(21)]);keep(['L',g(10),g(20),g(11),g(21)],[[g(10),g(20)],[g(11),g(21)]],lay_)}
    else if(t==='ARC'){const p=arcPts(g(10),g(20),g(40),g(50),g(51));add(p);keep(['A',g(10),g(20),g(40),g(50),g(51)],p,lay_)}
    else if(t==='CIRCLE'){const p=arcPts(g(10),g(20),g(40),0,360);p.pop();p.lay=lay_;lay[lay_]=(lay[lay_]||0)+1;closed.push(p);keep(['C',g(10),g(20),g(40)],p,lay_)}
    else if(t==='LWPOLYLINE'){const v=[];let cur=null;for(const[c,val]of e){if(c===10){cur={p:[+val,0],b:0};v.push(cur)}else if(c===20&&cur)cur.p[1]=+val;else if(c===42&&cur)cur.b=+val}
      const cl=(g(70)&1)===1,pts=[];const n=v.length;for(let k=0;k<(cl?n:n-1);k++){const s=bulgePts(v[k].p,v[(k+1)%n].p,v[k].b);pts.push(...(k?s.slice(1):s))}
      if(!cl&&!pts.length)continue;keep(['P',cl?1:0,v.flatMap(q=>[q.p[0],q.p[1],q.b])],pts.slice(),lay_);lay[lay_]=(lay[lay_]||0)+1;if(cl){pts.pop();pts.lay=lay_;closed.push(pts)}else for(let k=0;k<pts.length-1;k++)sg(pts[k],pts[k+1])}
    else if(t==='SPLINE'||t==='ELLIPSE'){const pts=t==='SPLINE'?splinePts(e):ellipsePts(g);
      if(pts.length<2){geo[t]=(geo[t]||0)+1;continue}lay[lay_]=(lay[lay_]||0)+1;
      const end=pts[pts.length-1],cl=(t==='SPLINE'&&(g(70)&1)===1)||Math.hypot(pts[0][0]-end[0],pts[0][1]-end[1])<1e-6;
      keep(['P',cl?1:0,pts.flatMap(q=>[q[0],q[1],0])],pts,lay_);   // SPLINE/ELLIPSE ficam como polilinha
      if(cl){if(Math.hypot(pts[0][0]-end[0],pts[0][1]-end[1])<1e-6)pts.pop();pts.lay=lay_;closed.push(pts)}else for(let k=0;k<pts.length-1;k++)sg(pts[k],pts[k+1])}
    else if(t==='POLYLINE'){const fl=g(70),v=[];   // polilinha antiga: vértices em entidades VERTEX até o SEQEND
      while(i<G.length&&G[i][0]===0&&G[i][1]==='VERTEX'){let j=i+1,x=0,y=0,b=0,vf=0;
        while(j<G.length&&G[j][0]!==0){const[c,val]=G[j];if(c===10)x=+val;else if(c===20)y=+val;else if(c===42)b=+val;else if(c===70)vf=+val;j++}
        i=j;if(!(vf&16))v.push({p:[x,y],b})}
      if(i<G.length&&G[i][0]===0&&G[i][1]==='SEQEND'){i++;while(i<G.length&&G[i][0]!==0)i++}
      if(fl&(16|64)||v.length<2){geo[t]=(geo[t]||0)+1;continue}   // malha 3D/poliface: fora
      const cl=(fl&1)===1,pts=[],n=v.length;for(let k=0;k<(cl?n:n-1);k++){const sg2=bulgePts(v[k].p,v[(k+1)%n].p,v[k].b);pts.push(...(k?sg2.slice(1):sg2))}
      keep(['P',cl?1:0,v.flatMap(q=>[q.p[0],q.p[1],q.b])],pts.slice(),lay_);
      lay[lay_]=(lay[lay_]||0)+1;if(cl){pts.pop();pts.lay=lay_;closed.push(pts)}else for(let k=0;k<pts.length-1;k++)sg(pts[k],pts[k+1])}
    else if(t==='INSERT')geo[t]=(geo[t]||0)+1;
    else if(['TEXT','MTEXT','DIMENSION','HATCH','POINT'].includes(t)){skipped++;
      if(t!=='TEXT'&&t!=='MTEXT'||texts.length>=TEXT_MAX)continue;   // texto não vira peça: só aparece e orienta a separação por material
      const s=t==='TEXT'?(e.find(x=>x[0]===1)||[0,''])[1]:mtextPlain(e.filter(x=>x[0]===3||x[0]===1).map(x=>x[1]).join(''));
      if(s.trim())texts.push({t:s.trim(),x:g(10),y:g(20),h:g(40,1)})}
  }
  const sc=r=>Object.assign(r.map(p=>[p[0]*scale,p[1]*scale]),{lay:r.lay});
  const sx=e=>{const o=e.slice(),k=o[0]==='P'?0:o[0]==='C'?3:o[0]==='A'?3:4;for(let i=1;i<=k;i++)o[i]*=scale;   // ângulo e bulge não mudam com a escala
    if(o[0]==='P')o[2]=o[2].map((v,i)=>i%3===2?v:v*scale);return o};
  return{segs:segs.map(sc),closed:closed.map(sc),skipped,geo,scale,lay,unitKnown,src:src.map(x=>({e:sx(x.e),bb:bbox([sc(x.pts)])})),
    texts:texts.map(q=>({t:q.t,x:q.x*scale,y:q.y*scale,h:q.h*scale}))}}
/* MTEXT sem os códigos de formatação: \P quebra de linha, {\f...;} fonte, \H, \C etc.; \\ \{ \} são literais. */
function mtextPlain(s){const E='\\{}';   // os escapes saem primeiro (marcados), senão \{ some com as chaves de formatação
  return s.replace(/\\([\\{}])/g,(m,c)=>''+E.indexOf(c)).replace(/\\[Pp]/g,' ').replace(/\\[A-OQ-Za-oq-z][^;\\{}]*;/g,'')
    .replace(/[{}]/g,'').replace(/(\d)/g,(m,d)=>E[d]).replace(/\s+/g,' ')}
function parseSVG(txt){const d=new DOMParser().parseFromString(txt,'image/svg+xml'),closed=[];
  d.querySelectorAll('path,polygon,polyline,rect,circle').forEach(el=>{const sv=document.createElementNS('http://www.w3.org/2000/svg','svg');sv.style.cssText='position:absolute;visibility:hidden';document.body.appendChild(sv);
    let p=el.cloneNode();sv.appendChild(p);if(!p.getTotalLength){sv.remove();return}
    try{const subs=(el.getAttribute('d')||'').split(/(?=[Mm])/).filter(s=>s.trim());(subs.length?subs:[null]).forEach(s=>{if(s){p.setAttribute('d',s)}const n=p.getTotalLength(),k=Math.max(24,Math.min(600,n/1.5|0)),r=[];for(let i=0;i<k;i++){const q=p.getPointAtLength(n*i/k);r.push([q.x,-q.y])}if(r.length>2)closed.push(r)})}catch(e){}sv.remove()});
  return{segs:[],closed,skipped:0,scale:1,lay:{}}}
function chain(segs,tol){
  const K=p=>Math.round(p[0]/tol)+','+Math.round(p[1]/tol),M=new Map();
  const ad=(k,i)=>{(M.get(k)||M.set(k,[]).get(k)).push(i)};
  segs.forEach((s,i)=>{ad(K(s[0]),i);ad(K(s[1]),i)});
  const used=new Uint8Array(segs.length),loops=[],lines=[];
  const walk=(pts,end,add)=>{for(;;){const ke=K(end),c=(M.get(ke)||[]).find(x=>!used[x]);if(c===undefined)return;used[c]=1;const s=segs[c];end=K(s[0])===ke?s[1]:s[0];add(end)}};
  for(let i=0;i<segs.length;i++){if(used[i])continue;used[i]=1;const pts=[segs[i][0],segs[i][1]];pts.lay=segs[i].lay;const k0=K(pts[0]);let end=pts[1],ok=false;
    for(;;){const ke=K(end);if(ke===k0&&pts.length>2){ok=true;break}
      const c=(M.get(ke)||[]).find(x=>!used[x]);if(c===undefined)break;used[c]=1;const s=segs[c];end=K(s[0])===ke?s[1]:s[0];pts.push(end)}
    if(ok){pts.pop();loops.push(pts)}
    else{walk(pts,pts[0],p=>pts.unshift(p));lines.push(pts)}}   // aberta (pique): anda também pela ponta de início, senão sairia partida em duas
  return{loops,open:lines.length,lines}}
/* Camadas do CAD no padrão Aspire/Alphacam: REBAIXO_5 (ou POCKET_5) = rebaixo de 5 mm; FURO_10 = furo cego de 10 mm. */
const PK_LAYER=/^(REBAIXO|POCKET|FURO)[_\- ]?(\d+(?:[.,]\d+)?)/i;
/* Fase 3: cada entidade de origem vai para a peça de menor caixa que contém a caixa dela, no mesmo referencial dos rings (origem 0,0). */
const SRC_MAX=20000;
const TEXT_MAX=2000;   // textos guardados por arquivo (títulos das colunas de material); o resto só conta como ignorado
function srcMove(e,dx,dy){const r=v=>+v.toFixed(4),o=e.slice();
  if(o[0]==='P')o[2]=o[2].map((v,i)=>r(i%3===0?v-dx:i%3===1?v-dy:v));
  else{o[1]=r(o[1]-dx);o[2]=r(o[2]-dy);if(o[0]==='L'){o[3]=r(o[3]-dx);o[4]=r(o[4]-dy)}else{o[3]=r(o[3]);if(o[0]==='A'){o[4]=r(o[4]);o[5]=r(o[5])}}}
  return o}
/* Piques: linha aberta vai para a menor peça cujo contorno externo tem o meio dela e cuja caixa tem a caixa dela.
   Fora de toda peça, só conta (out.loose). */
const lineMid=l=>{const k=Math.max(0,Math.floor((l.length-2)/2));return[(l[k][0]+l[k+1][0])/2,(l[k][1]+l[k+1][1])/2]};
function makeParts(rings,name,src,lines){
  const pk=[];
  rings=rings.filter(r=>{const m=PK_LAYER.exec(r.lay||'');if(m&&r.length>2){pk.push({r,d:+m[2].replace(',','.'),k:/^furo/i.test(m[1])?'furo':'rebaixo'});return false}return true});
  rings=rings.filter(r=>r.length>2&&Math.abs(area(r))>1e-3).sort((a,b)=>Math.abs(area(b))-Math.abs(area(a)));
  const depth=rings.map((r,i)=>{const pt=[(r[0][0]+r[1][0])/2,(r[0][1]+r[1][1])/2];let d=0;for(let j=0;j<i;j++)if(pip(pt,rings[j]))d++;return d});
  const out=[];
  rings.forEach((r,i)=>{if(depth[i]%2===0)out.push({rings:[r],o:i});else{let best=-1;for(let j=i-1;j>=0;j--)if(depth[j]===depth[i]-1&&pip([(r[0][0]+r[1][0])/2,(r[0][1]+r[1][1])/2],rings[j])){best=j;break}
    const p=out.find(x=>x.o===best);if(p)p.rings.push(r)}});
  const boxes=out.map(p=>bbox([p.rings[0]])),own=out.map(()=>[]),T=0.5;
  const inBox=(bb,b)=>bb.x0>=b.x0-T&&bb.y0>=b.y0-T&&bb.x1<=b.x1+T&&bb.y1<=b.y1+T;
  for(const x of src||[]){let best=-1;boxes.forEach((b,k)=>{if(inBox(x.bb,b)&&(best<0||b.w*b.h<boxes[best].w*boxes[best].h))best=k});if(best>=0)own[best].push(x.e)}
  const ownL=out.map(()=>[]);let loose=0;
  for(const l of lines||[]){if(l.length<2)continue;const bb=bbox([l]),m=lineMid(l);let best=-1;
    boxes.forEach((b,k)=>{if(inBox(bb,b)&&pip(m,out[k].rings[0])&&(best<0||b.w*b.h<boxes[best].w*boxes[best].h))best=k});if(best>=0)ownL[best].push(l);else loose++}
  const res=out.map((p,pi)=>{const b=bbox([p.rings[0]]),mv=r=>r.map(q=>[q[0]-b.x0,q[1]-b.y0]),rs=p.rings.map(mv),se=own[pi].length<=SRC_MAX?own[pi].map(e=>srcMove(e,b.x0,b.y0)):[];
    const mine=pk.filter(x=>!x.used&&pip(x.r[0],p.rings[0])&&!p.rings.slice(1).some(h=>pip(x.r[0],h)));mine.forEach(x=>{x.used=1});
    const A=Math.abs(area(rs[0]))-rs.slice(1).reduce((s,r)=>s+Math.abs(area(r)),0);
    const part={rings:rs,w:b.w,h:b.h,A,holes:rs.length-1,...(mine.length?{pk:mine.map(x=>({r:mv(x.r),d:x.d,k:x.k}))}:{}),...(ownL[pi].length?{ln:ownL[pi].map(mv)}:{}),...(se.length?{src:se}:{})};
    // onde a peça estava no desenho: só o visualizador da importação usa; não enumerável, não é gravado com a peça
    return Object.defineProperty(part,'at',{value:[b.x0,b.y0]})});
  return Object.defineProperty(res,'loose',{value:loose})}
/* Assinatura de peças iguais (agrupa repetidas na importação): área/4, lado maior, lado menor, furos. Não detecta mudança de geometria. */
const partSig=p=>[Math.round(p.A/4),Math.round(Math.max(p.w,p.h)),Math.round(Math.min(p.w,p.h)),p.holes].join('|')+((p.ln||[]).length?'|'+p.ln.length:'');   // piques só entram se houver: peça sem pique fica com a assinatura de antes
function addParts(list,mat,th,merge,x={}){
  for(const{src,...p}of list){const sig=partSig(p);
    const ex=merge&&S.parts.find(q=>q.sig===sig&&q.mat===mat&&q.th===th&&q.fileId===x.fileId);if(ex){ex.qty++;continue}
    const nth=S.parts.filter(q=>q.fileId===x.fileId).length+1;
    S.parts.push({...p,id:++S.uid,sig,qty:1,on:true,mirror:false,rot:'auto',mat,th,name:(x.stem||'Peça')+' '+nth,groupId:x.groupId||'',color:'',pick:false,fileId:x.fileId||'',thSrc:x.thSrc||'',matSrc:x.matSrc||'',projectId:S.projectId||''})}}

/* ---------- importação ---------- */
/* ---------- persistência no servidor (data/*.json) ---------- */
S.store={rev:0,projects:[],models:[],presets:[],settings:{naming:'{projeto}_{material}_{espessura}MM_{seq}'}};S.projectId=null;S.files=[];S.seq={};S.setQty={};S.savedNest=null;S.links=[];S.ready=false;
const sent={meta:'',models:'',proj:''};let saveT=null;
function setSaved(t,k){const el=$('#saved');el.textContent=t;el.className='saved '+(k||'')}
/* Rede caída vira mensagem clara em vez de "Failed to fetch". */
const OFF='O servidor local está desligado. Abra o iniciar.bat (ou rode python server.py) e tente de novo.';
async function sfetch(url,opt){if(opt&&opt.method==='POST')opt={...opt,headers:{...opt.headers,'X-Tab':TAB}};try{return await fetch(url,opt)}catch(e){setSaved('servidor desligado','bad');throw Error(OFF)}}
/* Id desta aba (trava de edição, cabeçalho X-Tab em todo POST do sfetch). randomUUID só existe em contexto seguro; pela LAN em http monta o v4 na mão. */
const TAB=window.TAB=crypto.randomUUID?crypto.randomUUID():(b=>(b[6]=b[6]&15|64,b[8]=b[8]&63|128,[...b].map(x=>x.toString(16).padStart(2,'0')).join('').replace(/^(.{8})(.{4})(.{4})(.{4})/,'$1-$2-$3-$4-')))(crypto.getRandomValues(new Uint8Array(16)));
async function api(path,body){const r=await sfetch(path,body===undefined?{}:{method:'POST',body:JSON.stringify(body)});if(!r.ok){const e=Error(await r.text());e.status=r.status;throw e}return r.json()}
function hist(kind,detail){api('/api/history',{kind,detail,project:S.projectId||''}).catch(()=>{})}
/* store.json por item (POST /api/store {ops}): só o que mudou desde o último estado confirmado (sent.meta), com o item de lá como base. */
const ID_KEYS=['projects','products','plans','library','models'];
function metaOps(a,b){const ops={},js=JSON.stringify;
  for(const k of ID_KEYS){const A=new Map((a[k]||[]).map(x=>[x.id,x])),B=new Set((b[k]||[]).map(x=>x.id)),upsert=[],remove=[];
    for(const x of b[k]||[]){const o=A.get(x.id);if(!o||js(o)!==js(x))upsert.push({item:x,base:o||null})}
    for(const[id,o]of A)if(!B.has(id))remove.push({id,base:o});
    if(upsert.length||remove.length)ops[k]={upsert,remove}}
  if(js(a.presets||[])!==js(b.presets||[]))ops.presets={list:b.presets||[],base:a.presets||[]};
  const set={},base={},sa=a.settings||{};for(const s in b.settings||{})if(js(sa[s])!==js(b.settings[s])){set[s]=b.settings[s];base[s]=sa[s]===undefined?null:sa[s]}
  if(Object.keys(set).length)ops.settings={set,base};return ops}
function applyOps(s,ops){for(const k in ops){const o=ops[k];
  if(k==='presets')s.presets=o.list;else if(k==='settings')s.settings={...s.settings,...o.set};
  else{const L=(s[k]||[]).filter(x=>!o.remove.some(r=>r.id===x.id));for(const{item}of o.upsert){const i=L.findIndex(x=>x.id===item.id);if(i<0)L.push(item);else L[i]=item}s[k]=L}}return s}
const normSets=L=>(Array.isArray(L)?L:[]).map((s,i)=>({id:String(s.id),name:String(s.name||'Modelo '+(i+1)),color:hexColor(s.color,PALETTE[i%PALETTE.length]),isolate:!!s.isolate,together:!!s.together}));
/* Estado do servidor na tela, com o que mudou aqui desde sent.meta reaplicado por cima (edição feita durante o envio não se perde).
   sent.meta passa a ser o do servidor: o diff seguinte manda só essa edição. Devolve true se a tela mudou. */
function absorb(d,conflicts){const before=JSON.stringify(metaPatch()),mine=sent.meta?metaOps(JSON.parse(sent.meta),JSON.parse(before)):{};
  for(const c of Array.isArray(conflicts)?conflicts:[]){const o=mine[c.key];if(!o)continue;   // item em conflito: fica a versão de lá, mesmo editado aqui durante o envio
    if(c.key==='presets')delete mine.presets;else if(c.key==='settings'){delete o.set[c.id];delete o.base[c.id]}else{o.upsert=o.upsert.filter(u=>u.item.id!==c.id);o.remove=o.remove.filter(r=>r.id!==c.id)}}
  const srv={projects:d.projects||[],products:d.products||[],plans:d.plans||[],library:d.library||[],models:normSets(d.models),presets:d.presets||[],settings:d.settings||{}};
  sent.meta=JSON.stringify(srv);const m=applyOps(srv,mine);
  Object.assign(S.store,d,{projects:m.projects,products:m.products,plans:m.plans,library:m.library,presets:m.presets,settings:m.settings});S.sets=m.models;
  const ids=new Set(S.sets.map(s=>s.id)),f=m.settings.forbid;S.forbid=(Array.isArray(f)?f:[]).filter(p=>Array.isArray(p)&&ids.has(p[0])&&ids.has(p[1])&&p[0]!==p[1]).map(p=>[p[0],p[1]]);$('#mix').checked=m.settings.mix!==false;
  return JSON.stringify(metaPatch())!==before}
const KEY_NAME={projects:'Projeto',products:'Produto',plans:'Planejamento',models:'Modelo',library:'Peça-modelo',presets:'Presets',settings:'Configurações'};
function conflictToast(c){if(!Array.isArray(c)||!c.length)return;
  const nm=x=>{const L=x.key==='models'?S.sets:S.store[x.key],it=x.id&&Array.isArray(L)&&L.find(y=>y.id===x.id);return(KEY_NAME[x.key]||'Item')+(x.id?' '+String(it?it.name||it.code||x.id:x.id):'')};
  toast(c.map(nm).join(', ')+(c.length>1?' foram alterados':' foi alterado')+' em outro aparelho; ficou a versão de lá.','bad')}
const metaPatch=()=>({projects:S.store.projects,products:S.store.products||[],plans:S.store.plans||[],library:S.store.library||[],models:S.sets,presets:S.store.presets,settings:{...S.store.settings,forbid:S.forbid,mix:$('#mix').checked}});
const projPayload=()=>({uid:S.uid,seq:S.seq,files:S.files,groups:S.groups,setQty:S.setQty,nest:S.savedNest,...(S.links.length?{links:S.links}:{}),parts:S.parts.filter(p=>!p.guest).map(({pick,guest,...p})=>p)});
function autosave(){if(!S.ready)return;clearTimeout(saveT);saveT=setTimeout(()=>flush(),700);setSaved('gravando…')}
/* Uma gravação por vez: quem chega durante uma espera por ela e grava de novo se ainda houver diferença (senão o rev do servidor dá 409). */
let flushP=null;
function flush(){if(flushP)return flushP.then(flush);flushP=flush0().finally(()=>{flushP=null});return flushP}
/* rev vai só no corpo enviado; sent.proj fica sem ele, senão cada gravação geraria outra. */
const projBody=(p,rev)=>JSON.stringify({...JSON.parse(p),rev:rev||0});
async function flush0(){
  if(!S.ready)return;clearTimeout(saveT);saveT=null;
  const m=JSON.stringify(metaPatch()),pid=S.readonly?null:S.projectId,p=pid?JSON.stringify(projPayload()):'',prev=S.projRev;
  try{
    if(m!==sent.meta){const ops=metaOps(JSON.parse(sent.meta||'{}'),JSON.parse(m));
      if(Object.keys(ops).length){const r=await api('/api/store',{ops});sent.meta=m;if(!r.store)S.store.rev=r.rev;else if(absorb({...r.store,rev:r.rev},r.conflicts))redrawStore();conflictToast(r.conflicts)}else sent.meta=m;
      const mm=JSON.stringify(S.sets);if(mm!==sent.models){if(sent.models)hist('models.update',{models:S.sets.map(s=>({id:s.id,name:s.name,color:s.color}))});sent.models=mm}}
    if(pid&&p!==sent.proj){const r=await api('/api/project/'+pid,JSON.parse(projBody(p,prev))).catch(e=>{e.proj=true;throw e});if(S.projectId===pid){sent.proj=p;if(r&&Number.isInteger(r.rev))S.projRev=r.rev}}
    setSaved('salvo '+new Date().toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'}),'ok');
  }catch(e){if(e.proj&&e.status===409&&/^Em edição/.test(e.message)){if(S.projectId===pid)roLost('project:'+pid,e.message);setSaved('só leitura','bad')}
    else if(e.proj&&e.status===409){S.ready=false;setSaved('dados alterados em outra janela: recarregue','bad');toast(e.message,'bad')}else setSaved('falha ao gravar','bad')}}
/* Fechar com algo por gravar: dispara a gravação (keepalive sobrevive ao fechamento) e pede confirmação. */
/* Saída da página: o aviso só adianta a gravação; o envio de última hora fica para o pagehide, quando a página sai de fato
   (gravar no aviso e o usuário ficar deixava rev e sent desatualizados: 409 falso na edição seguinte). */
const pending=()=>{if(!S.ready)return null;const m=JSON.stringify(metaPatch()),p=S.projectId&&!S.readonly?JSON.stringify(projPayload()):sent.proj;return flushP||m!==sent.meta||p!==sent.proj?{m,p}:null};
window.addEventListener('beforeunload',e=>{const pr=PR.id&&!PR.ro&&JSON.stringify(prodPayload())!==PR.sent;if(!pending()&&!pr)return;flush();if(pr)prodFlush().catch(()=>{});e.preventDefault();e.returnValue=''});   // produto também: o corpo dele costuma passar do limite do keepalive
/* keepalive aceita até 64 KB: corpo maior não vai (o beforeunload já pediu confirmação com algo pendente) */
const keep=(u,b)=>new Blob([b]).size>60000?null:fetch(u,{method:'POST',keepalive:true,headers:{'X-Tab':TAB},body:b}).catch(()=>{});
window.addEventListener('pagehide',()=>{const d=pending();if(!d)return;
  if(d.m!==sent.meta){const ops=metaOps(JSON.parse(sent.meta||'{}'),JSON.parse(d.m));if(Object.keys(ops).length)keep('/api/store',JSON.stringify({ops}))}
  if(d.p!==sent.proj)keep('/api/project/'+S.projectId,projBody(d.p,S.projRev))});

/* ---------- projetos ---------- */
const curProj=()=>S.store.projects.find(p=>p.id===S.projectId)||null;
const fileName=id=>{const f=S.files.find(x=>x.id===id);return f?f.name:''};
function renderProj(){const p=curProj();$('#projInfo').textContent='';$('#drop').classList.toggle('off',!p);$('#linkTag').hidden=true}
/* O arquivo do projeto é dado externo: números das peças viram números de verdade antes de chegar ao HTML. */
const num=(v,d)=>{const n=typeof v==='number'||typeof v==='string'&&v.trim()?+v:NaN;return Number.isFinite(n)?n:d};
const normPart=p=>({...p,id:num(p.id,0),qty:Math.max(1,Math.round(num(p.qty,1))),th:num(p.th,0)>0?num(p.th,1):1,w:Math.max(0,num(p.w,0)),h:Math.max(0,num(p.h,0)),A:num(p.A,0),holes:Math.max(0,Math.round(num(p.holes,0))),mat:String(p.mat??''),name:String(p.name??''),pick:false});
async function openProject(id){
  cancelNest();await flush();
  const d=id?await api('/api/project/'+id):{};
  /* troca tudo de uma vez, sem await no meio: um autosave aqui não pode mandar dados velhos para o id novo */
  clearTimeout(saveT);saveT=null;const moved=S.projectId!==(id||null);if(moved)S.readonly=false;S.projectId=id||null;S.projRev=Number.isInteger(d.rev)?d.rev:0;
  S.uid=Math.max(0,num(d.uid,0));S.parts=(d.parts||[]).map(normPart);for(const p of S.parts)if(!p.id)p.id=++S.uid;
  S.files=d.files||[];S.seq=d.seq||{};S.setQty=d.setQty||{};S.savedNest=d.nest||null;
  S.groups={};for(const k in d.groups||{}){const g=d.groups[k]||{};S.groups[k]={w:num(g.w,3000),h:num(g.h,1250)}}
  S.links=[];sent.proj=JSON.stringify(projPayload());
  S.res=null;S.snap=null;S.pdf=null;S.tab=null;
  if(S.store.settings.last!==id){S.store.settings.last=id;autosave()}
  renderProj();render();if(S.savedNest&&openSavedNest(true))render();if(moved){roUI();beat()}}
/* ---------- importação em lote com revisão ---------- */
const sha256=async buf=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',buf))].map(b=>b.toString(16).padStart(2,'0')).join('');
const thFromName=n=>{const m=n.match(/(\d+(?:[.,]\d+)?)\s*mm/i);return m?+m[1].replace(',','.'):null};
/* ---------- otimização de geometria (Modo 1, sem perda; geomopt.js) ----------
   Roda num Worker enquanto o usuário revisa a importação; ao confirmar, as peças recebem os anéis otimizados. Sem Worker, com falha ou
   fora do prazo, a peça segue com a geometria original e a revisão informa o motivo. Desligar: localStorage 'nest-geomopt' = 'off'. */
const GO_KEY='nest-geomopt',GO_MS=5500;
const goOn=()=>{try{return localStorage.getItem(GO_KEY)!=='off'}catch(e){return true}};
function goRun(parts){return new Promise(res=>{
  let w,done=false,to;
  const end=r=>{if(done)return;done=true;clearTimeout(to);try{w&&w.terminate()}catch(e){}res(r)};
  to=setTimeout(()=>end({err:'tempo esgotado'}),GO_MS);
  try{w=new Worker('/geomopt.worker.js',{type:'module'})}catch(e){return end({err:'Worker indisponível'+(e&&e.message?' ('+e.message+')':'')})}
  w.onmessage=e=>end(e.data||{err:'resposta vazia'});w.onerror=()=>end({err:'o otimizador não carregou'});
  try{w.postMessage({parts:parts.map(p=>({rings:p.rings,at:p.at})),cfg:{mode:1}})}catch(e){end({err:'falha ao enviar as peças'})}})}
function goNote(row){const r=row.goRes;if(!r)return;let t='';
  if(r.err)t='otimizador de geometria indisponível ('+r.err+'): peças com a geometria original';
  else{const p=r.report,why=[...new Set(p.reverted.map(x=>x.reason))].join('; ');
    if(p.changed)t=`geometria otimizada: ${p.before} → ${p.after} nós (−${String(p.pct).replace('.',',')}%) · desvio máx. ${p.maxDev.toFixed(6).replace('.',',')} mm`+(p.reverted.length?` · ${p.reverted.length} peça(s) mantida(s) como no arquivo (${why})`:'');
    else if(p.reverted.length)t=`geometria mantida como no arquivo em ${p.reverted.length} peça(s) (${why})`}
  if(t)row.warn.push(t);
  if(IMP&&IMP.rows.includes(row)&&!(document.activeElement&&document.activeElement.closest&&document.activeElement.closest('#impBody')))impRender()}
async function goApply(rows){for(const r of rows){if(!r.go)continue;const res=await r.go;r.go=null;
  if(!res||res.err||!res.parts||res.parts.length!==r.parts.length)continue;
  res.parts.forEach((q,i)=>{if(res.report.parts[i].status==='otimizada')r.parts[i].rings=q.rings});
  const p=res.report;if(p.changed)hist('geomopt',{file:r.name,before:p.before,after:p.after,pct:p.pct,maxDev:p.maxDev,reverted:p.reverted.length,ms:p.ms})}}
async function analyze(f,corel){
  const ext=f.name.split('.').pop().toLowerCase(),row={f,name:f.name,ext,size:f.size,include:true,warn:[],parts:[],err:'',model:'',dup:'',contours:0,unitKnown:true};
  try{
    const buf=await f.arrayBuffer();row.hash=await sha256(buf);let r;
    if(ext==='svg')r=parseSVG(new TextDecoder().decode(buf));
    else if(ext==='dxf'||ext==='dwg'||ext==='cdr'){let txt;   // DWG e CDR: o servidor converte em DXF
      if(ext!=='dxf'){const res=await sfetch('/api/'+ext,{method:'POST',headers:{'X-Filename':encodeURIComponent(f.name),...(corel?{'X-Cdr-Corel':'1'}:{})},body:buf});if(!res.ok)throw Error(await res.text());row.rapido=res.headers.get('X-Cdr-Leitor')==='tracedraw';txt=await res.text()}else txt=new TextDecoder().decode(buf);
      r=parseDXF(txt,$('#unit').value)}
    else throw Error('formato não suportado');
    const c=chain(r.segs,+$('#tol').value||.05);
    row.parts=makeParts([...r.closed,...c.loops],f.name,r.src,c.lines);row.contours=r.closed.length+c.loops.length;row.unitKnown=r.unitKnown!==false;
    row.texts=r.texts||[];row.asg=row.parts.map(()=>null);   // separação por material: preset, 'skip' ou nada, por peça
    row.marks=row.parts.reduce((s,p)=>s+(p.ln||[]).length,0);
    if(row.parts.loose)row.warn.push(row.parts.loose+' linha(s) aberta(s) fora das peças ignorada(s)');
    row.geo=Object.entries(r.geo||{}).map(([t,n])=>n+' '+t).join(', ');
    if(r.skipped)row.warn.push(r.skipped+' texto(s)/cota(s) ignorado(s)');
    if(!row.unitKnown)row.warn.push('unidade ausente no arquivo: assumido mm');
    if(!row.parts.length)row.err='nenhuma peça fechada encontrada';
    if(!row.err&&row.parts.length&&goOn())row.go=goRun(row.parts).then(r=>{row.goRes=r;goNote(row);return r});
  }catch(e){row.err=e.message||String(e)}
  const th=thFromName(f.name);
  row.mat=$('#defMat').value||'Material';row.matSrc='padrão';
  row.th=th||+$('#defTh').value||1;row.thSrc=th?'inferida do nome':'padrão';
  const known=IMP_TARGET==='product'&&PR.doc?PR.doc.files:S.files,same=known.find(x=>x.hash===row.hash);
  if(same&&row.hash){row.dup=same.name;row.include=false}
  else if(known.some(x=>x.name===f.name))row.warn.push('mesmo nome de um arquivo já importado, conteúdo diferente');
  if(row.err)row.include=false;
  return row}
let IMP=null;
function impRender(){
  IMP.rows.forEach(fitTh);
  const mods=S.sets.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  const src=(t)=>t?`<span class="tag ${t==='manual'?'':'inf'}">${esc(t)}</span>`:'';
  const B=IMP.bulk,nOn=IMP.rows.filter(r=>r.include&&!r.err).length;
  const bulk=IMP.rows.length<2?'':`<div class="imp imp-bulk"><div class="imp-hd"><div class="imp-name"><b>Mesma configuração para todos</b><span class="imp-meta">Aplica nos arquivos marcados (${nOn}).</span></div>
      <button type="button" data-bulk-apply ${nOn?'':'disabled'}>Aplicar aos marcados</button></div>
    <div class="imp-fields">
      <label class="f">Material<select data-b="mat">${matOptions(B.mat)}</select></label>
      <label class="f">Espessura${thField(B.mat,B.th,'data-b="th"')}</label>
      <label class="f">Modelo<select data-b="model"><option value="__keep">Manter o de cada arquivo</option><option value="" ${B.model===''?'selected':''}>Sem modelo</option>${S.sets.map(s=>`<option value="${esc(s.id)}" ${B.model===s.id?'selected':''}>${esc(s.name)}</option>`).join('')}</select></label>
    </div></div>`;
  $('#impBody').innerHTML=bulk+IMP.rows.map((r,i)=>{
    const st=r.err?`<span class="tag pend">erro: ${esc(r.err)}</span>`:r.dup?`<span class="tag pend">idêntico a ${esc(r.dup)}</span>`:'';
    const w=(r.geo?`<span class="tag pend">desenho não lido: ${esc(r.geo)}. A peça pode estar incompleta</span>`:'')+r.warn.map(x=>`<span class="tag inf">${esc(x)}</span>`).join('');
    return `<div class="imp" data-i="${i}"${r.include?'':' data-off'}>
      <div class="imp-hd"><input type="checkbox" data-k="include" ${r.include?'checked':''} ${r.err?'disabled':''} aria-label="Importar ${esc(r.name)}">
        <div class="imp-name"><b title="SHA-256 ${esc(r.hash||'')}">${esc(r.name)}</b><span class="imp-meta">${esc(r.ext)} · ${Math.max(1,Math.round(r.size/1024))} KB · ${r.contours} contorno(s) → ${r.parts.length} peça(s)${r.marks?` · ${r.marks} pique(s)`:''}</span></div>
        <div class="imp-st">${st}${w}${!st&&!w?'<span class="tag ok">pronto</span>':''}</div></div>
      ${r.rapido?`<div class="imp-sep"><button type="button" data-corel="${i}"${r.relendo?' disabled':''}>${r.relendo?'Lendo pelo CorelDRAW…':'Reler pelo CorelDRAW'}</button><span class="imp-meta">Lido pelo leitor rápido: confira as peças. Se faltar ou sobrar alguma, releia.</span></div>`:''}
      ${r.err||r.parts.length<2?'':sepResumo(r,i)}
      <div class="imp-fields">
        <label class="f"><span class="imp-lb">Material ${src(r.matSrc)}</span><select data-k="mat">${matOptions(r.mat)}</select></label>
        <label class="f"><span class="imp-lb">Espessura ${src(r.thSrc)}</span>${thField(r.mat,r.th,'data-k="th"')}</label>
        <label class="f"><span class="imp-lb">Modelo${r.model?'':' <span class="tag pend">pendente</span>'}</span><select data-k="model"><option value="">Sem modelo</option>${mods.replace(`value="${esc(r.model)}"`,`value="${esc(r.model)}" selected`)}</select></label>
      </div></div>`}).join('');
  const lendo=IMP.rows.some(r=>r.relendo);
  const n=IMP.rows.filter(r=>r.include).length,p=curProj(),dest=IMP_TARGET==='product'&&PR.doc?'produto '+PR.doc.name:'área de encaixe';
  $('#impModal').classList.toggle('prod',IMP_TARGET==='product');
  $('#impHead').textContent=`Destino: ${dest}. ${n} de ${IMP.rows.length} arquivo(s) serão importados.`;$('#impOk').disabled=!n||lendo}
/* Linha da revisão: botão do visualizador e, se já separada, os grupos (material e espessura abaixo valem para o resto). */
function sepResumo(r,i){const ps=loadPresets(),cont=new Map();let fora=0,sem=0;
  r.asg.forEach(a=>{if(a==='skip')fora++;else if(!a||!ps.some(p=>p.id===a))sem++;else cont.set(a,(cont.get(a)||0)+1)});
  const sep=cont.size||fora;
  const grupos=[...cont].map(([id,n])=>{const p=ps.find(x=>x.id===id);return `<span class="tag on">${n} · ${esc(p.mat)} ${+p.th} mm</span>`}).join('')
    +(fora?`<span class="tag">${fora} fora</span>`:'')+(sep&&sem?`<span class="tag pend">${sem} com o material abaixo</span>`:'');
  return `<div class="imp-sep"><button type="button" data-sep="${i}"><svg class="ic" aria-hidden="true"><use href="#i-cols"/></svg>${sep?'Editar separação':'Separar por material'}</button>${grupos||'<span class="imp-meta">Escolha o preset de cada grupo de peças no desenho.</span>'}</div>`}
/* Espessura da barra em lote: dentro das do material escolhido. */
function fitBulk(){const B=IMP.bulk,ts=presetThicknesses(B.mat);if(ts.length&&!ts.includes(+B.th))B.th=ts[0]}
$('#impBody').addEventListener('click',e=>{const b=IMP&&e.target.closest('[data-sep]');if(b)sepOpen(+b.dataset.sep)});
$('#impBody').addEventListener('click',e=>{const b=IMP&&e.target.closest('[data-corel]');if(b)relerCorel(+b.dataset.corel)});
/* Relê pelo CorelDRAW um CDR lido pelo leitor rápido: mantém o que foi escolhido na linha; se falhar, a linha fica como estava. */
async function relerCorel(i){const imp=IMP,old=imp.rows[i];if(old.relendo)return;old.relendo=true;impRender();
  const row=await analyze(old.f,true);old.relendo=false;
  if(IMP!==imp)return;
  if(row.err){impRender();toast(row.err,'bad');return}
  for(const k of['mat','matSrc','th','thSrc','model'])row[k]=old[k];
  imp.rows[i]=row;
  if(row.parts.length>1){const s=sugestao(row,sepPresets());if(s.n>=2)row.asg=s.asg}
  impRender()}
$('#impBody').addEventListener('click',e=>{if(!IMP||!e.target.closest('[data-bulk-apply]'))return;
  const B=IMP.bulk,use=IMP.rows.filter(r=>r.include&&!r.err);
  for(const r of use){r.mat=B.mat;r.matSrc='em lote';if(+B.th>0){r.th=+B.th;r.thSrc='em lote'}if(B.model!=='__keep')r.model=B.model}
  impRender();toast('Configuração aplicada a '+use.length+' arquivo(s).','ok')});
function reviewImport(rows){IMP={rows,bulk:{mat:(rows[0]&&rows[0].mat)||$('#defMat').value,th:(rows[0]&&rows[0].th)||+$('#defTh').value||1,model:'__keep'}};fitBulk();
  // arquivo com títulos de 2 ou mais presets ("MDF 18MM", "COMP 15MM"): já vem separado e o visualizador abre para conferir
  const ps=sepPresets();let abre=-1;
  rows.forEach((r,i)=>{if(r.err||!r.parts||r.parts.length<2)return;const s=sugestao(r,ps);if(s.n>=2){r.asg=s.asg;if(abre<0)abre=i}});
  impRender();showModal('impModal','#impOk');if(abre>=0)sepOpen(abre)}
$('#impBody').addEventListener('input',e=>{const b=e.target.dataset.b;
  if(b&&IMP){IMP.bulk[b]=b==='th'?+e.target.value:e.target.value;if(b==='mat'){fitBulk();impRender()}return}
  const tr=e.target.closest('[data-i]');if(!tr||!IMP)return;const r=IMP.rows[+tr.dataset.i],k=e.target.dataset.k;
  if(k==='include'){r.include=e.target.checked;impRender();return}
  if(k==='mat'){r.mat=e.target.value;r.matSrc='manual'}if(k==='th'){r.th=+e.target.value;r.thSrc='manual'}if(k==='model')r.model=e.target.value});
$('#impBody').addEventListener('change',e=>{if(IMP&&['mat','th','model'].includes(e.target.dataset.k))impRender()});
$('#impNo').onclick=()=>{hideModal('impModal');IMP=null};
$('#impOk').onclick=async()=>{
  const use=IMP.rows.filter(r=>r.include&&!r.err);
  const bad=use.find(r=>!(r.th>0)||!r.mat.trim());if(bad){toast('Informe material e espessura válidos em '+bad.name+'.','bad');return}
  const part=use.filter(r=>r.geo);
  if(part.length&&!await ask('Parte do desenho não foi lida e as peças podem sair incompletas (sem um furo ou um contorno):\n'+part.map(r=>'• '+r.name+': '+r.geo).join('\n')+'\n\nNo CAD, exploda os blocos (INSERT) antes de exportar o DXF. Importar mesmo assim?','Importar mesmo assim',true))return;
  if(!IMP)return;
  await goApply(use);if(!IMP)return;
  if(IMP_TARGET==='product'){prodCommit(use,part);return}
  const done=[];
  for(const r of use){const id=nid('f'),before=S.parts.length,grupos=sepGrupos(r);
    for(const g of grupos)addParts(g.parts,g.mat,g.th,true,{fileId:id,groupId:r.model,thSrc:g.thSrc,matSrc:g.matSrc,stem:r.name.replace(/\.\w+$/,'')});
    if(r.model)for(const q of S.parts.slice(before))q.qty*=setN(r.model);
    const sep=grupos.length>1||grupos.some(g=>g.matSrc==='seleção')?{grupos:grupos.map(g=>({mat:g.mat,th:g.th,parts:g.parts.length})),fora:r.asg.filter(a=>a==='skip').length}:{};
    S.files.push({id,name:r.name,format:r.ext,size:r.size,hash:r.hash,importedAt:new Date().toISOString(),status:'importado',parts:S.parts.length-before,unitKnown:r.unitKnown,mat:r.mat.trim(),th:r.th,thSrc:r.thSrc,matSrc:r.matSrc,...sep});
    done.push({name:r.name,hash:r.hash,parts:S.parts.length-before,mat:r.mat.trim(),th:r.th,thSrc:r.thSrc,...sep})}
  hideModal('impModal');IMP=null;
  if(!done.length){toast('Nada importado.','bad');return}
  const pend=S.parts.filter(p=>!p.groupId).length;
  $('#imsg').className='msg'+(pend?' w':' ok');$('#imsg').textContent=`${done.length} arquivo(s) importado(s).`+(pend?` ${pend} peça(s) sem modelo, pendentes de classificação.`:'');
  hist('import',{files:done,unread:part.map(r=>({name:r.name,entities:r.geo}))});S.res=null;S.snap=null;S.pdf=null;render();flush()};
/* ---------- separação por material (visualizador da importação) ----------
   Um arquivo com peças de vários materiais (colunas "MDF 18MM", "COMP 15MM"...) ganha um preset por peça:
   row.asg[i] = id do preset, 'skip' (não importar) ou null (usa o material/espessura da linha). */
const SEP_CORES=['#34d399','#fbbf24','#a78bfa','#f472b6','#60a5fa','#a3e635','#fb923c','#22d3ee','#e879f9','#f87171'];
const normTxt=s=>String(s==null?'':s).normalize('NFD').replace(/[̀-ͯ]/g,'').toUpperCase();
const sepPresets=()=>loadPresets().filter(p=>p.mat&&+p.th>0);
/* Título de coluna -> preset: a espessura ("18MM", "18,5 mm") e uma palavra antes dela que começa o nome do material
   ("COMP 15MM" -> Compensado 15 mm). Sem espessura no título, só vale se um único preset tiver esse material. */
function tituloPreset(txt,presets){const s=normTxt(txt),m=/(\d+(?:[.,]\d+)?)\s*MM\b/.exec(s),th=m?+m[1].replace(',','.'):null;
  const palavras=(m?s.slice(0,m.index):s).replace(/[^A-Z0-9]+/g,' ').trim().split(' ').filter(w=>w&&!/^\d/.test(w));
  for(const w of palavras){const c=presets.filter(p=>normTxt(p.mat).replace(/[^A-Z0-9]/g,'').startsWith(w)&&(th==null||+p.th===th));
    if(c.length&&(th!=null||c.length===1))return c[0]}
  return null}
const textBox=t=>({x0:t.x,y0:t.y,x1:t.x+Math.max(1,t.t.length)*t.h*0.6,y1:t.y+t.h});
const partBox=q=>{const[x,y]=q.at||[0,0];return{x0:x,y0:y,x1:x+q.w,y1:y+q.h}};
/* Sugestão pelos títulos: cada peça vai para o título casado mais próximo na horizontal entre os que estão acima dela;
   a caixinha em volta de um título (contorno pequeno que o contém) fica fora. Não mexe no que já foi escolhido.
   n = quantos presets diferentes os títulos indicam (2 ou mais abre o visualizador sozinho). */
function sugestao(row,presets){const asg=(row.asg||row.parts.map(()=>null)).slice(),tit=[];
  for(const t of row.texts||[]){const p=tituloPreset(t.t,presets);if(p){const b=textBox(t);tit.push({p,b,cx:(b.x0+b.x1)/2,h:t.h})}}
  if(!tit.length)return{asg,n:0};
  row.parts.forEach((q,i)=>{if(asg[i]!=null)return;const b=partBox(q),A=(b.x1-b.x0)*(b.y1-b.y0);
    const caixa=tit.some(x=>{const T=x.h;return b.x0<=x.b.x0+T&&b.y0<=x.b.y0+T&&b.x1>=x.b.x1-T&&b.y1>=x.b.y1-T&&A<=6*(x.b.x1-x.b.x0+2*T)*(x.b.y1-x.b.y0+2*T)});
    if(caixa){asg[i]='skip';return}
    const cx=(b.x0+b.x1)/2;let best=null,bd=Infinity;
    for(const x of tit){if(x.b.y0<b.y1-x.h)continue;const d=Math.abs(x.cx-cx)+(x.b.y0-b.y1)*1e-3;if(d<bd){bd=d;best=x}}
    if(best)asg[i]=best.p.id});
  return{asg,n:new Set(tit.map(x=>x.p.id)).size}}
/* Vista: tela = (x + X·k, y − Y·k) (o desenho tem y para cima). Zoom no ponto mantém parado o que está sob o cursor. */
function vZoom(V,f,sx,sy,min,max){const k=Math.min(max,Math.max(min,V.k*f)),r=k/V.k;return{k,x:sx-(sx-V.x)*r,y:sy-(sy-V.y)*r}}
function vFit(b,W,H,m){const w=Math.max(b.x1-b.x0,1e-6),h=Math.max(b.y1-b.y0,1e-6),k=Math.max(1e-6,Math.min((W-2*m)/w,(H-2*m)/h));
  return{k,x:(W-w*k)/2-b.x0*k,y:(H-h*k)/2+b.y1*k}}
const boxOf=bs=>bs.reduce((a,b)=>({x0:Math.min(a.x0,b.x0),y0:Math.min(a.y0,b.y0),x1:Math.max(a.x1,b.x1),y1:Math.max(a.y1,b.y1)}),{x0:Infinity,y0:Infinity,x1:-Infinity,y1:-Infinity});
/* Grupos de gravação de uma linha: um por preset escolhido, mais as peças sem escolha com o material da linha. */
function sepGrupos(r){const ps=loadPresets(),G=new Map();
  r.parts.forEach((q,i)=>{const a=r.asg&&r.asg[i];if(a==='skip')return;const p=a?ps.find(x=>x.id===a):null;
    const mat=p?p.mat.trim():r.mat.trim(),th=p?+p.th:r.th,k=mat+'\u0000'+th;
    if(!G.has(k))G.set(k,{mat,th,matSrc:p?'seleção':r.matSrc,thSrc:p?'seleção':r.thSrc,parts:[]});G.get(k).parts.push(q)});
  return[...G.values()]}
let SEP=null;
const SEP_NS='http://www.w3.org/2000/svg';
function sepOpen(i){const r=IMP.rows[i],ps=sepPresets();
  SEP={i,r,ps,asg:r.asg.slice(),sel:new Set(),q:'',pan:false,V:{k:1,x:0,y:0},lim:[1e-3,1e3],box:boxOf(r.parts.map(partBox))};
  $('#sepFile').textContent=r.name+' · '+r.parts.length+' peça(s)';
  const w=$('#sepWorld');w.replaceChildren();
  r.parts.forEach((q,k)=>{const[ox,oy]=q.at||[0,0],e=document.createElementNS(SEP_NS,'path');
    e.setAttribute('d',q.rings.map(g=>'M'+g.map(p=>(p[0]+ox).toFixed(2)+' '+(p[1]+oy).toFixed(2)).join('L')+'Z').join(''));
    e.setAttribute('fill-rule','evenodd');e.setAttribute('vector-effect','non-scaling-stroke');e.dataset.i=k;w.appendChild(e)});
  const t=$('#sepTxt');t.replaceChildren();
  for(const x of r.texts){const e=document.createElementNS(SEP_NS,'text');e.textContent=x.t;t.appendChild(e)}
  $('#sepQ').value='';sepTool(false);showModal('sepModal','#sepOk');SEP.solto=false;sepFit(SEP.box,true);sepPaint()}
/* tamanho do desenho na tela: offsetWidth não sofre a escala da animação de abertura do modal */
function sepSize(){const s=$('#sepSvg');return[s.clientWidth||800,s.clientHeight||500]}
function sepFit(b,base){const[W,H]=sepSize(),v=vFit(b,W,H,36);if(base){SEP.lim=[v.k/20,v.k*400];SEP.base=v.k}SEP.V=v;sepView()}
// enquanto o usuário não mexe no zoom, a vista acompanha o tamanho da janela (e a abertura do modal)
if(window.ResizeObserver)new ResizeObserver(()=>{if(SEP&&!SEP.solto&&!$('#sepModal').hidden)sepFit(SEP.box,true)}).observe($('#sepSvg'));
function sepView(){const V=SEP.V;$('#sepWorld').setAttribute('transform',`matrix(${V.k} 0 0 ${-V.k} ${V.x} ${V.y})`);
  [...$('#sepTxt').children].forEach((e,k)=>{const x=SEP.r.texts[k];e.setAttribute('x',V.x+x.x*V.k);e.setAttribute('y',V.y-x.y*V.k);
    e.setAttribute('font-size',Math.max(9,Math.min(48,x.h*V.k)))});
  $('#sepPct').textContent=Math.round(V.k/SEP.base*100)+'%'}
function sepZoom(f,sx,sy){SEP.solto=true;if(sx==null){const[W,H]=sepSize();sx=W/2;sy=H/2}SEP.V=vZoom(SEP.V,f,sx,sy,...SEP.lim);sepView()}
const sepCor=id=>{const k=SEP.ps.findIndex(p=>p.id===id);return k<0?'':SEP_CORES[k%SEP_CORES.length]};
/* ordem dos presets no painel (e dos atalhos 1–9): material, depois espessura */
const sepOrdem=()=>SEP.ps.slice().sort((a,b)=>normTxt(a.mat).localeCompare(normTxt(b.mat))||a.th-b.th);
function sepPaint(){
  [...$('#sepWorld').children].forEach(e=>{const i=+e.dataset.i,a=SEP.asg[i],c=a&&a!=='skip'?sepCor(a):'';
    e.setAttribute('class',(c?'has':'')+(a==='skip'?' skip':'')+(SEP.sel.has(i)?' sel':''));e.style.setProperty('--c',c||'')});
  const cont=id=>SEP.asg.filter(a=>a===id).length,ordem=sepOrdem(),q=normTxt(SEP.q),mats=[];
  ordem.forEach(p=>{const m=normTxt(p.mat);let g=mats.find(x=>x.k===m);if(!g)mats.push(g={k:m,nome:p.mat,ps:[]});g.ps.push(p)});
  const chip=p=>{const n=cont(p.id),k=ordem.indexOf(p)+1;
    return `<button type="button" class="sep-chip${n?' on':''}" data-sp="${esc(p.id)}" title="${esc(p.mat+' '+(+p.th)+' mm · chapa '+(+p.w)+' × '+(+p.h)+' mm'+(k<10?' · tecla '+k:''))}" style="--c:${sepCor(p.id)}"><span class="sep-dot"></span>${+p.th} mm${n?`<span class="sep-n">${n}</span>`:''}${k<10?`<kbd>${k}</kbd>`:''}</button>`};
  $('#sepPresets').innerHTML=SEP.ps.length?mats.filter(g=>!q||normTxt(g.nome+' '+g.ps.map(p=>p.th).join(' ')).includes(q)).map(g=>
    `<div class="sep-mat"><div class="sep-mat-hd"><b>${esc(g.nome)}</b><span>chapa ${+g.ps[0].w} × ${+g.ps[0].h}</span></div><div class="sep-chips">${g.ps.map(chip).join('')}</div></div>`).join('')
    +`<button type="button" class="sep-chip sep-skip" data-sp="skip" title="Tecla Delete">Não importar${cont('skip')?`<span class="sep-n">${cont('skip')}</span>`:''}</button>`
    :'<div class="msg w">Nenhum preset de encaixe com material e espessura. Salve presets em Encaixar para separar por material.</div>';
  const n=SEP.sel.size,fab=$('#sepFab');fab.hidden=!n;
  if(n){const usados=ordem.map(p=>[p,cont(p.id)]).filter(x=>x[1]).sort((a,b)=>b[1]-a[1]).map(x=>x[0]);
    $('#sepFabN').textContent=n+(n>1?' selecionadas':' selecionada');
    $('#sepFabChips').innerHTML=(usados.length?usados:ordem).slice(0,3).map(p=>{const k=ordem.indexOf(p)+1;
      return `<button type="button" class="sep-chip" data-sp="${esc(p.id)}" style="--c:${sepCor(p.id)}"><span class="sep-dot"></span>${esc(p.mat)} ${+p.th}${k<10?`<kbd>${k}</kbd>`:''}</button>`}).join('')}
  const sem=SEP.asg.filter(a=>a==null).length,fora=cont('skip');
  $('#sepSum').innerHTML=ordem.filter(p=>cont(p.id)).map(p=>`<span class="sep-chip" style="--c:${sepCor(p.id)}"><span class="sep-dot"></span>${cont(p.id)} · ${esc(p.mat)} ${+p.th} mm</span>`).join('')
    +(fora?`<span class="sep-chip sep-skip">${fora} fora</span>`:'')
    +(sem?`<span class="tag pend">${sem} sem preset: ${esc(SEP.r.mat)} ${+SEP.r.th} mm</span>`:'')
    +(!SEP.asg.some(a=>a!=null)?'<span class="msg">Arraste sobre o desenho para selecionar peças e escolha o preset.</span>':'')}
function sepAplicar(v){if(!SEP.sel.size){toast('Selecione peças no desenho antes.','bad');return}
  for(const i of SEP.sel)SEP.asg[i]=v===''?null:v;SEP.sel.clear();sepPaint()}
function sepTool(pan){SEP.pan=pan;$('#sepToolSel').classList.toggle('on',!pan);$('#sepToolPan').classList.toggle('on',pan);$('#sepSvg').classList.toggle('pan',pan)}
const sepPt=ev=>{const s=$('#sepSvg').getBoundingClientRect();return[ev.clientX-s.left,ev.clientY-s.top]};
const sepMundo=([sx,sy])=>[(sx-SEP.V.x)/SEP.V.k,(SEP.V.y-sy)/SEP.V.k];
let sepDrag=null,sepSpace=false;
$('#sepSvg').addEventListener('wheel',e=>{if(!SEP)return;e.preventDefault();sepZoom(e.deltaY<0?1.2:1/1.2,...sepPt(e))},{passive:false});
$('#sepSvg').addEventListener('pointerdown',e=>{if(!SEP||e.button===2)return;
  sepDrag={p:sepPt(e),V:{...SEP.V},pan:SEP.pan||sepSpace||e.button===1,shift:e.shiftKey,moved:false,alvo:e.target};if($('#sepSvg').setPointerCapture)$('#sepSvg').setPointerCapture(e.pointerId);if(e.button===1)e.preventDefault()});
$('#sepSvg').addEventListener('pointermove',e=>{const d=sepDrag;if(!d)return;const q=sepPt(e);
  if(Math.hypot(q[0]-d.p[0],q[1]-d.p[1])>3)d.moved=true;if(!d.moved)return;
  if(d.pan){SEP.solto=true;SEP.V={...d.V,x:d.V.x+q[0]-d.p[0],y:d.V.y+q[1]-d.p[1]};sepView();return}
  const b=$('#sepBand');b.setAttribute('x',Math.min(q[0],d.p[0]));b.setAttribute('y',Math.min(q[1],d.p[1]));
  b.setAttribute('width',Math.abs(q[0]-d.p[0]));b.setAttribute('height',Math.abs(q[1]-d.p[1]));b.style.display=''});   // SVG não tem .hidden
$('#sepSvg').addEventListener('pointerup',e=>{const d=sepDrag;sepDrag=null;if(!d||!SEP)return;$('#sepBand').style.display='none';if(d.pan)return;
  if(d.moved){const a=sepMundo(d.p),b=sepMundo(sepPt(e)),x0=Math.min(a[0],b[0]),x1=Math.max(a[0],b[0]),y0=Math.min(a[1],b[1]),y1=Math.max(a[1],b[1]);
    if(!d.shift)SEP.sel.clear();
    SEP.r.parts.forEach((q,i)=>{const p=partBox(q);if(p.x0>=x0&&p.x1<=x1&&p.y0>=y0&&p.y1<=y1)SEP.sel.add(i)})}
  else{const i=d.alvo&&d.alvo.dataset&&d.alvo.dataset.i;
    if(i==null)SEP.sel.clear();else{const k=+i,tinha=SEP.sel.has(k);if(!d.shift)SEP.sel.clear();if(tinha)SEP.sel.delete(k);else SEP.sel.add(k)}}
  sepPaint()});
$('#sepModal').addEventListener('click',e=>{if(!SEP)return;const b=e.target.closest('[data-sp]');if(b&&!b.closest('#sepSum')){sepAplicar(b.dataset.sp);return}
  const id=e.target.closest('button')&&e.target.closest('button').id;
  if(id==='sepToolSel')sepTool(false);else if(id==='sepToolPan')sepTool(true);
  else if(id==='sepZin')sepZoom(1.3);else if(id==='sepZout')sepZoom(1/1.3);else if(id==='sepZfit'){SEP.solto=false;sepFit(SEP.box)}
  else if(id==='sepZsel'){SEP.solto=true;sepFit(SEP.sel.size?boxOf([...SEP.sel].map(i=>partBox(SEP.r.parts[i]))):SEP.box)}
  else if(id==='sepAll'){SEP.r.parts.forEach((q,i)=>SEP.sel.add(i));sepPaint()}
  else if(id==='sepFabX'){SEP.sel.clear();sepPaint()}
  else if(id==='sepAuto'){const s=sugestao({...SEP.r,asg:SEP.asg},SEP.ps);
    if(!s.n){toast('Nenhum texto do arquivo casa com um preset (ex.: “MDF 18MM” com o preset MDF 18 mm).','bad');return}
    const antes=SEP.asg.filter(a=>a!=null).length;SEP.asg=s.asg;sepPaint();toast((SEP.asg.filter(a=>a!=null).length-antes)+' peça(s) separadas pelos textos do arquivo.','ok')}
  else if(id==='sepNo')sepFechar(false);else if(id==='sepOk')sepFechar(true)});
$('#sepQ').addEventListener('input',e=>{if(!SEP)return;SEP.q=e.target.value;sepPaint()});
function sepFechar(ok){if(!SEP)return;if(ok&&IMP&&IMP.rows[SEP.i]===SEP.r){SEP.r.asg=SEP.asg;impRender()}hideModal('sepModal');SEP=null}
document.addEventListener('keydown',e=>{if(!SEP||$('#sepModal').hidden||e.target.closest&&e.target.closest('input,select,textarea')||e.ctrlKey||e.metaKey||e.altKey)return;
  if(e.key===' '){sepSpace=true;e.preventDefault();return}
  const n=+e.key;if(n>=1&&n<=9&&e.key.length===1){const p=sepOrdem()[n-1];if(p){e.preventDefault();sepAplicar(p.id)}return}
  if(e.key==='Delete'||e.key==='Backspace'){e.preventDefault();sepAplicar('skip');return}
  if(e.key==='a'||e.key==='A'){e.preventDefault();SEP.r.parts.forEach((q,i)=>SEP.sel.add(i));sepPaint();return}
  if(e.key==='+'||e.key==='='){sepZoom(1.3);return}if(e.key==='-'){sepZoom(1/1.3);return}if(e.key==='0'){SEP.solto=false;sepFit(SEP.box)}});
document.addEventListener('keyup',e=>{if(e.key===' ')sepSpace=false});
async function startImport(files){files=[...files];if(!files.length)return;
  if(!S.ready){toast('Servidor indisponível: não é possível gravar a importação.','bad');return}
  if(!S.projectId){toast('Área de encaixe indisponível.','bad');return}
  IMP_TARGET='project';
  $('#imsg').className='msg';$('#imsg').textContent='Lendo '+files.length+' arquivo(s)…';
  const rows=[];for(const f of files)rows.push(await analyze(f));
  const seen=new Map();rows.forEach(r=>{if(r.hash&&seen.has(r.hash)&&!r.dup){r.dup=seen.get(r.hash)+' (neste lote)';r.include=false}else if(r.hash)seen.set(r.hash,r.name)});
  $('#imsg').textContent='';reviewImport(rows)}
const drop=$('#drop');
['dragover','dragenter'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();drop.classList.add('on')}));
['dragleave','drop'].forEach(e=>drop.addEventListener(e,()=>drop.classList.remove('on')));
drop.addEventListener('drop',ev=>{ev.preventDefault();startImport(ev.dataTransfer.files)});
$('#file').onchange=e=>{const fl=[...e.target.files];e.target.value='';startImport(fl)};

$('#job').addEventListener('input',()=>{$('#job').dataset.touched='1'});

/* ---------- encaixe ---------- */
function tf(rings,ang,mir){const a=ang*Math.PI/180,c=Math.cos(a),s=Math.sin(a);
  let r=rings.map(q=>q.map(([x,y])=>{if(mir)x=-x;return[x*c-y*s,x*s+y*c]}));const b=bbox(r);return{rings:r.map(q=>q.map(([x,y])=>[x-b.x0,y-b.y0])),w:b.w,h:b.h}}
/* Piques da peça na chapa: o mesmo giro/espelho de tf (origem na caixa dos contornos girados) mais a posição. */
const MK=new WeakMap();
function marksOf(q){const L=q.it&&q.it.ln;if(!Array.isArray(L)||!L.length)return[];
  let m=MK.get(q.it);if(!m||m.L!==L){m={L,k:new Map()};MK.set(q.it,m)}const k=q.a+'|'+(q.mi?1:0);
  if(!m.k.has(k)){const t=tf([...q.it.rings,...L],q.a,q.mi),n=q.it.rings.length,b=bbox(t.rings.slice(0,n));m.k.set(k,t.rings.slice(n).map(l=>l.map(([x,y])=>[x-b.x0,y-b.y0])))}
  return m.k.get(k).map(l=>l.map(([x,y])=>[x+q.x,y+q.y]))}
function mask(rings,w,h,cs,r){
  const W=Math.max(1,Math.ceil(w/cs-1e-6))+2*r,H=Math.max(1,Math.ceil(h/cs-1e-6))+2*r,m=new Uint8Array(W*H);
  for(let y=0;y<H;y++){const yy=(y-r+.5)*cs,xs=[];
    for(const q of rings)for(let i=0,n=q.length;i<n;i++){const a=q[i],b=q[(i+1)%n];if((a[1]>yy)!==(b[1]>yy))xs.push(a[0]+(yy-a[1])/(b[1]-a[1])*(b[0]-a[0]))}
    xs.sort((a,b)=>a-b);for(let k=0;k+1<xs.length;k+=2){const x0=Math.max(0,Math.round(xs[k]/cs-.5)+r),x1=Math.min(W-1,Math.round(xs[k+1]/cs-.5)+r);for(let x=x0;x<=x1;x++)m[y*W+x]=1}}
  /* Além do miolo, marca toda célula que o contorno toca: pontas agudas entre duas faixas não escapam e o espaço pedido vira um mínimo.
     Tocar = passar pelo interior da célula: lado exatamente na divisa não marca a vizinha (era uma célula a mais de folga). */
  for(const q of rings)for(let i=0,n=q.length;i<n;i++){const a=q[i],b=q[(i+1)%n],lo=Math.min(a[1],b[1]),hi=Math.max(a[1],b[1]);
    for(let y=Math.max(0,Math.floor(lo/cs+1e-6)+r),y1=Math.min(H-1,Math.ceil(hi/cs-1e-6)-1+r);y<=y1;y++){let xa=a[0],xb=b[0];
      if(lo!==hi){const b0=(y-r)*cs,ya=Math.max(lo,b0),yb=Math.min(hi,b0+cs);xa=a[0]+(ya-a[1])/(b[1]-a[1])*(b[0]-a[0]);xb=a[0]+(yb-a[1])/(b[1]-a[1])*(b[0]-a[0])}
      for(let x=Math.max(0,Math.floor(Math.min(xa,xb)/cs+1e-6)+r),x1=Math.min(W-1,Math.ceil(Math.max(xa,xb)/cs-1e-6)-1+r);x<=x1;x++)m[y*W+x]=1}}
  if(r>0){const t=new Uint8Array(W*H);for(let y=0;y<H;y++)for(let x=0;x<W;x++)if(m[y*W+x])for(let k=Math.max(0,x-r);k<=Math.min(W-1,x+r);k++)t[y*W+k]=1;
    m.fill(0);for(let y=0;y<H;y++)if(t.subarray(y*W,y*W+W).some(v=>v))for(let x=0;x<W;x++)if(t[y*W+x])for(let k=Math.max(0,y-r);k<=Math.min(H-1,y+r);k++)m[k*W+x]=1}
  const runs=[];for(let y=0;y<H;y++){let x=0;while(x<W){if(m[y*W+x]){let s=x;while(x<W&&m[y*W+x])x++;runs.push([y,s,x])}else x++}}
  return{W,H,runs}}
const fits=(sh,m,gx,gy)=>{const{W,occ}=sh;for(const[y,a,b]of m.runs){const o=(gy+y)*W+gx;for(let x=a;x<b;x++)if(occ[o+x])return false}return true};
function findSpot(sh,m,cap,e=0){
  for(let gx=e;gx<=Math.min(sh.W-m.W-e,cap);gx+=1)for(let gy=e;gy<=sh.H-m.H-e;gy+=1)if(fits(sh,m,gx,gy))return[gx,gy];return null}
function currentRules(){const pr=(curProj()||{}).prodRules||{};
  return {
    mix:$('#mix').checked,
    isolate:[...S.sets.filter(s=>s.isolate).map(s=>s.id),...(pr.isolate||[])],
    together:[...S.sets.filter(s=>s.together).map(s=>s.id),...(pr.together||[])],
    forbid:S.forbid.map(p=>[p[0],p[1]])
  };
}
function rulesActive(){const r=currentRules();return !r.mix||r.isolate.length>0||r.together.length>0||r.forbid.length>0}
/* Igual ao _allows do motor: a cor só separa chapa quando a regra pede. */
function sheetAllows(have,gid,rules){
  const isolate=new Set(rules.isolate||[]), together=new Set(rules.together||[]), forbid=rules.forbid||[];
  if(together.has(gid)) return !have.size || (have.size===1 && have.has(gid));
  for(const g of have) if(together.has(g)) return false;
  if(isolate.has(gid) || [...have].some(g=>isolate.has(g))) return !have.size || (have.size===1 && have.has(gid));
  if(!rules.mix) return !have.size || (have.size===1 && have.has(gid));
  for(const pair of forbid){const a=pair[0],b=pair[1];if((gid===a&&have.has(b))||(gid===b&&have.has(a)))return false}
  return true;
}
/* Espaço e margem por peça (vazio = do encaixe). A grade usa os menores; a peça com espaço maior ganha
   folga própria (r_a + r_b >= o maior dos dois) e a margem própria vira recuo e da borda, como nos motores do servidor. */
const ownMm=(v,d)=>v==null||v===''||!Number.isFinite(+v)||+v<0?d:+v;
function nestGroup(g,items,o,order){
  const gmin=Math.min(o.gap,...items.map(i=>ownMm(i.gap,o.gap))),mmin=Math.min(o.mar,...items.map(i=>ownMm(i.mar,o.mar)));
  const cs=o.cs,r=Math.ceil(gmin/2/cs),W=Math.floor((g.w-2*mmin)/cs),H=Math.floor((g.h-2*mmin)/cs),sheets=[],fail=[],failWhy=[];
  const rOf=it=>Math.max(r,Math.ceil(ownMm(it.gap,o.gap)/cs-1e-9)-r),eOf=it=>Math.max(0,Math.ceil((ownMm(it.mar,o.mar)-mmin)/cs-1e-9));
  if(W<1||H<1) return {sheets,fail:order.slice(),failWhy:order.map(()=>'tamanho')};
  /* a folga em volta da peça pode passar da área útil: a chapa ganha P células de cada lado e a margem real fica a pedida.
     shortcut: sem a compactação exata dos motores do servidor; espaço fora do múltiplo da grade e peça girada sobram folga. */
  const P=Math.max(0,...order.map(rOf)),Wp=W+2*P,Hp=H+2*P;
  const rules=o.rules||{mix:true,isolate:[],together:[],forbid:[]};
  const together=new Set(rules.together||[]), opened=new Map();
  const cache=new Map(),mk=(it,a,mi)=>{const k=it.id+'|'+a+'|'+mi;if(!cache.has(k)){const t=tf(it.rings,a,mi);cache.set(k,{...t,m:mask(o.fill===false?[t.rings[0]]:t.rings,t.w,t.h,cs,rOf(it))})}return cache.get(k)};
  /* Igual ao angle_set do motor: o giro da peça manda; 'auto' usa o global. shortcut: 'free' sem os ângulos do casco, só passo de 15°. */
  const angsOf=it=>{const md=it.rot;if(md==='0')return[0];if(md==='180')return[0,180];if(md==='90')return[0,90,180,270];
    const free=md==='free'||o.rot===-1,st=free?15:o.rot,a=[];if(st>0)for(let x=0;x<360;x+=st)a.push(x);else a.push(0);return a};
  // planejamento: produtos na ordem da lista (seq) e cada produto na mesma chapa ou nas vizinhas (near)
  if(o.seq)order=[...order].sort((a,b)=>(a.rank||0)-(b.rank||0));
  const span=new Map();
  for(const it of order){
    const gid=it.groupId||it.product||'';
    let put=false;const n0=sheets.length,sp0=o.near&&it.product?span.get(it.product):null;
    let tries=[...Array(n0+1).keys()];
    if(sp0){const pref=[];for(let k=sp0[0];k<=sp0[1]+1;k++)pref.push(k);if(sp0[0]>0)pref.push(sp0[0]-1);tries=[...pref.filter(k=>k<=n0),...tries.filter(k=>!pref.includes(k))]}
    for(const si of tries){if(put)break;
      if(si===sheets.length){
        if(together.has(gid)&&opened.has(gid)){fail.push(it);failWhy.push('junto');put=true;break}
        sheets.push({W:Wp,H:Hp,occ:new Uint8Array(Wp*Hp),placed:[],gids:new Set()});
      }
      const sh=sheets[si];
      if(together.has(gid)&&opened.has(gid)&&si!==opened.get(gid)) continue;
      if(!sheetAllows(sh.gids,gid,rules)){
        if(si===sheets.length-1&&sh.placed.length===0){sheets.pop();fail.push(it);failWhy.push('tamanho');put=true}
        continue;
      }
      let best=null;const ri=rOf(it),e=eOf(it)+P-ri;
      for(const a of angsOf(it))for(const mi of it.mirror?[0,1]:[0]){const c=mk(it,a,mi);if(c.m.W+2*e>Wp||c.m.H+2*e>Hp)continue;const sp=findSpot(sh,c.m,best?Math.ceil(best.sc/1e5)-c.m.W:1e9,e);if(!sp)continue;
        const sc=(sp[0]+c.m.W)*1e5+sp[1];if(!best||sc<best.sc)best={sc,a,mi,c,sp}}
      if(best){const{c,sp}=best;for(const[y,x0,x1]of c.m.runs)sh.occ.fill(1,(sp[1]+y)*Wp+sp[0]+x0,(sp[1]+y)*Wp+sp[0]+x1);
        sh.placed.push({it,rings:c.rings,x:mmin+(sp[0]+ri-P)*cs,y:mmin+(sp[1]+ri-P)*cs,w:c.w,h:c.h,a:best.a,mi:best.mi});
        sh.gids.add(gid);if(together.has(gid)&&!opened.has(gid))opened.set(gid,si);put=true;
        if(it.product){const q=span.get(it.product)||[si,si];span.set(it.product,[Math.min(q[0],si),Math.max(q[1],si)])}}
      else if(si===sheets.length-1&&sh.placed.length===0){sheets.pop();fail.push(it);failWhy.push('tamanho');put=true}
    }
    if(!put){fail.push(it);failWhy.push('tamanho')}
  }
  return{sheets,fail,failWhy}}
const used=g=>g.sheets.reduce((s,sh)=>s+sh.placed.reduce((q,p)=>q+p.it.A,0),0);
/* ---------- tempo de otimização ---------- */
const fmtSecs=v=>v<90?Math.round(v)+' s':(Math.round(v/6)/10).toLocaleString('pt-BR')+' min';
function setSecs(v,quiet){
  v=Math.max(5,Math.min(7200,Math.round(+v)||30));
  const pick=$('#secsPick'),known=[...pick.options].some(o=>o.value===String(v));
  pick.value=known?String(v):'';$('#secsBox').hidden=known;if(!known)$('#secsMin').value=Math.round(v/6)/10;
  if($('#secs').value!==String(v)){$('#secs').value=String(v);if(!quiet)$('#secs').dispatchEvent(new Event('change'))}
}
$('#secsPick').onchange=e=>{if(e.target.value)setSecs(e.target.value);else{$('#secsBox').hidden=false;setSecs((+$('#secsMin').value||45)*60);$('#secsBox').hidden=false;$('#secsPick').value='';$('#secsMin').focus()}};
$('#secsMin').addEventListener('change',e=>{const v=Math.max(5,Math.min(7200,Math.round((+e.target.value||1)*60)));$('#secs').value=String(v);$('#secs').dispatchEvent(new Event('change'))});

/* ---------- encaixe no servidor: tarefa com prévia, barra de progresso e parada ---------- */
let JOB=null;
function decodeNest(R,byId){const out={};
  for(const k in R){
    const why=Array.isArray(R[k].fail_why)&&R[k].fail_why.length===R[k].fail.length?R[k].fail_why:R[k].fail.map(()=>'tamanho');
    out[k]={fail:R[k].fail.map(i=>byId[i]),failWhy:why,sheets:R[k].sheets.map(sh=>({placed:sh.map(p=>{const it=byId[p.id],t=tf(it.rings,p.a,p.mi);return{it,rings:t.rings,w:t.w,h:t.h,x:p.x,y:p.y,a:p.a,mi:p.mi,...(p.blk?{blk:p.blk}:{}),...(p.fix?{fix:1}:{})}})})),ext:R[k].extent,gapMin:R[k].gap_min,marMin:R[k].mar_min,gapOk:R[k].gap_ok,workers:R[k].workers,iters:R[k].iters,engine:R[k].engine,stopped:!!R[k].stopped};
  }
  return out}
function progShow(elapsed,total,text){$('#prog').hidden=false;$('#progBar').style.width=Math.max(0,Math.min(100,total?elapsed/total*100:0))+'%';$('#progTxt').textContent=text}
function progHide(){$('#prog').hidden=true;$('#progBar').style.width='0';$('#stopNest').disabled=false;$('#stopNest').textContent='Parar e ficar com o melhor até agora'}
$('#stopNest').onclick=async()=>{if(!JOB||JOB.stopping)return;JOB.stopping=true;$('#stopNest').disabled=true;$('#stopNest').textContent='Parando…';
  try{await sfetch('/api/nest/stop/'+JOB.id,{method:'POST',body:'{}'})}catch(e){toast(e.message,'bad')}};
/* NEST.run conta execuções: resultado ou prévia de uma execução antiga (projeto trocado no meio) é descartado. */
const NEST={run:0,busy:false};
function cancelNest(){if(!NEST.busy)return;NEST.run++;NEST.busy=false;
  if(JOB&&!JOB.stopping){JOB.stopping=true;sfetch('/api/nest/stop/'+JOB.id,{method:'POST',body:'{}'}).catch(()=>{})}
  JOB=null;progHide();$('#go').disabled=false;$('#nmsg').className='msg w';$('#nmsg').textContent='Encaixe interrompido: o projeto mudou.'}
async function serverNest(o,run,custom){
  const G=custom?{}:groupsOf(),groups=custom?custom.groups:{},byId=custom?custom.byId:{},secs=custom&&o.seconds?+o.seconds:+$('#secs').value,nGroups=custom?Object.keys(groups).length:Object.keys(G).length;
  for(const k in G){const items=[];G[k].forEach(p=>{byId[p.id]=p;for(let i=0;i<p.qty;i++)items.push({id:p.id,rings:o.fill===false?[p.rings[0]]:p.rings,area:p.A,mirror:p.mirror,rot:p.rot,gid:p.groupId||p.product||'',gap:p.gap!=null?p.gap:S.groups[k].used.gap,mar:p.mar!=null?p.mar:S.groups[k].used.mar,...(p.product?{prod:p.product,rank:p.rank||0}:{})})});groups[k]={w:S.groups[k].w,h:S.groups[k].h,items,...(S.groups[k].shape?{shape:{outline:S.groups[k].shape.outline,holes:S.groups[k].shape.holes||[]}}:{})}}
  const r=await sfetch('/api/nest/start',{method:'POST',body:JSON.stringify({...o,seconds:secs,groups})});
  if(!r.ok)throw Error(await r.text());
  const id=(await r.json()).id;
  if(run!==NEST.run){sfetch('/api/nest/stop/'+id,{method:'POST',body:'{}'}).catch(()=>{});return null}
  const job={id,stopping:false};JOB=job;let rev=-1,seen=0,note='';
  progShow(0,secs,'Começando…');
  try{for(;;){
    await new Promise(z=>setTimeout(z,500));if(run!==NEST.run)return null;
    const q=await sfetch('/api/nest/poll/'+id+'?rev='+rev);if(!q.ok)throw Error(await q.text());
    const st=await q.json();if(run!==NEST.run)return null;
    if(st.error)throw Error(st.error);
    if(st.result)return decodeNest(st.result,byId);
    if(st.best&&st.rev!==rev&&!custom){rev=st.rev;const pv=decodeNest(st.best,byId),keys=Object.keys(pv);
      if(keys.length){const cur=keys[keys.length-1];if(keys.length!==seen||!pv[S.tab]){seen=keys.length;S.tab=cur}
        S.res=pv;S.snap=null;renderCore();
        const ns=keys.reduce((a,k)=>a+pv[k].sheets.length,0),last=(pv[cur].ext||[]).slice(-1)[0];
        note=' · '+(nGroups>1?'grupo '+keys.length+' de '+nGroups+' · ':'')+ns+' chapa'+(ns===1?'':'s')+(last?', '+last+' mm na última':'')}}
    if(st.queued)progShow(0,st.seconds,'Na fila ('+st.queued+'º): começa quando um encaixe em andamento terminar');   // servidor com encaixes no limite
    else progShow(st.elapsed,st.seconds,fmtSecs(st.elapsed)+' de '+fmtSecs(st.seconds)+note);
  }}finally{if(JOB===job){JOB=null;progHide()}}
}
function takeSnap(o,engine){
  S.xOff=new Set();   // encaixe novo: todas as chapas marcadas para exportar
  MAN.sel=null;MAN.undo=[];MAN.redo=[];
  const vals=S.res?Object.values(S.res):[];
  S.snap={
    opt:{gap:o.gap,mar:o.mar,rot:o.rot,cs:o.cs,secs:+$('#secs').value,fill:o.fill!==false,seq:!!o.seq,near:!!o.near,srv:$('#srv').checked,start:o.start,dir:o.dir,parallel:!!o.parallel,common:o.common||null},
    askedCs:+$('#res').value,
    rotLabel:$('#rot').selectedOptions[0]?$('#rot').selectedOptions[0].textContent:'',
    rules:currentRules(),
    sets:S.sets.map(s=>({...s})),
    groups:JSON.parse(JSON.stringify(S.groups)),
    preset:S.activePreset?{id:S.activePreset.id,name:S.activePreset.name}:null,
    engine,
    workers:engine==='servidor'?Math.max(1,...vals.map(v=>v.workers||1)):null,
    iters:vals.reduce((s,v)=>s+(v.iters||0),0)
  };
}
/* ---------- encaixe salvo no projeto ---------- */
/* Só posições são gravadas (peça, x, y, ângulo, espelho); o contorno é refeito a partir da peça ao abrir. */
const nestSig=()=>{const G=groupsOf();return JSON.stringify([S.parts.filter(p=>p.on).map(p=>[p.id,p.qty,p.mat,p.th,p.mirror,p.rot,p.sig]),Object.keys(G).sort().map(k=>[k,(S.groups[k]||{}).w,(S.groups[k]||{}).h,JSON.stringify((S.groups[k]||{}).shape||null)])])};
function packNest(){const o={};for(const k in S.res){const g=S.res[k];o[k]={sheets:g.sheets.map(sh=>sh.placed.map(q=>({id:q.it.id,x:q.x,y:q.y,a:q.a,mi:q.mi?1:0,...(q.blk?{blk:q.blk}:{}),...(q.fix?{fix:1}:{})}))),fail:(g.fail||[]).map(p=>p.id),failWhy:g.failWhy||[],ext:g.ext||null,gapMin:g.gapMin??null,marMin:g.marMin??null,gapOk:g.gapOk??null,workers:g.workers||null,iters:g.iters||0}}return o}
function unpackNest(R){const byId=new Map(S.parts.map(p=>[p.id,p])),need=id=>{const it=byId.get(id);if(!it)throw Error('peça ausente');return it},o={};
  for(const k in R){const g=R[k];o[k]={sheets:g.sheets.map(sh=>({placed:sh.map(q=>{const it=need(q.id),t=tf(it.rings,q.a,q.mi);return{it,rings:t.rings,w:t.w,h:t.h,x:q.x,y:q.y,a:q.a,mi:q.mi,...(q.blk?{blk:q.blk}:{}),...(q.fix?{fix:1}:{})}})})),fail:g.fail.map(need),failWhy:g.failWhy||[],ext:g.ext||undefined,gapMin:g.gapMin??undefined,marMin:g.marMin??undefined,gapOk:g.gapOk??undefined,workers:g.workers||undefined,iters:g.iters||0}}
  return o}
/* Definição de encaixe guardada com o encaixe salvo: volta para os campos de Encaixar ao abrir. */
function applySnap(sn){if(!sn||!sn.opt)return;const o=sn.opt;
  presetParams({rot:o.rot,res:sn.askedCs||o.cs,secs:o.secs,gap:o.gap,mar:o.mar,fill:o.fill,start:o.start,dir:o.dir,parallel:o.parallel,common:o.common});
  if(sn.rules)$('#mix').checked=sn.rules.mix!==false;if(o.srv!=null)$('#srv').checked=!!o.srv;
  if(sn.preset&&loadPresets().some(p=>p.id===sn.preset.id))S.activePreset={id:sn.preset.id,name:sn.preset.name};
  const m=curProj();if(m&&o.seq!=null){m.seq=!!o.seq;m.near=!!o.near}
  for(const k in sn.groups||{}){const g=sn.groups[k];if(g&&+g.w>0&&+g.h>0){const{used,...rest}=g;S.groups[k]={...rest,w:+g.w,h:+g.h,...(used&&used.edited?{edit:true,gap:used.gap,mar:used.mar}:{})};S.sheetMemory&&(S.sheetMemory[k]=S.groups[k])}}}
function snapText(sn){if(!sn||!sn.opt)return'';const o=sn.opt,t=v=>v>=60?(v/60)+' min':v+' s';
  return['Espaço '+(gmText(sn.groups,'gap')||o.gap+' mm'),'margem '+(gmText(sn.groups,'mar')||o.mar+' mm'),sn.rotLabel||('giro '+o.rot),'resolução '+(sn.askedCs||o.cs)+' mm',startText(o),o.parallel?'peças paralelas':'',o.common?'corte comum '+(o.common.mode==='fresa'?'fresa '+o.common.d+' mm':'laser/faca'):'','tempo '+t(o.secs),o.fill===false?'sem encaixe nos furos':'encaixe nos furos',
    o.seq?'ordem da lista':'',o.near?'produtos juntos':'',...Object.entries(sn.groups||{}).map(([k,g])=>k+' '+g.w+'×'+g.h)].filter(Boolean).join(' · ')}
const savedNestStale=()=>!!S.savedNest&&S.savedNest.sig!==nestSig();
function openSavedNest(quiet){
  const n=S.savedNest;if(!n)return false;
  if(savedNestStale()){if(!quiet)status('As peças ou as chapas mudaram depois que este encaixe foi salvo. Encaixe de novo e salve.',true);return false}
  try{S.res=unpackNest(n.res)}catch(e){S.res=null;if(!quiet)status('Não foi possível abrir o encaixe salvo.',true);return false}
  S.xOff=new Set();MAN.sel=null;MAN.undo=[];MAN.redo=[];S.snap=JSON.parse(JSON.stringify(n.snap));S.tab=S.res[n.tab]?n.tab:Object.keys(S.res)[0];S.pdf=null;applySnap(S.snap);
  $('#nmsg').className='msg ok';$('#nmsg').textContent='Encaixe salvo em '+whenLabel(n.savedAt)+' aberto.';
  return true}
$('#nestOpen').onclick=()=>{if(openSavedNest(false)){render();showResult()}};
$('#nestSave').onclick=async()=>{
  if(!S.res||!S.snap){status('Encaixe antes de salvar.',true);return}
  if(!S.projectId){status('Selecione um projeto.',true);return}
  {const pl=plans().find(p=>p.id===(curProj()||{}).plan),at=pl?pl.nestAt:S.savedNest&&S.savedNest.savedAt;
   if(at&&!await ask((pl?'O planejamento '+pl.name:'A área de encaixe')+' já tem um encaixe salvo em '+whenLabel(at)+'. Substituir por este?','Substituir',false))return}
  const sheets=Object.values(S.res).reduce((a,g)=>a+g.sheets.length,0);
  S.savedNest={savedAt:new Date().toISOString(),sig:nestSig(),tab:S.tab,sheets,snap:JSON.parse(JSON.stringify(S.snap)),res:packNest()};
  const pl=plans().find(p=>p.id===(curProj()||{}).plan);
  if(pl){try{await api('/api/plan/'+pl.id,{parts:S.parts.filter(p=>!p.guest).map(({pick,guest,...p})=>p),groups:S.groups,seq:S.seq,uid:S.uid,nest:S.savedNest})}
    catch(e){status('Não foi possível gravar no planejamento: '+e.message,true);return}
    pl.nestAt=S.savedNest.savedAt;pl.nestSheets=sheets;pl.nestDef=snapText(S.snap);
    {const q=sheetSeq(),list=[];for(const k in S.res)S.res[k].sheets.forEach((sh,i)=>list.push({nn:q.get(k+'|'+i),key:k,products:[...new Set(sh.placed.map(x=>prodPiece(x.it).prod||'Sem produto'))]}));
     pl.cutList=list.sort((a,b)=>String(a.nn).localeCompare(String(b.nn)));pl.cut={};if(!pl.status||pl.status==='planejado')pl.status='encaixado'}}
  hist('nest.save',{sheets,groups:Object.keys(S.res),plan:pl?pl.id:''});render();await flush();status(pl?'Encaixe salvo no planejamento '+pl.name+'.':'Encaixe salvo na área de encaixe.',false)};
async function runNest(){
  const run=++NEST.run;NEST.busy=true;$('#go').disabled=true;if(!S.res)render();
  try{await nestRun(run)}finally{if(run===NEST.run){NEST.busy=false;$('#go').disabled=!S.parts.some(p=>p.on);if(!S.res)render()}}}
async function nestRun(run){
  /* canto, sentido e peças paralelas: feitos no servidor (engine.py). shortcut: o motor do navegador ignora os três. */
  const o={gap:Math.max(0,+$('#gap').value||0),mar:Math.max(0,+$('#mar').value||0),rot:+$('#rot').value,cs:Math.max(0.5,+$('#res').value||2),fill:$('#fill').checked,start:$('#nStart').value,dir:$('#nDir').value,parallel:$('#par').checked,common:ccOpt(),rules:currentRules(),seq:!!(curProj()||{}).seq,near:!!(curProj()||{}).near};
  const G0=groupsOf();
  for(const k of Object.keys(G0)){const g=S.groups[k],m=gmOf(k);if(!(g&&g.w>2*m.mar+1&&g.h>2*m.mar+1)){status('A chapa de '+k+' precisa ser maior que as margens.',true);return}
    g.used={gap:m.gap,mar:m.mar,edited:m.edited,preset:m.preset?m.preset.name:''}}
  {const U=Object.keys(G0).map(k=>S.groups[k].used);if(U.length){o.gap=Math.min(...U.map(u=>u.gap));o.mar=Math.min(...U.map(u=>u.mar))}}
  S.res=null;S.snap=null;S.pdf=null;
  if($('#srv').checked){
    try{$('#nmsg').className='msg';$('#nmsg').textContent='Otimizando no servidor ('+fmtSecs(+$('#secs').value)+')…';await new Promise(r=>setTimeout(r,30));
      const R=await serverNest(o,run);if(run!==NEST.run||!R)return;S.res=R;S.tab=Object.keys(S.res)[0];takeSnap(o,'servidor');
      $('#nmsg').className='msg ok';{const v=Object.values(S.res),n=v.reduce((a,x)=>a+(x.iters||0),0),tail=', '+(v[0].workers||1)+' núcleo(s), '+n.toLocaleString('pt-BR')+' tentativa(s).';
        $('#nmsg').textContent=(v.some(x=>x.stopped)?'Parado antes do prazo, com o melhor até ali':'Pronto')+tail}
      toast('Encaixe pronto.','ok');render();return}
    catch(e){if(run!==NEST.run)return;
      /* só cai para o navegador com o servidor desligado; erro do servidor (400, 429, falha no job) é mostrado e para */
      if(e.message!==OFF){status(e.message||'Falha no encaixe do servidor.',true);return}
      $('#nmsg').className='msg w';$('#nmsg').textContent='Servidor indisponível ('+e.message+'); usando o motor do navegador…';await new Promise(r=>setTimeout(r,800))}}
  if(Object.keys(groupsOf()).some(k=>S.groups[k]&&S.groups[k].shape)){status('Chapa desenhada só encaixa no motor do servidor. Ligue o servidor e encaixe de novo.',true);return}
  const asked=o.cs;o.cs=Math.max(o.cs,3);const out={};const keys=Object.keys(groupsOf());let k=0;
  for(const key of keys){const g=S.groups[key],items=[];groupsOf()[key].forEach(p=>{for(let i=0;i<p.qty;i++)items.push(p)});
    $('#nmsg').textContent=`Encaixando ${key} (${++k}/${keys.length})…`;await new Promise(r=>setTimeout(r,20));if(run!==NEST.run)return;
    const orders=[(a,b)=>b.A-a.A,(a,b)=>Math.max(b.w,b.h)-Math.max(a.w,a.h),(a,b)=>b.w*b.h-a.w*a.h];let best=null;
    const og={...o,gap:g.used.gap,mar:g.used.mar};
    for(const f of orders){const res=nestGroup(g,items,og,[...items].sort(f));
      const sc=res.fail.length*1e9+res.sheets.length*1e6-(res.sheets.length?used(res)/res.sheets.length/(g.w*g.h)*1e5:0);
      if(!best||sc<best.sc)best={sc,res};await new Promise(r=>setTimeout(r,0));if(run!==NEST.run)return}
    out[key]=best.res}
  S.res=out;takeSnap(o,'navegador');if(asked<3)S.snap.askedCs=asked;
  $('#nmsg').className='msg ok';$('#nmsg').textContent='Pronto.';toast('Encaixe pronto.','ok');S.tab=Object.keys(S.res)[0];render()}
const showResult=()=>{if(matchMedia('(max-width:1100px)').matches)$('.mid').scrollIntoView({behavior:'smooth',block:'start'})};
$('#go').onclick=()=>runNest().then(()=>{if(S.res)showResult()});
/* corte comum: o modo e o diâmetro da fresa (a distância entre as peças do bloco) */
const ccOpt=()=>$('#cc').value?{mode:$('#cc').value,d:$('#cc').value==='fresa'?Math.max(0.5,+$('#ccD').value||6):0}:null;
$('#cc').addEventListener('change',()=>{$('#ccDBox').hidden=$('#cc').value!=='fresa'});
['gap','mar','rot','res','secs','fill','nStart','nDir','par','cc','ccD'].forEach(id=>$('#'+id).addEventListener('change',()=>{if(S.res){S.res=null;S.snap=null;S.pdf=null;$('#nmsg').className='msg w';$('#nmsg').textContent='Parâmetro alterado. Encaixe de novo.';render()}}));

/* ---------- cores e presets ---------- */
function hexColor(v,fb){return /^#[0-9a-fA-F]{6}$/.test(v||'')?v:fb}
function partColor(p){if(p.groupId){const s=S.sets.find(x=>x.id===p.groupId);if(s)return s.color}return hexColor(p.color,'#8b93a1')}
function nid(prefix){return prefix+Date.now().toString(36)+Math.random().toString(36).slice(2,7)}
function loadPresets(){return (S.store.presets||[]).filter(p=>p&&typeof p.name==='string'&&p.id)}
function savePresets(list){if(!S.ready)return false;S.store.presets=list;hist('presets.update',{names:list.map(p=>p.name)});render();return true}
function presetMsg(text,bad){const el=$('#pmsg');el.className='msg'+(bad?' w':' ok');el.textContent=text;toast(text,bad?'bad':'ok')}
function status(text,bad){const el=$('#nmsg');el.className='msg'+(bad?' w':' ok');el.textContent=text;toast(text,bad?'bad':'ok')}
/* Ao fechar, o foco volta para quem abriu o modal (teclado e leitor de tela não se perdem). */
function showModal(id,f){const m=$('#'+id);if(m.hidden)m._ret=document.activeElement;m.hidden=false;if(f)$(f).focus()}
function hideModal(id){const m=$('#'+id);if(m.hidden)return;m.hidden=true;const r=m._ret;m._ret=null;if(r&&r.isConnected&&r.focus)r.focus()}
let toastT=0,asking=false;
function toast(text,kind,undo){const el=$('#toast');if(!text){el.hidden=true;return}el.textContent=text;
  if(undo){const b=document.createElement('button');b.type='button';b.textContent='Desfazer';b.style.marginLeft='10px';b.onclick=()=>{el.hidden=true;undo()};el.appendChild(b)}
  el.className='toast '+(kind||'');el.hidden=false;el.style.animation='none';void el.offsetWidth;el.style.animation='';
  clearTimeout(toastT);toastT=setTimeout(()=>{el.hidden=true},undo?10000:3600)}
/* pw: mostra um campo de senha e devolve o texto digitado (ou false se cancelar); o campo é limpo ao fechar. */
function ask(text,yesLabel,danger,pw){
  if(asking) return Promise.resolve(false);
  asking=true;
  return new Promise(resolve=>{
    $('#askText').textContent=text;
    $('#askYes').textContent=yesLabel||'Continuar';
    $('#askYes').className=danger?'danger':'pri';
    const P=$('#askPw');P.value='';P.hidden=!pw;P.onkeydown=e=>{if(e.key==='Enter')done(true)};
    showModal('ask',pw?'#askPw':'#askNo');
    const done=v=>{asking=false;hideModal('ask');$('#askYes').onclick=null;$('#askNo').onclick=null;const s=P.value;P.value='';P.hidden=true;P.onkeydown=null;resolve(v&&pw?s:v)};
    $('#askYes').onclick=()=>done(true);
    $('#askNo').onclick=()=>done(false);
  });
}
/* Preset = encaixe de um material e espessura: a chapa e os parâmetros de Encaixar. Modelos e cores ficam de fora. */
function capturePreset(name,id){
  return {id:id||nid('p'),name,savedAt:new Date().toISOString(),
    mat:$('#presetMat').value.trim(),th:+$('#presetTh').value,w:+$('#presetW').value,h:+$('#presetH').value,
    gap:presetNum('presetGap','gap'),mar:presetNum('presetMar','mar'),rot:$('#rot').value,res:$('#res').value,secs:$('#secs').value,fill:$('#fill').checked,start:$('#nStart').value,dir:$('#nDir').value,parallel:$('#par').checked,common:ccOpt()};
}
function presetFieldsBad(){
  if(!$('#presetMat').value.trim())return 'Informe o material do preset.';
  for(const[id,what]of[['presetTh','a espessura'],['presetW','o comprimento da chapa'],['presetH','a largura da chapa']])if(!(+$('#'+id).value>0))return 'Informe '+what+' (maior que zero).';
  for(const[id,what]of[['presetGap','O espaço entre peças'],['presetMar','A margem']]){const v=$('#'+id).value;if(v!==''&&!(+v>=0))return what+' não pode ser negativo.'}
  return ''}
const presetKey=p=>p.mat+' · '+(+p.th)+' mm';
const presetLine=p=>(p.mat?presetKey(p)+' · chapa '+(+p.w)+'×'+(+p.h)+' mm · espaço '+(+p.gap)+' · margem '+(+p.mar)+' · ':'')+whenLabel(p.savedAt);
function fillPresetFields(p){$('#presetName').value=p.name;$('#presetMat').value=p.mat||'';$('#presetTh').value=p.th||'';$('#presetW').value=p.w||'';$('#presetH').value=p.h||'';
  $('#presetGap').value=Number.isFinite(+p.gap)?+p.gap:'';$('#presetMar').value=Number.isFinite(+p.mar)?+p.mar:''}
/* espaço e margem do formulário do preset; vazio = os de Encaixar */
const presetNum=(id,fb)=>{const v=$('#'+id).value;return Math.max(0,v===''||!Number.isFinite(+v)?+$('#'+fb).value||0:+v)};
/* Campos vazios começam com a chapa da aba aberta, para salvar o que está na tela. */
/* Acesso pela rede: só o computador principal liga e desliga (o servidor recusa /api/rede vindo de fora). */
function renderNet(n){
  $('#net').hidden=false;$('#netOn').checked=n.on;
  $('#netInfo').innerHTML=n.on?(n.active?`<span>Nos outros aparelhos, abra no navegador:</span>${(n.urls||[]).map(u=>`<code>${esc(u)}</code>`).join('')||'<span>Nenhum endereço de rede encontrado neste computador.</span>'}`:'<span>Feche e abra o programa para ligar o acesso.</span>'):'';
  $('#netMsg').textContent=!n.on&&n.active?'Feche e abra o programa para desligar o acesso.':''}
async function loadNet(){try{const n=await api('/api/rede');S.net=n;renderNet(n)}catch(e){$('#net').hidden=true}}
$('#netOn').onchange=async e=>{try{const n=await api('/api/rede',{on:e.target.checked});S.net={...S.net,...n};renderNet(S.net)}catch(x){toast(x.message,'bad');loadNet()}};
/* ---------- módulo fixo Usuários: só no computador principal (o servidor responde 403 para quem entrou pela rede) ---------- */
const U={lista:[],mods:[],pessoas:[],bloq:0,edit:null,q:'',fil:'todos',carregado:false};
const uPessoaNome=id=>{const p=U.pessoas.find(x=>x.id===id);return p?p.nome:id};
const U_ROT={produtos:['Produtos','Cadastro de produtos e peças'],planejamento:['Planejamento','Lotes e planejamento'],encaixe:['Encaixar','Encaixe nas chapas'],export:['Exportar','Exportar para corte'],
  presets:['Presets','Presets de corte'],producao:['Produção','Apontamento no chão de fábrica'],demandas:['Demandas','Demandas, agenda e avisos'],custos:['Custos','Custos e orçamento'],indicadores:['Indicadores','Indicadores da fábrica'],fiscal:['Fiscal','Notas fiscais e auditoria']};
const U_GRP=[['Núcleo',['produtos','planejamento','encaixe','export']],['Módulos de fábrica',['producao','demandas','custos','indicadores','fiscal']],['Configurações',['presets']]];
const modInfo=m=>((MODS.local||[]).find(x=>x.name===m)||{}).info||{};   // módulo local que se apresenta (docs/MODULOS.md)
const uRot=m=>U_ROT[m]?U_ROT[m][0]:modInfo(m).nome||m;
const uIc=n=>`<svg class="ic" aria-hidden="true"><use href="#${n}"/></svg>`;
async function usrAbrir(){U.edit=null;await usrCarregar();usrRender()}
async function usrCarregar(){try{const r=await api('/api/usuarios');U.lista=r.usuarios||[];U.mods=r.modulos||[];U.pessoas=r.pessoas||[];U.bloq=r.bloqueados||0;U.carregado=true}catch(e){U.carregado=false;toast(e.message||'Não foi possível carregar os usuários.','bad')}}
function usrRender(){const el=$('#usr');if(!el)return;el.innerHTML=U.edit===null?usrLista():usrForm()}
function usrLista(){
  const q=U.q.trim().toLowerCase();
  const L=U.lista.filter(u=>(U.fil==='todos'||(U.fil==='ativos'?u.ativo:!u.ativo))&&(!q||(u.login+' '+u.nome+' '+u.modulos.map(uRot).join(' ')).toLowerCase().includes(q)));
  const ativos=U.lista.filter(u=>u.ativo).length,sess=U.lista.reduce((s,u)=>s+(u.sessoes||0),0);
  const linhas=L.map(u=>`<div class="u-row${u.ativo?'':' off'}">
    <div class="u-nome"><span class="av">${esc(u.nome.slice(0,1).toUpperCase())}</span><div><b>${esc(u.nome)}</b><small>@${esc(u.login)}${u.admin?' · administrador':u.chao?' · chão de fábrica':''}</small></div></div>
    <div class="u-mods">${u.admin?'<span class="u-chip">Administrador · acesso a tudo</span>':u.modulos.length?u.modulos.map(m=>`<span class="u-chip">${esc(uRot(m))}${m==='demandas'&&u.pessoa?' · '+esc(uPessoaNome(u.pessoa)):''}</span>`).join(''):'<span class="u-chip n">Nenhum módulo</span>'}</div>
    <div class="u-ult"><span>${esc(u.ultimo||'nunca entrou')}</span><small>${u.sessoes?u.sessoes+' sessão(ões) aberta(s)':'&nbsp;'}</small></div>
    <div><span class="u-pill ${u.ativo?'ok':'off'}"><i></i>${u.ativo?'Ativo':'Desativado'}</span></div>
    <div class="u-act"><button type="button" data-ue="${esc(u.login)}">${uIc('i-edit')} Editar</button><button type="button" class="dng" data-ud="${esc(u.login)}" aria-label="Excluir ${esc(u.nome)}" title="Excluir">${uIc('i-trash')}</button></div></div>`).join('');
  return `<div class="u-hd"><div><h3>Acesso por usuário e senha</h3><p>Quem entra pelo domínio hospedado ou pela rede usa estes usuários. Cada um vê só os módulos que você liberar.</p></div><span class="sp"></span>
    <button type="button" class="pri" id="uNovo">${uIc('i-plus')} Novo usuário</button></div>
    <div class="u-stats"><div class="u-stat"><small>Usuários</small><b>${U.lista.length}</b></div><div class="u-stat"><small>Ativos</small><b>${ativos}</b></div><div class="u-stat"><small>Sessões abertas</small><b>${sess}</b></div><div class="u-stat"><small>IPs bloqueados</small><b>${U.bloq}</b></div></div>
    <div class="u-note">${uIc('i-lock')}<span>Este computador (administrador) entra direto, sem login. O login por usuário vale só para quem acessa pelo domínio ou pela rede. A tela Usuários só abre aqui.</span></div>
    <div class="u-tools"><input id="uBusca" type="search" placeholder="Buscar usuário ou módulo…" aria-label="Buscar" value="${esc(U.q)}" autocomplete="off">
      ${[['todos','Todos'],['ativos','Ativos'],['off','Desativados']].map(([k,t])=>`<button type="button" data-uf="${k}" aria-pressed="${U.fil===k}">${t}</button>`).join('')}</div>
    <div class="u-list"><div class="u-head"><span>Usuário</span><span>Módulos liberados</span><span>Último acesso</span><span>Status</span><span style="text-align:right">Ações</span></div>
    ${linhas||`<div class="u-vazio">${U.lista.length?'Nenhum usuário com esse filtro.':'Nenhum usuário ainda. Crie o primeiro em “Novo usuário”.'}</div>`}</div>`}
function usrForm(){
  const novo=U.edit==='',u=novo?{login:'',nome:'',modulos:[],ativo:true,chao:false,admin:false}:U.lista.find(x=>x.login===U.edit);
  if(!u){U.edit=null;return usrLista()}
  const grupos=U_GRP.map(([g,ks])=>{const ok=ks.filter(k=>U.mods.includes(k));return ok.length?`<div class="u-g"><span>${g}</span><div class="u-mgrid">${ok.map(k=>
    `<label class="u-mod">${uIc('i-'+({produtos:'box',planejamento:'plan',encaixe:'nest',export:'export',presets:'presets',producao:'box',demandas:'plan',custos:'box',indicadores:'plan',fiscal:'export'}[k]||'box'))}<span><b>${esc(uRot(k))}</b><small>${esc((U_ROT[k]||[])[1]||'')}</small></span><input type="checkbox" name="umod" value="${esc(k)}"${u.modulos.includes(k)?' checked':''}></label>`).join('')}</div></div>`:''}).join('');
  const extras=U.mods.filter(k=>!U_GRP.some(g=>g[1].includes(k)));
  const outros=extras.length?`<div class="u-g"><span>Outros módulos</span><div class="u-mgrid">${extras.map(k=>{const i=modInfo(k);return `<label class="u-mod">${uIc(esc(i.icone||'i-box'))}<span><b>${esc(uRot(k))}</b><small>${esc(i.descricao||'Módulo local')}</small></span><input type="checkbox" name="umod" value="${esc(k)}"${u.modulos.includes(k)?' checked':''}></label>`}).join('')}</div></div>`:'';
  return `<div class="u-crumb"><button type="button" id="uVolta">‹ Usuários</button><span>/</span><span>${novo?'Novo usuário':'Editar usuário'}</span></div>
    <div class="u-hd"><h3>${novo?'Novo usuário':esc(u.nome)}</h3></div>
    <div class="u-cols"><div class="u-box"><h4>${uIc('i-lock')} Dados de acesso</h4>
      <label class="f">Usuário (login)<input id="uLogin" value="${esc(u.login)}" ${novo?'':'readonly'} autocomplete="off" spellcheck="false" maxlength="30"><small>${novo?'Minúsculas, números, ponto, traço ou sublinhado. Não muda depois.':'O login não muda; para outro login, crie um usuário novo.'}</small></label>
      <label class="f">Nome de exibição<input id="uNome" value="${esc(u.nome)}" autocomplete="off" maxlength="60"></label>
      <label class="f">Senha<input id="uSenha" type="password" autocomplete="new-password" maxlength="128" placeholder="${novo?'Mínimo 8 caracteres':'Em branco mantém a atual'}"></label>
      <label class="f">Confirmar senha<input id="uSenha2" type="password" autocomplete="new-password" maxlength="128"></label>
      <div class="btns"><button type="button" id="uVer">Mostrar senha</button><button type="button" id="uGerar">Gerar senha</button></div>
      <div class="u-tg"><div><b>Usuário ativo</b><small>Desativado, não consegue entrar.</small></div><input type="checkbox" id="uAtivo" aria-label="Usuário ativo"${u.ativo?' checked':''}></div>
      <div class="u-tg"><div><b>Administrador</b><small>Acesso a tudo, inclusive criar usuários. Backup, licença, módulos e rede continuam só neste computador.</small></div><input type="checkbox" id="uAdmin" aria-label="Administrador"${u.admin?' checked':''}></div>
      <div class="u-tg"><div><b>Aparelho do chão de fábrica</b><small>Tela de tablet: só Produção e Demandas, sem o resto do programa.</small></div><input type="checkbox" id="uChao" aria-label="Aparelho do chão de fábrica"${u.chao?' checked':''}></div></div>
    <div class="u-box"><h4>${uIc('i-users')} Módulos liberados <span>marque o que este usuário pode abrir</span></h4>
      <div class="u-quick"><button type="button" data-uq="*" data-adm="1">Administrador (tudo)</button><button type="button" data-uq="demandas">Só Demandas</button><button type="button" data-uq="producao,demandas" data-chao="1">Chão de fábrica</button><button type="button" data-uq="produtos,planejamento,encaixe,export,presets">Escritório</button><button type="button" data-uq="*">Marcar tudo</button><button type="button" data-uq="">Limpar</button></div>
      ${grupos}${outros}
      ${usrPessoaCampo(u)}
      <div class="u-g"><span>Somente administrador</span><div class="u-mgrid"><div class="u-mod lock" title="Só o computador principal"><span><b>Usuários</b><small>Só no computador principal</small></span></div><div class="u-mod lock" title="Só o computador principal"><span><b>Sistema</b><small>Backup, licença, rede</small></span></div></div></div>
      <div class="u-sum" id="uSum"></div></div></div>
    <div class="u-foot">${novo?'':`<button type="button" class="dng" data-ud="${esc(u.login)}">${uIc('i-trash')} Excluir</button>`}<span class="sp"></span><button type="button" id="uCancela">Cancelar</button><button type="button" class="pri" id="uSalva">Salvar usuário</button></div>`}
function usrPessoaCampo(u){
  const ops=U.pessoas.map(p=>{const outro=p.usuario&&p.usuario!==u.login;
    return `<option value="${esc(p.id)}"${p.id===u.pessoa?' selected':''}${outro?' disabled':''}>${esc(p.nome)} — ${esc(p.setor_nome||p.setor||'sem setor')}${outro?' (já ligada a @'+esc(p.usuario)+')':''}</option>`}).join('');
  const sumida=u.pessoa&&!U.pessoas.some(p=>p.id===u.pessoa)?`<option value="${esc(u.pessoa)}" selected>${esc(u.pessoa)} (desativada ou removida)</option>`:'';
  return `<label class="f" id="uPessoaBox"${u.modulos.includes('demandas')||u.admin?'':' hidden'}>Pessoa nas Demandas
    <select id="uPessoa" aria-label="Pessoa nas Demandas"><option value="">Nenhuma (login normal das Demandas)</option>${sumida}${ops}</select>
    <small>Ao entrar, este usuário cai direto nas Demandas como essa pessoa, sem escolher quem é e sem código de 4 dígitos. Cada pessoa só pode estar ligada a um usuário.</small></label>`}
function usrResumo(){const adm=$('#uAdmin')&&$('#uAdmin').checked,el=$('#uSum');if(!el)return;
  document.querySelectorAll('#usr input[name=umod]').forEach(c=>{if(adm)c.checked=true;c.disabled=!!adm});
  if($('#uChao')){if(adm)$('#uChao').checked=false;$('#uChao').disabled=!!adm}
  const on=[...document.querySelectorAll('#usr input[name=umod]:checked')].map(c=>c.value);
  const dem=document.querySelector('#usr input[name=umod][value=demandas]'),cx=$('#uPessoaBox');if(cx)cx.hidden=!(dem&&dem.checked);
  if(adm){el.innerHTML='<span><b>Administrador:</b> vê todos os módulos e a tela Usuários.</span>';return}
  el.innerHTML=on.length?'<span>Vai ver só:</span> '+on.map(k=>`<span class="u-chip">${esc(uRot(k))}</span>`).join(''):'<span><b>Nenhum módulo marcado.</b> O usuário entra, mas não vê nada.</span>'}
async function usrSalvar(){
  const novo=U.edit==='',body={nome:$('#uNome').value.trim(),ativo:$('#uAtivo').checked,chao:$('#uChao').checked,admin:$('#uAdmin').checked,
    modulos:[...document.querySelectorAll('#usr input[name=umod]:checked')].map(c=>c.value)};
  body.pessoa=body.modulos.includes('demandas')&&$('#uPessoa')?$('#uPessoa').value:'';   // sem Demandas marcadas, a ligação some
  const s1=$('#uSenha').value,s2=$('#uSenha2').value;
  if(novo){body.login=$('#uLogin').value.trim().toLowerCase();if(!s1){toast('Defina uma senha.','bad');return}}else body.login=U.edit;
  if(s1||s2){if(s1!==s2){toast('A confirmação da senha não confere.','bad');return}if(s1.length<8){toast('A senha precisa ter pelo menos 8 caracteres.','bad');return}body.senha=s1}
  try{const r=await api(novo?'/api/usuarios/criar':'/api/usuarios/editar',body);U.lista=r.usuarios||[];U.mods=r.modulos||U.mods;U.pessoas=r.pessoas||U.pessoas;U.bloq=r.bloqueados||0;U.edit=null;usrRender();toast('Usuário '+(novo?'criado':'salvo')+'.','ok')}
  catch(e){toast(e.message||'Não foi possível salvar.','bad')}}
async function usrExcluir(login){
  const u=U.lista.find(x=>x.login===login);if(!u)return;
  if(!await ask('Excluir o usuário “'+u.nome+'” (@'+u.login+')? Quem estiver logado com ele sai agora. Não dá para desfazer.','Excluir'))return;
  try{const r=await api('/api/usuarios/excluir',{login});U.lista=r.usuarios||[];U.pessoas=r.pessoas||U.pessoas;U.bloq=r.bloqueados||0;U.edit=null;usrRender();toast('Usuário excluído.','ok')}catch(e){toast(e.message||'Não foi possível excluir.','bad')}}
document.addEventListener('click',e=>{const t=e.target;if(!t.closest||!t.closest('#usr'))return;
  const b=t.closest('button');if(!b)return;
  if(b.id==='uNovo'){U.edit='';usrRender();usrResumo();return}
  if(b.dataset.ue){U.edit=b.dataset.ue;usrRender();usrResumo();return}
  if(b.dataset.ud){usrExcluir(b.dataset.ud);return}
  if(b.dataset.uf){U.fil=b.dataset.uf;usrRender();return}
  if(b.id==='uVolta'||b.id==='uCancela'){U.edit=null;usrRender();return}
  if(b.id==='uSalva'){usrSalvar();return}
  if(b.id==='uVer'){const on=$('#uSenha').type==='password';$('#uSenha').type=$('#uSenha2').type=on?'text':'password';b.textContent=on?'Ocultar senha':'Mostrar senha';return}
  if(b.id==='uGerar'){const al='abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789',r=crypto.getRandomValues(new Uint32Array(14));
    $('#uSenha').value=$('#uSenha2').value=[...r].map(n=>al[n%al.length]).join('');$('#uSenha').type=$('#uSenha2').type='text';$('#uVer').textContent='Ocultar senha';return}
  if(b.dataset.uq!==undefined){const q=b.dataset.uq,lista=q==='*'?U.mods:q.split(',').filter(Boolean);
    $('#uAdmin').checked=!!b.dataset.adm;
    document.querySelectorAll('#usr input[name=umod]').forEach(c=>{c.checked=lista.includes(c.value)});
    if(b.dataset.chao)$('#uChao').checked=true;usrResumo()}});
document.addEventListener('change',e=>{
  if(e.target.id==='uPessoa'&&e.target.value){const d=document.querySelector('#usr input[name=umod][value=demandas]');if(d)d.checked=true}   // ligar a uma pessoa libera as Demandas
  if(e.target.name==='umod'||e.target.id==='uAdmin'||e.target.id==='uPessoa')usrResumo()});
document.addEventListener('input',e=>{if(e.target.id==='uBusca'){U.q=e.target.value;const p=e.target.selectionStart;usrRender();const n=$('#uBusca');if(n){n.focus();n.setSelectionRange(p,p)}}});
/* Backup, módulos e licença: só no computador principal (o servidor responde 403 para aparelho da rede). A senha só passa pelo campo e pelo POST. */
const fmtBytes=n=>n<1024?n+' B':n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';
const b64=async f=>{const u=new Uint8Array(await f.arrayBuffer());let s='';for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s)};
function renderBk(d){const c=d.config||{},u=d.ultimo;$('#bkAuto').checked=!!c.auto;$('#bkInt').value=c.intervalo_h||'';$('#bkKeep').value=c.manter||'';$('#bkDir').value=c.destino||'';
  $('#bkPw').value='';$('#bkPw').placeholder=c.tem_senha?'deixe em branco para manter':'obrigatória para criar o backup';
  $('#bkMsg').className='msg'+(u&&(!u.ok||u.aviso)?' w':'');$('#bkMsg').textContent=!u?'Nenhum backup automático ainda.':!u.ok?'Último backup automático falhou ('+whenLabel(u.quando)+'): '+(u.erro||'erro'):u.aviso?'Último backup automático ('+whenLabel(u.quando)+') sem o Fiscal: '+u.aviso:'Último backup automático: '+whenLabel(u.quando);
  $('#bkList').innerHTML=(d.arquivos||[]).map(a=>`<div class="pair"><span>${esc(whenLabel(a.data)||a.arquivo)} · ${esc(fmtBytes(+a.bytes||0))}${a.sem_fiscal?' <span class="tag pend">sem o Fiscal</span>':''}</span><button type="button" data-bk="${esc(a.arquivo)}"${a.sem_fiscal?' data-sf="1"':''}>Restaurar</button></div>`).join('')||'<div class="msg">Nenhum backup na pasta.</div>'}
function renderMods(d){$('#modList').innerHTML=(d.modulos||[]).map(m=>`<div class="pair"><span>${esc(m.nome)} ${esc(m.versao||'')} <span class="tag ${m.ok?'on':'pend'}">${m.ok?'ok':'erro'}</span>${m.erro?' '+esc(m.erro):''}</span><button type="button" class="danger" data-mod="${esc(m.nome)}">Remover</button></div>`).join('')||'<div class="msg">Nenhum módulo instalado.</div>'}
function renderLic(l){S.licMaq=l.maquina||'';
  $('#licInfo').innerHTML=(l.ok?'':`<span class="msg w">${esc(l.erro||'Sem licença válida.')}</span>`)+`<span>Cliente: ${esc(l.cliente||'—')}</span><span>Validade: ${esc(l.validade||'—')}</span><span>Módulos liberados: ${esc((l.modulos||[]).join(', ')||'nenhum')}</span><span>Código da máquina:</span><code>${esc(S.licMaq)}</code>`}
async function loadMaq(){const r=await Promise.allSettled([api('/api/backup'),api('/api/modulos'),api('/api/licenca')]),no=r.some(x=>x.reason&&x.reason.status===403);
  $('#maqNote').hidden=!no;
  ['#bk','#mods','#lic'].forEach((id,i)=>{const x=r[i];$(id).hidden=no||!!x.reason;if(!no&&x.value)[renderBk,renderMods,renderLic][i](x.value);if(!no&&x.reason&&x.reason.status!==404)toast(x.reason.message,'bad')})}
const pickDir=window.cutflow&&window.cutflow.escolherPasta;$('#bkPick').hidden=!pickDir;
$('#bkPick').onclick=async()=>{const p=await pickDir();if(p)$('#bkDir').value=p};
$('#bkSave').onclick=async()=>{const b={auto:$('#bkAuto').checked,intervalo_h:+$('#bkInt').value,manter:+$('#bkKeep').value,destino:$('#bkDir').value.trim()},pw=$('#bkPw').value;if(pw)b.senha=pw;
  try{renderBk(await api('/api/backup/config',b));toast('Configuração do backup salva.','ok')}catch(x){toast(x.message,'bad')}};
$('#bkNow').onclick=async e=>{const B=e.currentTarget,pw=$('#bkPw').value;B.disabled=true;
  try{const r=await api('/api/backup/agora',pw?{senha:pw}:{});$('#bkPw').value='';toast(r.aviso?'Backup criado sem o Fiscal: '+r.arquivo+'. '+r.aviso:'Backup criado: '+r.arquivo,r.aviso?'bad':'ok')}catch(x){toast(x.message,'bad')}finally{B.disabled=false;loadMaq()}};
$('#bkList').onclick=async e=>{const b=e.target.closest('[data-bk]');if(!b)return;
  const senha=await ask('Restaurar o backup '+b.dataset.bk+'?\n'+(b.dataset.sf?'Ele não tem o Fiscal: os dados atuais do Fiscal continuam como estão.\n':'')+'Os dados atuais vão para uma cópia de segurança e serão substituídos.\nDigite a senha do backup:','Restaurar',true,true);if(senha===false)return;
  try{await api('/api/backup/restaurar',{arquivo:b.dataset.bk,senha});toast('Backup restaurado. Recarregando…','ok');setTimeout(()=>location.reload(),900)}catch(x){toast(x.message,'bad')}};
$('#modAdd').onclick=()=>$('#modFile').click();
$('#modFile').onchange=async e=>{const fs=[...e.target.files];e.target.value='';if(!fs.length)return;
  const ok=[],bad=[];for(const f of fs){try{const m=await api('/api/modulos/instalar',{nome_arquivo:f.name,dados:await b64(f)});ok.push(m.nome+' '+(m.versao||''))}catch(x){bad.push(f.name+': '+x.message)}}
  toast([ok.length?'Instalado: '+ok.join(', ')+'.':'',bad.length?'Recusado: '+bad.join(' | '):''].filter(Boolean).join(' '),bad.length?'bad':'ok');loadMaq()};
$('#modList').onclick=async e=>{const b=e.target.closest('[data-mod]');if(!b||!await ask('Remover o módulo '+b.dataset.mod+'?','Remover',true))return;
  try{await api('/api/modulos/remover',{nome:b.dataset.mod});toast('Módulo removido.','ok')}catch(x){toast(x.message,'bad')}loadMaq()};
$('#licAdd').onclick=()=>$('#licFile').click();
$('#licFile').onchange=async e=>{const f=e.target.files[0];e.target.value='';if(!f)return;
  try{const l=await api('/api/licenca',{dados:await b64(f)});renderLic(l);toast(l.ok?'Licença carregada.':l.erro||'Licença inválida.',l.ok?'ok':'bad')}catch(x){toast(x.message,'bad')}};
$('#licCopy').onclick=async()=>{try{await navigator.clipboard.writeText(S.licMaq||'');toast('Código da máquina copiado.','ok')}catch(x){toast('Não deu para copiar: selecione o código e copie.','bad')}};
function prefillPreset(){
  if($('#presetGap').value==='')$('#presetGap').value=$('#gap').value;if($('#presetMar').value==='')$('#presetMar').value=$('#mar').value;
  if(['presetMat','presetTh','presetW','presetH'].some(id=>$('#'+id).value))return;
  const k=S.tab&&S.groups[S.tab]?S.tab:Object.keys(S.groups)[0];if(!k)return;
  const[mat,th]=k.split(' · '),g=S.groups[k];
  $('#presetMat').value=mat;$('#presetTh').value=parseFloat(th)||'';$('#presetW').value=g.w;$('#presetH').value=g.h}
function setSel(id,v){const el=$('#'+id);if([...el.options].some(o=>o.value===String(v)))el.value=String(v)}
function selectedPreset(){return loadPresets().find(p=>p.id===S.presetId)||null}
/* Materiais da importação: os dos presets de encaixe; sem preset com material, a lista padrão do app. */
function presetMaterials(){
  const m=[...new Set(loadPresets().map(p=>String(p.mat||'').trim()).filter(Boolean))].sort((a,b)=>a.localeCompare(b,'pt-BR'));
  return m.length?m:[...$('#mats').options].map(o=>o.value)}
const matOptions=cur=>presetMaterials().map(m=>`<option value="${esc(m)}" ${m===cur?'selected':''}>${esc(m)}</option>`).join('');
function renderMaterials(){
  const el=$('#defMat'),cur=el.value,list=presetMaterials();
  el.innerHTML=matOptions(list.includes(cur)?cur:list[0]);
  const fromPresets=loadPresets().some(p=>String(p.mat||'').trim());
  renderDefTh();
  $('#defMatHint').textContent=fromPresets?'Os materiais vêm dos presets de encaixe. Para incluir outro, salve um preset com ele.':'Nenhum preset com material: usando a lista padrão. Salve presets de encaixe para escolher seus materiais aqui.'}
/* Espessuras: as dos presets do material escolhido. Material sem preset continua com campo livre. */
function presetThicknesses(mat){const m=String(mat||'').trim().toLowerCase();
  return [...new Set(loadPresets().filter(p=>String(p.mat||'').trim().toLowerCase()===m&&+p.th>0).map(p=>+p.th))].sort((a,b)=>a-b)}
function thField(mat,cur,attr){const ts=presetThicknesses(mat);
  return ts.length?`<select ${attr}>${ts.map(t=>`<option value="${t}" ${t===+cur?'selected':''}>${t} mm</option>`).join('')}</select>`:`<input ${attr} type="number" step=".1" min=".1" value="${esc(cur)}">`}
function renderDefTh(){const mat=$('#defMat').value,cur=+$('#defTh').value,ts=presetThicknesses(mat);
  $('#defThBox').innerHTML=thField(mat,ts.length&&!ts.includes(cur)?ts[0]:(cur||3),'id="defTh"')}
/* Na revisão, espessura fora dos presets do material vira a primeira do preset, com aviso quando o nome do arquivo dizia outra. */
function fitTh(r){const ts=presetThicknesses(r.mat);if(!ts.length||ts.includes(+r.th))return;
  const was=r.thSrc==='inferida do nome'?r.th:0;r.th=ts[0];r.thSrc=was?'preset (o nome dizia '+was+' mm)':'preset'}
$('#defMat').addEventListener('change',renderDefTh);
function renderPresets(){
  renderMaterials();
  const list=loadPresets();
  $('#presetList').innerHTML=list.map(p=>`<button type="button" class="preset-item ${p.id===S.presetId?'on':''}" data-pid="${esc(p.id)}"><b>${esc(p.name)}</b><span>${esc(presetLine(p))}</span></button>`).join('')||'<div class="msg">Nenhum preset salvo.</div>';
  const on=!!selectedPreset();
  ['presetApply','presetUpdate','presetDup','presetDel'].forEach(id=>$('#'+id).disabled=!on);
}
function presetParams(preset){
  setSel('rot',preset.rot);setSel('res',preset.res);setSecs(preset.secs,true);
  if(Number.isFinite(+preset.gap)) $('#gap').value=+preset.gap;
  if(Number.isFinite(+preset.mar)) $('#mar').value=+preset.mar;
  /* o motor do servidor (Rust) é sempre a primeira opção: preset não o desliga */$('#fill').checked=preset.fill!==false;
  setSel('nStart',preset.start||'bl');setSel('nDir',preset.dir||'col');$('#par').checked=!!preset.parallel;$('#cc').value=preset.common&&preset.common.mode||'';if(preset.common&&+preset.common.d>0)$('#ccD').value=+preset.common.d;$('#ccDBox').hidden=$('#cc').value!=='fresa';
}
const START_TXT={bl:'canto inferior esquerdo',tl:'canto superior esquerdo',br:'canto inferior direito',tr:'canto superior direito'};
const startText=o=>'início no '+(START_TXT[o.start]||START_TXT.bl)+', em '+(o.dir==='row'?'linhas':'colunas');
/* Espaço e margem de cada chapa (cartão do material em Encaixar): os do preset dela, o escolhido no cartão
   ou o do mesmo material e espessura, travados; "Editar" libera valores só deste encaixe. Sem preset, os
   padrões (4 e 5 mm), editáveis direto. Cada peça leva os da sua chapa para o motor. */
const presetHasGap=p=>!!p&&p.gap!==''&&p.mar!==''&&p.gap!=null&&p.mar!=null&&Number.isFinite(+p.gap)&&Number.isFinite(+p.mar);
function presetOfGroup(k){const g=S.groups[k]||{},L=loadPresets();
  return L.find(p=>p.id===g.presetId&&presetHasGap(p))||L.find(p=>p.mat&&presetKey(p).toLowerCase()===String(k).toLowerCase()&&presetHasGap(p))||null}
function gmOf(k){const g=S.groups[k]||{},p=presetOfGroup(k),own=v=>v!=null&&v!==''&&Number.isFinite(+v);
  if(p&&!g.edit)return{gap:+p.gap,mar:+p.mar,preset:p,edited:false,locked:true};
  return{gap:own(g.gap)?+g.gap:p?+p.gap:Math.max(0,+$('#gap').value||0),mar:own(g.mar)?+g.mar:p?+p.mar:Math.max(0,+$('#mar').value||0),preset:p,edited:!!p,locked:false}}
/* o que valeu no encaixe (guardado na chapa do encaixe salvo): para o ajuste manual, a sobra e o reencaixe */
const usedOf=k=>{const g=S.snap&&S.snap.groups&&S.snap.groups[k];return g&&g.used?g.used:{gap:(S.snap&&+S.snap.opt.gap)||0,mar:(S.snap&&+S.snap.opt.mar)||0}};
const keepGm=g=>g?{...(g.presetId?{presetId:g.presetId}:{}),...(g.edit?{edit:true}:{}),...(g.gap!=null?{gap:g.gap}:{}),...(g.mar!=null?{mar:g.mar}:{})}:{};
function gmText(groups,f){const L=Object.entries(groups||{}).filter(([,g])=>g&&g.used).map(([k,g])=>[k,g.used[f],g.used.edited]);
  if(!L.length)return'';const one=L.every(x=>x[1]===L[0][1]&&!x[2]);return one?mmxt(L[0][1])+' mm':L.map(([k,v,e])=>k+': '+mmxt(v)+' mm'+(e?' (editado)':'')).join('; ')}
function applyPreset(preset){
  presetParams(preset);
  // presets antigos guardavam várias chapas por chave; os novos, a do seu material e espessura
  const sheets={...(preset.sheets||{})};
  if(preset.mat&&+preset.th>0&&+preset.w>0&&+preset.h>0) sheets[presetKey(preset)]={w:+preset.w,h:+preset.h};
  let matched=0;
  for(const[k,g]of Object.entries(sheets)){if(!(g&&+g.w>0&&+g.h>0))continue;
    for(const key of [k,...Object.keys(S.groups).filter(x=>x!==k&&x.toLowerCase()===k.toLowerCase())]){S.sheetMemory[key]={w:+g.w,h:+g.h};if(S.groups[key]){S.groups[key]={w:+g.w,h:+g.h,presetId:preset.id};matched++}}}
  S.activePreset={id:preset.id,name:preset.name};
  S.presetId=preset.id;
  S.res=null;S.snap=null;S.pdf=null;
  render();renderPresets();
  let msg='Preset aplicado.';
  if(matched) msg+=' Chapa de '+matched+' material(is) atualizada.';
  else if(Object.keys(sheets).length) msg+=' A chapa entra quando o material '+(preset.mat?presetKey(preset):'correspondente')+' aparecer no projeto.';
  presetMsg(msg,false);
}
$('#presetList').onclick=e=>{const b=e.target.closest('[data-pid]');if(!b)return;S.presetId=b.dataset.pid;const p=selectedPreset();if(p)fillPresetFields(p);$('#pmsg').textContent='Selecionado: '+p.name+'. Aplicar carrega estas configurações.';$('#pmsg').className='msg';renderPresets()};
$('#presetName').addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();$('#presetSave').click()}});
$('#presetSave').onclick=async()=>{
  const name=$('#presetName').value.trim();
  if(!name){presetMsg('Dê um nome ao preset.',true);return}
  const bad=presetFieldsBad();if(bad){presetMsg(bad,true);return}
  const list=loadPresets();
  const hit=list.find(p=>p.name.toLowerCase()===name.toLowerCase());
  if(hit && !await ask('Já existe um preset com o nome “'+name+'”. Substituir as configurações salvas?','Substituir',true)) return;
  const item=capturePreset(name,hit&&hit.id);
  const next=hit?list.map(p=>p.id===hit.id?item:p):list.concat(item);
  if(!savePresets(next)){presetMsg('Não foi possível gravar o preset neste navegador.',true);return}
  S.presetId=item.id;S.activePreset={id:item.id,name:item.name};
  if(S.snap&&S.res)S.snap.preset={id:item.id,name:item.name};
  renderPresets();render();flash('#presetList .preset-item.on');presetMsg('Preset “'+name+'” salvo.',false);
};
$('#presetApply').onclick=async()=>{
  const p=selectedPreset();if(!p){presetMsg('Selecione um preset.',true);return}
  if(!await ask('Aplicar o preset “'+p.name+'” troca '+(p.mat?'a chapa de '+presetKey(p)+' e ':'')+'os parâmetros de Encaixar (espaço, margem, rotação, tempo). Modelos, cores e peças não mudam. Continuar?','Aplicar',false)) return;
  applyPreset(p);
};
$('#presetUpdate').onclick=async()=>{
  const p=selectedPreset();if(!p){presetMsg('Selecione um preset para atualizar.',true);return}
  const name=$('#presetName').value.trim()||p.name;
  const bad=presetFieldsBad();if(bad){presetMsg(bad,true);return}
  if(!await ask('Substituir o preset “'+p.name+'” pelas configurações atuais?','Substituir',true)) return;
  const list=loadPresets();
  const clash=list.find(x=>x.id!==p.id&&x.name.toLowerCase()===name.toLowerCase());
  if(clash){presetMsg('Já existe outro preset com esse nome.',true);return}
  const item=capturePreset(name,p.id);
  if(!savePresets(list.map(x=>x.id===p.id?item:x))){presetMsg('Não foi possível gravar o preset neste navegador.',true);return}
  S.activePreset={id:item.id,name:item.name};
  if(S.snap&&S.res)S.snap.preset={id:item.id,name:item.name};
  renderPresets();render();flash('#presetList .preset-item.on');presetMsg('Preset “'+name+'” atualizado.',false);
};
$('#presetDup').onclick=()=>{
  const p=selectedPreset();if(!p){presetMsg('Selecione um preset para duplicar.',true);return}
  const list=loadPresets();
  let name=p.name+' cópia',n=2;
  while(list.some(x=>x.name.toLowerCase()===name.toLowerCase())) name=p.name+' cópia '+n++;
  const item={...JSON.parse(JSON.stringify(p)),id:nid('p'),name,savedAt:new Date().toISOString()};
  if(!savePresets(list.concat(item))){presetMsg('Não foi possível gravar o preset neste navegador.',true);return}
  S.presetId=item.id;$('#presetName').value=item.name;renderPresets();presetMsg('Preset duplicado como “'+name+'”.',false);
};
$('#presetDel').onclick=async()=>{
  const p=selectedPreset();if(!p){presetMsg('Selecione um preset para excluir.',true);return}
  if(!await ask('Excluir o preset “'+p.name+'”? Essa ação não pode ser desfeita.','Excluir',true)) return;
  if(!savePresets(loadPresets().filter(x=>x.id!==p.id))){presetMsg('Não foi possível gravar a exclusão neste navegador.',true);return}
  if(S.activePreset&&S.activePreset.id===p.id)S.activePreset=null;
  S.presetId=null;renderPresets();presetMsg('Preset excluído.',false);
};
/* Cor de modelo: automática e única. Primeiro a paleta; depois tons gerados, o mais longe possível dos já usados. */
const hsl2hex=(h,sa,l)=>{sa/=100;l/=100;const f=n=>{const k=(n+h/30)%12,a=sa*Math.min(l,1-l);return Math.round(255*(l-a*Math.max(-1,Math.min(k-3,9-k,1)))).toString(16).padStart(2,'0')};return '#'+f(0)+f(8)+f(4)};
const rgbOf=h=>[1,3,5].map(i=>parseInt(h.slice(i,i+2),16));
const colorGap=(a,b)=>{const x=rgbOf(a),y=rgbOf(b);return Math.hypot(x[0]-y[0],x[1]-y[1],x[2]-y[2])};
function nextColor(skip){
  const used=S.sets.filter(x=>x!==skip).map(x=>String(x.color).toLowerCase());
  const free=PALETTE.find(c=>!used.includes(c));if(free)return free;
  for(let min=70;min>=0;min-=10)for(let k=0;k<360;k++){const c=hsl2hex(k*137.508%360,[70,55,85][k%3],[60,45,72][(k/3|0)%3]);if(!used.includes(c)&&used.every(u=>colorGap(u,c)>min))return c}
  for(;;){const c='#'+Math.floor(Math.random()*0x1000000).toString(16).padStart(6,'0');if(!used.includes(c))return c}
}
function uniqueColors(){const seen=new Set();let n=0;for(const x of S.sets){if(seen.has(String(x.color).toLowerCase())){x.color=nextColor(x);n++}seen.add(String(x.color).toLowerCase())}return n}
function picked(){return S.parts.filter(p=>p.pick&&!p.guest)}
/* Quantidade de modelos (por projeto): a quantidade de cada peça do modelo é a de um modelo × este número. */
const setN=id=>Math.max(1,Math.round(+S.setQty[id])||1);
function moveToSet(p,gid){gid=gid||'';if(p.groupId===gid)return;const a=p.groupId?setN(p.groupId):1,b=gid?setN(gid):1;p.qty=Math.max(1,Math.round(p.qty/a*b));p.groupId=gid}
function setCount(id,v){
  const s=S.sets.find(x=>x.id===id);if(!s)return;
  const n=setN(id),m=Math.max(1,Math.round(+v)||1);if(m===n){render();return}
  const parts=S.parts.filter(p=>p.groupId===id&&!p.guest),odd=parts.filter(p=>p.qty%n).length;
  for(const p of parts)p.qty=Math.max(1,Math.round(p.qty/n*m));
  if(m>1)S.setQty[id]=m;else delete S.setQty[id];
  S.res=null;S.snap=null;S.pdf=null;render();
  toast(odd?odd+' peça(s) não tinham quantidade múltipla de '+n+': valor arredondado, confira.':m+' × '+s.name+': quantidades das peças atualizadas.',odd?'bad':'ok');
}
/* Filtro da lista de peças: só a vista, não muda dados. */
const PV={q:'',f:'',open:new Set(),mopen:new Set()};
const partVisible=p=>(!PV.f||(PV.f==='__pend'?!p.groupId:p.groupId===PV.f))&&(!PV.q||String(p.name).toLowerCase().includes(PV.q));
$('#partSearch').addEventListener('input',e=>{PV.q=e.target.value.trim().toLowerCase();renderCore()});
$('#partFilter').addEventListener('change',e=>{PV.f=e.target.value;renderCore()});
function updateColorButtons(){const n=picked().length;$('#applyColor').disabled=!n;$('#clearGroup').disabled=!n;$('#delPicked').disabled=!n;$('#delPicked').textContent=n?'Excluir ('+n+')':'Excluir';
  $('#actbar').classList.toggle('on',!!n);$('#selInfo').textContent=n+' marcada(s)'}
/* Quadro: clicar no desenho marca; − e + mudam a quantidade; o que está aberto em "Mais opções" sobrevive ao redesenho. */
$('#parts').addEventListener('click',e=>{
  const st=e.target.closest('[data-step]');
  if(st){const q=st.closest('.part').querySelector('[data-f=qty]');q.value=Math.max(1,(+q.value||1)+(+st.dataset.step));q.dispatchEvent(new Event('input',{bubbles:true}));q.dispatchEvent(new Event('change',{bubbles:true}));return}
  if(e.target.closest('[data-go-import]')){showView('import');return}
  const art=e.target.closest('.tile-art');
  if(art&&!e.target.closest('.tile-check')){const cb=art.querySelector('[data-f=pick]');if(cb.disabled)return;cb.checked=!cb.checked;cb.dispatchEvent(new Event('input',{bubbles:true}))}});
$('#parts').addEventListener('toggle',e=>{const d=e.target;if(!d.matches||!d.matches('.tile-more'))return;d.open?PV.open.add(d.dataset.more):PV.open.delete(d.dataset.more)},true);
$('#legend').addEventListener('click',e=>{
  const m=e.target.closest('[data-mf]');if(m){PV.f=m.dataset.mf;renderCore();return}
  const ed=e.target.closest('[data-medit]');if(ed){const id=ed.dataset.medit;PV.mopen.has(id)?PV.mopen.delete(id):PV.mopen.add(id);renderLegend()}});
$('#applyColor').onclick=async()=>{
  const parts=picked();if(!parts.length){toast('Marque ao menos uma peça.','bad');return}
  // destino escolhido na barra; sem escolha, vale o nome digitado em "Novo modelo" (cria se não existir)
  const name=$('#setName').value.trim();let st=S.sets.find(x=>x.id===$('#pickTarget').value);
  if(!st&&!name){toast('Escolha o modelo em "Mover para…".','bad');$('#pickTarget').focus();return}
  st=st||S.sets.find(x=>x.name.toLowerCase()===name.toLowerCase());
  if(!st){st={id:nid('c'),name,color:nextColor(),isolate:false,together:false};S.sets.push(st)}
  for(const p of parts)moveToSet(p,st.id);toast('Peças no modelo '+st.name+'.','ok');
  if(rulesActive()){S.res=null;S.snap=null;S.pdf=null}
  render();
};
$('#newSet').onclick=()=>{
  const name=$('#setName').value.trim();
  if(!name){toast('Dê um nome ao modelo.','bad');$('#setName').focus();return}
  if(S.sets.some(x=>x.name.toLowerCase()===name.toLowerCase())){toast('Já existe um modelo com esse nome.','bad');return}
  S.sets.push({id:nid('c'),name,color:nextColor(),isolate:false,together:false});
  $('#setName').value='';render();toast('Modelo '+name+' criado.','ok');
};
$('#setName').addEventListener('keydown',e=>{if(e.key==='Enter'&&!picked().length){e.preventDefault();$('#newSet').click()}});
$('#clearGroup').onclick=()=>{
  const parts=picked();if(!parts.length){toast('Marque ao menos uma peça.','bad');return}
  for(const p of parts){if(p.groupId){const s=S.sets.find(x=>x.id===p.groupId);if(s&&!p.color)p.color=s.color;moveToSet(p,'')}}
  if(rulesActive()){S.res=null;S.snap=null;S.pdf=null}
  render();toast('Peças fora do conjunto.','ok');
};
$('#pickAll').onclick=()=>{S.parts.forEach(p=>{if(!p.guest&&partVisible(p))p.pick=true});render()};
$('#pickNone').onclick=()=>{S.parts.forEach(p=>{p.pick=false});render()};
$('#mix').addEventListener('change',()=>{S.res=null;S.snap=null;S.pdf=null;render();status($('#mix').checked?'Cores diferentes podem compartilhar a chapa. Encaixe de novo.':'Cada conjunto vai para chapas separadas. Encaixe de novo.',false)});
/* Exclui peças do projeto aberto; arquivo de origem que ficar sem peça sai junto, para poder ser reimportado. */
async function removeParts(list,what){
  list=list.filter(p=>!p.guest);if(!list.length)return false;
  const un=list.reduce((a,p)=>a+p.qty,0);
  if(!await ask('Excluir '+what+' deste projeto ('+list.length+' peça(s), '+un+' un)? Essa ação não pode ser desfeita.','Excluir',true))return false;
  const ids=new Set(list.map(p=>p.id)),at=S.parts.map((p,i)=>ids.has(p.id)?[i,p]:null).filter(Boolean),pid=S.projectId;
  S.parts=S.parts.filter(p=>!ids.has(p.id));
  const gone=S.files.filter(f=>!S.parts.some(p=>p.fileId===f.id));
  S.files=S.files.filter(f=>!gone.includes(f));
  hist('parts.delete',{parts:list.map(p=>p.name),files:gone.map(f=>f.name)});
  S.res=null;S.snap=null;S.pdf=null;render();
  toast(list.length+' peça(s) excluída(s).','ok',()=>{
    if(S.projectId!==pid){toast('O projeto mudou: não dá mais para desfazer.','bad');return}
    for(const[i,p]of at){p.pick=false;S.parts.splice(Math.min(i,S.parts.length),0,p)}
    S.files.push(...gone);hist('parts.restore',{parts:list.map(p=>p.name)});
    S.res=null;S.snap=null;S.pdf=null;render();toast('Peças restauradas.','ok')});
  return true;
}
$('#delPicked').onclick=()=>removeParts(picked(),'as peças marcadas');
$('#parts').addEventListener('click',e=>{const b=e.target.closest('[data-del-part]');if(!b)return;const p=S.parts[+b.closest('.part').dataset.i];if(p)removeParts([p],'"'+p.name+'"')});
$('#legend').onclick=async e=>{
  const dp=e.target.closest('[data-del-set-parts]');
  if(dp){const s=S.sets.find(x=>x.id===dp.dataset.delSetParts);if(s)removeParts(S.parts.filter(p=>p.groupId===s.id),'todas as peças do modelo “'+s.name+'”');return}
  const btn=e.target.closest('[data-del-set]');if(!btn)return;
  const s=S.sets.find(x=>x.id===btn.dataset.delSet);if(!s)return;
  if(!await ask('Excluir o modelo “'+s.name+'”? Ele some de todos os projetos. As peças permanecem, sem modelo.','Excluir',true))return;
  const at=S.sets.indexOf(s),pairs=S.forbid.filter(p=>p[0]===s.id||p[1]===s.id),n=S.setQty[s.id],pid=S.projectId,was=[];
  S.sets=S.sets.filter(x=>x.id!==s.id);
  S.forbid=S.forbid.filter(p=>p[0]!==s.id&&p[1]!==s.id);delete S.setQty[s.id];
  for(const p of S.parts) if(p.groupId===s.id){was.push([p,p.color]);if(!p.color)p.color=s.color;p.groupId=''}
  S.res=null;S.snap=null;S.pdf=null;
  render();toast('Modelo excluído.','ok',()=>{
    if(S.sets.some(x=>x.id===s.id))return;
    S.sets.splice(Math.min(at,S.sets.length),0,s);S.forbid.push(...pairs);
    if(S.projectId===pid){if(n)S.setQty[s.id]=n;for(const[p,c]of was)if(S.parts.includes(p)){p.groupId=s.id;p.color=c}}
    S.res=null;S.snap=null;S.pdf=null;render();toast('Modelo restaurado.','ok')});
};
$('#forbidAdd').onclick=()=>{
  const a=$('#fa').value,b=$('#fb').value;
  if(!a||!b){toast('Crie ao menos dois conjuntos.','bad');return}
  if(a===b){toast('Escolha dois conjuntos diferentes.','bad');return}
  if(S.forbid.some(p=>(p[0]===a&&p[1]===b)||(p[0]===b&&p[1]===a))){toast('Esse par já está impedido.','bad');return}
  S.forbid.push([a,b]);S.res=null;S.snap=null;S.pdf=null;render();status('Estes conjuntos não entram na mesma chapa. Encaixe de novo.',false);
};
$('#forbids').onclick=e=>{
  const btn=e.target.closest('[data-unforbid]');if(!btn)return;
  const i=+btn.dataset.unforbid;S.forbid.splice(i,1);S.res=null;S.snap=null;S.pdf=null;render();status('Mistura liberada para esse par. Encaixe de novo.',false);
};

/* ---------- interface ---------- */
const gk=p=>p.mat+' · '+p.th+' mm';
/* Opções de "Chapa padrão": os presets salvos (os deste material e espessura primeiro) e as medidas comuns. */
function sheetOptions(k,g){
  const lk=k.toLowerCase(),mine=p=>p.mat&&presetKey(p).toLowerCase()===lk;
  const ps=loadPresets().filter(p=>+p.w>0&&+p.h>0).sort((a,b)=>mine(b)-mine(a));
  const hit=g.shape?null:ps.find(p=>mine(p)&&+p.w===g.w&&+p.h===g.h);
  const sizes=[[2750,1840],[2750,1850],[2440,1220],[3000,1250],[3000,1500]];
  const ms=sheetModels();
  return `<option value="" ${g.shape?'':'selected'}>Personalizada</option>`+
    (ms.length?'<optgroup label="Chapas desenhadas">'+ms.map(m=>`<option value="s:${esc(m.id)}" ${g.shape&&g.shape.id===m.id?'selected':''}>${esc(m.name)}</option>`).join('')+'</optgroup>':'')+
    (ps.length?'<optgroup label="Presets">'+ps.map(p=>`<option value="p:${esc(p.id)}" ${p===hit?'selected':''}>${esc(p.name)} · ${esc(+p.w)}×${esc(+p.h)} mm</option>`).join('')+'</optgroup>':'')+
    '<optgroup label="Medidas comuns">'+sizes.map(([w,hh])=>`<option value="${w}x${hh}" ${!hit&&!g.shape&&g.w===w&&g.h===hh?'selected':''}>${w}×${hh} mm</option>`).join('')+'</optgroup>'}
function groupsOf(){const o={};S.parts.filter(p=>p.on).forEach(p=>(o[gk(p)]||(o[gk(p)]=[])).push(p));return o}
const path=rs=>rs.map(r=>'M'+r.map(p=>p[0].toFixed(1)+' '+(-p[1]).toFixed(1)).join('L')+'Z').join('');
const pathOpen=ls=>ls.map(l=>'M'+l.map(p=>p[0].toFixed(1)+' '+(-p[1]).toFixed(1)).join('L')).join('');   // piques: linhas abertas, sem o Z
const lnSVG=(ls,c)=>ls&&ls.length?`<path class="pq" d="${pathOpen(ls)}" fill="none" stroke="${c}" stroke-width="1" vector-effect="non-scaling-stroke" pointer-events="none"/>`:'';
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function whenLabel(v){const d=new Date(v);return Number.isNaN(d.getTime())?'':d.toLocaleString('pt-BR',{dateStyle:'short',timeStyle:'short'})}
function setNameOf(id){const s=S.sets.find(x=>x.id===id);return s?s.name:'Sem modelo'}
function ruleHintText(){
  const r=currentRules();
  if(r.mix&&!r.isolate.length&&!r.together.length&&!r.forbid.length) return 'A cor identifica o conjunto. O encaixe continua misturando as peças na mesma chapa.';
  const bits=[];
  bits.push(r.mix?'Cores diferentes ainda podem dividir a chapa, salvo a regra abaixo.':'Cada conjunto fica em chapas separadas. Peças sem conjunto formam o grupo delas.');
  if(r.isolate.length) bits.push('Conjunto exclusivo não mistura com outro.');
  if(r.together.length) bits.push('Conjunto marcado para ficar junto usa uma chapa só.');
  if(r.forbid.length) bits.push('Há pares que não podem se misturar.');
  return bits.join(' ');
}
function renderLegend(){
  const n=f=>S.parts.filter(p=>f==='__pend'?!p.groupId:p.groupId===f).length;
  const row=(f,dot,name,num,extra='')=>`<button type="button" class="mrow${PV.f===f?' on':''}" data-mf="${esc(f)}"${extra}>${dot}<span class="mname">${esc(name)}</span><span class="mnum">${esc(num)}</span></button>`;
  $('#legend').innerHTML=row('','<span class="mdot all"></span>','Todas as peças',S.parts.length)+row('__pend','<span class="mdot pend"></span>','Sem modelo',n('__pend'))+
    S.sets.map(s=>{const parts=S.parts.filter(p=>p.groupId===s.id),q=parts.reduce((a,p)=>a+(p.on?p.qty:0),0),open=PV.mopen.has(s.id);
      return `<div class="mitem${PV.f===s.id?' on':''}"><div class="mhead">${row(s.id,`<span class="mdot" style="background:${esc(s.color)}"></span>`,s.name,parts.length)}
        <button type="button" class="icon medit" data-medit="${esc(s.id)}" aria-expanded="${open}" aria-label="Editar modelo ${esc(s.name)}" title="Editar modelo"><svg class="ic" aria-hidden="true"><use href="#i-edit"/></svg></button></div>
        ${open?`<div class="mbody setcard"><div class="top"><input type="color" value="${esc(s.color)}" data-set="${esc(s.id)}" data-set-f="color" aria-label="Cor de ${esc(s.name)}"><input type="text" value="${esc(s.name)}" data-set="${esc(s.id)}" data-set-f="name" aria-label="Nome do modelo" maxlength="60"></div>
          <div class="setstats"><span><b>${esc(q)}</b> un no encaixe</span><label class="setn">× <input type="number" min="1" step="1" value="${esc(setN(s.id))}" data-set="${esc(s.id)}" data-set-f="count" aria-label="Quantidade de modelos ${esc(s.name)}"> modelo(s)</label></div>
          <div class="flags"><label><input type="checkbox" data-set="${esc(s.id)}" data-set-f="isolate" ${s.isolate?'checked':''}> Chapas só deste modelo</label><label><input type="checkbox" data-set="${esc(s.id)}" data-set-f="together" ${s.together?'checked':''}> Tudo na mesma chapa</label></div>
          <div class="btns"><button type="button" data-del-set-parts="${esc(s.id)}" ${parts.length?'':'disabled'}>Excluir peças</button><button type="button" class="danger" data-del-set="${esc(s.id)}" aria-label="Excluir modelo ${esc(s.name)}">Excluir modelo</button></div></div>`:''}</div>`}).join('')+
    (S.sets.length?'':'<div class="msg">Nenhum modelo ainda. Digite um nome acima e clique em Criar.</div>');
  // listas que dependem dos modelos: filtro do quadro e destino da barra de ações
  const mopts=S.sets.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  $('#partFilter').innerHTML='<option value="">Todas as peças</option><option value="__pend">Sem modelo</option>'+mopts;$('#partFilter').value=S.sets.some(s=>s.id===PV.f)||PV.f==='__pend'?PV.f:(PV.f='');
  const tg=$('#pickTarget').value;$('#pickTarget').innerHTML='<option value="">Mover para…</option>'+mopts;$('#pickTarget').value=S.sets.some(s=>s.id===tg)?tg:'';
  const opts=S.sets.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');
  $('#fa').innerHTML=opts;$('#fb').innerHTML=opts;$('#forbidAdd').disabled=S.sets.length<2;
  $('#forbids').innerHTML=S.forbid.map((p,i)=>{const A=S.sets.find(s=>s.id===p[0]),B=S.sets.find(s=>s.id===p[1]);if(!A||!B)return '';return `<div class="pair"><span><i class="sw" style="background:${esc(A.color)}"></i>${esc(A.name)} × <i class="sw" style="background:${esc(B.color)}"></i>${esc(B.name)}</span><button type="button" data-unforbid="${i}">Tirar</button></div>`}).join('');
  $('#ruleHint').textContent=ruleHintText();
}
function legendBar(){
  const bits=S.sets.map(s=>{const q=S.parts.filter(p=>p.on&&p.groupId===s.id).reduce((a,p)=>a+p.qty,0);if(!q)return '';return `<span class="lg"><i class="sw" style="background:${esc(s.color)}"></i>${esc(s.name)}<b>${esc(q)}</b></span>`}).filter(Boolean);
  const loose=S.parts.filter(p=>p.on&&!p.groupId).reduce((a,p)=>a+p.qty,0);
  if(loose) bits.push(`<span class="lg"><i class="sw" style="background:#8b93a1"></i>Sem conjunto<b>${esc(loose)}</b></span>`);
  return bits.length?`<div class="legend-bar">${bits.join('')}</div>`:'';
}
function render(){renderCore();autosave()}
function renderCore(){
  $('#go').disabled=NEST.busy||!S.parts.some(p=>p.on);
  /* a lista é refeita por innerHTML: guarda o campo com foco e a rolagem para devolver depois */
  const fa=document.activeElement,fp=fa&&fa.closest&&fa.closest('#parts .part'),fk=fp&&fa.dataset.f?[fp.dataset.i,fa.dataset.f]:null,pst=$('#panel').scrollTop,mst=$('.mid').scrollTop;
  $('#pcount').textContent=S.parts.length?`${S.parts.reduce((s,p)=>s+(p.on?p.qty:0),0)} un · ${S.parts.length} únicas`:'';
  let shown=0;const ROT=[['auto','Giro padrão'],['free','Giro livre 360°'],['90','Giro 90°'],['180','Giro 180° (veio)'],['0','Fixo (veio)']];
  $('#parts').innerHTML=S.parts.map((p,i)=>{if(!partVisible(p))return '';shown++;const col=partColor(p),ro=p.guest?' disabled':'',open=PV.open.has(String(p.id));
   const tags=(p.groupId?'':'<span class="tag pend">sem modelo</span>')+(p.guest?'<span class="tag inf" title="Peça de outro projeto, juntada só para o encaixe">'+esc(projCode(p.guest))+'</span>':'')+(p.thSrc&&p.thSrc!=='manual'?'<span class="tag inf" title="Espessura não lida do arquivo">esp. '+esc(p.thSrc)+'</span>':'');
   return `<article class="part tile${p.on?'':' off'}${p.pick?' pick':''}${p.groupId?'':' pend'}${p.guest?' guest':''}" data-i="${i}" style="--c:${col};--i:${shown}">
   <div class="tile-art" title="Clique para marcar"><svg viewBox="-2 ${esc(-p.h-2)} ${esc(p.w+4)} ${esc(p.h+4)}" aria-hidden="true"><path d="${path(p.rings)}" fill="${col}" fill-opacity=".9" fill-rule="evenodd"/>${lnSVG(p.ln,'#1a1c20')}</svg>
    <label class="tile-check"><input type="checkbox" data-f="pick" ${p.pick?'checked':''}${ro} aria-label="Marcar ${esc(p.name)}"></label>${p.on?'':'<span class="tile-flag">fora do encaixe</span>'}</div>
   <div class="tile-body">
    <div class="tile-name" title="${esc(p.name)}">${esc(p.name)}</div>
    <div class="tile-meta" title="${esc(fileName(p.fileId))}">${esc(p.w.toFixed(0))}×${esc(p.h.toFixed(0))} mm${p.holes?` · ${esc(p.holes)} furo${p.holes>1?'s':''}`:''} · ${esc(p.mat)} ${esc(p.th)} mm</div>
    ${tags?`<div class="tile-tags">${tags}</div>`:''}
    <div class="tile-ctl"><select class="tile-model" data-f="groupId"${ro} aria-label="Modelo de ${esc(p.name)}"><option value="">Sem modelo</option>${S.sets.map(s=>`<option value="${esc(s.id)}" ${p.groupId===s.id?'selected':''}>${esc(s.name)}</option>`).join('')}</select>
     <div class="stepper"><button type="button" data-step="-1"${ro} aria-label="Diminuir quantidade de ${esc(p.name)}">−</button><input type="number" min="1" value="${esc(p.qty)}" data-f="qty"${ro} aria-label="Quantidade de ${esc(p.name)}"><button type="button" data-step="1"${ro} aria-label="Aumentar quantidade de ${esc(p.name)}">+</button></div></div>
    <details class="tile-more" data-more="${esc(p.id)}"${open?' open':''}><summary>Mais opções</summary><div class="tile-more-in">
     <div class="tile-grid"><label class="f">Material<input value="${esc(p.mat)}" data-f="mat"${ro} list="mats" aria-label="Material de ${esc(p.name)}"></label><label class="f">Esp. (mm)<input type="number" step=".1" value="${esc(p.th)}" data-f="th"${ro} aria-label="Espessura de ${esc(p.name)}"></label></div>
     <div class="tile-opts"><label><input type="checkbox" data-f="on" ${p.on?'checked':''}${ro}> No encaixe</label><select data-f="rot"${ro} aria-label="Giro de ${esc(p.name)}">${ROT.map(([v,t])=>`<option value="${v}" ${p.rot===v?'selected':''}>${t}</option>`).join('')}</select><label><input type="checkbox" data-f="mirror" ${p.mirror?'checked':''}${ro}> Espelhar</label></div>
     <button type="button" class="tile-del" data-del-part${ro}><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg>Excluir peça</button></div></details>
   </div></article>`}).join('')||`<div class="board-empty">${S.parts.length?'Nenhuma peça com esse filtro.':'<b>Nenhuma peça neste projeto.</b>Importe arquivos DXF, DWG, CDR ou SVG para começar.<button type="button" class="pri" data-go-import>Importar arquivos</button>'}</div>`;
  const fl=PV.f==='__pend'?'Sem modelo':(S.sets.find(s=>s.id===PV.f)||{}).name;
  $('#pvInfo').textContent=S.parts.length&&(PV.q||PV.f)?'Mostrando '+shown+' de '+S.parts.length+' peças'+(fl?' · '+fl:'')+(PV.q?' · busca “'+PV.q+'”':''):'';
  if(fk){const el=$(`#parts .part[data-i="${fk[0]}"] [data-f="${fk[1]}"]`);if(el&&!el.disabled)el.focus({preventScroll:true})}$('#panel').scrollTop=pst;$('.mid').scrollTop=mst;
  const G=groupsOf();
  Object.keys(G).forEach(k=>{if(!S.groups[k]){const mem=S.sheetMemory&&S.sheetMemory[k];if(mem&&+mem.w>0&&+mem.h>0)S.groups[k]={w:+mem.w,h:+mem.h,...(mem.shape?{shape:mem.shape}:{})};else if(presetOfGroup(k)&&+presetOfGroup(k).w>0&&+presetOfGroup(k).h>0){const p=presetOfGroup(k);S.groups[k]={w:+p.w,h:+p.h,presetId:p.id}}else{const t=+k.split('· ')[1].replace(' mm','');const mdf=/mdf|mdp|compens/i.test(k);S.groups[k]=mdf?{w:2750,h:1840}:{w:3000,h:t>=6?1500:1250}}}});
  $('#groups').innerHTML=Object.keys(G).map(k=>{const g=S.groups[k],q=G[k].reduce((s,p)=>s+p.qty,0),a=G[k].reduce((s,p)=>s+p.A*p.qty,0)/1e6;
   const mn=!GOPEN.has(k),m=gmOf(k);
   return`<div class="grp${mn?' min':''}" data-k="${esc(k)}"><div class="t">${esc(k)} <span>${q} un · ${a.toFixed(2)} m²</span><button type="button" class="icon grp-min" data-gmin aria-expanded="${!mn}" aria-label="Mostrar ou recolher ${esc(k)}"><svg class="ic" aria-hidden="true"><use href="#i-chev"/></svg></button></div><div class="grp-sum">Chapa ${esc(g.w)} × ${esc(g.h)} mm · espaço ${esc(m.gap)} mm · margem ${esc(m.mar)} mm</div><label class="f">Chapa padrão<select data-preset>${sheetOptions(k,g)}</select></label><div class="row3"><label class="f">Comprimento<input type="number" data-g="w" value="${esc(g.w)}"${g.shape?' readonly':''} aria-label="Comprimento da chapa ${esc(k)}"></label><label class="f">Largura<input type="number" data-g="h" value="${esc(g.h)}"${g.shape?' readonly':''} aria-label="Largura da chapa ${esc(k)}"></label></div>
     ${gmCard(k)}
     <div class="grp-sh">${g.shape?`<span>Desenhada: ${esc(g.shape.name)} · ${esc(nfmt(sheetArea(g)/1e6,2))} m² úteis</span><button type="button" data-sh-edit>Editar desenho</button>${sheetModels().some(x=>x.id===g.shape.id)?'<button type="button" data-sh-del>Excluir desenho</button>':''}`:''}${MODS.editor?'<button type="button" data-sh-new>Desenhar chapa…</button><button type="button" data-sh-imp>Importar contorno…</button>':''}</div></div>`}).join('')||'<div class="msg">Sem grupos ainda.</div>';
  renderLegend();updateColorButtons();
  const R=S.res,tabs=R?Object.keys(R):[];if(R&&!R[S.tab])S.tab=tabs[0];
  $('#tabs').innerHTML=tabs.map(k=>`<button type="button" class="tab ${k===S.tab?'on':''}" data-t="${esc(k)}">${esc(k)}</button>`).join('');
  const npl=((S.store&&S.store.plans)||[]).find(p=>p.id===(curProj()||{}).plan);$('#nestPlan').innerHTML=npl?'Planejamento: <b>'+esc(npl.name)+'</b>':'Sem planejamento: peças enviadas direto ao encaixe.';
  const ready=!!(R&&S.snap);$('#xLock').hidden=ready;patPreview();renderXSheets();
  ['pdfPrev','pdfGo'].forEach(id=>{const el=$('#'+id);if(el)el.disabled=!ready});document.querySelectorAll('[data-x]').forEach(b=>{b.disabled=!ready});
  $('#pdfDl').disabled=!S.pdf;$('#modalDl').disabled=!S.pdf;
  const sv=S.savedNest,old=savedNestStale();$('#nestSave').disabled=!ready;$('#nestOpen').disabled=!sv||old;
  $('#nestInfo').className='msg'+(old?' w':'');$('#nestInfo').textContent=sv?'Encaixe salvo em '+whenLabel(sv.savedAt)+' · '+sv.sheets+' chapa(s).'+(old?' As peças ou chapas mudaram desde então: ele não pode mais ser aberto.':''):'Nenhum encaixe salvo neste projeto.';
  if(!R){$('#kpi').textContent=S.parts.length?'pronto para encaixar':'sem peças';const stage=$('#stage');stage.classList.remove('sheets-in');stage.dataset.sheetSig='';stage.dataset.sheetDone='';if(!S.parts.length)stage.innerHTML='<div class="empty"><b>Importe um arquivo para começar.</b>Cada contorno fechado vira uma peça; furos internos são reconhecidos.</div>';else if(NEST.busy)stage.innerHTML='<div class="empty"><b>Calculando o encaixe…</b>As chapas aparecem aqui quando o cálculo terminar.</div>';else stage.innerHTML='<div class="empty"><b>Peças prontas para encaixar.</b>Ajuste material, espessura e quantidade e clique em Encaixar.</div>';return}
  const gr=R[S.tab],g=S.groups[S.tab];let tot=0,ar=0,ns=0;Object.keys(R).forEach(k=>{ns+=R[k].sheets.length;const gg=S.groups[k];ar+=R[k].sheets.length*sheetArea(gg);tot+=used(R[k])});
  /* folga medida pelo motor do servidor depois da compactação (o motor do navegador não mede) */
  const fol=gr.gapMin!=null?` · folga medida <b>${esc(nfmt(gr.gapMin,2))} mm</b>`+(gr.marMin!=null?` · margem <b>${esc(nfmt(gr.marMin,2))} mm</b>`:''):'';
  $('#kpi').innerHTML=(ns?`<b>${ns}</b> chapa${ns>1?'s':''} · aproveitamento <b>${(tot/ar*100).toFixed(1)}%</b>`:`<b>0</b> chapas · nada encaixado`)+fol;
  const nJunto=(gr.failWhy||[]).filter(w=>w==='junto').length,nMan=(gr.failWhy||[]).filter(w=>w==='manual').length,nSize=(gr.fail||[]).length-nJunto-nMan;
  let warn='';
  if(nSize) warn+=`${nSize} peça(s) não cabem na chapa de ${g.w}×${g.h} mm.`;
  if(nJunto) warn+=(warn?' ':'')+`${nJunto} peça(s) não couberam na mesma chapa do conjunto.`;
  if(gr.gapOk===false) warn+=(warn?' ':'')+'A folga medida ficou abaixo do espaço ou da margem pedidos. Confira antes de cortar.';
  const stage=$('#stage'),sig=(S.tab||'')+':'+gr.sheets.map(sh=>sh.placed.length).join(','),done=S.snap?'1':'';
  const play=stage.dataset.sheetSig!==sig||(done==='1'&&stage.dataset.sheetDone!=='1');
  stage.dataset.sheetSig=sig;stage.dataset.sheetDone=done;stage.classList.remove('sheets-in');stage.classList.toggle('manual',!!(S.manual&&S.snap));
  stage.innerHTML=(warn?`<div class="msg w" style="margin-bottom:8px">${esc(warn)}</div>`:'')+legendBar()+manualBar(gr)+gr.sheets.map((sh,si)=>{
    const u=sh.placed.reduce((s,p)=>s+p.it.A,0)/sheetArea(g)*100,rem=remnantOf(S.tab,sh);
    return`<div class="sheetbox" style="--i:${Math.min(si,8)}"><div class="hd"><b>Chapa ${si+1}</b><span>${esc(g.w)}×${esc(g.h)} mm</span><span>${sh.placed.length} ${sh.placed.length===1?'peça':'peças'}</span>${gr.ext&&gr.ext[si]!=null?`<span>usado ${esc(gr.ext[si])} mm</span>`:''}${rem?`<span>${esc(rem.text)}</span>`:''}<span class="bar"><i style="width:${Math.max(0,Math.min(100,u))}%"></i></span><b>${u.toFixed(1)}%</b></div><div class="cv">${sheetSVG(sh,g,false,si,rem)}</div></div>`}).join('');
  if(play){void stage.offsetWidth;stage.classList.add('sheets-in')}
  carryRedraw()}
/* si (só na tela): índice da chapa, para o encaixe manual achar a peça clicada */
function sheetSVG(sh,g,plain,si,rem){
  if(plain&&(S.snap&&S.snap.opt.common)&&sh.placed.some(q=>q.blk)){const cg=cutGeometry(sh),seg=(l,c)=>`<path d="M${l[0][0].toFixed(3)} ${(-l[0][1]).toFixed(3)}L${l[1][0].toFixed(3)} ${(-l[1][1]).toFixed(3)}" stroke="${c}" stroke-width=".5" fill="none"/>`;
    sh={placed:[]};var extra=cg.parts.map(p=>`<path d="${path(p.rings)}" fill="none" fill-rule="evenodd" stroke="#000" stroke-width=".5" vector-effect="non-scaling-stroke"/>`).join('')+cg.cut.map(l=>seg(l,'#000')).join('')+cg.common.map(l=>seg(l,'#00f')).join('')+lnSVG(cg.marks,'#000')}
  const man=si!=null,sel=man&&MAN.sel&&MAN.sel.key===S.tab&&MAN.sel.si===si?MAN.sel.pi:-1,c=MAN.carry,held=man&&c&&c.src==='sheet'&&c.key===S.tab&&c.from.si===si?c.from.pi:-1;
  const body=sh.placed.map((p,pi)=>{
    const col=partColor(p.it);
    return `<path${man?` class="pc${pi===sel?' sel':''}${p.fix?' fix':''}${pi===held?' held':''}" data-pi="${pi}"`:''} transform="translate(${p.x.toFixed(1)} ${(-p.y).toFixed(1)})" d="${path(p.rings)}" fill="${plain?'none':col}" fill-opacity=".82" fill-rule="evenodd" stroke="${plain?'#000':'#1a1c20cc'}" stroke-width="${plain?.5:1.2}" vector-effect="non-scaling-stroke"><title>${esc(p.it.name)}</title></path>${pi===held?'':lnSVG(marksOf(p),plain?'#000':'#1a1c20')}`;
  }).join('');
  if(g.shape){const sp=`<path d="${path([g.shape.outline,...(g.shape.holes||[])])}" fill="${plain?'#fff':'var(--sheet)'}" fill-rule="evenodd" stroke="${plain?'#000':'currentColor'}" stroke-opacity=".5" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
    return `<svg${man?` data-si="${si}"`:''} viewBox="-20 ${esc(-g.h-20)} ${esc(g.w+40)} ${esc(g.h+40)}" xmlns="http://www.w3.org/2000/svg">${sp}${body}${extra||''}${remSVG(rem,plain)}</svg>`}
  return `<svg${man?` data-si="${si}"`:''} viewBox="-20 ${esc(-g.h-20)} ${esc(g.w+40)} ${esc(g.h+40)}" xmlns="http://www.w3.org/2000/svg"><rect x="0" y="${esc(-g.h)}" width="${esc(g.w)}" height="${esc(g.h)}" fill="${plain?'#fff':'none'}" stroke="${plain?'#000':'currentColor'}" stroke-opacity=".5" stroke-width="2"/>${body}${extra||''}${remSVG(rem,plain)}</svg>`;
}
/* ---------- seccionar a sobra (cortes retos, como no Alphacam) ----------
   Depois da última peça, no sentido do encaixe, a chapa é cortada a `espaço` mm da peça mais avançada (corte reto).
   Em L, um degrau aproveita também a faixa livre acima das últimas peças. Sobra menor que a mínima não é cortada.
   As contas são feitas no "quadro do encaixe" (X avança no sentido do preenchimento a partir do canto de início)
   e voltam para a chapa real. shortcut: em chapa desenhada a linha atravessa a caixa da chapa, não para no contorno.
   Contorno (perfil): a linha desce em degraus a `espaço` mm das peças; a sobra informada é o maior retângulo livre.
   shortcut: os degraus seguem a caixa de cada peça, não o contorno real (peça curva deixa folga); offset real se pedirem. */
const remCfg=()=>{const r=S.store.settings.remnant||{};return{mode:['reto','L','perfil'].includes(r.mode)?r.mode:'',min:+r.min>0?+r.min:300}};
function remnantOf(key,sh){const c=remCfg(),g=S.groups[key];if(!c.mode||!sh||!sh.placed.length||!S.snap||!g)return null;
  const o=S.snap.opt,gap=+usedOf(key).gap||0,sx=o.start==='br'||o.start==='tr',sy=o.start==='tl'||o.start==='tr',rows=o.dir==='row';
  const FW=rows?g.h:g.w,FH=rows?g.w:g.h;
  const toF=(u,v)=>rows?[sy?g.h-v:v,sx?g.w-u:u]:[sx?g.w-u:u,sy?g.h-v:v];
  const back=([X,Y])=>rows?[sx?g.w-Y:Y,sy?g.h-X:X]:[sx?g.w-X:X,sy?g.h-Y:Y];
  const B=sh.placed.map(q=>{const a=toF(q.x,q.y),b=toF(q.x+q.w,q.y+q.h);return[Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[0],b[0]),Math.max(a[1],b[1])]});
  const xA=Math.max(...B.map(b=>b[2]))+gap,aOk=FW-xA>=c.min&&FH>=c.min,xEnd=aOk?xA:FW;
  const dims=(w,h)=>rows?{w:h,h:w}:{w,h},parts=[],cut=[],rF=[],descarte={cut:[],parts:[],text:'sobra menor que '+c.min+' mm: descarte'};
  const fin=labF=>{const txt=parts.map(p=>Math.round(p.w)+' × '+Math.round(p.h)+' mm').join(' + ');
    const rects=rF.map(([a,b,c,d])=>{const p=back([a,b]),q=back([c,d]);return[Math.min(p[0],q[0]),Math.min(p[1],q[1]),Math.max(p[0],q[0]),Math.max(p[1],q[1])]});
    return{cut:cut.map(l=>l.map(back)),parts,rects,text:'sobra '+txt,lab:back(labF)}};
  if(c.mode==='perfil'){
    // faixas de Y de cada peça (com o espaço) e, em cada trecho entre elas, o X mais avançado
    const ys=[...new Set([0,FH,...B.flatMap(b=>[b[1]-gap,b[3]+gap])].map(y=>Math.max(0,Math.min(FH,y))))].sort((a,b)=>a-b),iv=[];
    for(let i=0;i+1<ys.length;i++){const m=(ys[i]+ys[i+1])/2,x=Math.min(FW,Math.max(0,...B.filter(b=>b[1]-gap<m&&b[3]+gap>m).map(b=>b[2]+gap)));
      const l=iv[iv.length-1];if(l&&l.x===x)l.y1=ys[i+1];else iv.push({y0:ys[i],y1:ys[i+1],x})}
    const pts=iv.flatMap(v=>[[v.x,v.y0],[v.x,v.y1]]);let run=[];
    for(let i=0;i+1<pts.length;i++){const a=pts[i],b=pts[i+1];
      if(!run.length)run.push(a);run.push(b)}
    if(run.length>1)cut.push(run);
    let top=null;
    for(let i=0;i<iv.length;i++){let mx=0;for(let j=i;j<iv.length;j++){mx=Math.max(mx,iv[j].x);const w=FW-mx,h=iv[j].y1-iv[i].y0;
      if(w>=c.min&&h>=c.min&&(!top||w*h>top.w*top.h))top={x:mx,y0:iv[i].y0,y1:iv[j].y1,w,h}}}
    if(!cut.length||!top)return descarte;
    parts.push(dims(top.w,top.h));rF.push([top.x,top.y0,FW,top.y1]);return fin([(top.x+FW)/2,(top.y0+top.y1)/2])}
  let best=null;
  if(c.mode==='L')for(const xB of[0,...B.map(b=>b[2]+gap)]){if(xEnd-xB<c.min)continue;
    // peças a menos de `espaço` do corte vertical (ou além dele) ficam abaixo do degrau
    const near=B.filter(b=>b[2]+gap>xB+1e-9);if(!near.length)continue;const yB=Math.max(...near.map(b=>b[3]))+gap;
    if(FH-yB<c.min)continue;const ar=(xEnd-xB)*(FH-yB);if(!best||ar>best.ar)best={xB,yB,ar}}
  if(best){cut.push(aOk?[[best.xB,FH],[best.xB,best.yB],[xA,best.yB],[xA,0]]:[[best.xB,FH],[best.xB,best.yB],[FW,best.yB]]);
    if(aOk){parts.push(dims(FW-xA,FH));rF.push([xA,0,FW,FH])}parts.push(dims(xEnd-best.xB,FH-best.yB));rF.push([best.xB,best.yB,xEnd,FH])}
  else if(aOk){cut.push([[xA,0],[xA,FH]]);parts.push(dims(FW-xA,FH));rF.push([xA,0,FW,FH])}
  if(!cut.length)return descarte;
  // posição do rótulo: meio da sobra principal
  return fin(aOk?[(xA+FW)/2,FH/2]:[(best.xB+FW)/2,(best.yB+FH)/2])}
function remSVG(rem,plain){if(!rem||!rem.cut.length)return'';
  return rem.cut.map(l=>`<polyline points="${l.map(p=>p[0].toFixed(1)+','+(-p[1]).toFixed(1)).join(' ')}" fill="none" stroke="${plain?'#d00':'#ff6b6b'}" stroke-width="${plain?.5:2}" ${plain?'':'stroke-dasharray="10 6"'} vector-effect="non-scaling-stroke"/>`).join('')+
    (plain?'':`<text x="${rem.lab[0].toFixed(1)}" y="${(-rem.lab[1]).toFixed(1)}" text-anchor="middle" fill="#ff8b8b" font-size="${Math.max(10,Math.min(60,(rem.parts[0]?Math.min(rem.parts[0].w,rem.parts[0].h):100)/8))}">${esc(rem.text)}</text>`)}
function syncRem(){const c=remCfg();$('#remMode').value=c.mode;$('#remMin').value=c.min}
['remMode','remMin'].forEach(id=>$('#'+id).addEventListener('change',()=>{S.store.settings.remnant={mode:$('#remMode').value,min:Math.max(1,+$('#remMin').value||300)};S.pdf=null;render()}));
/* ---------- chapa desenhada ----------
   Modelos em settings.sheets: {id, name, outline:[[x,y]...], holes:[[[x,y]...]...]}, em mm, canto inferior
   esquerdo em (0, 0). A chapa do grupo leva uma cópia em S.groups[k].shape (o encaixe salvo fica completo). */
const sheetModels=()=>{const st=S.store.settings;if(!Array.isArray(st.sheets))st.sheets=[];return st.sheets};
const ringArea=r=>r.reduce((a,p,i)=>{const q=r[(i+1)%r.length];return a+p[0]*q[1]-q[0]*p[1]},0)/2;
/* área útil para o aproveitamento: o contorno desenhado menos os recortes */
const sheetArea=g=>g.shape?Math.abs(ringArea(g.shape.outline))-(g.shape.holes||[]).reduce((a,h)=>a+Math.abs(ringArea(h)),0):g.w*g.h;
const shapeOf=m=>{const xs=m.outline.map(p=>p[0]),ys=m.outline.map(p=>p[1]);return{w:Math.max(...xs),h:Math.max(...ys),shape:{id:m.id,name:m.name,outline:m.outline.map(p=>[+p[0],+p[1]]),holes:(m.holes||[]).map(r=>r.map(p=>[+p[0],+p[1]]))}}};
function gmCard(k){const m=gmOf(k),ro=m.locked?' readonly':'',p=m.preset;
  return `<div class="grp-gm-hd"><span>${p?(m.locked?'Espaço e margem do preset “'+esc(p.name)+'”':'Editado neste encaixe (preset: '+esc(+p.gap)+' / '+esc(+p.mar)+' mm)'):'Sem preset para este material: valores deste encaixe'}</span>${p?`<button type="button" data-gm-edit>${m.locked?'Editar':'Voltar ao preset'}</button>`:''}</div>
    <div class="row3 grp-gm"><label class="f">Espaço entre peças (mm)<input type="number" min="0" step="0.5" data-gm="gap" value="${esc(m.gap)}"${ro} aria-label="Espaço entre peças em ${esc(k)}"></label><label class="f">Margem da chapa (mm)<input type="number" min="0" step="1" data-gm="mar" value="${esc(m.mar)}"${ro} aria-label="Margem da chapa em ${esc(k)}"></label></div>`}
$('#groups').addEventListener('click',async e=>{const mb=e.target.closest('[data-gmin]');if(mb){const gc=mb.closest('.grp'),on=gc.classList.toggle('min');GOPEN[on?'delete':'add'](gc.dataset.k);mb.setAttribute('aria-expanded',!on);return}const ed=e.target.closest('[data-gm-edit]'),gc=ed&&ed.closest('.grp');
  if(gc){const k=gc.dataset.k,g=S.groups[k],m=gmOf(k);if(m.locked){g.edit=true;g.gap=m.gap;g.mar=m.mar}else{delete g.edit;delete g.gap;delete g.mar}
    S.res=null;S.snap=null;S.pdf=null;render();if(g.edit){const el=gc.isConnected?gc:document.querySelector(`#groups .grp[data-k="${CSS.escape(k)}"]`);const i=el&&el.querySelector('[data-gm="gap"]');if(i){i.focus();i.select()}}return}const b=e.target.closest('[data-sh-new],[data-sh-edit],[data-sh-imp],[data-sh-del]'),gr=b&&b.closest('.grp');if(!gr)return;
  const k=gr.dataset.k,g=S.groups[k];
  if(b.hasAttribute('data-sh-imp')){$('#shFile').dataset.k=k;$('#shFile').click();return}
  if(b.hasAttribute('data-sh-del')){const m=g&&g.shape&&sheetModels().find(x=>x.id===g.shape.id);if(!m)return;
    if(!await ask('Excluir o desenho “'+m.name+'”? As chapas que já usam este desenho continuam com ele até trocar.','Excluir',true))return;
    S.store.settings.sheets=sheetModels().filter(x=>x!==m);render();return}
  openSheetEditor(k,b.hasAttribute('data-sh-edit')&&g&&g.shape?g.shape.id:null)});
/* chapa no editor de peças em modo chapa: sem produto nem variantes; o esboço fica no modelo da chapa */
async function openSheetEditor(k,id,rings,name){let E;try{E=await ensureEditor()}catch(e){return toast(e.message,'bad')}
  const own=S.groups[k]&&S.groups[k].shape,m=id?sheetModels().find(x=>x.id===id)||(own&&own.id===id?own:null):null,g=S.groups[k]||{w:2750,h:1840};
  const sk=!rings&&m&&m.sketch,sid=m?m.id:nid('sh');let rev=0;
  const part={...makeParts(rings||(m?[m.outline,...(m.holes||[])]:[[[0,0],[g.w,0],[g.w,g.h],[0,g.h]]]),'chapa')[0],id:1,
    name:name||(m?m.name:'Chapa '+(sheetModels().length+1)),qty:1,mat:k,th:1,rot:'auto',mirror:false,...(sk?{sketch:m.sketch}:{})};
  part.sig=partSig(part);
  E.open({sheet:true,product:{name:'Chapa desenhada',params:sk&&m.params||[],parts:[part],rev},partId:1,calc:{makeParts,partSig},
    onSave:async({part:p,params})=>{const o=p.rings[0].map(q=>[+q[0],+q[1]]);
      const md={id:sid,name:part.name,outline:ringArea(o)<0?o.reverse():o,holes:p.rings.slice(1).map(r=>r.map(q=>[+q[0],+q[1]])),sketch:p.sketch,params:params||[]};
      const L=sheetModels(),i=L.findIndex(x=>x.id===sid);if(i>=0)L[i]=md;else L.push(md);
      S.groups[k]={...shapeOf(md),...keepGm(S.groups[k])};S.sheetMemory[k]=S.groups[k];S.res=null;S.snap=null;S.pdf=null;
      hist('sheet.save',{id:sid,name:md.name});render();return{rev:++rev}}}).catch(e=>toast(e.message,'bad'))}
$('#shFile').onchange=async e=>{const f=e.target.files[0],k=e.target.dataset.k;e.target.value='';if(!f)return;const row=await analyze(f);
  if(row.err||!row.parts.length)return toast('Não deu para ler o contorno: '+(row.err||'nenhum contorno fechado'),'bad');
  openSheetEditor(k,null,row.parts.reduce((a,b)=>b.A>a.A?b:a).rings,f.name.replace(/\.\w+$/,''))};
/* obstáculos da chapa desenhada (encaixe manual): fora do contorno e cada recorte; a distância deles é a margem da peça */
function shapeBodies(g){if(!g.shape)return[];const far=1000,mk=rings=>{const pts=[],segs=[],bb=[Infinity,Infinity,-Infinity,-Infinity];
    for(const r of rings)for(let i=0;i<r.length;i++){const a=r[i],b=r[(i+1)%r.length];pts.push(a);segs.push([a,b]);bb[0]=Math.min(bb[0],a[0]);bb[1]=Math.min(bb[1],a[1]);bb[2]=Math.max(bb[2],a[0]);bb[3]=Math.max(bb[3],a[1])}
    return{pts,segs,bb,gap:-1,mar:0}};
  return[mk([[[-far,-far],[g.w+far,-far],[g.w+far,g.h+far],[-far,g.h+far]],g.shape.outline]),...(g.shape.holes||[]).map(h=>mk([h]))]}
/* ---------- encaixe manual ----------
   Com "Ajuste manual" ligado: clicar pega a peça (ela segue o cursor), clicar de novo solta; arrastar também move.
   Na mão a peça gira e espelha, fica vermelha onde invade outra peça, o espaço ou a margem, e já aparece encostada
   na vizinha a exatamente o espaço, se estiver perto (ímã, Alt desliga); onde não cabe, pula para a posição livre mais próxima. Clicar na bandeja guarda a peça; da
   bandeja, clicar numa peça a pega. Delete tira da chapa, Ctrl+Z / Ctrl+Y desfazem e refazem.
   As contas são as mesmas da compactação do motor. */
const MAN={sel:null,undo:[],redo:[],carry:null,step:90};   // step: giro do R (graus); carry: peça na mão
const SNAP_MM=12;   // ímã: encosta na vizinha (ou na margem) que estiver até esta distância
const manGap=it=>ownMm(it.gap,usedOf(gk(it)).gap),manMar=it=>ownMm(it.mar,usedOf(gk(it)).mar);
function bodyOf(q){const pts=[],segs=[],bb=[Infinity,Infinity,-Infinity,-Infinity];
  for(const r of q.rings)for(let i=0;i<r.length;i++){const a=[r[i][0]+q.x,r[i][1]+q.y],b=[r[(i+1)%r.length][0]+q.x,r[(i+1)%r.length][1]+q.y];
    pts.push(a);segs.push([a,b]);bb[0]=Math.min(bb[0],a[0]);bb[1]=Math.min(bb[1],a[1]);bb[2]=Math.max(bb[2],a[0]);bb[3]=Math.max(bb[3],a[1])}
  return{pts,segs,bb,gap:manGap(q.it),mar:manMar(q.it),blk:q.blk||''}}
/* distância exigida entre duas peças: no mesmo bloco de corte comum, a do corte (0 ou o diâmetro da fresa) */
const needOf=(A,B)=>A.blk&&A.blk===B.blk?(S.snap&&S.snap.opt.common&&S.snap.opt.common.mode==='fresa'?+S.snap.opt.common.d||0:0):Math.max(A.gap,B.gap);
function segPt(p,a,b){const dx=b[0]-a[0],dy=b[1]-a[1],l2=dx*dx+dy*dy,t=l2>0?Math.max(0,Math.min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/l2)):0;return[a[0]+t*dx,a[1]+t*dy]}
function inBody(B,q){let c=false;for(const[a,b]of B.segs)if((a[1]>q[1])!==(b[1]>q[1])&&q[0]<a[0]+(q[1]-a[1])/(b[1]-a[1])*(b[0]-a[0]))c=!c;return c}
function crosses(a,b,c,d){const o=(p,q,r)=>(q[0]-p[0])*(r[1]-p[1])-(q[1]-p[1])*(r[0]-p[0]);return o(a,b,c)*o(a,b,d)<-1e-9&&o(c,d,a)*o(c,d,b)<-1e-9}
/* menor distância entre os contornos; -1 se um entra no outro */
function bodyGap(A,B,lim){
  if(A.bb[0]-lim>B.bb[2]||B.bb[0]-lim>A.bb[2]||A.bb[1]-lim>B.bb[3]||B.bb[1]-lim>A.bb[3])return Infinity;
  for(const[a,b]of A.segs)for(const[c,d]of B.segs)if(crosses(a,b,c,d))return -1;
  let dmin=Infinity;
  for(const[P,Q]of[[A,B],[B,A]]){let tested=false;
    for(const v of P.pts){let d=Infinity;for(const[s0,s1]of Q.segs){const c=segPt(v,s0,s1);d=Math.min(d,Math.hypot(v[0]-c[0],v[1]-c[1]))}
      dmin=Math.min(dmin,d);
      // sem cruzamento, os vértices fora da divisa estão todos dentro ou todos fora: basta testar um
      if(!tested&&d>1e-6){tested=true;if(inBody(Q,v))return -1}}}
  return dmin}
function marginOk(B,g){return B.bb[0]>=B.mar-0.01&&B.bb[1]>=B.mar-0.01&&B.bb[2]<=g.w-B.mar+0.01&&B.bb[3]<=g.h-B.mar+0.01}
/* a peça q cabe na chapa sh sem invadir as outras (skip = índice dela mesma) */
function fitsAt(sh,g,q,skip){const A=bodyOf(q);if(!marginOk(A,g))return false;
  return sh.placed.every((o,i)=>{if(i===skip)return true;const B=bodyOf(o),need=needOf(A,B);const d=bodyGap(A,B,need+0.02);return d>=need-0.01})
    &&shapeBodies(g).every(O=>bodyGap(A,O,A.mar+0.02)>=A.mar-0.01)}
/* quanto a peça anda na direção u até encostar (a `espaço` mm de outra peça ou na margem) */
function raySeg(p,u,a,b,g,o){const c=segPt(p,a,b),ex=p[0]-c[0],ey=p[1]-c[1],dist=Math.hypot(ex,ey);
  if(dist<g+1e-7){if(dist>1e-7)return u[0]*ex+u[1]*ey<-1e-9?0:Infinity;return inBody(o,[p[0]+1e-3*u[0],p[1]+1e-3*u[1]])?0:Infinity}
  let t=Infinity;
  for(const q of[a,b]){const dx=p[0]-q[0],dy=p[1]-q[1],bq=u[0]*dx+u[1]*dy,disc=bq*bq-(dx*dx+dy*dy-g*g);if(disc>=0){const r=-bq-Math.sqrt(disc);if(r>=0)t=Math.min(t,r)}}
  const dx=b[0]-a[0],dy=b[1]-a[1],l2=dx*dx+dy*dy;
  if(l2>1e-18){const l=Math.sqrt(l2),n=[-dy/l,dx/l],den=u[0]*n[0]+u[1]*n[1];
    if(Math.abs(den)>1e-12)for(const s of[g,-g]){const r=((a[0]-p[0])*n[0]+(a[1]-p[1])*n[1]+s)/den;
      if(r>=0){const lam=((p[0]+r*u[0]-a[0])*dx+(p[1]+r*u[1]-a[1])*dy)/l2;if(lam>=0&&lam<=1)t=Math.min(t,r)}}}
  return t}
function sweepPts(A,O,u,g,t){for(const p of A.pts)for(const[s0,s1]of O.segs){t=Math.min(t,raySeg(p,u,s0,s1,g,O));if(t<=0)return 0}return t}
function travel(sh,g,q,skip,u,lim){const A=bodyOf(q);
  let t=Math.min(lim,u[0]<0?A.bb[0]-A.mar:u[0]>0?g.w-A.mar-A.bb[2]:u[1]<0?A.bb[1]-A.mar:g.h-A.mar-A.bb[3]);
  sh.placed.forEach((o,i)=>{if(i===skip||t<=0)return;const B=bodyOf(o),need=needOf(A,B);
    const ex=[A.bb[0]-need+Math.min(0,u[0]*t),A.bb[1]-need+Math.min(0,u[1]*t),A.bb[2]+need+Math.max(0,u[0]*t),A.bb[3]+need+Math.max(0,u[1]*t)];
    if(B.bb[0]>ex[2]||B.bb[2]<ex[0]||B.bb[1]>ex[3]||B.bb[3]<ex[1])return;
    t=sweepPts(A,B,u,need,t);t=sweepPts(B,A,[-u[0],-u[1]],need,t)});
  for(const O of shapeBodies(g)){if(t<=0)break;t=sweepPts(A,O,u,A.mar,t);t=sweepPts(O,A,[-u[0],-u[1]],A.mar,t)}
  return Math.max(0,t-1e-6)}
/* ímã: em cada eixo, encosta no que estiver mais perto (até SNAP_MM) */
function magnet(sh,g,q,skip){const lim=SNAP_MM+1,near=t=>t<SNAP_MM;   // travel volta lim quando nada encosta até lá
  for(const ax of[0,1]){const lo=travel(sh,g,q,skip,ax?[0,-1]:[-1,0],lim),hi=travel(sh,g,q,skip,ax?[0,1]:[1,0],lim);
    const d=near(lo)&&(lo<=hi||!near(hi))?-lo:near(hi)?hi:0;if(ax)q.y+=d;else q.x+=d}}
/* onde não cabe, a peça pula para a posição livre mais próxima do cursor (até o maior lado dela + SNAP_MM):
   encostada, a `espaço` mm, na caixa de uma vizinha ou na margem. false = nada livre por perto (fica no cursor).
   shortcut: candidatas pelas caixas; reentrância de peça curva fica com Alt + ímã fino, busca em anel se pedirem. */
function nearestFit(sh,g,q,skip){const x0=q.x,y0=q.y;magnet(sh,g,q,skip);if(fitsAt(sh,g,q,skip))return true;
  const A=bodyOf({...q,x:x0,y:y0}),ox=A.bb[0]-x0,oy=A.bb[1]-y0,w=A.bb[2]-A.bb[0],h=A.bb[3]-A.bb[1],R=Math.max(w,h)+SNAP_MM;
  const xs=[x0,A.mar-ox,g.w-A.mar-w-ox],ys=[y0,A.mar-oy,g.h-A.mar-h-oy];
  sh.placed.forEach((o,i)=>{if(i===skip)return;const B=bodyOf(o);
    if(B.bb[0]>A.bb[2]+R||B.bb[2]<A.bb[0]-R||B.bb[1]>A.bb[3]+R||B.bb[3]<A.bb[1]-R)return;const n=needOf(A,B);
    xs.push(B.bb[2]+n-ox,B.bb[0]-n-w-ox);ys.push(B.bb[3]+n-oy,B.bb[1]-n-h-oy)});
  const C=[];for(const x of xs)for(const y of ys){const d=Math.hypot(x-x0,y-y0);if(d<=R)C.push([d,x,y])}
  C.sort((a,b)=>a[0]-b[0]);
  for(const[,x,y]of C){q.x=x;q.y=y;if(!fitsAt(sh,g,q,skip))continue;
    magnet(sh,g,q,skip);if(!fitsAt(sh,g,q,skip)){q.x=x;q.y=y}return true}
  q.x=x0;q.y=y0;return false}
/* folga medida de novo depois de mexer à mão */
function remeasure(key){const gr=S.res[key],g=S.groups[key];let gmin=Infinity,mmin=Infinity,ok=true;
  const O=shapeBodies(g);
  for(const sh of gr.sheets){const B=sh.placed.map(bodyOf);
    B.forEach((a,i)=>{const m=Math.min(a.bb[0],a.bb[1],g.w-a.bb[2],g.h-a.bb[3],...O.map(o=>{const d=bodyGap(a,o,a.mar+1);return d<0?0:d}));mmin=Math.min(mmin,m);ok=ok&&m>=a.mar-0.01;
      for(const b of B.slice(i+1)){const need=needOf(a,b),d=bodyGap(a,b,need+1);if(d===Infinity)continue;gmin=Math.min(gmin,Math.max(0,d));ok=ok&&d>=need-0.01}})}
  gr.gapMin=Number.isFinite(gmin)?Math.round(gmin*100)/100:null;gr.marMin=Number.isFinite(mmin)?Math.round(mmin*100)/100:null;gr.gapOk=ok;gr.ext=null}
function manPush(){MAN.undo.push(JSON.stringify(packNest()));if(MAN.undo.length>50)MAN.undo.shift();MAN.redo=[]}
function manDone(key,msg){remeasure(key);S.pdf=null;render();if(msg)toast(msg,'ok')}
function manRestore(from,to){if(!from.length||!S.res)return;to.push(JSON.stringify(packNest()));
  try{const R=unpackNest(JSON.parse(from.pop()));for(const k in R)S.res[k]=R[k]}catch(e){toast('Não foi possível desfazer.','bad');return}
  MAN.sel=null;MAN.carry=null;for(const k in S.res)remeasure(k);S.pdf=null;render()}
function placedOf(it,a,mi,x,y){const t=tf(it.rings,a,mi);return{it,rings:t.rings,w:t.w,h:t.h,x,y,a,mi}}
function toTray(key,si,pi){const gr=S.res[key],q=gr.sheets[si].placed.splice(pi,1)[0];gr.fail=gr.fail||[];gr.failWhy=gr.failWhy||gr.fail.map(()=>'tamanho');gr.fail.push(q.it);gr.failWhy.push('manual');MAN.sel=null}
/* nome, giro e espelho da peça na mão (ou da selecionada) */
function manInfo(gr){const q=manTarget();if(!q)return'<span class="man-none">Nenhuma peça selecionada</span>';
  const a=String(Math.round(q.a*10)/10).replace('.',',');
  return `<b title="${esc(q.it.name)}">${esc(q.it.name)}</b><span>${esc(a)}°${q.mi?' · espelhada':''}${q.fix?' · fixa':''}${MAN.carry?' · na mão':''}</span>`}
function manualBar(gr){if(!S.snap)return'';const c=MAN.carry,q=S.manual&&manTarget();
  const tray=(gr.fail||[]).map((it,i)=>`<button type="button" class="tray-it${c&&c.src==='tray'&&c.from.i===i?' on':''}" data-tray="${i}" title="${esc(it.name)}"${S.manual?'':' disabled'}><svg viewBox="-2 ${esc(-it.h-2)} ${esc(it.w+4)} ${esc(it.h+4)}" aria-hidden="true"><path d="${path(it.rings)}" fill="${partColor(it)}" fill-rule="evenodd"/></svg><span>${esc(it.name)}</span></button>`).join('');
  const hint=!S.manual?'':c?'<b>Clique</b> para soltar · <kbd>R</kbd> <kbd>Shift</kbd>+<kbd>R</kbd> ou a roda do mouse giram · roda apertada arrasta a vista · <kbd>M</kbd> espelha · <kbd>Esc</kbd> devolve · <kbd>Del</kbd> ou clique na bandeja guarda · encaixa na posição livre mais próxima · <kbd>Alt</kbd> solta livre'
    :'<b>Clique</b> numa peça para pegar e clique de novo para soltar (arrastar também funciona) · <kbd>R</kbd> gira · <kbd>M</kbd> espelha · <kbd>F</kbd> fixa · <kbd>Del</kbd> tira';
  const fixed=q&&q.fix,dis=b=>b?' disabled':'';
  const bar=`<div class="manbar"><label class="man-sw"><input type="checkbox" role="switch" id="manOn" ${S.manual?'checked':''}><span>Ajuste manual</span></label>
    ${S.manual?`<div class="man-grp man-piece"><span class="man-info" id="manInfo">${manInfo(gr)}</span>
      <button type="button" class="man-ic" id="manRotL"${dis(!q)} title="Girar no sentido anti-horário (Shift+R)" aria-label="Girar no sentido anti-horário">↺</button><button type="button" class="man-ic" id="manRotR"${dis(!q)} title="Girar no sentido horário (R)" aria-label="Girar no sentido horário">↻</button>
      <label class="man-step" title="Passo do giro: R gira para um lado, Shift+R para o outro"><span>passo</span><input type="number" id="manStep" min="0.5" max="359" step="0.5" value="${esc(MAN.step)}"><span>°</span></label>
      <button type="button" id="manMir"${dis(!q||!q.it.mirror)} title="${q&&!q.it.mirror?'Espelhamento não liberado para esta peça':'Espelhar (M)'}">⇋ Espelhar</button></div>
    <div class="man-grp"><button type="button" id="manFix"${dis(!q||(c&&c.src==='tray'))} title="Fixa a peça (tecla F): o reencaixe não mexe nela">${fixed?'Soltar':'Fixar'}</button><button type="button" id="manRenest"${dis(!gr.sheets.some(sh=>sh.placed.some(p=>p.fix)))} title="Encaixa de novo as peças não fixadas (e as da bandeja) em volta das fixas">Reencaixar o resto</button></div>
    <div class="man-grp"><button type="button" class="man-ic" id="manUndo"${dis(!MAN.undo.length)} title="Desfazer (Ctrl+Z)" aria-label="Desfazer">↶</button><button type="button" class="man-ic" id="manRedo"${dis(!MAN.redo.length)} title="Refazer (Ctrl+Y)" aria-label="Refazer">↷</button></div>
    <div class="man-hint${c?' on':''}">${hint}</div>`:''}</div>`;
  const showTray=tray||(c&&c.src==='sheet');
  return `<div class="man-dock${c?' carrying':''}">${bar}${showTray?`<div class="tray${c&&c.src==='sheet'?' drop':''}"><b>Bandeja</b><span>${!S.manual?'ligue o ajuste manual para colocar na chapa':c&&c.src==='sheet'?'clique aqui para guardar a peça':'clique numa peça para pegá-la'}</span>${tray?`<div class="tray-list">${tray}</div>`:''}</div>`:''}</div>`}
function svgPoint(svg,cx,cy){const m=svg.getScreenCTM();if(!m)return null;const p=new DOMPoint(cx,cy).matrixTransform(m.inverse());return[p.x,-p.y]}
$('#stage').addEventListener('change',e=>{if(e.target.id==='manStep'){const v=+e.target.value;if(v>0&&v<360)MAN.step=v;else e.target.value=MAN.step;return}
  if(e.target.id==='manOn'){S.manual=e.target.checked;MAN.sel=null;MAN.carry=null;renderCore()}});
$('#stage').addEventListener('click',e=>{if(e.target.closest('#manUndo'))manRestore(MAN.undo,MAN.redo);else if(e.target.closest('#manRedo'))manRestore(MAN.redo,MAN.undo);
  else if(e.target.closest('#manRotL'))turnSel(1);else if(e.target.closest('#manRotR'))turnSel(-1);else if(e.target.closest('#manMir'))mirrorSel();
  else if(e.target.closest('#manFix'))toggleFix();else if(e.target.closest('#manRenest'))renestRest().catch(x=>status(x.message,true))});
function toggleFix(){const s=MAN.sel;if(!s||s.key!==S.tab)return;const q=S.res[s.key].sheets[s.si].placed[s.pi];if(!q)return;manPush();q.fix=q.fix?0:1;renderCore()}
/* Reencaixa as peças soltas (não fixadas, e as da bandeja) em volta das fixadas, no motor do servidor. */
async function renestRest(){const key=S.tab,gr=S.res[key],g=S.groups[key];if(!gr||!S.snap)return;
  const pins=[],rest=[];gr.sheets.forEach((sh,si)=>sh.placed.forEach(q=>q.fix?pins.push({si,q}):rest.push(q.it)));rest.push(...(gr.fail||[]));
  if(!pins.length)return toast('Fixe ao menos uma peça (tecla F) antes de reencaixar.','bad');
  if(!rest.length)return toast('Todas as peças estão fixadas.','bad');
  if(!await ask('Encaixar de novo '+rest.length+' peça(s) em volta das '+pins.length+' fixada(s)? As fixadas não saem do lugar.','Reencaixar',false))return;
  const u=usedOf(key),o={...S.snap.opt,gap:u.gap,mar:u.mar,rules:currentRules()},byId={},items=rest.map(p=>{byId[p.id]=p;return{id:p.id,rings:o.fill===false?[p.rings[0]]:p.rings,area:p.A,mirror:p.mirror,rot:p.rot,gid:p.groupId||p.product||'',...(p.gap!=null?{gap:p.gap}:{}),...(p.mar!=null?{mar:p.mar}:{}),...(p.product?{prod:p.product,rank:p.rank||0}:{})}});
  for(const{q}of pins)byId[q.it.id]=q.it;
  const fixed=pins.map(({si,q})=>({sheet:si,gap:ownMm(q.it.gap,o.gap),rings:q.rings.map(r=>r.map(([x,y])=>[x+q.x,y+q.y])),place:{id:q.it.id,a:q.a,mi:q.mi?1:0,x:q.x,y:q.y,fix:1,...(q.blk?{blk:q.blk}:{})}}));
  const groups={[key]:{w:g.w,h:g.h,items,fixed,...(g.shape?{shape:{outline:g.shape.outline,holes:g.shape.holes||[]}}:{})}};
  const run=++NEST.run;NEST.busy=true;$('#go').disabled=true;
  try{$('#nmsg').className='msg';$('#nmsg').textContent='Reencaixando em volta das peças fixadas…';
    const R=await serverNest(o,run,{groups,byId});if(run!==NEST.run||!R||!R[key])return;
    manPush();S.res[key]=R[key];MAN.sel=null;MAN.carry=null;S.pdf=null;$('#nmsg').className='msg ok';$('#nmsg').textContent='Reencaixe pronto: as peças fixadas ficaram no lugar.';render();toast('Reencaixe pronto.','ok')}
  catch(e){if(run===NEST.run)status(e.message===OFF?'O reencaixe precisa do motor do servidor.':e.message,true)}
  finally{if(run===NEST.run){NEST.busy=false;$('#go').disabled=!S.parts.some(p=>p.on)}}}
/* peça na mão: clicar pega (ela segue o cursor), clicar de novo solta; arrastar e soltar também funciona.
   Na mão: R / Shift+R / Shift+roda giram, M espelha, Esc devolve, Delete leva para a bandeja.
   c.from: {si,pi} da chapa ou {i} da bandeja; c.last: último ponto do cursor sobre uma chapa; ox/oy: cursor menos a origem da peça. */
const DRAG_PX=4;
function carryStart(c,e,svg){MAN.carry={...c,down:true,justPicked:true,dragging:false,press:[e.clientX,e.clientY],ptr:{x:e.clientX,y:e.clientY,over:!!svg},last:svg?{si:+svg.dataset.si,cx:e.clientX,cy:e.clientY,alt:e.altKey}:null};renderCore()}
/* fora das chapas (e logo depois de pegar da bandeja) a peça na mão segue o cursor na escala da chapa */
function ghostDraw(){let el=$('#carryGhost');const c=MAN.carry;
  if(!c||c.ptr.over){if(el)el.style.display='none';return}
  if(!el){el=document.createElementNS('http://www.w3.org/2000/svg','svg');el.id='carryGhost';el.setAttribute('aria-hidden','true');document.body.appendChild(el)}
  const sv=$('#stage svg[data-si]'),vw=sv?+(sv.getAttribute('viewBox')||'').split(/\s+/)[2]:0,k=(vw?sv.getBoundingClientRect().width/vw:0)||0.15;   // px por mm
  el.setAttribute('viewBox',`0 ${-c.h} ${c.w} ${c.h}`);el.setAttribute('width',Math.max(8,c.w*k));el.setAttribute('height',Math.max(8,c.h*k));
  el.style.cssText=`display:block;left:${c.ptr.x-c.ox*k}px;top:${c.ptr.y-(c.h-c.oy)*k}px`;
  el.innerHTML=`<path d="${path(c.rings)}" fill="${partColor(c.it)}" fill-rule="evenodd" vector-effect="non-scaling-stroke"/>`}
/* painel flutuante enquanto há peça na mão: girar, espelhar, devolver, guardar */
/* a barra não fica na frente do cursor: sobe quando o ponteiro chega perto dela e desce quando ele chega perto de cima */
function hudSide(c){const h=$('#carryHud');if(!h)return;const r=h.getBoundingClientRect(),m=24,x=c.ptr.x,y=c.ptr.y,top=h.classList.contains('top');
  if(x<r.left-m||x>r.right+m)return;
  if(!top&&y>r.top-m)h.classList.add('top');else if(top&&y<r.bottom+m)h.classList.remove('top')}
function hudDraw(){let h=$('#carryHud');const c=MAN.carry;if(!c){if(h){h.hidden=true;h.classList.remove('top')}return}
  if(!h){h=document.createElement('div');h.id='carryHud';h.className='carry-hud';h.setAttribute('role','toolbar');h.setAttribute('aria-label','Peça na mão');document.body.appendChild(h);
    h.addEventListener('click',e=>{const b=e.target.closest('button[data-hud]');if(!b||!MAN.carry)return;const k=b.dataset.hud;
      if(k==='l')turnSel(1);else if(k==='r')turnSel(-1);else if(k==='m')mirrorSel();else if(k==='back')carryCancel();else if(k==='put')carryToTray()})}
  h.hidden=false;h.innerHTML=`<span class="man-info" id="hudInfo">${manInfo()}</span>
    <button type="button" class="man-ic" data-hud="l" title="Girar no sentido anti-horário (Shift+R)" aria-label="Girar no sentido anti-horário">↺</button><button type="button" class="man-ic" data-hud="r" title="Girar no sentido horário (R)" aria-label="Girar no sentido horário">↻</button>
    <button type="button" data-hud="m"${c.it.mirror?'':' disabled'} title="${c.it.mirror?'Espelhar (M)':'Espelhamento não liberado para esta peça'}">⇋ Espelhar</button>
    <button type="button" data-hud="back" title="Devolve a peça para onde estava (Esc)">Devolver</button>${c.src==='sheet'?'<button type="button" data-hud="put" title="Tira a peça da chapa (Delete)">Guardar na bandeja</button>':''}`}
function carryLive(c){const gr=S.res&&S.res[c.key];if(!S.manual||!gr||c.key!==S.tab)return false;
  if(c.src==='tray')return(gr.fail||[])[c.from.i]===c.it;const sh=gr.sheets[c.from.si];return!!(sh&&sh.placed[c.from.pi]&&sh.placed[c.from.pi].it===c.it)}
function carryCancel(){MAN.carry=null;renderCore()}
/* posição que a peça teria no ponto do cursor (já com o ímã) e se cabe ali */
function carryCompute(){const c=MAN.carry,l=c&&c.last;if(!l)return null;const svg=$(`#stage svg[data-si="${l.si}"]`),sh=S.res[c.key].sheets[l.si];if(!svg||!sh)return null;
  const p=svgPoint(svg,l.cx,l.cy);if(!p)return null;const g=S.groups[c.key],skip=c.src==='sheet'&&l.si===c.from.si?c.from.pi:-1;
  const q={it:c.it,rings:c.rings,w:c.w,h:c.h,x:p[0]-c.ox,y:p[1]-c.oy,a:c.a,mi:c.mi,...(c.fix?{fix:1}:{}),...(c.blk?{blk:c.blk}:{})};
  if(!l.alt)nearestFit(sh,g,q,skip);return{svg,si:l.si,q,ok:fitsAt(sh,g,q,skip)}}
function carryDraw(){const r=carryCompute();if(!r)return;
  document.querySelectorAll('#stage path.carry').forEach(x=>{if(x.parentNode!==r.svg)x.remove()});
  let el=r.svg.querySelector('path.carry');if(!el){el=document.createElementNS('http://www.w3.org/2000/svg','path');r.svg.appendChild(el)}
  el.setAttribute('class','carry'+(r.ok?'':' bad'));el.setAttribute('d',path(r.q.rings));el.setAttribute('fill',partColor(r.q.it));el.setAttribute('fill-rule','evenodd');
  el.setAttribute('vector-effect','non-scaling-stroke');el.setAttribute('transform',`translate(${r.q.x.toFixed(1)} ${(-r.q.y).toFixed(1)})`)}
/* depois de cada render: a peça na mão volta a ser desenhada (ou é largada, se o encaixe mudou por baixo dela) */
function carryRedraw(){const c=MAN.carry;if(c&&!carryLive(c))return carryCancel();if(c)carryDraw();ghostDraw();hudDraw()}
function carryTurn(a,mi){const c=MAN.carry,t=tf(c.it.rings,a,mi);c.ox+=(t.w-c.w)/2;c.oy+=(t.h-c.h)/2;   // gira em volta do centro
  Object.assign(c,{a,mi,rings:t.rings,w:t.w,h:t.h});carryDraw();ghostDraw();for(const id of['#manInfo','#hudInfo']){const i=$(id);if(i)i.innerHTML=manInfo()}}
function carryDrop(){const c=MAN.carry,r=carryCompute();if(!r)return;
  if(!r.ok)return toast('Não cabe ali: invade outra peça, o espaço ou a margem. Continua na mão.','bad');
  const key=c.key,gr=S.res[key],q=r.q;MAN.carry=null;
  if(c.src==='sheet'&&r.si===c.from.si){const o=gr.sheets[r.si].placed[c.from.pi];if(o.x===q.x&&o.y===q.y&&o.a===q.a&&!o.mi===!q.mi){renderCore();return}}
  manPush();
  if(c.src==='tray'){gr.fail.splice(c.from.i,1);if(gr.failWhy)gr.failWhy.splice(c.from.i,1);gr.sheets[r.si].placed.push(q)}
  else if(r.si===c.from.si)gr.sheets[r.si].placed[c.from.pi]=q;
  else{gr.sheets[c.from.si].placed.splice(c.from.pi,1);gr.sheets[r.si].placed.push(q)}
  MAN.sel={key,si:r.si,pi:gr.sheets[r.si].placed.indexOf(q)};manDone(key)}
function carryToTray(){const c=MAN.carry;if(c.src==='tray')return carryCancel();MAN.carry=null;manPush();toTray(c.key,c.from.si,c.from.pi);manDone(c.key,'Peça na bandeja.')}
$('#stage').addEventListener('pointerdown',e=>{if(!S.manual||!S.res)return;const c=MAN.carry,svg=e.target.closest('svg[data-si]'),tb=e.target.closest('[data-tray]');
  if(c){if(e.button===2){e.preventDefault();carryCancel();return}
    if(e.button===0&&(svg||e.target.closest('.tray'))){e.preventDefault();c.down=true;c.press=[e.clientX,e.clientY]}return}
  if(e.button!==0)return;const key=S.tab,gr=S.res[key];
  if(tb){const i=+tb.dataset.tray,it=(gr.fail||[])[i];if(!it)return;e.preventDefault();const t=tf(it.rings,0,0);
    carryStart({key,src:'tray',from:{i},it,a:0,mi:0,rings:t.rings,w:t.w,h:t.h,ox:t.w/2,oy:t.h/2},e,null);return}
  const el=e.target.closest('path.pc');
  if(!el||!svg){if(MAN.sel&&svg){MAN.sel=null;renderCore()}return}
  const si=+svg.dataset.si,pi=+el.dataset.pi,q=gr.sheets[si].placed[pi],p0=svgPoint(svg,e.clientX,e.clientY);if(!q||!p0)return;
  e.preventDefault();MAN.sel={key,si,pi};
  carryStart({key,src:'sheet',from:{si,pi},it:q.it,a:q.a,mi:q.mi?1:0,fix:q.fix?1:0,blk:q.blk||'',rings:q.rings,w:q.w,h:q.h,ox:p0[0]-q.x,oy:p0[1]-q.y},e,svg)});
$('#stage').addEventListener('contextmenu',e=>{if(MAN.carry)e.preventDefault()});
/* arrastando: perto da borda de cima ou de baixo, a área das chapas rola sozinha (chega até a última chapa) */
function stageScroller(){const m=$('.mid');return m&&m.scrollHeight>m.clientHeight+1&&/auto|scroll/.test(getComputedStyle(m).overflowY)?m:document.scrollingElement}
function edgeScroll(y){const sc=stageScroller();if(!sc)return;const r=sc===document.scrollingElement?{top:0,bottom:innerHeight}:sc.getBoundingClientRect(),z=80;
  const dy=y<r.top+z?y-(r.top+z):y>r.bottom-z?y-(r.bottom-z):0;if(dy)sc.scrollTop+=Math.round(dy*0.5)}
document.addEventListener('pointermove',e=>{const c=MAN.carry;if(!c)return;
  if(c.down&&!c.dragging&&Math.hypot(e.clientX-c.press[0],e.clientY-c.press[1])>DRAG_PX)c.dragging=true;
  if(c.dragging)edgeScroll(e.clientY);
  const svg=e.target.closest&&e.target.closest('#stage svg[data-si]');c.ptr={x:e.clientX,y:e.clientY,over:!!svg};
  if(svg)c.last={si:+svg.dataset.si,cx:e.clientX,cy:e.clientY,alt:e.altKey};
  else{c.last=null;document.querySelectorAll('#stage path.carry').forEach(x=>x.remove())}   // fora das chapas: só o fantasma no cursor
  hudSide(c);
  if(!c.raf)c.raf=requestAnimationFrame(()=>{c.raf=0;if(MAN.carry===c){carryDraw();ghostDraw()}})});
document.addEventListener('pointerup',e=>{const c=MAN.carry;if(!c||!c.down||e.button!==0)return;c.down=false;
  if(c.justPicked&&!c.dragging){c.justPicked=false;return}   // o clique que pegou a peça
  const dragged=c.dragging;c.justPicked=false;c.dragging=false;
  const svg=e.target.closest&&e.target.closest('#stage svg[data-si]');
  if(svg){c.last={si:+svg.dataset.si,cx:e.clientX,cy:e.clientY,alt:e.altKey};carryDrop();return}
  if(e.target.closest&&e.target.closest('#stage .tray'))carryToTray()});   // arrastou e soltou fora: continua na mão
/* a roda gira a peça na mão (Ctrl+roda continua sendo o zoom; sem peça na mão ela rola as chapas) */
let wheelAt=0;
$('#stage').addEventListener('wheel',e=>{if(!MAN.carry||e.ctrlKey)return;e.preventDefault();
  const d=e.deltaY||e.deltaX,now=Date.now();if(!d||now-wheelAt<120)return;wheelAt=now;turnSel(d>0?-1:1)},{passive:false});
/* botão do meio apertado e arrastado move a vista: rola a chapa ampliada e, no que ela não absorve, a lista (também com peça na mão) */
let PAN=null;
function panEnd(){PAN=null;$('#stage').classList.remove('panning')}
$('#stage').addEventListener('mousedown',e=>{if(e.button===1&&S.manual&&S.res)e.preventDefault()});   // tira o autoscroll do navegador
$('#stage').addEventListener('pointerdown',e=>{if(e.button!==1||!S.manual||!S.res)return;e.preventDefault();
  const cv=e.target.closest('.cv'),sc=stageScroller();
  PAN={x:e.clientX,y:e.clientY,cv,cl:cv?cv.scrollLeft:0,ct:cv?cv.scrollTop:0,sc,st:sc?sc.scrollTop:0};$('#stage').classList.add('panning')});
document.addEventListener('pointermove',e=>{if(!PAN)return;const dx=e.clientX-PAN.x,dy=e.clientY-PAN.y;
  if(PAN.cv){PAN.cv.scrollLeft=PAN.cl-dx;PAN.cv.scrollTop=PAN.ct-dy}
  if(PAN.sc)PAN.sc.scrollTop=PAN.st+(PAN.cv?PAN.ct-dy-PAN.cv.scrollTop:-dy)});
document.addEventListener('pointerup',e=>{if(PAN&&e.button===1)panEnd()});
document.addEventListener('pointercancel',panEnd);
/* teclado: R gira (passo do giro da peça), M espelha, Delete tira da chapa, Esc solta, Ctrl+Z/Y */
document.addEventListener('keydown',e=>{if(!S.manual||!S.res||mainEl.dataset.view==='produtos')return;const tg=e.target;if(tg&&(tg.isContentEditable||/^(INPUT|SELECT|TEXTAREA)$/.test(tg.tagName)))return;
  if((e.ctrlKey||e.metaKey)&&!e.altKey&&(e.key==='z'||e.key==='y'||e.key==='Z')){e.preventDefault();if(MAN.carry)MAN.carry=null;if(e.key==='y'||e.shiftKey)manRestore(MAN.redo,MAN.undo);else manRestore(MAN.undo,MAN.redo);return}
  const k=e.key.toLowerCase(),c=MAN.carry;
  if(c){if(k==='escape')carryCancel();else if(k==='delete'||k==='backspace')carryToTray();else if(k==='r')turnSel(e.shiftKey?1:-1);else if(k==='m')mirrorSel();
    else if(k==='f'&&c.src==='sheet'){MAN.carry=null;toggleFix()}else return;e.preventDefault();return}
  const s=MAN.sel;if(!s||s.key!==S.tab)return;const sh=S.res[s.key].sheets[s.si];if(!sh||!sh.placed[s.pi])return;
  if(k==='escape'){MAN.sel=null;renderCore();return}
  if(k==='delete'||k==='backspace'){e.preventDefault();manPush();toTray(s.key,s.si,s.pi);manDone(s.key,'Peça na bandeja.');return}
  if(k==='f'){e.preventDefault();toggleFix();return}
  if(k==='r'){e.preventDefault();turnSel(e.shiftKey?1:-1)   /* ângulo positivo = anti-horário (y para cima) */;return}
  if(k==='m'){e.preventDefault();mirrorSel()}});
/* a peça que R/M/botões mexem: a da mão, senão a selecionada */
function manTarget(){if(MAN.carry)return MAN.carry;const s=MAN.sel;if(!s||s.key!==S.tab||!S.res||!S.res[s.key])return null;const sh=S.res[s.key].sheets[s.si];return sh&&sh.placed[s.pi]||null}
/* Giro pelo passo escolhido (R, Shift+R, Shift+roda ou os botões), dentro do giro que a peça permite:
   fixa (veio) não gira; 0/180 só de 180 em 180; 90 e passos do encaixe só nos múltiplos; giro livre, qualquer grau. */
function turnSel(dir){const q=manTarget();if(!q)return;
  const st=Math.abs(+MAN.step)||90,mode=q.it.rot==='auto'?String(S.snap.opt.rot):q.it.rot,base=mode==='0'?0:mode==='180'?180:mode==='90'?90:mode==='free'||mode==='-1'?0:+mode;
  if(mode==='0')return toast('Giro travado nesta peça (veio).','bad');
  if(base>0&&Math.abs(st/base-Math.round(st/base))>1e-9)return toast('Esta peça só gira de '+base+' em '+base+'°. Use um passo múltiplo de '+base+'.','bad');
  setTurn(((q.a+dir*st)%360+360)%360,q.mi)}
function mirrorSel(){const q=manTarget();if(!q)return;if(!q.it.mirror)return toast('Espelhamento não liberado para esta peça.','bad');setTurn(q.a,q.mi?0:1)}
function setTurn(a,mi){if(MAN.carry)carryTurn(a,mi);else placeTurned(MAN.sel,a,mi)}
function placeTurned(s,a,mi){const key=s.key,g=S.groups[key],sh=S.res[key].sheets[s.si],q=sh.placed[s.pi],cx=q.x+q.w/2,cy=q.y+q.h/2,t0=tf(q.it.rings,a,mi);
  const nq={...placedOf(q.it,a,mi,cx-t0.w/2,cy-t0.h/2),...(q.fix?{fix:1}:{}),...(q.blk?{blk:q.blk}:{})};
  if(!fitsAt(sh,g,nq,s.pi))return toast('Girada ou espelhada ali, a peça invadiria a vizinha. Clique na peça para pegá-la e gire na mão.','bad');
  manPush();sh.placed[s.pi]=nq;manDone(key)}
document.addEventListener('input',e=>{const t=e.target,pe=t.closest('.part'),ge=t.closest('.grp');
  if(t.dataset.setF==='name'){const s=S.sets.find(x=>x.id===t.dataset.set);if(s)s.name=t.value;return}
  if(pe&&t.dataset.f){const p=S.parts[+pe.dataset.i],f=t.dataset.f;if(p.guest)return;
    if(f==='pick'){p.pick=t.checked;pe.classList.toggle('pick',p.pick);updateColorButtons();return}
    if(f==='groupId') return;
    p[f]=t.tagName==='SELECT'?t.value:t.type==='checkbox'?t.checked:t.type==='number'?(+t.value||(f==='th'?1:1)):t.value;if(f==='th')p.thSrc='manual';if(f==='mat')p.matSrc='manual';S.res=null;S.snap=null;S.pdf=null}
  if(ge&&t.dataset.gm){const g=S.groups[ge.dataset.k];if(gmOf(ge.dataset.k).locked)return;g[t.dataset.gm]=Math.max(0,+t.value||0);S.res=null;S.snap=null;S.pdf=null;return}
  if(ge&&t.dataset.g){const g=S.groups[ge.dataset.k];if(g.shape)return;g[t.dataset.g]=+t.value||1;S.sheetMemory[ge.dataset.k]={w:g.w,h:g.h};S.res=null;S.snap=null;S.pdf=null}});
document.addEventListener('change',e=>{
  const t=e.target;
  if(t.dataset.set){const s=S.sets.find(x=>x.id===t.dataset.set);if(!s)return;const f=t.dataset.setF;
    if(f==='name'){s.name=t.value;render();return}
    if(f==='count'){setCount(s.id,t.value);return}
    if(f==='color'){const c=hexColor(t.value,s.color).toLowerCase();if(S.sets.some(x=>x!==s&&String(x.color).toLowerCase()===c)){toast('Essa cor já é de outro modelo. Cada modelo tem a sua.','bad');render();return}s.color=c}
    if(f==='isolate') s.isolate=t.checked;
    if(f==='together') s.together=t.checked;
    if(f==='isolate'||f==='together'){S.res=null;S.snap=null;S.pdf=null;$('#nmsg').className='msg w';$('#nmsg').textContent='Regra alterada. Encaixe de novo para valer no cálculo.'}
    render();return}
  const pe=t.closest('.part');
  if(pe&&t.dataset.f==='groupId'){const p=S.parts[+pe.dataset.i];if(p.guest)return;moveToSet(p,t.value);if(rulesActive()){S.res=null;S.snap=null;S.pdf=null;$('#nmsg').className='msg w';$('#nmsg').textContent='Conjunto alterado. Encaixe de novo para a regra valer.'}render();return}
  const pr=t.closest('.grp');
  if(pr&&t.dataset.g){render();return}
  if(pr&&t.hasAttribute('data-preset')&&t.value.startsWith('p:')){const p=loadPresets().find(x=>x.id===t.value.slice(2));if(!p)return render();
    const k=pr.dataset.k;S.groups[k]={w:+p.w,h:+p.h,presetId:p.id};S.sheetMemory[k]=S.groups[k];presetParams(p);
    S.activePreset={id:p.id,name:p.name};S.presetId=p.id;S.res=null;S.snap=null;S.pdf=null;render();renderPresets();
    toast('Preset “'+p.name+'” aplicado: chapa '+(+p.w)+'×'+(+p.h)+' mm, espaço '+(+p.gap)+', margem '+(+p.mar)+'.','ok');return}
  if(pr&&t.hasAttribute('data-preset')&&t.value.startsWith('s:')){const m=sheetModels().find(x=>x.id===t.value.slice(2));if(!m)return render();
    const k=pr.dataset.k;S.groups[k]={...shapeOf(m),...keepGm(S.groups[k])};S.sheetMemory[k]=S.groups[k];S.res=null;S.snap=null;S.pdf=null;render();toast('Chapa desenhada “'+m.name+'” em '+k+'.','ok');return}
  if(pr&&t.hasAttribute('data-preset')&&!t.value&&S.groups[pr.dataset.k].shape){const g=S.groups[pr.dataset.k];S.groups[pr.dataset.k]={w:g.w,h:g.h,...keepGm(g)};S.sheetMemory[pr.dataset.k]=S.groups[pr.dataset.k];S.res=null;S.snap=null;S.pdf=null;render();return}
  if(pr&&t.hasAttribute('data-preset')&&t.value){const[w,hh]=t.value.split('x').map(Number);S.groups[pr.dataset.k]={w,h:hh,...keepGm(S.groups[pr.dataset.k])};S.sheetMemory[pr.dataset.k]={w,h:hh};S.res=null;S.snap=null;S.pdf=null;render();return}
  /* depois do Tab: o foco já está no próximo campo e renderCore o devolve no campo recriado */
  if(pe&&['mat','th','on','qty'].includes(t.dataset.f))setTimeout(render)});
$('#tabs').onclick=e=>{const k=e.target.dataset.t;if(k){S.tab=k;render()}};

/* ---------- relatório ---------- */
function nfmt(n,d){return Number(n).toLocaleString('pt-BR',{minimumFractionDigits:d,maximumFractionDigits:d})}
function m2txt(mm2){return nfmt(mm2/1e6,3)+' m²'}
function pctxt(v){return v==null?'não calculado':nfmt(v,1)+'%'}
function mmxt(n){if(!Number.isFinite(n))return '—';const r=Math.round(n);return Math.abs(n-r)<0.05?r.toLocaleString('pt-BR'):nfmt(n,1)}
function nearly(a,b){return Math.abs(a-b)<=Math.max(0.05,Math.abs(b)*1e-6)}
function jobName(){return ($('#job').value||S.file||'encaixe').trim()||'encaixe'}
function audit(){
  const issues=[],R=S.res,snap=S.snap;
  if(!R||!snap) return ['Não há encaixe calculado.'];
  for(const k of Object.keys(R)){
    const g=snap.groups[k],live=S.groups[k],gr=R[k];
    if(!g||!(g.w>0)||!(g.h>0)){issues.push('Chapa sem medida válida em '+k+'.');continue}
    if(!live||live.w!==g.w||live.h!==g.h) issues.push('A medida da chapa mudou depois do encaixe ('+k+').');
    const placed={},failed={};
    let occ=0,pcs=0;
    for(const sh of gr.sheets){
      let shOcc=0;
      for(const p of sh.placed){
        if(!p.it||!Number.isFinite(p.it.A)||p.it.A<0){issues.push('Área de peça inválida.');continue}
        if(gk(p.it)!==k) issues.push(p.it.name+' foi parar em chapa de outro material.');
        shOcc+=p.it.A;placed[p.it.id]=(placed[p.it.id]||0)+1;pcs++;
      }
      occ+=shOcc;
      if(shOcc-sheetArea(g)>0.05) issues.push('Área ocupada maior que a chapa em '+k+'.');
    }
    (gr.fail||[]).forEach(p=>{if(!p){issues.push('Falha de encaixe sem peça.');return}failed[p.id]=(failed[p.id]||0)+1});
    let req=0;
    for(const p of (groupsOf()[k]||[])){
      req+=p.qty;
      const got=(placed[p.id]||0)+(failed[p.id]||0);
      if(got!==p.qty) issues.push(p.name+': '+got+' peça(s) no resultado, quantidade pedida '+p.qty+'.');
    }
    if(pcs+(gr.fail||[]).length!==req) issues.push('A soma de peças encaixadas e de fora não fecha em '+k+'.');
    if(!nearly(used(gr),occ)) issues.push('Área ocupada divergente em '+k+'.');
    if((gr.failWhy||[]).length && gr.failWhy.length!==(gr.fail||[]).length) issues.push('Motivo da falha incompleto em '+k+'.');
  }
  return issues;
}
function reportModel(){
  const issues=audit();
  if(issues.length) throw Error('Relatório bloqueado. '+issues.slice(0,3).join(' '));
  const snap=S.snap,when=new Date(),fseq=sheetSeq();   // nome da chapa = nome do arquivo exportado
  const groups=[];
  let sheetN=0,sheetA=0,occA=0,reqN=0,placeN=0,failN=0;
  for(const k of Object.keys(S.res)){
    const gr=S.res[k],g=snap.groups[k],perSheet=sheetArea(g);
    const sheets=gr.sheets.map((sh,i)=>{
      const occ=sh.placed.reduce((s,p)=>s+p.it.A,0);
      const by={};
      for(const p of sh.placed){const id=p.it.id;if(!by[id])by[id]={id,name:p.it.name,n:0,color:partColor(p.it),w:p.it.w,h:p.it.h,holes:p.it.holes||0};by[id].n++}
      return {n:i+1,file:sheetFile(k,i,fseq),w:g.w,h:g.h,shape:g.shape||null,rem:remnantOf(k,sh),pcs:sh.placed.length,occ,area:perSheet,waste:perSheet-occ,util:perSheet?occ/perSheet*100:null,extent:gr.ext&&gr.ext[i]!=null?gr.ext[i]:null,counts:Object.values(by),raw:sh};
    });
    const occ=sheets.reduce((s,sh)=>s+sh.occ,0);
    const parts=(groupsOf()[k]||[]).map(p=>{
      const placed=sheets.reduce((s,sh)=>s+sh.counts.filter(c=>c.id===p.id).reduce((a,c)=>a+c.n,0),0);
      return {name:p.name,qty:p.qty,placed,w:p.w,h:p.h,area:p.A,holes:p.holes||0,group:p.groupId?setNameOf(p.groupId):'Sem conjunto',color:partColor(p)};
    });
    const placedSum=parts.reduce((s,p)=>s+p.placed,0);
    const gArea=sheets.length*perSheet;
    groups.push({key:k,w:g.w,h:g.h,sheets,parts,occ,sheetArea:gArea,waste:gArea-occ,util:gArea?occ/gArea*100:null,fail:failRows(gr),rawG:g});
    sheetN+=sheets.length;sheetA+=gArea;occA+=occ;reqN+=parts.reduce((s,p)=>s+p.qty,0);placeN+=placedSum;failN+=(gr.fail||[]).length;
    if(!nearly(placedSum,sheets.reduce((s,sh)=>s+sh.pcs,0))) throw Error('Relatório bloqueado. Contagem por chapa não fecha em '+k+'.');
  }
  if(!nearly(occA,groups.reduce((s,g)=>s+g.occ,0))) throw Error('Relatório bloqueado. A área ocupada não fecha.');
  const rules=snap.rules||{mix:true,isolate:[],together:[],forbid:[]};
  const legend=[];
  for(const s of S.sets){
    const parts=S.parts.filter(p=>p.on&&p.groupId===s.id);
    if(!parts.length) continue;
    legend.push({name:s.name,color:s.color,qty:parts.reduce((a,p)=>a+p.qty,0),names:parts.map(p=>p.name),rule:ruleOf(s.id,rules)});
  }
  const loose=S.parts.filter(p=>p.on&&!p.groupId);
  if(loose.length) legend.push({name:'Sem conjunto',color:'#8b93a1',qty:loose.reduce((a,p)=>a+p.qty,0),names:loose.map(p=>p.name),rule:rules.mix?'Pode compartilhar a chapa':'Chapas separadas dos conjuntos nomeados'});
  // relatório simples: produtos (cor, unidades, peças, chapas) e chapas na ordem de corte com a perda
  const seq=sheetSeq(),pl=plans().find(p=>p.id===(curProj()||{}).plan),byP=new Map(),order=[];
  for(const g of groups)for(const sh of g.sheets){const nn=seq.get(g.key+'|'+(sh.n-1)),names=new Set(),here=new Map();
    for(const q of sh.raw.placed){const pid=q.it.product||'',pn=pid?((prodIdx().find(x=>x.id===pid)||{}).name||String(q.it.name).split(' · ')[0]):'Sem produto';
      let r=byP.get(pid);if(!r){r={id:pid,name:pn,color:partColor(q.it),pcs:0,area:0,sheets:new Set(),rank:Number.isFinite(q.it.rank)?q.it.rank:1e9,units:pid&&pl?((pl.items||[]).find(x=>x.id===pid)||{}).qty||null:null};byP.set(pid,r)}
      r.pcs++;r.area+=q.it.A;r.sheets.add(nn);names.add(pn);
      const h=here.get(pid)||here.set(pid,{name:pn,color:r.color,pcs:0,rank:r.rank}).get(pid);h.pcs++}
    order.push({nn,file:sheetFile(g.key,sh.n-1,seq),key:g.key,w:sh.w,h:sh.h,shape:sh.shape,rem:sh.rem,area:sh.area,occ:sh.occ,waste:sh.waste,loss:sh.area?sh.waste/sh.area*100:null,products:[...names],legend:[...here.values()].sort((a,b)=>a.rank-b.rank),extent:sh.extent,pieces:sh.counts,raw:sh.raw,mar:snap.opt.mar})}
  order.sort((a,b)=>String(a.nn).localeCompare(String(b.nn)));order.forEach(o=>o.total=order.length);
  const products=[...byP.values()].sort((a,b)=>a.rank-b.rank||a.name.localeCompare(b.name,'pt-BR')).map(r=>({...r,sheets:[...r.sheets].sort()}));
  return {
    plan:pl?pl.name:'',order,products,
    pedido:pl?[pl.client&&['Cliente',pl.client],pl.op&&['OP',pl.op],pl.due&&['Entrega',dueTxt(pl.due)],pl.notes&&['Observações',pl.notes]].filter(Boolean):[],
    job:jobName(),when,whenLabel:when.toLocaleString('pt-BR',{dateStyle:'short',timeStyle:'medium'}),
    preset:snap.preset&&snap.preset.name?snap.preset.name:'',
    gapTxt:gmText(snap.groups,'gap'),marTxt:gmText(snap.groups,'mar'),engine:snap.engine,workers:snap.workers,iters:snap.iters||0,opt:snap.opt,askedCs:snap.askedCs,rotLabel:snap.rotLabel||'',
    rules,rulesText:rulesParagraph(rules),legend,groups,
    totals:{sheets:sheetN,sheetArea:sheetA,occ:occA,waste:sheetA-occA,util:sheetA?occA/sheetA*100:null,requested:reqN,placed:placeN,failed:failN}
  };
}
function failRows(gr){
  const rows=[];
  (gr.fail||[]).forEach((p,i)=>{
    const why=(gr.failWhy||[])[i]||'tamanho';
    const hit=rows.find(r=>r.name===p.name&&r.why===why);
    if(hit) hit.n++; else rows.push({name:p.name,why,n:1,color:partColor(p)});
  });
  return rows;
}
function ruleOf(id,rules){
  if((rules.together||[]).includes(id)) return 'Mesma chapa, sem misturar';
  if((rules.isolate||[]).includes(id)) return 'Chapas exclusivas';
  if(!rules.mix) return 'Chapas separadas dos outros conjuntos';
  const ban=(rules.forbid||[]).filter(p=>p[0]===id||p[1]===id);
  if(ban.length){const names=ban.map(p=>setNameOf(p[0]===id?p[1]:p[0]));return 'Não mistura com '+names.join(', ')}
  return 'Pode compartilhar a chapa';
}
function rulesParagraph(rules){
  const bits=[];
  bits.push(rules.mix?'Peças de cores diferentes puderam ocupar a mesma chapa.':'Conjuntos diferentes foram para chapas diferentes.');
  const nome=id=>setNameOf(id);
  if((rules.isolate||[]).length) bits.push('Chapas exclusivas: '+(rules.isolate.map(nome).join(', '))+'.');
  if((rules.together||[]).length) bits.push('Manter na mesma chapa: '+(rules.together.map(nome).join(', '))+'.');
  if((rules.forbid||[]).length) bits.push('Sem misturar: '+rules.forbid.map(p=>nome(p[0])+' × '+nome(p[1])).join('; ')+'.');
  if(rules.mix&&!(rules.isolate||[]).length&&!(rules.together||[]).length&&!(rules.forbid||[]).length) return 'Nenhuma regra de separação. A cor só identifica o conjunto.';
  return bits.join(' ');
}
function fingerprint(m){
  return JSON.stringify({pdfOpts:pdfOpts(),job:m.job,preset:m.preset,opt:m.opt,rules:m.rulesText,totals:m.totals,legend:m.legend,groups:m.groups.map(g=>({key:g.key,w:g.w,h:g.h,occ:g.occ,waste:g.waste,util:g.util,parts:g.parts,fail:g.fail,sheets:g.sheets.map(s=>({n:s.n,pcs:s.pcs,occ:s.occ,waste:s.waste,util:s.util,extent:s.extent,counts:s.counts}))}))});
}
function modelHtml(m){return mapHtml(m,true)}
/* Cota no canvas: linha com traços nas pontas e o valor no meio (em pé na vertical). */
function cota(ctx,x1,y1,x2,y2,txt,col){const v=Math.abs(x1-x2)<1e-6;ctx.save();ctx.strokeStyle=col;ctx.lineWidth=5;ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);
  for(const[x,y]of[[x1,y1],[x2,y2]]){if(v){ctx.moveTo(x-18,y);ctx.lineTo(x+18,y)}else{ctx.moveTo(x,y-18);ctx.lineTo(x,y+18)}}ctx.stroke();
  ctx.font='bold 48px sans-serif';ctx.textAlign='center';ctx.textBaseline='middle';ctx.translate((x1+x2)/2,(y1+y2)/2);if(v)ctx.rotate(-Math.PI/2);
  const w=ctx.measureText(txt).width+16;ctx.fillStyle='#fff';ctx.fillRect(-w/2,-28,w,56);ctx.fillStyle=col;ctx.fillText(txt,0,0);ctx.restore()}
/* Opções do desenho da chapa no relatório: peças só com contorno (economia de tinta) e a espessura dele, em px do canvas de 1200. */
const pdfOpts=()=>{const o=$('#pdfOutline');return{outline:!!(o&&o.checked),lw:+($('#pdfLw')||{}).value||5}};
function drawSheet(sh,g,mar,rem,dims,extent){
  const maxW=1200,pad=dims?100:36,sc=(maxW-pad*2)/g.w,H=Math.round(g.h*sc+pad*2),po=pdfOpts();
  const c=document.createElement('canvas');c.width=maxW;c.height=Math.max(180,H);
  const ctx=c.getContext('2d');
  ctx.fillStyle='#ffffff';ctx.fillRect(0,0,c.width,c.height);
  const X=x=>pad+x*sc,Y=y=>pad+(g.h-y)*sc;
  ctx.strokeStyle='#222';ctx.lineWidth=3;
  if(g.shape){ctx.beginPath();[g.shape.outline,...(g.shape.holes||[])].forEach(r=>{r.forEach((p,i)=>i?ctx.lineTo(X(p[0]),Y(p[1])):ctx.moveTo(X(p[0]),Y(p[1])));ctx.closePath()});ctx.stroke()}
  else ctx.strokeRect(X(0),Y(g.h),g.w*sc,g.h*sc);
  if(!g.shape&&mar>0&&g.w>2*mar&&g.h>2*mar){ctx.save();ctx.strokeStyle='#b7b1a6';ctx.setLineDash([5,4]);ctx.lineWidth=1;ctx.strokeRect(X(mar),Y(g.h-mar),(g.w-2*mar)*sc,(g.h-2*mar)*sc);ctx.restore()}
  for(const p of sh.placed){
    ctx.beginPath();
    p.rings.forEach(r=>{r.forEach((pt,i)=>{const x=X(p.x+pt[0]),y=Y(p.y+pt[1]);if(i===0)ctx.moveTo(x,y);else ctx.lineTo(x,y)});ctx.closePath()});
    const col=partColor(p.it);
    if(po.outline){ctx.strokeStyle=col;ctx.lineWidth=po.lw;ctx.lineJoin='round';ctx.stroke();ctx.lineJoin='miter'}
    else{ctx.fillStyle=col;ctx.fill('evenodd');ctx.strokeStyle='#1a1c20';ctx.lineWidth=1;ctx.stroke()}
  }
  if(rem&&rem.cut.length){ctx.save();ctx.strokeStyle='#d33';ctx.lineWidth=2;ctx.setLineDash([8,5]);
    for(const l of rem.cut){ctx.beginPath();l.forEach((p,k)=>k?ctx.lineTo(X(p[0]),Y(p[1])):ctx.moveTo(X(p[0]),Y(p[1])));ctx.stroke()}
    ctx.fillStyle='#b22';ctx.font='bold 14px sans-serif';ctx.textAlign='center';if(!dims)ctx.fillText(rem.text,X(rem.lab[0]),Y(rem.lab[1]));ctx.restore()}
  if(dims){cota(ctx,X(0),Y(g.h)-64,X(g.w),Y(g.h)-64,mmxt(g.w),'#12399a');cota(ctx,X(0)-64,Y(0),X(0)-64,Y(g.h),mmxt(g.h),'#12399a');
    for(const[x0,y0,x1,y1,col='#b71c1c']of(rem&&rem.rects)||[]){if((x1-x0)*sc>90)cota(ctx,X(x0),Y(y1)+44,X(x1),Y(y1)+44,mmxt(x1-x0),col);if((y1-y0)*sc>90)cota(ctx,X(x1)-44,Y(y0),X(x1)-44,Y(y1),mmxt(y1-y0),col)}
    if(extent!=null&&S.snap){const o=S.snap.opt,sx=o.start==='br'||o.start==='tr',sy=o.start==='tl'||o.start==='tr';
      if(o.dir==='row'){const yA=sy?g.h:0,yB=sy?g.h-extent:extent,xp=X(g.w)+64;cota(ctx,xp,Y(yA),xp,Y(yB),mmxt(extent),'#1b5e20')}
      else{const xA=sx?g.w:0,xB=sx?g.w-extent:extent,yp=Y(0)+64;cota(ctx,X(xA),yp,X(xB),yp,mmxt(extent),'#1b5e20')}}}
  return c;
}
const pdfSimple=()=>$('#pdfKind').value==='simple';
$('#pdfKind').onchange=$('#pdfPer').onchange=$('#pdfOutline').onchange=$('#pdfLw').onchange=()=>{$('#pdfLwBox').hidden=!$('#pdfOutline').checked;S.pdf=null;$('#pdfDl').disabled=true;$('#modalDl').disabled=true;if(!$('#modal').hidden)try{showModel(reportModel())}catch(e){status(e.message,true)}};
/* Prévia em folhas A4: zoom (ajustar à largura, 100%, 150%), página atual e navegação */
const PVW={z:'fit'};
function pvPage(){const b=$('#modalBody'),pgs=[...b.querySelectorAll('.pv-page')];if(!pgs.length)return;
  const top=b.getBoundingClientRect().top+b.clientHeight/3;let cur=0;pgs.forEach((p,i)=>{if(p.getBoundingClientRect().top<=top)cur=i});
  $('#pvPg').textContent='Página '+(cur+1)+' de '+pgs.length;$('#pvPrev').disabled=cur<=0;$('#pvNext').disabled=cur>=pgs.length-1;return cur}
function pvZoom(){const b=$('#modalBody'),el=$('#pvPages');if(!el)return;
  const z=PVW.z==='fit'?Math.min(1.6,Math.max(.3,(b.clientWidth-32)/595)):+PVW.z;el.style.setProperty('--pvz',String(Math.round(z*100)/100));
  document.querySelectorAll('#pvBar [data-z]').forEach(x=>x.setAttribute('aria-pressed',String(x.dataset.z===String(PVW.z))));pvPage()}
function pvGo(d){const pgs=[...$('#modalBody').querySelectorAll('.pv-page')],i=Math.max(0,Math.min(pgs.length-1,(pvPage()||0)+d));if(pgs[i]&&pgs[i].scrollIntoView)pgs[i].scrollIntoView({block:'start',behavior:'smooth'})}
$('#pvPrev').onclick=()=>pvGo(-1);$('#pvNext').onclick=()=>pvGo(1);
$('#pvBar').addEventListener('click',e=>{const b=e.target.closest('[data-z]');if(b){PVW.z=b.dataset.z;pvZoom()}});
$('#modalBody').addEventListener('scroll',pvPage,{passive:true});
window.addEventListener('resize',()=>{if(!$('#modal').hidden&&PVW.z==='fit')pvZoom()});
function showModel(m){const full=!pdfSimple(),b=$('#modalBody'),keep=b.scrollTop;b.innerHTML=full?modelHtml(m):simpleHtml(m);mountSimple(m);
  $('#pvOpt').textContent=pvOptTxt(m,full);pvZoom();b.scrollTop=keep}
function openPreview(){
  try{const m=reportModel();showModel(m);showModal('modal','#modalX')}
  catch(e){status(e.message,true)}
}
function generatePdf(){
  try{
    const m=reportModel();
    const simple=pdfSimple(),bytes=simple?simplePdf(m):modelPdf(m);
    S.pdf={bytes,name:safeName(m.plan||m.job)+(simple?'_relatorio_simples.pdf':'_relatorio.pdf'),fingerprint:fingerprint(m)};
    $('#pdfDl').disabled=false;$('#modalDl').disabled=false;
    if(!$('#modal').hidden)showModel(m);
    status('PDF gerado. Já pode baixar.',false);
  }catch(e){status(e.message,true)}
}
function downloadReady(){
  if(!S.pdf){status('Gere o PDF antes de baixar.',true);return}
  let now;
  try{now=fingerprint(reportModel())}catch(e){status(e.message,true);return}
  if(now!==S.pdf.fingerprint){status('Os dados mudaram depois da geração. Gere o PDF de novo.',true);S.pdf=null;$('#pdfDl').disabled=true;$('#modalDl').disabled=true;return}
  dl(S.pdf.name,S.pdf.bytes,'application/pdf');
}
// relatório também é saída do encaixe: produto alterado depois do envio bloqueia (staleBlock)
const notStale=f=>async()=>{if(!await staleBlock())f()};
$('#pdfPrev').onclick=notStale(openPreview);
$('#pdfGo').onclick=notStale(generatePdf);
$('#pdfDl').onclick=notStale(downloadReady);
$('#modalPdf').onclick=notStale(generatePdf);
$('#modalDl').onclick=downloadReady;
$('#modalX').onclick=()=>hideModal('modal');
$('#modal').onclick=e=>{if(e.target.id==='modal')hideModal('modal')};
$('#ask').onclick=e=>{if(e.target.id==='ask'&&$('#askNo').onclick)$('#askNo').click()};
document.addEventListener('keydown',e=>{if(e.key!=='Tab')return;const m=document.querySelector('#ask:not([hidden])')||[...document.querySelectorAll('.modal:not([hidden])')].pop();if(!m)return;
  const f=[...m.querySelectorAll('button,[href],input,select,textarea,[tabindex]:not([tabindex="-1"])')].filter(x=>!x.disabled&&x.offsetParent);if(!f.length)return;
  const a=f[0],z=f[f.length-1],el=document.activeElement;
  if(!m.contains(el)){e.preventDefault();a.focus()}else if(e.shiftKey&&el===a){e.preventDefault();z.focus()}else if(!e.shiftKey&&el===z){e.preventDefault();a.focus()}});
document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;if(!$('#ask').hidden&&$('#askNo').onclick){$('#askNo').click();return}
  if(!$('#sepModal').hidden){if(SEP&&SEP.sel.size){SEP.sel.clear();sepPaint()}else sepFechar(false);return}
  if(!$('#impModal').hidden){$('#impNo').click();return}hideModal('modal')});

/* ---------- PDF ---------- */
const PW=595,PH=842,ML=40,MT=74,MB=44,CW=PW-80;
function pdfStr(s){
  let o='(';
  for(const ch of String(s)){
    let c=ch.codePointAt(0);
    if(c>255){const map={'€':0x80,'–':0x96,'—':0x97,'‘':0x91,'’':0x92,'“':0x93,'”':0x94,'…':0x85,'•':0x95};c=map[ch]||63}
    if(c===40||c===41||c===92) o+='\\'+String.fromCharCode(c);
    else if(c<32||c>126) o+='\\'+c.toString(8).padStart(3,'0');
    else o+=String.fromCharCode(c);
  }
  return o+')';
}
function latin1(s){const u=new Uint8Array(s.length);for(let i=0;i<s.length;i++)u[i]=s.charCodeAt(i)&255;return u}
function T(x,y,text,size,font){return `BT /${font} ${size} Tf 1 0 0 1 ${x.toFixed(2)} ${y.toFixed(2)} Tm ${pdfStr(text)} Tj ET\n`}
function clipText(text,width,size){const max=Math.max(1,Math.floor((width-4)/(size*0.5)));text=String(text);return text.length>max?text.slice(0,max-3)+'...':text}
function wrapText(text,size,maxW){const max=Math.max(8,Math.floor(maxW/(size*0.5)));const words=String(text).split(/\s+/),lines=[];let cur='';for(const w of words){const t=cur?cur+' '+w:w;if(t.length>max&&cur){lines.push(cur);cur=w}else cur=t}if(cur)lines.push(cur);return lines.length?lines:['']}
function hexRgb(hex){const n=parseInt(String(hex).slice(1),16)||0;return[(n>>16)/255,((n>>8)&255)/255,(n&255)/255]}
function buildPdf(pageContents,images,box=[595,842]){
  const nImg=images.length,nPages=pageContents.length,firstImg=5,firstPage=5+nImg,pageNums=[];
  for(let i=0;i<nPages;i++) pageNums.push(firstPage+i*2);
  const chunks=[];let off=0;const offsets=[0];
  function add(data){const b=typeof data==='string'?latin1(data):data;chunks.push(b);off+=b.length}
  function addObj(n,parts){offsets[n]=off;add(n+' 0 obj\n');for(const p of parts)add(p);add('\nendobj\n')}
  add('%PDF-1.4\n');
  addObj(1,['<< /Type /Catalog /Pages 2 0 R >>']);
  addObj(2,['<< /Type /Pages /Count '+nPages+' /Kids ['+pageNums.map(n=>n+' 0 R').join(' ')+'] >>']);
  addObj(3,['<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>']);
  addObj(4,['<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>']);
  images.forEach((im,i)=>{const header=`<< /Type /XObject /Subtype /Image /Width ${im.w} /Height ${im.h} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${im.data.length} >>\nstream\n`;addObj(firstImg+i,[header,im.data,'\nendstream'])});
  pageContents.forEach((content,i)=>{
    const pn=pageNums[i],cn=pn+1,cb=latin1(content);
    const xobj=images.map((im,k)=>'/Im'+k+' '+(firstImg+k)+' 0 R').join(' ');
    addObj(pn,['<< /Type /Page /Parent 2 0 R /MediaBox [0 0 '+box[0]+' '+box[1]+'] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> /XObject << '+xobj+' >> >> /Contents '+cn+' 0 R >>']);
    addObj(cn,['<< /Length '+cb.length+' >>\nstream\n',cb,'\nendstream']);
  });
  const start=off,count=firstPage+nPages*2;
  let xref='xref\n0 '+count+'\n0000000000 65535 f \n';
  for(let i=1;i<count;i++){if(offsets[i]==null)throw Error('PDF incompleto');xref+=String(offsets[i]).padStart(10,'0')+' 00000 n \n'}
  xref+='trailer\n<< /Size '+count+' /Root 1 0 R >>\nstartxref\n'+start+'\n%%EOF';
  add(xref);
  const out=new Uint8Array(off);let p=0;for(const c of chunks){out.set(c,p);p+=c.length}
  return out;
}
function paintPages(blocks,images,whenLabel){
  const pages=[];let cur=[],y=PH-MT;
  function flush(){if(cur.length)pages.push(cur);cur=[];y=PH-MT}
  for(const b of blocks){if(y-b.h<MB)flush();cur.push(b.draw(y));y-=b.h}
  flush();
  if(!pages.length)pages.push(['']);
  const streams=pages.map((chunks,i)=>{
    const head='0.886 0.416 0.102 RG 1.3 w 40 814 m 555 814 l S\n0.886 0.416 0.102 rg\n'+T(40,822,'ENCAIXE / CHAPA',8,'F2')+'0.25 0.23 0.2 rg\n'+T(330,822,'Relatório de encaixe',8,'F1');
    const foot='0.75 0.72 0.66 RG 0.4 w 40 32 m 555 32 l S\n0.35 0.33 0.3 rg\n'+T(40,18,whenLabel,8,'F1')+T(430,18,'Página '+(i+1)+' de '+pages.length,8,'F1');
    return head+chunks.join('')+foot;
  });
  return buildPdf(streams,images);
}
function modelPdf(m){return mapPdf(m,true)}

/* ---------- exportação ---------- */
function dl(name,data,type){const blob=data instanceof Blob?data:new Blob([data],{type});const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)}
/* Corte comum na exportação: dentro de cada bloco, lados paralelos a `d` mm (0 no laser/faca, o diâmetro da
   fresa) viram uma linha só: o próprio lado no laser, a linha do centro na fresa (camada CORTE_COMUM, fresa
   sem compensação). O que sobra dos lados sai como segmentos soltos; peças fora de bloco saem fechadas. */
function cutGeometry(sh){const cc=(S.snap&&S.snap.opt.common)||{},parts=[],segs=[],cut=[],common=[],marks=[];
  for(const q of sh.placed){marks.push(...marksOf(q));const R=q.rings.map(r=>r.map(([x,y])=>[x+q.x,y+q.y]));if(!q.blk||!cc.mode){parts.push({q,rings:R});continue}
    for(const r of R)for(let i=0;i<r.length;i++){const a=r[i],b=r[(i+1)%r.length],L=Math.hypot(b[0]-a[0],b[1]-a[1]);if(L>1e-6)segs.push({a,b,L,u:[(b[0]-a[0])/L,(b[1]-a[1])/L],q,iv:[]})}}
  const D=cc.mode==='fresa'?(+cc.d||0):0,tol=0.02;
  for(let i=0;i<segs.length;i++)for(let j=i+1;j<segs.length;j++){const s=segs[i],t=segs[j];if(s.q===t.q||s.q.blk!==t.q.blk)continue;
    if(Math.max(s.a[0],s.b[0])+D+tol<Math.min(t.a[0],t.b[0])||Math.max(t.a[0],t.b[0])+D+tol<Math.min(s.a[0],s.b[0])||Math.max(s.a[1],s.b[1])+D+tol<Math.min(t.a[1],t.b[1])||Math.max(t.a[1],t.b[1])+D+tol<Math.min(s.a[1],s.b[1]))continue;
    if(Math.abs(s.u[0]*t.u[1]-s.u[1]*t.u[0])>1e-6)continue;   // não paralelos
    const side=(t.a[0]-s.a[0])*s.u[1]-(t.a[1]-s.a[1])*s.u[0];if(Math.abs(Math.abs(side)-D)>tol)continue;
    const pa=(t.a[0]-s.a[0])*s.u[0]+(t.a[1]-s.a[1])*s.u[1],pb=(t.b[0]-s.a[0])*s.u[0]+(t.b[1]-s.a[1])*s.u[1],lo=Math.max(0,Math.min(pa,pb)),hi=Math.min(s.L,Math.max(pa,pb));
    if(hi-lo<0.05)continue;
    const P=k=>[s.a[0]+s.u[0]*k,s.a[1]+s.u[1]*k],p0=P(lo),p1=P(hi),tp=p=>(p[0]-t.a[0])*t.u[0]+(p[1]-t.a[1])*t.u[1];
    s.iv.push([lo,hi]);t.iv.push([Math.min(tp(p0),tp(p1)),Math.max(tp(p0),tp(p1))]);
    // linha do centro: metade do caminho até o lado vizinho (no laser, o próprio lado)
    const n=[s.u[1]*Math.sign(side),-s.u[0]*Math.sign(side)],h=D/2;
    (D>0?common:cut).push([[p0[0]+n[0]*h,p0[1]+n[1]*h],[p1[0]+n[0]*h,p1[1]+n[1]*h]])}
  for(const s of segs){const iv=s.iv.sort((x,y)=>x[0]-y[0]);let at=0;
    for(const[lo,hi]of iv){if(lo-at>0.01)cut.push([[s.a[0]+s.u[0]*at,s.a[1]+s.u[1]*at],[s.a[0]+s.u[0]*lo,s.a[1]+s.u[1]*lo]]);at=Math.max(at,hi)}
    if(s.L-at>0.01)cut.push([[s.a[0]+s.u[0]*at,s.a[1]+s.u[1]*at],s.b])}
  return{parts,cut:mergeLines(cut),common:mergeLines(common),marks}}
/* junta pedaços colineares que se tocam ou se sobrepõem (contorno importado em muitos pontos, lado repetido) */
function mergeLines(L){
  // cada pedaço vira (ângulo, distância da reta à origem); retas quase iguais (2e-4 rad, 0,03 mm) são a mesma
  const S_=[];
  for(const[a,b]of L){let ux=b[0]-a[0],uy=b[1]-a[1];const n=Math.hypot(ux,uy);if(n<1e-9)continue;ux/=n;uy/=n;
    let ang=Math.atan2(uy,ux);if(ang<=-Math.PI/2+2e-4||ang>Math.PI/2+2e-4){ux=-ux;uy=-uy;ang=Math.atan2(uy,ux)}
    S_.push({a,b,ux,uy,ang,off:a[0]*uy-a[1]*ux})}
  S_.sort((p,q)=>p.ang-q.ang||p.off-q.off);
  const groups=[];
  for(const s of S_){const g=groups.find(g=>Math.abs(g.ang-s.ang)<2e-4&&Math.abs(g.off-s.off)<0.03);
    if(g)g.m.push(s);else groups.push({ang:s.ang,off:s.off,ux:s.ux,uy:s.uy,o:s.a,m:[s]})}
  const out=[];
  for(const g of groups){const t=p=>(p[0]-g.o[0])*g.ux+(p[1]-g.o[1])*g.uy;g.iv=g.m.map(s=>{const ta=t(s.a),tb=t(s.b);return[Math.min(ta,tb),Math.max(ta,tb)]});g.iv.sort((x,y)=>x[0]-y[0]);let cur=null;const P=k=>[g.o[0]+g.ux*k,g.o[1]+g.uy*k];
    for(const iv of g.iv){if(cur&&iv[0]<=cur[1]+0.01)cur[1]=Math.max(cur[1],iv[1]);else{if(cur)out.push([P(cur[0]),P(cur[1])]);cur=[...iv]}}
    if(cur)out.push([P(cur[0]),P(cur[1])])}
  return out}
function dxfSheets(list){let o='0\nSECTION\n2\nENTITIES\n';
  const ln=([a,b],layer,oy)=>{o+=`0\nLINE\n8\n${layer}\n10\n${a[0].toFixed(4)}\n20\n${(a[1]+oy).toFixed(4)}\n11\n${b[0].toFixed(4)}\n21\n${(b[1]+oy).toFixed(4)}\n`};
  const pl=(pts,layer,open)=>{o+=`0\nPOLYLINE\n8\n${layer}\n66\n1\n70\n${open?0:1}\n`;pts.forEach(([x,y])=>o+=`0\nVERTEX\n8\n${layer}\n10\n${x.toFixed(4)}\n20\n${y.toFixed(4)}\n`);o+='0\nSEQEND\n8\n'+layer+'\n'};
  let oy=0;for(const{sh,g,rem}of list){if(rem)rem.cut.forEach(l=>pl(l.map(([x,y])=>[x,y+oy]),'CORTE_SOBRA',true));if(g.shape)[g.shape.outline,...(g.shape.holes||[])].forEach(r=>pl(r.map(([x,y])=>[x,y+oy]),'CHAPA'));else pl([[0,oy],[g.w,oy],[g.w,oy+g.h],[0,oy+g.h]],'CHAPA');
    const cg=cutGeometry(sh);for(const p of cg.parts)for(const r of p.rings)pl(r.map(([x,y])=>[x,y+oy]),'CORTE');
    cg.marks.forEach(l=>pl(l.map(([x,y])=>[x,y+oy]),'PIQUE',true));   // piques: referência no Aspire, camada própria
    cg.cut.forEach(l=>ln(l,'CORTE',oy));cg.common.forEach(l=>ln(l,'CORTE_COMUM',oy));oy+=g.h+200}
  return o+'0\nENDSEC\n0\nEOF\n'}
const cur=()=>{const gr=S.res[S.tab],g=S.groups[S.tab];return gr.sheets.map(sh=>({sh,g}))};
/* Nome padrão de exportação: NN-<espessura>MM-<material>-<planejamento>. NN é a ordem de corte entre todas as chapas
   do encaixe: primeiro as chapas com o produto que vem antes no planejamento (menor posição na lista). */
function sheetSeq(){const L=[],keys=Object.keys(S.res||{});
  keys.forEach((k,gi)=>S.res[k].sheets.forEach((sh,i)=>L.push({k,i,gi,r:Math.min(1e9,...sh.placed.map(q=>Number.isFinite(q.it.rank)?q.it.rank:1e9))})));
  L.sort((a,b)=>a.r-b.r||a.gi-b.gi||a.i-b.i);
  const w=Math.max(2,String(L.length).length);return new Map(L.map((x,n)=>[x.k+'|'+x.i,String(n+1).padStart(w,'0')]))}
const planLabel=()=>{const m=curProj()||{};return plain(String(m.plan&&m.product||'ENCAIXE').trim()||'ENCAIXE')};   // sem planejamento enviado: ENCAIXE
function sheetTag(k){const[mat,thTxt]=String(k).split(' · '),th=String(thTxt||'').replace(/\s*mm$/,'').replace(',','.');
  return th+'MM-'+(plain(String(mat||'').trim())||'Material')}
function sheetFile(k,i,seq){return safeName((seq||sheetSeq()).get(k+'|'+i)+'-'+sheetTag(k)+'-'+planLabel())}
const safeName=s=>String(s||'encaixe').normalize('NFD').replace(/[̀-ͯ]/g,'').replace(/[^\w.-]+/g,'_').replace(/^_+|_+$/g,'')||'encaixe';
const nm=()=>safeName((($('#job').value||S.file)||'pecas')+'_'+S.tab);
/* Exportação igual em todos os formatos: chapa por chapa ou todas em um arquivo (chapas empilhadas, 200 mm entre elas),
   na aba aberta ou em todas as espessuras. */
const xKeys=()=>$('#xScope').checked?Object.keys(S.res||{}):[S.tab];
/* Chapas marcadas para exportar (S.xOff guarda as desmarcadas). O nome mantém o NN da ordem de corte. */
const xIdx=key=>S.res[key].sheets.map((_,i)=>i).filter(i=>!S.xOff.has(key+'|'+i)&&S.res[key].sheets[i].placed.length);   // chapa esvaziada à mão não sai
function renderXSheets(){const box=$('#xSheets');if(!S.res||!S.tab||!S.res[S.tab]){box.innerHTML='';return}
  const q=sheetSeq();
  box.innerHTML=xKeys().filter(k=>S.res[k]).map(k=>{const g=S.groups[k],L=S.res[k].sheets,on=xIdx(k).length;
    return `<div class="xsh-grp"><div class="xsh-hd"><b>${esc(k)}</b><span>${esc(on)} de ${esc(L.length)}</span><span class="xsh-act"><button type="button" data-xall="${esc(k)}">Todas</button><button type="button" data-xnone="${esc(k)}">Nenhuma</button></span></div>
      <div class="xsh-list">${L.map((sh,i)=>{const u=sh.placed.reduce((s,p)=>s+p.it.A,0)/sheetArea(g)*100;
        return `<label class="f chk xsh"><input type="checkbox" data-xs="${esc(k+'|'+i)}" ${S.xOff.has(k+'|'+i)?'':'checked'}><span><b>${esc(sheetFile(k,i,q))}</b> · ${esc(sh.placed.length)} peça(s) · ${esc(u.toFixed(1))}%</span></label>`}).join('')}</div></div>`}).join('')}
$('#xSheets').addEventListener('change',e=>{const t=e.target.closest('[data-xs]');if(!t)return;if(t.checked)S.xOff.delete(t.dataset.xs);else S.xOff.add(t.dataset.xs);renderXSheets()});
$('#xSheets').addEventListener('click',e=>{const a=e.target.closest('[data-xall]'),z=e.target.closest('[data-xnone]'),k=(a||z)&&(a||z).getAttribute(a?'data-xall':'data-xnone');if(!k||!S.res[k])return;
  S.res[k].sheets.forEach((_,i)=>{if(a)S.xOff.delete(k+'|'+i);else S.xOff.add(k+'|'+i)});renderXSheets()});
$('#xScope').addEventListener('change',renderXSheets);
function allName(key){return safeName('TODAS-'+sheetTag(key)+'-'+planLabel())}
function stacked(key,idx){const g=S.groups[key],L=(idx||S.res[key].sheets.map((_,i)=>i)).map(i=>S.res[key].sheets[i]);let oy=0;const placed=[];
  L.forEach((sh,i)=>{for(const q of sh.placed)placed.push({...q,y:q.y+oy});oy+=g.h+(i<L.length-1?200:0)});
  return{sh:{placed},g:{w:g.w,h:oy}}}
const svgOf=(sh,g,rem)=>sheetSVG(sh,g,true,undefined,rem).replace('<svg ',`<svg width="${g.w}mm" height="${g.h}mm" `);
async function exportAs(fmt,mode){if(!S.res||!S.tab){toast('Encaixe antes de exportar.','bad');return}
  if(await staleBlock())return;
  const keys=xKeys().filter(k=>S.res[k]&&xIdx(k).length),q=sheetSeq();let n=0;
  if(!keys.length){toast('Marque ao menos uma chapa para exportar.','bad');return}
  if(fmt==='eps')return exportEps(keys,mode);
  status('Gerando '+fmt.toUpperCase()+'…',false);
  try{for(const key of keys){const g=S.groups[key],idx=xIdx(key),L=idx.map(i=>({sh:S.res[key].sheets[i],g,rem:remnantOf(key,S.res[key].sheets[i])}));
      const files=mode==='one'?[{name:allName(key),list:L,one:stacked(key,idx)}]:L.map((c,n)=>({name:sheetFile(key,idx[n],q),list:[c],one:c}));
      for(const f of files){
        if(fmt==='dxf')dl(f.name+'.dxf',dxfSheets(f.list),'text/plain');
        else if(fmt==='svg')dl(f.name+'.svg',svgOf(f.one.sh,f.one.g,f.one.rem),'image/svg+xml');
        else if(fmt==='dwg'){const r=await sfetch('/api/dxf-dwg',{method:'POST',body:dxfSheets(f.list)});if(!r.ok){status(await r.text(),true);return}dl(f.name+'.dwg',await r.blob(),'application/acad')}
        n++}}
    hist('export',{format:fmt,mode,keys,files:n});status(n+' arquivo(s) '+fmt.toUpperCase()+' gerado(s).',false)}
  catch(e){status(e.message,true)}}
document.addEventListener('click',e=>{const b=e.target.closest('[data-x]');if(b)exportAs(b.dataset.x,b.dataset.xm).catch(x=>status(x.message,true))});
document.querySelectorAll('[data-fmt]').forEach(b=>b.addEventListener('click',()=>{
  document.querySelectorAll('[data-fmt]').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'));
  $('#xGo').dataset.x=b.dataset.fmt}));
$('#xMode').addEventListener('change',()=>{$('#xGo').dataset.xm=$('#xMode').value});
renderPresets();render();
/* ---------- exportação EPS ---------- */
function plain(t){return String(t).normalize('NFD').replace(/[\u0300-\u036f]/g,'')}
function nameFrom(pat,ctx){return safeName(plain(pat.replace(/\{(\w+)\}/g,(_,k)=>ctx[k]==null?'':ctx[k])).replace(/\s+/g,'_').replace(/_{2,}/g,'_'))}
const epsCut=sh=>{const cg=cutGeometry(sh),lines=cg.cut.concat(cg.common);return{parts:cg.parts.map(p=>({rings:p.rings,color:partColor(p.q.it)})),...(lines.length?{lines}:{}),...(cg.marks.length?{marks:cg.marks}:{})}};
function epsPlan(keys,mode){
  const q=sheetSeq(),items=[],used={};
  for(const key of keys){const[mat,thTxt]=key.split(' · '),th=thTxt.replace(' mm',''),sk=[S.projectId,mat,th].join('|');
    if(mode==='one'){const{sh,g}=stacked(key,xIdx(key));items.push({key,sk,n:0,name:allName(key)+'.eps',mat,th,one:true,sheet:{w:g.w,h:g.h,...epsCut(sh)},parts:sh.placed.length,src:[...new Set(sh.placed.map(q=>fileName(q.it.fileId)).filter(Boolean))]});continue}
    for(const[i,sh]of S.res[key].sheets.entries()){if(S.xOff.has(key+'|'+i))continue;const n=(used[sk]??(S.seq[sk]||0))+1;used[sk]=n;
      const name=sheetFile(key,i,q)+'.eps',g=S.groups[key];
      const rem=remnantOf(key,sh);
      items.push({key,sk,n,name,mat,th,sheet:{w:g.w,h:g.h,...(rem&&rem.cut.length?{cut:rem.cut}:{}),...(g.shape?{outline:[g.shape.outline,...(g.shape.holes||[])]}:{}),...epsCut(sh)},parts:sh.placed.length,src:[...new Set(sh.placed.map(q=>fileName(q.it.fileId)).filter(Boolean))]})}}
  return items}
async function exportEps(keys,mode){
  const p=curProj();if(!p){toast('Selecione um projeto.','bad');return}
  if(!S.res||!S.snap){toast('Encaixe antes de exportar.','bad');return}
  const items=epsPlan(keys,mode),pend=S.parts.filter(q=>q.on&&!q.groupId).length,guess=S.parts.filter(q=>q.on&&q.thSrc&&q.thSrc!=='manual').length,fails=keys.reduce((a,k)=>a+(S.res[k].fail||[]).length,0);
  const warns=[];if(pend)warns.push(pend+' peça(s) sem modelo (pendentes de classificação)');if(guess)warns.push(guess+' peça(s) com espessura não lida do arquivo (inferida do nome ou padrão)');if(fails)warns.push(fails+' peça(s) não couberam e ficarão fora dos arquivos');
  const text=`Exportar ${items.length} arquivo(s) EPS de ${planLabel()}:\n`+items.map(i=>'• '+i.name+' ('+i.parts+(i.parts===1?' peça, ':' peças, ')+i.sheet.w+'×'+i.sheet.h+' mm)').join('\n')+(warns.length?'\n\nAvisos:\n'+warns.map(w=>'• '+w).join('\n'):'')+'\n\nOs arquivos só são baixados depois de conferidos com o desenho de origem.';
  if(!await ask(text,'Exportar',false))return;
  status('Gerando e conferindo EPS…',false);
  // num arquivo só, o contorno seria um retângulo em volta de todas as chapas: sai
  let R;try{R=await api('/api/eps',{opts:{colors:$('#epsColors').checked,frame:$('#epsFrame').checked&&mode!=='one'},sheets:items.map(i=>({name:i.name,title:planLabel()+' '+i.mat+' '+i.th+'mm',sheet:i.sheet}))})}
  catch(e){status(e.message,true);hist('export.error',{format:'eps',error:e.message});return}
  const log=[];let ok=0;
  R.files.forEach((f,i)=>{const it=items[i],good=f.check.ok;
    if(good){dl(f.name,f.eps,'application/postscript');if(!it.one)S.seq[it.sk]=Math.max(S.seq[it.sk]||0,it.n);ok++}
    log.push({name:f.name,ok:good,issues:f.check.issues,bbox_mm:f.check.bbox_mm,contours:f.check.rings,max_dev_mm:f.check.max_dev_mm,material:it.mat,thickness:it.th,parts:it.parts,sources:it.src})});
  hist('export',{format:'eps',project:{code:p.code,product:p.product,lot:p.lot,order:p.order},pattern:$('#namePat').value,opts:{colors:$('#epsColors').checked,frame:$('#epsFrame').checked},preset:S.activePreset?S.activePreset.name:null,files:log,warnings:warns});
  const bad=log.filter(x=>!x.ok);
  status(bad.length?`${ok} de ${log.length} EPS gerados. Falha em: ${bad.map(b=>b.name+' ('+b.issues.join('; ')+')').join(' | ')}`:`${ok} EPS gerado(s) e conferido(s): medidas e contornos iguais ao desenho.`,!!bad.length);
  flush()}
/* Prévia do nome com o projeto e a chapa da aba aberta (sequência ilustrativa 001). */
function patPreview(){const k=S.tab||Object.keys(S.groups)[0]||'Material · 15 mm';
  $('#patPrev').textContent=safeName('01-'+sheetTag(k)+'-'+planLabel())+'.eps'}

/* ---------- início ---------- */
/* Aparelho do chão de fábrica (entrou com o PIN do chão): só a produção e a tela de operador das demandas, trocadas
   por duas abas no topo. Cada tela tem o próprio login (operador da produção; setor e pessoa das demandas).
   O servidor recusa o resto (403); aqui a tela nem pede. /api/eu ausente ou com erro: segue o programa inteiro, como antes. */
const OPER_TELAS=[['producao','🏭 Chão de fábrica'],['demandas','📋 Demandas']];
const OPER_ROT={producao:'🏭 Chão de fábrica',demandas:'📋 Demandas',custos:'💰 Custos',indicadores:'📊 Indicadores',fiscal:'🧾 Fiscal'};
const CORE_VIEWS=['produtos','planejamento','encaixe','export','presets'];
let OPER=false,EU=null;
async function sair(){try{await api('/api/logout',{})}catch(e){}location.reload()}
/* Quem entrou pelo domínio ou pela rede (usuário e senha): o menu mostra só o que o cadastro libera. O servidor recusa o resto (403). */
function acesso(eu){
  const mods=eu&&eu.modulos,rem=!!(eu&&eu.usuario);
  document.querySelectorAll('.nav[data-view]').forEach(b=>{const v=b.dataset.view;
    if(v==='usuarios')b.hidden=!(eu&&(eu.papel==='maquina'||eu.admin));
    else if(rem&&!eu.admin&&v==='sistema')b.hidden=true;
    else if(mods&&CORE_VIEWS.includes(v)&&!mods.includes(v))b.hidden=true});
  navMobile();
  if(rem){$('#who').hidden=false;$('#whoAv').textContent=(eu.nome||eu.usuario||'?').slice(0,1).toUpperCase();$('#whoNome').textContent=eu.nome||eu.usuario;
    $('#whoSub').textContent=eu.admin?'administrador':eu.papel==='operador'?'chão de fábrica':(mods&&mods.length?mods.length+' módulo(s)':'sem módulos');$('#logout').onclick=sair}}
function operTabs(telas){
  const nav=document.createElement('nav');nav.className='oper-tabs';nav.setAttribute('aria-label','Telas deste aparelho');
  const marca=v=>nav.querySelectorAll('button').forEach(b=>{const on=b.dataset.view===v;b.classList.toggle('on',on);b.setAttribute('aria-pressed',on)});
  for(const[v,rotulo]of telas){const b=document.createElement('button');b.type='button';b.dataset.view=v;b.textContent=rotulo;
    if(v==='demandas'){b.dataset.local='demandas';const n=document.createElement('b');n.className='dm-navbadge';n.hidden=true;b.append(n)}   // o módulo atualiza o contador
    b.onclick=()=>{showView(v);marca(v)};nav.append(b)}
  if(EU&&EU.usuario){const s=document.createElement('button');s.type='button';s.className='oper-sair';s.textContent='Sair';s.onclick=sair;nav.append(s)}
  appEl.insertBefore(nav,mainEl);appEl.classList.add('oper-com-abas');return marca}
(async()=>{
  const eu=await api('/api/eu').catch(()=>null);EU=eu;acesso(eu);
  const soLocal=!!(eu&&eu.modulos&&!eu.modulos.some(m=>CORE_VIEWS.includes(m)));
  if(eu&&(eu.papel==='operador'||soLocal)){OPER=true;document.documentElement.dataset.papel=eu.papel==='operador'?'operador':'limitado';
    await loadModules();
    const inst=new Set((MODS.local||[]).map(x=>x.name));
    const quer=(eu.papel==='operador'?OPER_TELAS.map(t=>t[0]).filter(v=>!eu.modulos||eu.modulos.includes(v)):eu.modulos).filter(v=>inst.has(v));
    for(let i=0;i<150&&!quer.every(v=>NestLocal.views[v]);i++)await new Promise(r=>setTimeout(r,100));   // o script do módulo registra a tela ao carregar
    const telas=quer.filter(v=>NestLocal.views[v]).map(v=>[v,OPER_ROT[v]||modInfo(v).nome||v]);
    if(!telas.length){toast('Nenhum módulo liberado está disponível neste aparelho.','bad');if(eu.usuario&&!$('.oper-tabs')){operTabs([]);}return}
    showView(telas[0][0]);
    if(telas.length>1)operTabs(telas)(telas[0][0]);
    return}
  try{
    absorb(await api('/api/store'));sent.models=JSON.stringify(S.sets);uniqueColors();
    let migrated=false;
    try{const old=JSON.parse(localStorage.getItem(STORE)||'{}').presets;if(Array.isArray(old)&&old.length&&!S.store.presets.length){S.store.presets=old;migrated=true}}catch(e){}
    S.ready=true;renderPresets();syncRem();
    if(!Array.isArray(S.store.products))S.store.products=[];
    if(!S.store.projects.some(p=>p.id===MESA)){S.store.projects.push({id:MESA,code:'MESA',product:'Área de encaixe',order:'',lot:'',createdAt:new Date().toISOString(),status:'aberto',notes:''});await flush()}
    await openProject(MESA);renderProducts();loadModules();checkProdStale();
    if(migrated){hist('presets.migrate',{n:S.store.presets.length});autosave()}
    setSaved('dados no servidor','ok');
    if(eu&&eu.modulos&&!eu.modulos.includes('produtos')){const f=CORE_VIEWS.find(v=>eu.modulos.includes(v));if(f)showView(f)}
  }catch(e){setSaved('servidor indisponível: nada será gravado','bad');renderProj()}
})();

/* ---------- interface: navegação, painel e zoom (só aparência; não toca em dados nem no encaixe) ---------- */
const mainEl=$('main'),appEl=$('#app');
function kickView(){mainEl.classList.remove('view-in');void mainEl.offsetWidth;mainEl.classList.add('view-in');clearTimeout(mainEl._vin);mainEl._vin=setTimeout(()=>mainEl.classList.remove('view-in'),280)}
/* Temas de cor (Sistema › Tema): só trocam os tokens de cor em index.html (html[data-tema]); guardado por navegador em localStorage. cores = fundo, tom, acento, texto. */
const TEMAS=[
  {id:'',nome:'Padrão',cores:['#0b0f14','#283444','#38bdf8','#f1f5f9'],bar:'#101720'},
  {id:'lima',nome:'Lima',cores:['#000000','#66666e','#c6f91f','#ffffff'],bar:'#0c0c0d'},
  {id:'ambar',nome:'Âmbar',cores:['#17110b','#7a5a3a','#f59e0b','#fdf3e3'],bar:'#231a11'},
  {id:'rubi',nome:'Rubi',cores:['#14080d','#7a2a42','#ff3d6e','#ffe9ef'],bar:'#200c13'},
  {id:'violeta',nome:'Violeta',cores:['#0e0a1f','#4b3a8c','#a78bfa','#ede9fe'],bar:'#15102c'},
  {id:'esmeralda',nome:'Esmeralda',cores:['#06140f','#1f5a46','#22d39a','#e6fff6'],bar:'#091c16'},
  {id:'claro',nome:'Claro',cores:['#f5f6f8','#cdd3dc','#4f46e5','#111827'],bar:'#ffffff'},
  {id:'piucore',nome:'Piu Core',cores:['#ebebeb','#58585b','#000000','#000000'],bar:'#ebebeb'}];
const temaAtual=()=>{const t=document.documentElement.dataset.tema||'';return TEMAS.some(x=>x.id===t)?t:''};
function aplicarTema(id){
  const t=TEMAS.find(x=>x.id===id)||TEMAS[0],el=document.documentElement;
  const anim=!(window.matchMedia&&matchMedia('(prefers-reduced-motion:reduce)').matches);
  if(anim){el.classList.add('tema-anim');clearTimeout(el._ta);el._ta=setTimeout(()=>el.classList.remove('tema-anim'),400)}
  if(t.id)el.dataset.tema=t.id;else delete el.dataset.tema;
  try{t.id?localStorage.setItem('cf-tema',t.id):localStorage.removeItem('cf-tema')}catch(e){}
  const m=document.querySelector('meta[name=theme-color]');if(m)m.content=t.bar;
  document.dispatchEvent(new CustomEvent('cf-tema',{detail:t.id}));renderTemas(true)}
function renderTemas(pick){const g=$('#temaGrid');if(!g)return;const cur=temaAtual();
  g.innerHTML=TEMAS.map(t=>`<button type="button" class="tema-c${pick&&t.id===cur?' pick':''}" data-tema-id="${t.id}" aria-pressed="${t.id===cur}"><div class="sw">${t.cores.map(c=>`<i style="background:${c}"></i>`).join('')}</div><span>${esc(t.nome)}</span></button>`).join('')}
$('#temaGrid').addEventListener('click',e=>{const b=e.target.closest('[data-tema-id]');if(b)aplicarTema(b.dataset.temaId)});
const SO_PAINEL=['export','presets','sistema','usuarios'];   // telas sem visualizador: o painel é a tela, não recolhe
function showView(v,toggle){
  const changed=mainEl.dataset.view!==v;
  const bd=v==='produtos'?$('#prodboard'):v==='pecas'?$('#board'):null;
  if(v==='produtos')renderProducts();
  if(v==='planejamento')renderPlan();
  if(v==='encaixe'&&changed)checkProdStale();
  if(bd&&changed){bd.classList.add('enter');clearTimeout(bd._t);bd._t=setTimeout(()=>bd.classList.remove('enter'),900)}
  if(v==='presets')prefillPreset();
  if(v==='sistema'){renderTemas();loadNet();loadMaq()}
  if(v==='usuarios')usrAbrir();
  if(NestLocal.views[v])NestLocal.views[v].open();
  const same=mainEl.dataset.view===v&&!mainEl.classList.contains('nopanel');
  mainEl.dataset.view=v;mainEl.classList.toggle('nopanel',!!toggle&&same&&!SO_PAINEL.includes(v));
  $('#go').classList.toggle('pri',v==='encaixe'||v==='export');['#kpi','#saved','#go'].forEach(s=>{$(s).hidden=v!=='encaixe'});
  const open=!mainEl.classList.contains('nopanel');
  document.querySelectorAll('.sec[data-view]').forEach(el=>{el.hidden=el.dataset.view!==v});
  document.querySelectorAll('.nav[data-view]').forEach(b=>{const on=open&&b.dataset.view===v;b.classList.toggle('on',on);if(on)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current')});
  $('#panelToggle').setAttribute('aria-expanded',open);
  navMobile();
  if(changed){kickView();roUI();beat()}}
/* Celular: a barra de baixo mostra Produtos, Planejamento e a última tela aberta; o resto vai na folha "Mais".
   A folha é montada a cada abertura a partir dos botões do menu (os módulos de local/ criam os deles), então tela nova entra sozinha. */
const M_FAV=['produtos','planejamento'];let mUlt=null;
function navMobile(){
  const v=mainEl.dataset.view;if(v&&!M_FAV.includes(v))mUlt=v;
  const navs=[...document.querySelectorAll('.rail .nav[data-view]')],livres=navs.filter(b=>!b.hidden);
  const terc=livres.find(b=>b.dataset.view===mUlt)||livres.find(b=>!M_FAV.includes(b.dataset.view));
  navs.forEach(b=>b.classList.toggle('m-fav',M_FAV.includes(b.dataset.view)||b===terc))}
const M_GRUPOS=['Início','Produção','Módulos','Configurações'];
function maisAbrir(){
  const body=document.querySelector('#maisSheet .ms-body'),grupos=new Map(M_GRUPOS.map(g=>[g,[]]));
  document.querySelectorAll('.rail .navgrp').forEach(g=>{const rot=(g.querySelector('.navlbl')||{}).textContent;
    g.querySelectorAll('.nav[data-view]').forEach(b=>{if(!b.hidden)(grupos.get(b.dataset.local?'Módulos':rot)||grupos.get('Módulos')).push(b)})});
  let i=0;body.replaceChildren();
  for(const[nome,bs]of grupos){if(!bs.length)continue;
    const h=document.createElement('h4');h.textContent=nome;const grid=document.createElement('div');grid.className='ms-grid';
    for(const b of bs){const it=document.createElement('button');it.type='button';it.className='ms-it'+(b.classList.contains('on')?' on':'');it.dataset.view=b.dataset.view;it.style.setProperty('--i',i++);
      const ic=b.querySelector('.ic');if(ic)it.append(ic.cloneNode(true));
      const sp=document.createElement('span');sp.textContent=b.getAttribute('aria-label')||(b.querySelector('span')||b).textContent;it.append(sp);
      it.onclick=()=>{maisFechar(false);b.click()};grid.append(it)}
    body.append(h,grid)}
  const sh=$('#maisSheet');sh.hidden=false;$('#navMais').setAttribute('aria-expanded','true');
  const on=body.querySelector('.on')||body.querySelector('.ms-it');if(on)on.focus()}
function maisFechar(volta=true){const sh=$('#maisSheet');if(sh.hidden)return;sh.hidden=true;$('#navMais').setAttribute('aria-expanded','false');if(volta)$('#navMais').focus()}
$('#navMais').onclick=maisAbrir;
$('#maisSheet').addEventListener('click',e=>{if(e.target.closest('[data-fechar]'))maisFechar()});
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('#maisSheet').hidden){maisFechar();e.stopPropagation()}},true);
navMobile();
kickView();
$('.rail').addEventListener('click',e=>{const b=e.target.closest('.nav[data-view]');if(!b)return;
  // menu Produtos / Planejamento: sempre volta para a lista (tela inicial da aba)
  const back=(b.dataset.view==='produtos'&&!!PR.id)||(b.dataset.view==='planejamento'&&!!PL.id);
  if(b.dataset.view==='produtos'&&PR.id)openProduct(null).catch(x=>toast(x.message,'bad'));
  if(b.dataset.view==='planejamento'&&PL.id){PL.id=null;renderPlan()}
  showView(b.dataset.view,!back)});   // voltando para a lista: não recolhe o painel
$('#go').addEventListener('click',()=>{if(['pecas','produtos','planejamento'].includes(mainEl.dataset.view))showView('encaixe')},true);
$('#panelToggle').onclick=()=>showView(mainEl.dataset.view,true);
$('#railToggle').onclick=()=>{const wide=$('.rail').offsetWidth>100;appEl.classList.toggle('rail-min',wide);appEl.classList.toggle('rail-max',!wide);
  $('#railToggle').querySelector('span').textContent=wide?'Expandir menu':'Recolher menu'};
const ZOOMS=[1,1.5,2,3,4,6,8];let zf=1;
function setZoom(z){zf=Math.max(1,Math.min(ZOOMS[ZOOMS.length-1],z));const st=$('#stage');st.style.setProperty('--z',zf);st.classList.toggle('zoomed',zf>1);
  $('#zVal').textContent=zf>1?Math.round(zf*100)+'%':'Ajustado';$('#zOut').disabled=$('#zFit').disabled=zf<=1;$('#zIn').disabled=zf>=ZOOMS[ZOOMS.length-1]}
$('#zIn').onclick=()=>setZoom(ZOOMS.find(z=>z>zf+1e-6)||zf);$('#zOut').onclick=()=>setZoom([...ZOOMS].reverse().find(z=>z<zf-1e-6)||1);$('#zFit').onclick=()=>setZoom(1);
/* Ctrl + roda sobre uma chapa: zoom centrado no cursor. A roda sozinha continua rolando a lista. */
$('#stage').addEventListener('wheel',e=>{if(!e.ctrlKey)return;const cv=e.target.closest('.cv');if(!cv)return;e.preventDefault();
  const r=cv.getBoundingClientRect(),mx=e.clientX-r.left,my=e.clientY-r.top,fx=(cv.scrollLeft+mx)/cv.scrollWidth,fy=(cv.scrollTop+my)/cv.scrollHeight;
  setZoom(zf*Math.pow(1.0015,-e.deltaY));
  cv.scrollLeft=fx*cv.scrollWidth-mx;cv.scrollTop=fy*cv.scrollHeight-my},{passive:false});
setZoom(1);

/* ---------- Produtos: base de produtos (catálogo) ----------
   Cada produto tem nome e as peças importadas (quantidade, giro, espelhamento, material e espessura),
   gravados em data/product_<id>.json. O índice (nome, contagens) vai no store.json. */
const MESA='mesa';   // área de encaixe interna, até a tela de pedido/OP existir
let IMP_TARGET='project';
/* edit: trava contra clique acidental (só na tela); ao abrir um produto começa desligada */
const PR={id:null,doc:null,rev:0,sent:'',t:null,mat:'',edit:false,stale:false,ro:null};   // ro: quem edita em outro aparelho (só leitura aqui)
let MODS={};   // módulos opcionais ativos (/api/modules)
const PROD_ROT=[['auto','Giro padrão'],['free','Giro livre 360°'],['90','Giro 90°'],['180','Giro 180° (veio)'],['0','Fixo (veio)']];
const prodIdx=()=>S.store.products||(S.store.products=[]);
const matKey=p=>(String(p.mat||'').trim()||'Sem material')+' · '+p.th+' mm';
/* Cor fixa por material (pelo nome), só para identificar na tela. */
function matColor(p){const k=String(p.mat||'').trim().toLowerCase();let h=0;for(const ch of k)h=(h*31+ch.charCodeAt(0))>>>0;return PALETTE[h%PALETTE.length]}
const initials=t=>String(t||'?').trim().split(/[\s_-]+/).filter(Boolean).map(w=>w[0]).join('').slice(0,2).toUpperCase()||'?';
// marcas iguais na mesma lista ganham ·2, ·3… na ordem de criação (ex.: PLANEJAMENTO-3 e a cópia)
const marks=names=>{const n={};return names.map(t=>{const m=initials(t);n[m]=(n[m]||0)+1;return n[m]>1?m+'·'+n[m]:m})};
/* params/variants/origin: Editor de Peças (docs/EDITOR-CONTRATO.md §3); ausentes = produto antigo, o JSON os omite */
const prodPayload=()=>({name:PR.doc.name,code:PR.doc.code,uid:PR.doc.uid,files:PR.doc.files,parts:PR.doc.parts,createdAt:PR.doc.createdAt,params:PR.doc.params,variants:PR.doc.variants,origin:PR.doc.origin});
function prodSyncIdx(){const ix=prodIdx().find(x=>x.id===PR.id);if(!ix)return;const P=PR.doc.parts;
  Object.assign(ix,{name:PR.doc.name,code:PR.doc.code,parts:P.length,units:P.reduce((a,p)=>a+p.qty,0),updatedAt:new Date().toISOString()});autosave()}
/* Código é opcional; repetido em outro produto só avisa (sem diferenciar maiúsculas). */
const codeDup=(code,id)=>{const k=String(code||'').trim().toLowerCase();return k?prodIdx().find(x=>x.id!==id&&String(x.code||'').trim().toLowerCase()===k)||null:null};
function prodCodeWarn(){const o=PR.doc&&codeDup(PR.doc.code,PR.id),el=$('#prodCodeDup');el.hidden=!o;el.textContent=o?'Código já usado em “'+o.name+'”.':'';
  const tag=$('#prodSide .pcode');if(tag&&PR.doc){tag.textContent=PR.doc.code;tag.hidden=!PR.doc.code}}
async function prodSave(){if(!PR.id||PR.ro)return;const id=PR.id,body=JSON.stringify(prodPayload());if(body===PR.sent)return;
  const r=await api('/api/product/'+id,{...prodPayload(),rev:PR.rev}).catch(e=>{if(e.status===409&&/^Em edição/.test(e.message)&&id===PR.id)roLost('product:'+id,e.message);throw e});
  if(id!==PR.id)return;PR.rev=r.rev;PR.sent=body}
function prodChanged(){if(PR.ro)return;prodSyncIdx();clearTimeout(PR.t);setSaved('gravando…');PR.t=setTimeout(()=>prodSave().then(()=>setSaved('salvo','ok')).catch(e=>{setSaved('falha ao gravar','bad');toast(e.message,'bad')}),600)}
async function prodFlush(){clearTimeout(PR.t);if(PR.id)await prodSave()}
addEventListener('pagehide',()=>{if(!PR.id||PR.ro)return;const body=JSON.stringify(prodPayload());if(body!==PR.sent)keep('/api/product/'+PR.id,JSON.stringify({...prodPayload(),rev:PR.rev}))});
async function openProduct(id){await prodFlush();
  if(!id){PR.id=null;PR.doc=null;PR.ro=null;renderProducts();roUI();beat();return}
  const d=await api('/api/product/'+id),moved=id!==PR.id;if(moved)PR.ro=null;
  PR.id=id;PR.mat=moved?'':PR.mat;PR.edit=false;PR.stale=false;PR.rev=Number.isInteger(d.rev)?d.rev:0;
  PR.doc={name:String(d.name||(prodIdx().find(x=>x.id===id)||{}).name||'Produto'),code:String(d.code||'').trim().slice(0,40),uid:Math.max(0,num(d.uid,0)),files:Array.isArray(d.files)?d.files:[],createdAt:d.createdAt||'',
    params:Array.isArray(d.params)?d.params:undefined,variants:Array.isArray(d.variants)?d.variants:undefined,origin:d.origin&&typeof d.origin==='object'?d.origin:undefined,
    parts:(Array.isArray(d.parts)?d.parts:[]).map(p=>({...normPart(p),mirror:!!p.mirror,rot:PROD_ROT.some(r=>r[0]===p.rot)?p.rot:'auto',gap:p.gap==null?null:Math.max(0,num(p.gap,0)),mar:p.mar==null?null:Math.max(0,num(p.mar,0))}))};
  PR.sent=JSON.stringify(prodPayload());renderProducts();if(moved){roUI();beat()}}
function renderProducts(){const home=!PR.id;$('#prodHome').hidden=!home;$('#prodDetail').hidden=home;
  const L=prodIdx(),dt=v=>{const d=new Date(v);return isNaN(d)?'':d.toLocaleDateString('pt-BR')};
  $('#prodCount').textContent=L.length?L.length+' no total':'';
  if(home){const q=($('#prodFilter').value||'').trim().toLowerCase(),ord=L.filter(p=>!q||[p.name,p.code].join(' ').toLowerCase().includes(q)).sort((a,b)=>String(b.createdAt||'').localeCompare(String(a.createdAt||'')));
    const mk=marks(ord.map(p=>p.name).reverse()).reverse();$('#prodList').innerHTML=ord.map((p,k)=>`<article class="pcard" style="--i:${k}">
      <button type="button" class="pcard-open" data-prod="${esc(p.id)}" aria-label="Abrir produto ${esc(p.name)}"><span class="pcard-mark" aria-hidden="true">${esc(mk[k])}</span>
        <span class="pcard-txt">${p.code?`<span class="pcode">${esc(p.code)}</span>`:''}<b>${esc(p.name)}</b><span>${esc(p.parts||0)} peça(s) · ${esc(p.units||0)} unidade(s)</span></span></button>
      <div class="pcard-meta">${p.createdAt?`<span>Criado em ${esc(dt(p.createdAt))}</span>`:''}</div>
      <div class="pcard-foot"><span class="pcard-hint">Abrir →</span><button type="button" class="icon pcard-del" data-del-prod="${esc(p.id)}" aria-label="Excluir produto ${esc(p.name)}" title="Excluir produto"><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg></button></div></article>`).join('')
      ||`<div class="board-empty">${L.length?'Nenhum produto com esse nome ou código.<button type="button" class="ghost" data-clear-q="prodFilter">Limpar busca</button>':'<b>Nenhum produto ainda.</b>Crie o primeiro e importe as peças dele.<button type="button" class="pri" data-new-prod>Novo produto</button>'}</div>`;
    const old=S.store.projects.filter(p=>p.id!==MESA);$('#oldProj').hidden=!old.length;
    $('#oldList').innerHTML=old.map(p=>`<div class="plan-item"><span class="pcard-mark" aria-hidden="true">${esc(initials(p.code))}</span><span><b>${esc(p.code)} · ${esc(p.product)}</b><small>${p.createdAt?'Criado em '+esc(dt(p.createdAt)):''}</small></span><button type="button" data-old="${esc(p.id)}">Importar como produto</button></div>`).join('');
    const tot=k=>L.reduce((a,p)=>a+(+p[k]||0),0);
    $('#prodSide').innerHTML=L.length?`<div class="psum"><dl class="psum-dl"><div><dt>Produtos</dt><dd>${esc(L.length)}</dd></div><div><dt>Peças</dt><dd>${esc(tot('parts'))}</dd></div><div><dt>Unidades</dt><dd>${esc(tot('units'))}</dd></div></dl><div class="msg">Abra um produto para ver e editar as peças.</div></div>`:'<div class="msg">Crie um produto para começar a base.</div>';return}
  renderProduct()}
function renderProduct(){const d=PR.doc,P=d.parts,un=P.reduce((a,p)=>a+p.qty,0),ro=PR.edit?'':' disabled';
  if(document.activeElement!==$('#prodName'))$('#prodName').value=d.name;
  if(document.activeElement!==$('#prodCode'))$('#prodCode').value=d.code;$('#prodCode').readOnly=!PR.edit;
  $('#prodEdit').checked=PR.edit;$('#prodEdit').disabled=!!PR.ro;$('#prodLock').hidden=PR.edit;$('#prodName').readOnly=!PR.edit;$('#prodImport').disabled=!PR.edit;$('#prodDetail').classList.toggle('locked',!PR.edit);
  $('#prodInfo').textContent=P.length+' peça(s) · '+un+' unidade(s)';
  // visualização por material: filtro no topo e um bloco por material · espessura (os dados não mudam)
  const groups=new Map();for(const p of P){const k=matKey(p);if(!groups.has(k))groups.set(k,[]);groups.get(k).push(p)}
  if(PR.mat&&!groups.has(PR.mat))PR.mat='';
  $('#prodMats').innerHTML=groups.size>1?`<button type="button" class="mat-chip" data-mat="" aria-pressed="${!PR.mat}">Todos <small>${esc(P.length)}</small></button>`+[...groups].map(([k,L])=>`<button type="button" class="mat-chip" data-mat="${esc(k)}" aria-pressed="${PR.mat===k}"><span class="mat-dot" style="--mc:${matColor(L[0])}"></span>${esc(k)} <small>${esc(L.length)}</small></button>`).join(''):'';
  const card=(p,k)=>`<article class="ppart" data-pp="${esc(p.id)}" style="--i:${k};--mc:${matColor(p)}">
      <div class="ppart-art"><svg viewBox="-2 ${esc(-p.h-2)} ${esc(p.w+4)} ${esc(p.h+4)}" aria-hidden="true"><path d="${path(p.rings)}" fill="${matColor(p)}" fill-opacity=".85" fill-rule="evenodd"/>${(p.pk||[]).map(k2=>`<path d="${path([k2.r])}" fill="var(--ok)" fill-opacity=".7"/>`).join('')}${lnSVG(p.ln,'#1a1c20')}</svg></div>
      <input class="ppart-name" data-pf="name" value="${esc(p.name)}" maxlength="120" aria-label="Nome da peça"${ro}>
      <span class="ppart-meta">${esc(Math.round(p.w))} × ${esc(Math.round(p.h))} mm · ${esc(p.mat)} ${esc(p.th)} mm${p.holes?' · '+esc(p.holes)+' furo(s)':''}${(p.pk||[]).length?' · '+esc(p.pk.length)+' rebaixo(s)':''}${(p.ln||[]).length?' · '+esc(p.ln.length)+' pique(s)':''}</span>
      <div class="ppart-ctl"><label class="f">Quantidade<input type="number" min="1" step="1" data-pf="qty" value="${esc(p.qty)}"${ro}></label>
        <label class="f">Giro<select data-pf="rot"${ro}>${PROD_ROT.map(([v,t])=>`<option value="${v}" ${p.rot===v?'selected':''}>${t}</option>`).join('')}</select></label>
        <label class="f">Espaço entre peças (mm)<input type="number" min="0" step="0.5" data-pf="gap" value="${p.gap==null?'':esc(p.gap)}"${ro} placeholder="global" title="Espaço entre esta peça e as vizinhas. Vazio = o do encaixe."></label>
        <label class="f">Margem da chapa (mm)<input type="number" min="0" step="0.5" data-pf="mar" value="${p.mar==null?'':esc(p.mar)}"${ro} placeholder="global" title="Distância mínima desta peça até a borda da chapa. Vazio = a do encaixe."></label></div>
      <div class="ppart-foot"><label class="f chk" title="Permite que o encaixe use a peça espelhada"><input type="checkbox" data-pf="mirror" ${p.mirror?'checked':''}${ro}> Espelhar</label>
        ${MODS.editor?`<button type="button" data-pedit${ro} aria-label="Editar peça ${esc(p.name)}" title="Abrir no editor de peças">Editar peça</button>`:''}<button type="button" class="icon pcard-del" data-pdel${ro} aria-label="Excluir peça ${esc(p.name)}" title="Excluir peça"><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg></button></div></article>`;
  $('#prodParts').innerHTML=[...groups].filter(([k])=>!PR.mat||PR.mat===k).map(([k,L])=>`<section class="pgroup"><header class="pgroup-hd"><span class="mat-dot" style="--mc:${matColor(L[0])}"></span><b>${esc(k)}</b><span>${esc(L.length)} peça(s) · ${esc(L.reduce((a,p)=>a+p.qty,0))} unidade(s)</span></header><div class="ptiles">${L.map(card).join('')}</div></section>`).join('')
    ||'<div class="board-empty"><b>Produto sem peças.</b>Importe os desenhos (DXF, DWG, CDR ou SVG) das peças deste produto.<button type="button" class="pri" data-prod-import${ro}>Importar peças</button></div>';
  const mats=[...new Set(P.map(p=>p.mat+' · '+p.th+' mm'))];
  $('#prodSide').innerHTML=`<div class="psum"><div class="psum-hd"><span class="pcard-mark" aria-hidden="true">${esc(initials(d.name))}</span><div><span class="pcode"${d.code?'':' hidden'}>${esc(d.code)}</span><b>${esc(d.name)}</b><span>${esc(d.files.length)} arquivo(s) importado(s)</span></div></div>
    <dl class="psum-dl"><div><dt>Peças</dt><dd>${esc(P.length)}</dd></div><div><dt>Unidades</dt><dd>${esc(un)}</dd></div></dl>
    ${mats.length?`<div class="psum-links"><b>Materiais</b>${mats.map(m=>`<span class="tag inf">${esc(m)}</span>`).join('')}</div>`:''}
    <button type="button" data-prod-dup>Duplicar produto</button>
    <button type="button" class="psum-del" data-del-prod="${esc(PR.id)}"${ro}><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg>Excluir produto</button></div>`;
  prodCodeWarn()}
function prodCommit(use,partial){const d=PR.doc,done=[];
  for(const r of use){const fid=nid('f'),stem=r.name.replace(/\.\w+$/,''),before=d.parts.length,grupos=sepGrupos(r);
    for(const{mat,th,parts}of grupos)for(const p of parts){const sig=partSig(p);
      const ex=d.parts.find(q=>q.sig===sig&&q.fileId===fid&&q.mat===mat&&q.th===th);if(ex){ex.qty++;continue}
      d.parts.push({...p,id:++d.uid,sig,qty:1,mirror:false,rot:'auto',gap:null,mar:null,mat,th,name:stem+' '+(d.parts.length-before+1),fileId:fid})}
    const sep=grupos.length>1||grupos.some(g=>g.matSrc==='seleção')?{grupos:grupos.map(g=>({mat:g.mat,th:g.th,parts:g.parts.length})),fora:r.asg.filter(a=>a==='skip').length}:{};
    d.files.push({id:fid,name:r.name,format:r.ext,size:r.size,hash:r.hash,importedAt:new Date().toISOString(),parts:d.parts.length-before,mat:r.mat.trim(),th:r.th,...sep});
    done.push({name:r.name,parts:d.parts.length-before,...sep})}
  hideModal('impModal');IMP=null;IMP_TARGET='project';
  if(!done.length){toast('Nada importado.','bad');return}
  hist('product.import',{id:PR.id,name:d.name,files:done,unread:partial.map(r=>({name:r.name,entities:r.geo}))});
  renderProduct();prodChanged();toast(done.reduce((a,x)=>a+x.parts,0)+' peça(s) importada(s) para '+d.name+'.','ok')}
async function startProdImport(files){files=[...files];if(!files.length||!PR.id||!PR.edit)return;
  IMP_TARGET='product';const rows=[];for(const f of files)rows.push(await analyze(f));
  const seen=new Map();rows.forEach(r=>{if(r.hash&&seen.has(r.hash)&&!r.dup){r.dup=seen.get(r.hash)+' (neste lote)';r.include=false}else if(r.hash)seen.set(r.hash,r.name)});
  reviewImport(rows)}
async function newProduct(){await prodFlush();
  let n=1,name='Novo produto';while(prodIdx().some(p=>p.name===name))name='Novo produto '+(++n);
  const id=nid('pr'),now=new Date().toISOString();
  try{await api('/api/product/'+id,{name,code:'',uid:0,files:[],parts:[],createdAt:now})}catch(e){toast(e.message,'bad');return}
  prodIdx().push({id,name,code:'',parts:0,units:0,createdAt:now});autosave();hist('product.create',{id,name});
  await openProduct(id);PR.edit=true;renderProduct();const el=$('#prodName');el.focus();el.select()}
async function deleteProduct(id){const p=prodIdx().find(x=>x.id===id);if(!p)return;
  if(!await ask('Excluir o produto “'+p.name+'” ('+(p.parts||0)+' peça(s))?\n\nEle sai da base. O arquivo fica guardado na pasta data/ marcado como excluído e pode ser recuperado depois.','Excluir produto',true))return;
  if(PR.id===id){clearTimeout(PR.t);PR.id=null;PR.doc=null}
  try{await api('/api/product/'+id+'/delete',{})}catch(e){toast(e.message,'bad');return}
  S.store.products=prodIdx().filter(x=>x.id!==id);autosave();hist('product.delete',{id,name:p.name});renderProducts();toast('Produto '+p.name+' excluído.','ok')}
$('#prodNew').onclick=()=>newProduct().catch(e=>toast(e.message,'bad'));
$('#prodFilter').addEventListener('input',renderProducts);
$('#prodBack').onclick=()=>openProduct(null).catch(e=>toast(e.message,'bad'));
$('#prodImport').onclick=()=>{if(PR.edit)$('#prodFile').click()};
$('#prodEdit').onchange=e=>{PR.edit=e.target.checked;renderProduct()};
$('#prodFile').onchange=e=>{const fl=[...e.target.files];e.target.value='';startProdImport(fl).catch(x=>toast(x.message,'bad'))};
$('#prodName').addEventListener('input',e=>{if(!PR.doc||!PR.edit)return;PR.doc.name=e.target.value.slice(0,120);prodChanged();$('#prodSide b').textContent=PR.doc.name});
$('#prodName').addEventListener('change',e=>{if(PR.doc&&!PR.doc.name.trim()){PR.doc.name='Produto sem nome';e.target.value=PR.doc.name;prodChanged()}});
$('#prodCode').addEventListener('input',e=>{if(!PR.doc||!PR.edit)return;PR.doc.code=e.target.value.trim().slice(0,40);prodChanged();prodCodeWarn()});
$('#prodCode').addEventListener('change',e=>{if(PR.doc)e.target.value=PR.doc.code});
document.addEventListener('click',e=>{const b=e.target.closest('[data-clear-q]');if(!b)return;const i=$('#'+b.dataset.clearQ);i.value='';i.dispatchEvent(new Event('input',{bubbles:true}));i.focus()});
$('#prodboard').addEventListener('click',e=>{
  const o=e.target.closest('[data-prod]');if(o){openProduct(o.dataset.prod).catch(x=>toast(x.message,'bad'));return}
  if(e.target.closest('[data-new-prod]')){newProduct();return}
  if(e.target.closest('[data-prod-import]')){if(PR.edit)$('#prodFile').click();return}
  const mc=e.target.closest('[data-mat]');if(mc){PR.mat=mc.dataset.mat;renderProduct();return}
  const ed=e.target.closest('[data-pedit]');if(ed&&PR.doc&&PR.edit){openPartEditor(+ed.closest('[data-pp]').dataset.pp).catch(x=>toast(x.message,'bad'));return}
  const del=e.target.closest('[data-pdel]');if(del&&PR.doc&&PR.edit){const id=+del.closest('[data-pp]').dataset.pp,p=PR.doc.parts.find(x=>x.id===id);if(!p)return;
    ask('Excluir a peça “'+p.name+'” deste produto?','Excluir',true).then(ok=>{if(!ok)return;PR.doc.parts=PR.doc.parts.filter(x=>x!==p);renderProduct();prodChanged()})}});
$('#prodParts').addEventListener('change',e=>{const el=e.target.closest('[data-pf]');if(!el||!PR.doc||!PR.edit)return;const p=PR.doc.parts.find(x=>x.id===+el.closest('[data-pp]').dataset.pp);if(!p)return;
  const f=el.dataset.pf;if(f==='qty')p.qty=Math.max(1,Math.round(+el.value||1));else if(f==='mirror')p.mirror=el.checked;else if(f==='rot')p.rot=el.value;else if(f==='name')p.name=el.value.trim().slice(0,120)||p.name;
  else if(f==='gap'||f==='mar')p[f]=el.value.trim()===''?null:Math.max(0,Math.min(500,+el.value||0));   // vazio = valor global do encaixe
  renderProduct();prodChanged()});
document.addEventListener('click',e=>{const b=e.target.closest('[data-del-prod]');if(b)deleteProduct(b.dataset.delProd).catch(x=>toast(x.message,'bad'))});

/* ---------- Planejamento: banco de planejamentos (produtos × quantidade) ----------
   store.json "plans": [{id, name, createdAt, sentAt, items:[{id, qty}]}]. Enviar troca as peças da área de
   encaixe pelas dos produtos, cada peça com quantidade = quantidade da peça × unidades do produto. */
const PL={id:null};
const plans=()=>{const st=S.store;if(!Array.isArray(st.plans))st.plans=[];
  if(Array.isArray(st.settings.plan)){if(st.settings.plan.length)st.plans.push({id:nid('pl'),name:'Planejamento 1',createdAt:new Date().toISOString(),items:st.settings.plan});delete st.settings.plan;autosave()}   // plano único antigo
  return st.plans};
const curPlan=()=>plans().find(p=>p.id===PL.id)||null;
const planItems=pl=>{pl.items=(pl.items||[]).filter(r=>r&&prodIdx().some(p=>p.id===r.id));
  // cada produto tem uma cor que não se repete no mesmo planejamento (vira a cor das peças no encaixe)
  const used=new Set();for(const r of pl.items){const c=hexColor(r.color,'');if(!c||used.has(c.toLowerCase()))r.color=freeColor(used);else r.color=c;used.add(r.color.toLowerCase())}
  return pl.items};
function freeColor(used){const c=PALETTE.find(x=>!used.has(x.toLowerCase()));if(c)return c;
  for(let k=0;;k++){const h=(k*137.508)%360,v=hslHex(h,70,60);if(!used.has(v))return v}}
function hslHex(h,s,l){s/=100;l/=100;const f=n=>{const k=(n+h/30)%12,c=l-s*Math.min(l,1-l)*Math.max(-1,Math.min(k-3,9-k,1));return Math.round(c*255).toString(16).padStart(2,'0')};return '#'+f(0)+f(8)+f(4)}
const planUnits=pl=>planItems(pl).reduce((a,r)=>a+((prodIdx().find(x=>x.id===r.id)||{}).units||0)*r.qty,0);
function renderPlan(){const pl=curPlan();$('#planHome').hidden=!!pl;$('#planDetail').hidden=!pl;
  const dt=v=>{const d=new Date(v);return isNaN(d)?'':d.toLocaleDateString('pt-BR')};
  if(!pl){const L=plans(),q=($('#planSearch').value||'').trim().toLowerCase();
    $('#planCount').textContent=L.length?L.length+' no total':'';
    const cnt={};L.forEach(p=>{const k=planStatus(p);cnt[k]=(cnt[k]||0)+1});
    $('#planStatusChips').innerHTML=L.length?`<button type="button" class="mat-chip" data-stf="" aria-pressed="${!PL.stf}">Todos <small>${L.length}</small></button>`+PLAN_ST.filter(([k])=>cnt[k]).map(([k,t])=>`<button type="button" class="mat-chip" data-stf="${k}" aria-pressed="${PL.stf===k}">${t} <small>${cnt[k]}</small></button>`).join('')+(L.some(late)?`<button type="button" class="mat-chip" data-stf="atrasado" aria-pressed="${PL.stf==='atrasado'}">Atrasados <small>${L.filter(late).length}</small></button>`:''):'';
    const PC=L.filter(p=>(!q||[p.name,p.client,p.op].join(' ').toLowerCase().includes(q))&&(!PL.stf||(PL.stf==='atrasado'?late(p):planStatus(p)===PL.stf))).sort((a,b)=>String(b.createdAt||'').localeCompare(String(a.createdAt||'')));const mk=marks(PC.map(p=>p.name).reverse()).reverse();
    $('#planCards').innerHTML=PC.map((p,k)=>`<article class="pcard" style="--i:${k}">
      <button type="button" class="pcard-open" data-plan="${esc(p.id)}" aria-label="Abrir planejamento ${esc(p.name)}"><span class="pcard-mark" aria-hidden="true">${esc(mk[k])}</span>
        <span class="pcard-txt"><b>${esc(p.name)}</b><span>${esc(planItems(p).length)} produto(s) · ${esc(planUnits(p))} peça(s)</span></span></button>
      <div class="pcard-meta">${stTag(p)}${p.client?`<span>${esc(p.client)}</span>`:''}${p.op?`<span>OP ${esc(p.op)}</span>`:''}${p.due?`<span>Entrega ${esc(dueTxt(p.due))}</span>`:''}${p.createdAt?`<span>Criado em ${esc(dt(p.createdAt))}</span>`:''}</div>
      <div class="pcard-foot"><span class="pcard-hint">Abrir →</span><button type="button" class="icon pcard-del" data-del-plan="${esc(p.id)}" aria-label="Excluir planejamento ${esc(p.name)}" title="Excluir planejamento"><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg></button></div></article>`).join('')
      ||`<div class="board-empty">${L.length?'Nenhum planejamento com esse nome.<button type="button" class="ghost" data-clear-q="planSearch">Limpar busca</button>':'<b>Nenhum planejamento ainda.</b>Crie um e escolha os produtos e quantidades.<button type="button" class="pri" data-new-plan>Novo planejamento</button>'}</div>`;
    $('#planSide').innerHTML=L.length?`<div class="psum"><dl class="psum-dl"><div><dt>Planejamentos</dt><dd>${esc(L.length)}</dd></div>${PLAN_ST.filter(([k])=>cnt[k]).map(([k,t])=>`<div><dt>${esc(t)}</dt><dd>${esc(cnt[k])}</dd></div>`).join('')}</dl><div class="msg">Abra um planejamento para editar e enviar ao encaixe.</div></div>`:'<div class="msg">Crie um planejamento para começar.</div>';return}
  const L=planItems(pl),P=prodIdx(),q=($('#planFilter').value||'').trim().toLowerCase();
  if(document.activeElement!==$('#planName'))$('#planName').value=pl.name;
  document.querySelectorAll('[data-plf]').forEach(el=>{if(document.activeElement!==el)el.value=el.dataset.plf==='status'?planStatus(pl):(pl[el.dataset.plf]||'')});
  $('#planCat').innerHTML=P.filter(p=>!q||[p.name,p.code].join(' ').toLowerCase().includes(q)).sort((a,b)=>String(a.name).localeCompare(String(b.name),'pt-BR')).map(p=>{const inPlan=L.some(r=>r.id===p.id);
    return `<div class="plan-item${inPlan?' in':''}"><span class="pcard-mark" aria-hidden="true">${esc(initials(p.name))}</span><span>${p.code?`<span class="pcode">${esc(p.code)}</span>`:''}<b>${esc(p.name)}</b><small>${esc(p.parts||0)} peça(s) · ${esc(p.units||0)} unidade(s) por produto</small></span>
      <button type="button" data-plan-add="${esc(p.id)}" ${inPlan?'disabled':''}>${inPlan?'Adicionado':'Adicionar'}</button></div>`}).join('')
    ||`<div class="msg">${P.length?'Nenhum produto com esse nome ou código.':'Nenhum produto na base. Crie em Produtos.'}</div>`;
  $('#planSeq').checked=pl.seq!==false;$('#planNear').checked=pl.near!==false;
  $('#planRows').innerHTML=L.map((r,k)=>{const p=P.find(x=>x.id===r.id);return `<div class="plan-item plan-row" data-plan-row="${esc(r.id)}"><span class="plan-ord"><button type="button" data-plan-mv="-1" ${k?'':'disabled'} aria-label="Subir ${esc(p.name)}">▲</button><b>${k+1}</b><button type="button" data-plan-mv="1" ${k<L.length-1?'':'disabled'} aria-label="Descer ${esc(p.name)}">▼</button></span><span class="pcard-mark" aria-hidden="true" style="background:${esc(r.color)};color:#04121c">${esc(initials(p.name))}</span>
      <span>${p.code?`<span class="pcode">${esc(p.code)}</span>`:''}<b>${esc(p.name)}</b><small>${esc((p.units||0)*r.qty)} peça(s) no encaixe</small></span>
      <input type="color" value="${esc(r.color)}" data-plan-color aria-label="Cor de ${esc(p.name)}" title="Cor das peças deste produto no encaixe">
      <label class="f"><input type="number" min="1" step="1" value="${esc(r.qty)}" data-plan-qty aria-label="Quantidade de ${esc(p.name)}"></label>
      <button type="button" class="icon pcard-del" data-plan-del aria-label="Tirar ${esc(p.name)} do planejamento" title="Tirar do planejamento"><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg></button>
      <label class="plan-rule">Regra de chapa<select data-plan-rule aria-label="Regra de chapa de ${esc(p.name)}">${[['','Livre'],['isolate','Chapa exclusiva (sem outros produtos)'],['together','Tudo na mesma chapa (o que não couber fica de fora)']].map(([v,t])=>`<option value="${v}" ${(r.rule||'')===v?'selected':''}>${t}</option>`).join('')}</select></label></div>`}).join('')
    ||'<div class="board-empty"><b>Planejamento vazio.</b>Adicione produtos da lista ao lado.</div>';
  const units=planUnits(pl),prods=L.reduce((a,r)=>a+r.qty,0);
  $('#planInfo').textContent=L.length+' produto(s) · '+units+' peça(s)';
  [$('#planSend'),$('#planClear')].forEach(b=>{b.disabled=!L.length});
  $('#planSide').innerHTML=`<div class="psum"><div class="psum-hd"><span class="pcard-mark" aria-hidden="true">${esc(initials(pl.name))}</span><div><b>${esc(pl.name)}</b><span class="st-row">${stTag(pl)}</span><span>${pl.sentAt?'Enviado ao encaixe em '+esc(dt(pl.sentAt)):'Ainda não enviado'}</span></div></div>
    <dl class="psum-dl"><div><dt>Produtos</dt><dd>${esc(L.length)}</dd></div><div><dt>Unidades de produto</dt><dd>${esc(prods)}</dd></div><div><dt>Peças no encaixe</dt><dd>${esc(units)}</dd></div></dl>
    ${pl.nestAt?`<div class="plan-saved"><b>Encaixe salvo</b><span>${esc(whenLabel(pl.nestAt))} · ${esc(pl.nestSheets||0)} chapa(s)</span>${pl.nestDef?`<small class="plan-def">${esc(pl.nestDef)}</small>`:''}<button type="button" data-plan-open>Abrir encaixe salvo</button></div>`:''}
    ${cutPanel(pl)}
    <button type="button" class="pri" data-plan-send ${L.length?'':'disabled'}>Enviar para o encaixe</button>
    <button type="button" data-plan-dup>Duplicar planejamento</button>
    <div class="msg">Enviar troca as peças da área de encaixe pelas deste planejamento. Depois, em Encaixar, confira chapa, espaço, margem, rotação e tempo.</div>
    <button type="button" class="psum-del" data-del-plan="${esc(pl.id)}"><svg class="ic" aria-hidden="true"><use href="#i-trash"/></svg>Excluir planejamento</button></div>`}
function planSave(){autosave();renderPlan()}
function newPlan(){let n=plans().length+1,name='PLANEJAMENTO-'+n;while(plans().some(p=>p.name===name))name='PLANEJAMENTO-'+(++n);
  const p={id:nid('pl'),name,createdAt:new Date().toISOString(),items:[]};plans().push(p);PL.id=p.id;hist('plan.create',{id:p.id,name});planSave();
  const el=$('#planName');el.focus();el.select()}
async function deletePlan(id){const p=plans().find(x=>x.id===id);if(!p)return;
  const mesa=curProj(),noEncaixe=!!mesa&&mesa.plan===id,n=noEncaixe?S.parts.filter(q=>!q.guest).length:0;
  if(!await ask('Excluir o planejamento “'+p.name+'” ('+planItems(p).length+' produto(s))?\n\nOs produtos continuam na base; só o planejamento sai.'+(noEncaixe?'\n\nEle está na área de encaixe: as '+n+' peça(s) e o encaixe calculado também saem.':''),'Excluir planejamento',true))return;
  S.store.plans=plans().filter(x=>x!==p);if(PL.id===id)PL.id=null;hist('plan.delete',{id,name:p.name});if(noEncaixe)clearNest();planSave();toast('Planejamento '+p.name+' excluído.','ok')}
$('#planNew').onclick=newPlan;
$('#planSearch').addEventListener('input',renderPlan);
$('#planFilter').addEventListener('input',renderPlan);
$('#planBack').onclick=()=>{PL.id=null;renderPlan()};
$('#planName').addEventListener('input',e=>{const pl=curPlan();if(!pl)return;pl.name=e.target.value.slice(0,120);autosave();const b=$('#planSide .psum-hd b');if(b)b.textContent=pl.name});
$('#planName').addEventListener('change',e=>{const pl=curPlan();if(pl&&!pl.name.trim()){pl.name='Planejamento sem nome';e.target.value=pl.name;planSave()}});
$('#planboard').addEventListener('click',e=>{
  const o=e.target.closest('[data-plan]');if(o){PL.id=o.dataset.plan;renderPlan();return}
  if(e.target.closest('[data-new-plan]')){newPlan();return}
  const pl=curPlan();if(!pl)return;
  const add=e.target.closest('[data-plan-add]');if(add){const it=planItems(pl);it.push({id:add.dataset.planAdd,qty:1,color:freeColor(new Set(it.map(r=>r.color.toLowerCase())))});planSave();return}
  const del=e.target.closest('[data-plan-del]');if(del){const id=del.closest('[data-plan-row]').dataset.planRow;pl.items=planItems(pl).filter(r=>r.id!==id);planSave();return}
  const mv=e.target.closest('[data-plan-mv]');if(mv){const it=planItems(pl),i=it.findIndex(r=>r.id===mv.closest('[data-plan-row]').dataset.planRow),j=i+(+mv.dataset.planMv);
    if(i>=0&&j>=0&&j<it.length){[it[i],it[j]]=[it[j],it[i]];planSave()}}});
function planOpt(k,v){const pl=curPlan();if(!pl)return;pl[k]=v;const mesa=curProj();if(mesa&&mesa.plan===pl.id)mesa[k]=v;planSave()}
$('#planSeq').onchange=e=>planOpt('seq',e.target.checked);
$('#planNear').onchange=e=>planOpt('near',e.target.checked);
const prodRules=pl=>({isolate:planItems(pl).filter(r=>r.rule==='isolate').map(r=>r.id),together:planItems(pl).filter(r=>r.rule==='together').map(r=>r.id)});
$('#planRows').addEventListener('change',e=>{const pl=curPlan(),cl=e.target.closest('[data-plan-color]');
  const rl=e.target.closest('[data-plan-rule]');if(rl&&pl){const r=planItems(pl).find(x=>x.id===rl.closest('[data-plan-row]').dataset.planRow);if(r){r.rule=rl.value||undefined;const m=curProj();if(m&&m.plan===pl.id)m.prodRules=prodRules(pl);planSave()}return}if(cl&&pl){const r=planItems(pl).find(x=>x.id===cl.closest('[data-plan-row]').dataset.planRow);if(!r)return;
    const c=cl.value.toLowerCase(),dup=planItems(pl).find(x=>x!==r&&x.color.toLowerCase()===c);
    if(dup){toast('Esta cor já é de '+((prodIdx().find(p=>p.id===dup.id)||{}).name||'outro produto')+' neste planejamento. Escolha outra.','bad');cl.value=r.color;return}
    r.color=cl.value;planSave();return}
  const el=e.target.closest('[data-plan-qty]');if(!el||!pl)return;const r=planItems(pl).find(x=>x.id===el.closest('[data-plan-row]').dataset.planRow);if(!r)return;
  r.qty=Math.max(1,Math.min(100000,Math.round(+el.value||1)));planSave()});
$('#planClear').onclick=async()=>{const pl=curPlan();if(pl&&await ask('Tirar todos os produtos de “'+pl.name+'”?','Limpar',true)){pl.items=[];planSave()}};
async function sendPlan(){const pl=curPlan();if(!pl)return;const L=planItems(pl);if(!L.length)return;
  await prodFlush();
  const docs=[];for(const r of L){try{docs.push({r,d:await api('/api/product/'+r.id)})}catch(e){toast('Não foi possível ler o produto: '+e.message,'bad');return}}
  const n=docs.reduce((a,{r,d})=>a+(d.parts||[]).reduce((q,p)=>q+Math.max(1,Math.round(num(p.qty,1)))*r.qty,0),0),old=S.parts.filter(p=>!p.guest).length;
  if(!n){toast('Os produtos deste planejamento não têm peças.','bad');return}
  if(!await ask(`Enviar “${pl.name}” para o encaixe: ${n} peça(s) de ${L.length} produto(s)?`+(old?`\n\nAs ${old} peça(s) que estão hoje na área de encaixe saem e o encaixe calculado é descartado.`:''),'Enviar',!!old))return;
  cancelNest();
  const parts=[];let uid=0;
  for(const[rank,{r,d}]of docs.entries()){const pn=String(d.name||'Produto');
    for(const p0 of d.parts||[]){const{sketch,src,...p}=normPart(p0);   // esboço fica no produto: encaixe e arquivos de corte só levam o contorno
      parts.push({...p,prodRev:Number.isInteger(d.rev)?d.rev:0,prodPart:p0.id,geo:geoOf(p0),id:++uid,qty:p.qty*r.qty,on:true,mirror:!!p0.mirror,rot:PROD_ROT.some(x=>x[0]===p0.rot)?p0.rot:'auto',gap:p0.gap==null?null:Math.max(0,num(p0.gap,0)),mar:p0.mar==null?null:Math.max(0,num(p0.mar,0)),
        name:pn+' · '+p.name,groupId:'',color:r.color,pick:false,fileId:'',projectId:S.projectId,product:r.id,rank})}}
  S.parts=parts;S.uid=uid;S.files=[];S.links=[];S.res=null;S.snap=null;S.pdf=null;S.savedNest=null;S.prodStale=[];$('#staleMsg').hidden=true;
  pl.sentAt=new Date().toISOString();const mesa=curProj();if(mesa){mesa.product=pl.name;mesa.plan=pl.id;mesa.seq=pl.seq!==false;mesa.near=pl.near!==false;mesa.prodRules=prodRules(pl)}   // nome no relatório/exportação; Salvar encaixe grava neste planejamento
  hist('plan.send',{id:pl.id,name:pl.name,products:L.map(r=>({id:r.id,name:(prodIdx().find(p=>p.id===r.id)||{}).name,qty:r.qty})),parts:n});
  render();autosave();showView('encaixe');toast(n+' peça(s) de '+pl.name+' no encaixe. Confira a configuração e clique em Encaixar.','ok')}
$('#planSend').onclick=()=>sendPlan().catch(e=>toast(e.message,'bad'));
document.addEventListener('click',e=>{if(e.target.closest('[data-plan-open]'))openPlanNest().catch(x=>toast(x.message,'bad'));if(e.target.closest('[data-plan-send]'))sendPlan().catch(x=>toast(x.message,'bad'));const d=e.target.closest('[data-del-plan]');if(d)deletePlan(d.dataset.delPlan).catch(x=>toast(x.message,'bad'))});

/* Abre o encaixe salvo do planejamento: peças, chapas e posições voltam para a área de encaixe. */
async function openPlanNest(){const pl=curPlan();if(!pl||!pl.nestAt)return;
  const old=S.parts.filter(p=>!p.guest).length,same=(curProj()||{}).plan===pl.id;
  if(old&&!same&&!await ask('Abrir o encaixe salvo de “'+pl.name+'”? As '+old+' peça(s) da área de encaixe saem.','Abrir',true))return;
  let d;try{d=await api('/api/plan/'+pl.id)}catch(e){toast(e.message,'bad');return}
  if(!d.nest||!Array.isArray(d.parts)){toast('Este planejamento não tem encaixe salvo no servidor.','bad');return}
  cancelNest();
  S.parts=d.parts.map(p=>({...normPart(p),gap:p.gap==null?null:num(p.gap,0),mar:p.mar==null?null:num(p.mar,0),rank:num(p.rank,0)}));S.uid=Math.max(0,num(d.uid,0),...S.parts.map(p=>p.id));
  S.groups={};for(const k in d.groups||{}){const g=d.groups[k]||{};S.groups[k]={w:num(g.w,3000),h:num(g.h,1250)}}
  S.seq=d.seq||{};S.files=[];S.links=[];S.savedNest=d.nest;S.res=null;S.snap=null;S.pdf=null;
  const mesa=curProj();if(mesa){mesa.product=pl.name;mesa.plan=pl.id;mesa.seq=pl.seq!==false;mesa.near=pl.near!==false;mesa.prodRules=prodRules(pl)}
  if(!openSavedNest(false)){render();autosave();return}
  render();autosave();showView('encaixe');showResult();toast('Encaixe de '+pl.name+' aberto.','ok');checkProdStale()}

/* Prévia e PDF do mapa de corte: mesmos rótulos. Simples lista produtos; detalhado lista cada peça. */
const simpleStats=(occ,area)=>({occ:m2txt(occ),util:pctxt(area?occ/area*100:null),ref:m2txt(area-occ)+' ('+pctxt(area?(area-occ)/area*100:null)+')'});
function mapSub(m){const t=m.totals;return ['Mapa de corte',t.sheets+' chapa(s)',m.whenLabel,...m.pedido.map(r=>r[0]+': '+r[1])].join('  ·  ')}
function sheetCaption(o){return o.key+' · '+mmxt(o.w)+' × '+mmxt(o.h)+' mm · '+m2txt(o.area)}
function extentLine(o){return o.extent==null?'':'Comprimento usado '+mmxt(o.extent)+' mm'}
function chipTxt(l,full){const size=full&&l.w!=null?' · '+mmxt(l.w)+'×'+mmxt(l.h)+(l.holes?' · '+l.holes+' furo'+(l.holes>1?'s':''):''):'';return l.name+size+' ('+l.pcs+')'}
function cardLegend(o,full){return full?(o.pieces||[]).map(c=>({color:c.color,name:c.name,pcs:c.n,w:c.w,h:c.h,holes:c.holes||0})):o.legend}
function detailRaw(m){
  const t=m.totals,fails=m.groups.flatMap(g=>g.fail);
  const raw=['Peças pedidas '+t.requested+' · encaixadas '+t.placed+' · de fora '+t.failed,
    'Espaço '+(m.gapTxt||mmxt(m.opt.gap)+' mm')+' · Margem '+(m.marTxt||mmxt(m.opt.mar)+' mm')+(m.preset?' · Preset '+m.preset:''),
    'Rotação: '+m.rotLabel];
  if(m.rulesText) raw.push(m.rulesText);
  if(fails.length) raw.push('Fora do encaixe: '+fails.map(f=>f.name+' × '+f.n+' ('+(f.why==='junto'?'não coube na mesma chapa do conjunto':'não cabe na chapa')+')').join('; ')+'.');
  raw.push('Área usada é a área líquida das peças, com furos descontados. O refugo é a chapa menos essa área: margem, espaçamento, furos e vazio.');
  return raw}
function detailLines(m){return detailRaw(m).flatMap(s=>wrapText(s,8,CW))}
function sumVals(m){const t=m.totals,st=simpleStats(t.occ,t.sheetArea);return [['ÁREA DE CHAPA UTILIZADA',st.occ+' de '+m2txt(t.sheetArea),'blue'],['APROVEITAMENTO',st.util,'green'],['REFUGO',st.ref,'orange']]}
function cardVals(o){const st=simpleStats(o.occ,o.area);return [['USADO',st.occ,'blue'],['APROVEITAMENTO',st.util,'green'],['REFUGO',st.ref,'orange']]}
function statHtml(vals){return `<div class="rmap-stats">${vals.map(([lab,val,k])=>`<div class="rs rs-${k}"><small>${esc(lab)}</small><b title="${esc(val)}">${esc(val)}</b></div>`).join('')}</div>`}
/* Páginas do relatório: a mesma divisão na prévia e no PDF (chapas por folha = pdfPer). Cada página é a lista de posições em m.order. */
function pageModel(m,full){const per=pdfPer(),n=m.order.length,pages=[];
  for(let i=0;i<n||i===0;i+=per){const ix=[];for(let k=i;k<Math.min(i+per,n);k++)ix.push(k);pages.push(ix)}
  return{per,extra:full?detailLines(m):[],pages}}
const pvFs=n=>n>4?7:n>2?8:10;
function pvOptTxt(m,full){const o=pdfOpts(),pm=pageModel(m,full);
  return[full?'Detalhado':'Simples',pm.per+' por folha',pm.pages.length+(pm.pages.length===1?' folha':' folhas'),o.outline?'peças só contorno':''].filter(Boolean).join(' · ')}
/* Prévia em folhas A4 (595×842 pt, como no PDF): cabeçalho, resumo na 1ª folha, grade de chapas e rodapé com a página. */
function mapHtml(m,full){
  const pm=pageModel(m,full),N=pm.pages.length;
  const head=`<div class="pv-sum"><h2>${esc(m.plan||m.job)}</h2><p class="rmap-sub">${esc(mapSub(m))}</p>${statHtml(sumVals(m))}${pm.extra.map(l=>`<p class="pv-ex">${esc(l)}</p>`).join('')}</div>`;
  return`<div class="pv-pages" id="pvPages">${pm.pages.map((ix,pi)=>{const [cols,rows]=gridFor(ix.length),cards=ix.map(k=>{const o=m.order[k],num=o.nn+' / '+o.total,ex=extentLine(o);
      return`<article class="rcard"><header><b>${esc(o.file)}</b><span>${esc(num)}</span></header><p class="rc-cap">${esc(sheetCaption(o))}</p>${statHtml(cardVals(o))}${ex?`<p class="rc-cap">${esc(ex)}</p>`:''}<p class="sheet-leg">${cardLegend(o,full).map(l=>`<span><i class="sw" style="background:${esc(l.color)}"></i>${esc(chipTxt(l,full))}</span>`).join('')}</p><div class="pv-fig" data-sfig="${esc(o.nn)}"></div></article>`}).join('');
    return`<section class="pv-page" data-pg="${pi+1}" style="--cols:${cols};--rows:${rows};--fs:${pvFs(ix.length)}px"><div class="pv-hd"><b>ENCAIXE / CHAPA</b><span>Relatório de encaixe</span></div>${pi===0?head:''}<div class="pv-grid">${cards}</div><div class="pv-ft"><span>${esc(m.whenLabel)}</span><span>Página ${pi+1} de ${N}</span></div></section>`}).join('')}</div>`}
function simpleHtml(m){return mapHtml(m,false)}
function mountSimple(m){for(const o of m.order){const host=document.querySelector('[data-sfig="'+CSS.escape(String(o.nn))+'"]');if(!host)continue;const c=drawSheet(o.raw,{w:o.w,h:o.h,shape:o.shape},o.mar,o.rem,true,o.extent);c.className='sheetcanvas';host.appendChild(c)}}
/* Resumo do topo da 1ª folha: nome, data/pedido e três caixas (área usada, aproveitamento, refugo). */
const SUMH=82,RGB={dark:'0.15 0.18 0.23',blue:'0.18 0.38 0.66',green:'0.11 0.52 0.32',orange:'0.82 0.38 0.13',line:'0.84 0.86 0.89',soft:'0.96 0.97 0.98',ink:'0.13 0.15 0.18',mute:'0.42 0.45 0.5'};
const rect=(x,y,w,h,rgb,stroke)=>rgb+(stroke?' RG 0.6 w\n':' rg\n')+x.toFixed(2)+' '+y.toFixed(2)+' '+w.toFixed(2)+' '+h.toFixed(2)+' re '+(stroke?'S':'f')+'\n';
const tw=(t,size)=>String(t).length*size*0.53;   // largura aproximada na Helvetica
function statBoxes(x,top,w,h,fs,vals){const g=4,bw=(w-2*g)/3;let o='';
  vals.forEach(([lab,val,rgb],i)=>{const bx=x+i*(bw+g);const ls=fs*0.68,vs=fs*1.1;o+=rect(bx,top-h,bw,h,RGB[rgb])+'1 1 1 rg\n'+T(bx+5,top-3-ls,clipText(lab,bw-6,ls),ls,'F2')+T(bx+5,top-h+fs*0.42,clipText(val,bw-6,vs),vs,'F2')});return o}
function simpleHead(m,top,extra){
  let o=RGB.ink+' rg\n'+T(ML,top-18,clipText(m.plan||m.job,CW,18),18,'F2')+RGB.mute+' rg\n'+T(ML,top-31,clipText(mapSub(m),CW,8),8,'F1');
  o+=statBoxes(ML,top-38,CW,34,12,sumVals(m));
  (extra||[]).forEach((ln,i)=>{o+=RGB.ink+' rg\n'+T(ML,top-SUMH-10-i*12,ln,8,'F1')});
  return o}
function headRoom(extra){return SUMH+(extra&&extra.length?extra.length*12+8:0)}
/* Cartão da chapa: faixa, linha com material/medida/m² da chapa, três caixas, produtos ou peças, desenho com cotas. */
function simpleCard(o,im,x,top,w,h,fs,full){const pad=6,bh=fs*2.2,num=o.nn+' / '+o.total;
  let s=rect(x,top-h,w,h,'1 1 1')+rect(x,top-h,w,h,RGB.line,true)+rect(x,top-bh,w,bh,RGB.dark)+'1 1 1 rg\n'+T(x+pad,top-bh/2-fs*0.38,clipText(o.file,w-tw(num,fs)-3*pad,fs*1.05),fs*1.05,'F2')+T(x+w-pad-tw(num,fs),top-bh/2-fs*0.38,num,fs,'F2');
  let y=top-bh-pad,cs=Math.max(6,fs*0.8);
  s+=RGB.mute+' rg\n'+T(x+pad,y-cs,clipText(sheetCaption(o),w-2*pad,cs),cs,'F1');y-=cs+3;
  const ex=extentLine(o);if(ex){s+=RGB.ink+' rg\n'+T(x+pad,y-cs,clipText(ex,w-2*pad,cs),cs,'F1');y-=cs+3}
  const sh=fs*2.6;s+=statBoxes(x+pad,y,w-2*pad,sh,fs,cardVals(o));y-=sh+pad;
  const ls=fs*0.85,lh=ls+4,lines=[[]];let cx=0;
  for(const l of cardLegend(o,full)){const t=chipTxt(l,full),cw=ls+3+tw(t,ls)+8;if(cx+cw>w-2*pad&&lines[lines.length-1].length){lines.push([]);cx=0}lines[lines.length-1].push([l,t]);cx+=cw}
  const show=lines.slice(0,2),hidden=lines.slice(2).reduce((a,r)=>a+r.length,0);
  show.forEach(row=>{let lx=x+pad;row.forEach(([l,t],k)=>{const last=k===row.length-1&&hidden&&row===show[show.length-1];
    s+=hexRgb(l.color).map(v=>v.toFixed(3)).join(' ')+' rg\n'+lx.toFixed(2)+' '+(y-ls).toFixed(2)+' '+ls.toFixed(2)+' '+ls.toFixed(2)+' re f\n'+RGB.ink+' rg\n'+T(lx+ls+3,y-ls+1,t+(last?'  +'+hidden:''),ls,'F1');lx+=ls+3+tw(t,ls)+8});y-=lh});
  const ih=Math.max(12,y-(top-h)-pad),iw=w-2*pad;  let dw=iw,dh=im.h*(dw/im.w);if(dh>ih){dh=ih;dw=im.w*(dh/im.h)}
  return s+`q ${dw.toFixed(2)} 0 0 ${dh.toFixed(2)} ${(x+pad+(iw-dw)/2).toFixed(2)} ${(top-h+pad+(ih-dh)/2).toFixed(2)} cm /Im${im.idx} Do Q\n`}
function canvasJpeg(canvas){
  const url=canvas.toDataURL('image/jpeg',0.84),bin=atob(url.split(',')[1]),data=new Uint8Array(bin.length);
  for(let i=0;i<bin.length;i++)data[i]=bin.charCodeAt(i);
  if(data[0]!==0xFF||data[1]!==0xD8) throw Error('Falha ao desenhar a chapa para o PDF.');
  return {w:canvas.width,h:canvas.height,data};
}
function mapPdf(m,full){const images=[],blocks=[],extra=full?detailLines(m):[],room=headRoom(extra);
  const cells=m.order.map(o=>{const im=canvasJpeg(drawSheet(o.raw,{w:o.w,h:o.h,shape:o.shape},o.mar,o.rem,true,o.extent));im.idx=images.length;images.push(im);return{o,im}});
  pageModel(m,full).pages.forEach((ix,pi)=>{const pc=ix.map(k=>cells[k]),first=pi===0,[cols,rows]=gridFor(pc.length),fs=pc.length>4?7:pc.length>2?8:10;
    blocks.push({h:PH-MT-MB-1,draw(top){let o=first?simpleHead(m,top,extra):'';const t0=top-(first?room:0),gap=8,cw=(CW-gap*(cols-1))/cols,ch=(t0-MB-2-gap*(rows-1))/rows;
      pc.forEach((c,k)=>{o+=simpleCard(c.o,c.im,ML+(k%cols)*(cw+gap),t0-Math.floor(k/cols)*(ch+gap),cw,ch,fs,full)});return o}})})
  return paintPages(blocks,images,m.whenLabel)}
function simplePdf(m){return mapPdf(m,false)}
/* Módulos opcionais: módulo de local/<nome> registra a tela em NestLocal.views[<nome>] (definido no topo). */
async function loadModules(){let m={};try{m=await api('/api/modules')}catch(e){}
  MODS=m;   // o editor de peças (~770 KB) só baixa ao abrir: ensureEditor
  if(PR.doc)renderProduct();if(S.ready)render();   // botões de chapa no encaixe dependem de MODS.editor
  const loc=new Set((m.local||[]).map(x=>x.name));   // módulos de local/: cada um cria o próprio botão (.nav[data-local]) e tela
  document.querySelectorAll('.nav[data-local]').forEach(b=>{b.hidden=!loc.has(b.dataset.local)});navMobile();
  if(NestLocal.views[mainEl.dataset.view]&&!loc.has(mainEl.dataset.view))showView('produtos');
  for(const x of m.local||[])for(const src of x.page||[]){if($('script[src="'+src+'"],link[href="'+src+'"]'))continue;
    if(src.endsWith('.css')){const ln=document.createElement('link');ln.rel='stylesheet';ln.href=src;document.head.appendChild(ln)}
    else{const sc=document.createElement('script');sc.src=src;document.body.appendChild(sc)}}}

/* Projeto da versão anterior vira produto: mesmas peças (quantidade, giro, espelhamento, material, espessura). */
async function oldToProduct(pid){const p=S.store.projects.find(x=>x.id===pid);if(!p)return;
  let d;try{d=await api('/api/project/'+pid)}catch(e){toast(e.message,'bad');return}
  const parts=(d.parts||[]).map(normPart).filter(q=>!q.guest);if(!parts.length){toast('O projeto '+p.code+' não tem peças.','bad');return}
  const name=(p.code+' · '+p.product).slice(0,120);
  if(!await ask('Criar o produto “'+name+'” com as '+parts.length+' peça(s) do projeto antigo?\n\nO projeto continua guardado em data/.','Importar',false))return;
  await prodFlush();const id=nid('pr'),now=new Date().toISOString();let uid=0;
  const P=parts.map(q=>({rings:q.rings,w:q.w,h:q.h,A:q.A,holes:q.holes,...(q.pk?{pk:q.pk}:{}),...(q.ln?{ln:q.ln}:{}),id:++uid,sig:q.sig,qty:q.qty,mirror:!!q.mirror,rot:PROD_ROT.some(r=>r[0]===q.rot)?q.rot:'auto',gap:null,mar:null,mat:q.mat,th:q.th,name:q.name,fileId:q.fileId||''}));
  const code=String(p.code||'').trim().slice(0,40);
  try{await api('/api/product/'+id,{name,code,uid,files:d.files||[],parts:P,createdAt:now})}catch(e){toast(e.message,'bad');return}
  prodIdx().push({id,name,code,parts:P.length,units:P.reduce((a,q)=>a+q.qty,0),createdAt:now});autosave();hist('product.from_project',{id,project:pid,name});
  await openProduct(id);toast('Produto '+name+' criado a partir do projeto antigo.','ok')}
document.addEventListener('click',e=>{const b=e.target.closest('[data-old]');if(b)oldToProduct(b.dataset.old).catch(x=>toast(x.message,'bad'))});

/* ---------- pedido, status e corte do planejamento ---------- */
const PLAN_ST=[['planejado','Planejado'],['encaixado','Encaixado'],['em_corte','Em corte'],['cortado','Cortado'],['entregue','Entregue']];
const planStatus=p=>PLAN_ST.some(x=>x[0]===p.status)?p.status:'planejado';
const today=()=>new Date().toISOString().slice(0,10);
const late=p=>!!p.due&&p.due<today()&&planStatus(p)!=='entregue';
const dueTxt=d=>{const[y,m,dd]=String(d).split('-');return dd&&m?dd+'/'+m+'/'+y:d};
const stTag=p=>`<span class="st st-${planStatus(p)}">${esc((PLAN_ST.find(x=>x[0]===planStatus(p))||[])[1])}</span>${late(p)?'<span class="st st-atrasado">Atrasado</span>':''}`;
function cutPanel(pl){const L=pl.cutList||[];if(!L.length)return'';const cut=pl.cut||{},n=L.filter(c=>cut[c.nn]).length;
  return `<div class="plan-saved"><b>Corte · ${n} de ${L.length} chapa(s)</b><div class="cut-bar"><i style="width:${Math.round(n/L.length*100)}%"></i></div>
    <div class="cut-list">${L.map(c=>`<label class="f chk"><input type="checkbox" data-cut="${esc(c.nn)}" ${cut[c.nn]?'checked':''}> Chapa ${esc(c.nn)} · ${esc(c.key)} · ${esc(c.products.join(', '))}</label>`).join('')}</div></div>`}
document.addEventListener('change',e=>{const pl=curPlan();if(!pl)return;
  const f=e.target.closest('[data-plf]');if(f){pl[f.dataset.plf]=f.value.trim().slice(0,400);if(f.dataset.plf==='status')pl.statusAt=new Date().toISOString();planSave();return}
  const c=e.target.closest('[data-cut]');if(c){pl.cut=pl.cut||{};if(c.checked)pl.cut[c.dataset.cut]=new Date().toISOString();else delete pl.cut[c.dataset.cut];
    const L=pl.cutList||[],n=L.filter(x=>pl.cut[x.nn]).length;
    if(planStatus(pl)!=='entregue')pl.status=n===0?'encaixado':n<L.length?'em_corte':'cortado';hist('plan.cut',{id:pl.id,sheet:c.dataset.cut,cut:c.checked});planSave()}});
document.addEventListener('click',e=>{const sf=e.target.closest('[data-stf]');if(sf){PL.stf=sf.dataset.stf;renderPlan();return}
  if(e.target.closest('[data-plan-dup]')){const pl=curPlan();if(!pl)return;
    const p={id:nid('pl'),name:(pl.name+' (cópia)').slice(0,120),createdAt:new Date().toISOString(),items:planItems(pl).map(r=>({...r})),seq:pl.seq,near:pl.near,client:pl.client,op:'',due:'',notes:pl.notes,status:'planejado'};
    plans().push(p);PL.id=p.id;hist('plan.create',{id:p.id,name:p.name,from:pl.id});planSave();toast('Planejamento duplicado. Ajuste nome, OP e entrega.','ok');return}
  if(e.target.closest('[data-prod-dup]'))dupProduct().catch(x=>toast(x.message,'bad'))});
async function dupProduct(){if(!PR.id)return;await prodFlush();const d=PR.doc,id=nid('pr'),now=new Date().toISOString(),name=(d.name+' (cópia)').slice(0,120);
  try{await api('/api/product/'+id,{name,code:'',uid:d.uid,files:d.files,parts:d.parts,params:d.params,createdAt:now})}catch(e){toast(e.message,'bad');return}   // a cópia nasce sem código: não repete o do original
  prodIdx().push({id,name,code:'',parts:d.parts.length,units:d.parts.reduce((a,p)=>a+p.qty,0),createdAt:now});autosave();hist('product.create',{id,name,from:PR.id});
  await openProduct(id);toast('Produto duplicado.','ok')}

/* Editor de peças sob demanda: css + ES module na 1ª abertura (o módulo define window.PartEditor ao carregar). */
let EDITOR_P=null;
function ensureEditor(){if(window.PartEditor)return Promise.resolve(window.PartEditor);
  if(!MODS.editor)return Promise.reject(Error('O editor de peças não está disponível.'));
  return EDITOR_P||(EDITOR_P=new Promise((ok,no)=>{
    const ln=document.createElement('link');ln.rel='stylesheet';ln.href='/editor/editor.css';document.head.appendChild(ln);
    const sc=document.createElement('script');sc.type='module';sc.src='/editor/editor.js';
    const falhou=()=>{EDITOR_P=null;sc.remove();ln.remove();no(Error('O editor de peças não carregou. Tente de novo.'))};   // próxima abertura tenta de novo
    sc.onload=()=>window.PartEditor?ok(window.PartEditor):falhou();sc.onerror=falhou;document.head.appendChild(sc)}))}
/* ---------- Editor de Peças (módulo opcional editor/, docs/EDITOR-CONTRATO.md §6/§7) ----------
   O editor trabalha numa cópia e nunca chama /api: quem grava é aqui, com a rev do produto (409 = recarregar, nunca sobrescrever). */
const PART_GEO=['rings','w','h','A','holes','pk','sketch','geo','src','ln'];   // o que o editor recalcula; o resto da peça (id, qty, giro, material...) fica
function withGeo(old,q){const n={};for(const[k,v]of Object.entries(old))if(!PART_GEO.includes(k))n[k]=v;
  for(const k of PART_GEO)if(q[k]!=null)n[k]=q[k];n.sig=partSig(n);return normPart(n)}
async function openPartEditor(id){let E;try{E=await ensureEditor()}catch(e){toast(e.message,'bad');return}
  if(PR.ro){toast('Produto em edição no '+PR.ro+': o editor de peças só abre depois de Assumir edição.','bad');return}
  await prodFlush();const pid=PR.id;if(!PR.doc||!PR.doc.parts.some(p=>p.id===id))return;
  E.open({product:JSON.parse(JSON.stringify({id:pid,rev:PR.rev,...prodPayload()})),partId:id,calc:{makeParts,partSig},
    onSave:x=>editorSave(pid,id,x||{}),
    onClose:()=>{$('#partEditor').hidden=true;if(PR.stale&&PR.id===pid){PR.stale=false;openProduct(pid).catch(e=>toast(e.message,'bad'))}},
    onGenerateVariants:v=>genVariants(pid,v),library:LIB,onExport:editorExport,nestInfo:nestInfo(pid)})}
/* Planejamentos enviados/encaixados que levam este produto (aviso "Saída para o encaixe" do editor). */
const nestInfo=pid=>plans().filter(pl=>(pl.sentAt||pl.nestAt)&&(pl.items||[]).some(r=>r&&r.id===pid)).map(pl=>({plan:pl.id,name:String(pl.name||''),at:pl.nestAt||pl.sentAt}));
/* Biblioteca de peças-modelo: data/part_<id>.json (servidor confere) + índice {id,name,createdAt} em store.json "library". */
const libIdx=()=>S.store.library||(S.store.library=[]);
const LIB={
  async list(){const L=libIdx().slice(),D=await Promise.all(L.map(x=>api('/api/part/'+x.id).then(d=>d,()=>null)));   // arquivo sumido ou ilegível: fica fora
    return L.map((x,i)=>({id:x.id,name:String(x.name),part:D[i]&&D[i].part})).filter(x=>x.part&&Array.isArray(x.part.rings))},
  async add({name,part}={}){const nm=String(name||'').trim().slice(0,120);if(!nm)throw Error('Dê um nome à peça-modelo.');
    if(!part||!Array.isArray(part.rings)||!part.rings.length)throw Error('Peça-modelo sem contorno.');
    const{id:_,qty,rot,mirror,gap,mar,fileId,pick,on,...p}=part,id=nid('pm'),now=new Date().toISOString();   // só a peça; nada do produto de onde veio
    await api('/api/part/'+id,{name:nm,part:p});
    libIdx().push({id,name:nm,createdAt:now});autosave();hist('library.add',{id,name:nm});return{id,name:nm}},
  async remove(id){const ix=libIdx().find(x=>x.id===id);if(!ix)return false;
    await api('/api/part/'+id+'/delete',{});S.store.library=libIdx().filter(x=>x!==ix);autosave();hist('library.remove',{id,name:ix.name});return true}};
/* "DXF de desenho" (com cotas) gerado pelo editor: só baixa, separado dos arquivos de corte. */
const EXPORT_TYPES={dxf:'application/dxf',svg:'image/svg+xml',txt:'text/plain',json:'application/json'};
function editorExport({name,text,type}={}){
  if(typeof text!=='string'||!text)throw Error('Nada para exportar.');
  if(text.length>50*1024*1024)throw Error('Arquivo grande demais para exportar.');
  let nm=safeName(String(name||'desenho')).replace(/^[._]+/,'')||'desenho',ext=(nm.match(/\.(\w+)$/)||[])[1];ext=ext&&EXPORT_TYPES[ext.toLowerCase()]?ext.toLowerCase():null;
  if(!ext){ext=Object.keys(EXPORT_TYPES).find(k=>EXPORT_TYPES[k]===type)||'dxf';nm+='.'+ext}
  dl(nm,text,EXPORT_TYPES[ext]);hist('product.drawing_export',{id:PR.id,name:nm});return nm}
async function editorSave(pid,id,{part,params,variants,rebuilt}){
  if(PR.id!==pid||!PR.doc)throw Error('O produto foi fechado: nada foi gravado.');
  const i=PR.doc.parts.findIndex(p=>p.id===id);if(i<0)throw Error('A peça não existe mais neste produto.');
  if(!part||!Array.isArray(part.rings)||!part.rings.length)throw Error('Peça sem contorno: nada foi gravado.');
  if(params!=null&&!Array.isArray(params))throw Error('Parâmetros inválidos: nada foi gravado.');
  if(variants!=null&&!Array.isArray(variants))throw Error('Variantes inválidas: nada foi gravado.');
  if(rebuilt!=null&&!Array.isArray(rebuilt))throw Error('Peças reconstruídas inválidas: nada foi gravado.');
  for(const q of rebuilt||[]){const k=PR.doc.parts.findIndex(p=>p.id===(q&&q.id));
    if(k<0||k===i||!Array.isArray(q.rings)||!q.rings.length)throw Error('Peça reconstruída inválida ('+String(q&&q.id)+'): nada foi gravado.')}
  const old=PR.doc.parts[i],oldParts=PR.doc.parts.slice(),oldParams=PR.doc.params,oldVar=PR.doc.variants;
  PR.doc.parts[i]=withGeo(old,part);if(params)PR.doc.params=params;
  // "Aplicar a todas as peças": das outras peças troca só a geometria (esboço, nome, qtd... ficam); uma gravação só
  for(const q of rebuilt||[]){const k=PR.doc.parts.findIndex(p=>p.id===q.id),n={...PR.doc.parts[k]};delete n.pk;delete n.ln;   // piques vêm do esboço da peça reconstruída, como o contorno
    for(const f of ['rings','w','h','A','holes','pk','ln','geo'])if(q[f]!=null)n[f]=q[f];n.sig=partSig(n);PR.doc.parts[k]=normPart(n)}
  // tabela de variantes: o produto já gerado de cada uma (product) é do app e fica
  if(variants)PR.doc.variants=variants.map(v=>{const o=(oldVar||[]).find(x=>x.id===String(v&&v.id));return{id:String(v&&v.id),name:String(v&&v.name||v&&v.id||''),set:{...(v&&v.set||{})},...(o&&o.product?{product:o.product}:{})}});
  clearTimeout(PR.t);
  try{await prodSave()}catch(e){PR.doc.parts=oldParts;PR.doc.params=oldParams;PR.doc.variants=oldVar;   // recusado: a tela volta ao gravado
    if(e.status===409&&!/^Em edição/.test(e.message)){PR.stale=true;throw Error('O produto mudou em outra janela: nada foi gravado. Feche o editor para recarregar o produto.')}
    throw e}
  prodSyncIdx();renderProduct();setSaved('salvo','ok');hist('product.part_edit',{id:pid,part:id,name:PR.doc.parts[i].name});
  if(S.parts.some(p=>p.product===pid))checkProdStale();
  return{rev:PR.rev}}
/* Variantes = produtos novos (origin.baseRev = rev da base). Já criada, mesmos valores e baseRev igual à rev atual: nada a fazer;
   senão pede confirmação (e avisa que sobrescreve). Monta todas antes de gravar: erro numa não deixa metade gravada. */
/* Produto do servidor; null se não existe (apagado: o servidor devolve um documento vazio, rev 0, ou 404). */
const prodGet=id=>api('/api/product/'+id).then(d=>d&&Number.isInteger(d.rev)&&d.rev>0?d:null,e=>{if(e.status===404)return null;throw e});
async function genVariants(pid,list){
  if(PR.id!==pid||!PR.doc)throw Error('O produto foi fechado: nenhuma variante foi gravada.');
  if(!window.PartEditor||!Array.isArray(list)||!list.length)return[];
  await prodFlush();const base=PR.doc,old=base.variants||[],now=new Date().toISOString();
  const rows=list.map(v=>{const o=old.find(x=>x.id===String(v.id)&&x.product);return{id:String(v.id),name:String(v.name||v.id).slice(0,120),set:{...(v.set||{})},product:o?o.product:nid('pr'),upd:!!o,same:!!o&&JSON.stringify(o.set||{})===JSON.stringify(v.set||{})}});
  const docs=new Map();for(const r of rows)if(r.upd){const d=await prodGet(r.product);if(d)docs.set(r.id,d);else{r.upd=false;r.same=false;r.product=nid('pr')}}   // produto da variante apagado: vira variante nova
  const todo=rows.filter(r=>!r.upd||!r.same||((docs.get(r.id)||{}).origin||{}).baseRev!==PR.rev);
  if(!todo.length){toast('As variantes já estão atualizadas com a base.','ok');return Object.assign(rows.map(r=>({id:r.id,product:r.product})),{rev:PR.rev})}
  const built=todo.map(r=>{const set={};for(const[k,v]of Object.entries(r.set))set[k.toLowerCase()]=String(v);
    const parts=base.parts.map(p=>{if(!p.sketch)return p;const q=PartEditor.rebuildPart(base,p,r.set);
      if(!q||q.err||!Array.isArray(q.rings))throw Error('Variante '+r.name+', peça '+p.name+': '+(q&&q.err||'não foi possível recalcular'));return withGeo(p,q)});
    return{r,parts,params:(base.params||[]).map(p=>set[p.name.toLowerCase()]!=null?{...p,expr:set[p.name.toLowerCase()]}:p)}});
  const nNew=todo.filter(r=>!r.upd).length,nUpd=todo.length-nNew;
  if(!await ask([nNew?'Criar '+nNew+' produto(s) de variante de “'+base.name+'”?':'',nUpd?'Atualizar '+nUpd+' variante(s) já criada(s)? As peças e os parâmetros delas serão sobrescritos pelos da base.':''].filter(Boolean).join('\n\n'),nUpd?'Atualizar':'Criar',!!nUpd))return[];
  // ordem: variantes primeiro, base (com variants[].product) por último; falha em qualquer passo desfaz o que já foi gravado
  const prevV=base.variants,nextV=[...old.filter(o=>!rows.some(r=>r.id===o.id)),...rows.map(({upd,same,...r})=>r)];
  const baseRev=PR.rev+(JSON.stringify(nextV)!==JSON.stringify(prevV)?1:0),done=[];
  try{
    for(const{r,parts,params}of built){const d=docs.get(r.id);
      const w=await api('/api/product/'+r.product,{name:r.name,code:d&&d.code||'',uid:base.uid,files:base.files,parts,params,origin:{base:pid,variant:r.id,baseRev},createdAt:d&&d.createdAt||now,rev:d?d.rev:0});
      done.push({id:r.product,d,rev:w.rev})}
    base.variants=nextV;await prodSave()}
  catch(e){base.variants=prevV;
    for(const x of done.reverse()){try{if(x.d)await api('/api/product/'+x.id,{...x.d,rev:x.rev});else await api('/api/product/'+x.id+'/delete',{})}catch(e2){}}
    prodSyncIdx();throw e}
  for(const{r,parts}of built){const ix=prodIdx().find(x=>x.id===r.product),info={name:r.name,parts:parts.length,units:parts.reduce((a,p)=>a+p.qty,0),updatedAt:now};
    if(ix)Object.assign(ix,info);else prodIdx().push({id:r.product,createdAt:now,...info})}
  prodSyncIdx();hist('product.variants',{id:pid,name:base.name,baseRev,variants:built.map(b=>({id:b.r.id,name:b.r.name,product:b.r.product}))});
  toast(built.length+' variante(s) gravada(s) como produto.','ok');return Object.assign(rows.map(r=>({id:r.id,product:r.product})),{rev:PR.rev})}

/* Encaixe × produto: a peça enviada guarda prodRev/prodPart/geo. Produto com outra rev e geometria diferente (ou peça
   excluída) = encaixe desatualizado: aviso e exportação bloqueada. Só nome/quantidade mudados não contam. */
const STALE_MSG='Peças alteradas desde o encaixe — reencaixar';
function geoOf(p){const r=L=>(Array.isArray(L)?L:[]).map(q=>[+(+q[0]).toFixed(3),+(+q[1]).toFixed(3)]),s=JSON.stringify([(p.rings||[]).map(r),(p.pk||[]).map(k=>[r(k.r),k.d,k.k])]);
  let a=0x811c9dc5,b=0x01000193^s.length;for(let i=0;i<s.length;i++){const c=s.charCodeAt(i);a=Math.imul(a^c,0x01000193)>>>0;b=Math.imul(b^c,0x5bd1e995)>>>0}
  return a.toString(16).padStart(8,'0')+b.toString(16).padStart(8,'0')}
/* Nome do produto da peça enviada: do arquivo, do índice ou do próprio nome da peça ("Produto · peça"); o id nunca vai para a tela. */
const prodLabel=(p,d)=>String(d&&d.name||(prodIdx().find(x=>x.id===p.product)||{}).name||String(p.name||'').split(' · ')[0]||'Produto');
/* Área de encaixe vazia: o que sendPlan troca, sem as peças novas. Planejamento enviado excluído leva o encaixe junto. */
function clearNest(){cancelNest();
  S.parts=[];S.files=[];S.links=[];S.res=null;S.snap=null;S.pdf=null;S.savedNest=null;S.prodStale=[];$('#staleMsg').hidden=true;$('#staleMsg').textContent='';
  const mesa=curProj();if(mesa){delete mesa.plan;delete mesa.product;delete mesa.prodRules}
  render()}   // render() já agenda a gravação
async function checkProdStale(){
  const mesa=curProj();
  if(mesa&&mesa.plan&&!S.readonly&&!plans().some(p=>p.id===mesa.plan)){clearNest();toast('Planejamento excluído: área de encaixe limpa.','ok');return S.prodStale}   // excluído aqui antes desta versão ou em outro aparelho
  const L=S.parts.filter(p=>p.product&&Number.isInteger(p.prodRev)),docs=new Map(),bad=new Set();
  // falha fechada: produto apagado = desatualizado; sem resposta do servidor = não dá para conferir, bloqueia também
  await Promise.all([...new Set(L.map(p=>p.product))].map(id=>prodGet(id).then(d=>docs.set(id,d||{parts:[]}),()=>docs.set(id,null))));
  for(const p of L){const d=docs.get(p.product);if(d===null){bad.add(prodLabel(p)+' (não foi possível conferir)');continue}
    if(d.rev===p.prodRev)continue;
    const src=(Array.isArray(d.parts)?d.parts:[]).find(x=>x&&x.id===p.prodPart);if(!src||geoOf(src)!==p.geo)bad.add(prodLabel(p,d)+(Number.isInteger(d.rev)?'':' (produto excluído)'))}
  const was=S.prodStale.join('|');S.prodStale=[...bad];
  const msg=STALE_MSG+': '+S.prodStale.join(', ')+'. Envie o planejamento de novo e encaixe.',el=$('#staleMsg');
  el.hidden=!S.prodStale.length;el.textContent=S.prodStale.length?msg:'';   // fica visível até resolver, separado do status do encaixe
  if(S.prodStale.length&&S.prodStale.join('|')!==was)status(msg,true);
  return S.prodStale}
async function staleBlock(){if(!(await checkProdStale()).length)return false;toast(STALE_MSG+' antes de exportar ('+S.prodStale.join(', ')+').','bad');return true}

/* Produto e peça de uma peça do encaixe: o nome é "Produto · peça", mas o produto também pode ter "·". */
function prodPiece(it){const full=String(it.name||''),pn=it.product?((prodIdx().find(x=>x.id===it.product)||{}).name||''):'';
  if(pn&&full.startsWith(pn+' · '))return{prod:pn,piece:full.slice(pn.length+3)};return{prod:pn,piece:full}}
/* Chapas por folha no PDF: 1, 2, 4, 6, 8 ou 12. */
const PER_GRID={1:[1,1],2:[1,2],4:[2,2],6:[2,3],8:[2,4],12:[3,4]};
const gridFor=n=>n<=1?[1,1]:n<=2?[1,2]:n<=4?[2,2]:n<=6?[2,3]:[2,4];   // a folha com menos chapas usa células maiores
/* Automático: o máximo de chapas por folha que ainda fica legível. Legendas longas (muitas peças ou produtos
   numa chapa) pedem célula maior: no máximo 6 por folha. */
function pdfPer(){const v=$('#pdfPer').value;if(v!=='auto')return PER_GRID[+v]?+v:1;
  const L=[];for(const k in S.res||{})for(const sh of S.res[k].sheets)L.push(new Set(sh.placed.map(q=>pdfSimple()?(q.it.product||q.it.name):q.it.id)).size);
  const n=L.length,leg=Math.max(0,...L);if(pdfSimple())return 8;if(n<=1)return 1;if(n<=2)return 2;if(n<=4)return 4;if(n<=6||leg>3)return 6;return 8}

/* ---------- vários aparelhos: trava de edição e mudanças dos outros (POST /api/presence a cada 5 s, só com a aba visível) ----------
   hold = documento da tela (projeto nas telas de encaixe, produto aberto em Produtos, documento de um módulo local via NestLocal); em só leitura vai só
   watch e a faixa oferece Assumir edição (take). Sem resposta: "reconectando…"; o pedido seguinte refaz a trava. */
const NO_PROJ=['produtos','planejamento','presets','sistema','usuarios'];
function curDoc(){const v=mainEl.dataset.view;if(v==='produtos')return PR.id?{kind:'product',id:PR.id}:null;return!NO_PROJ.includes(v)&&!NestLocal.views[v]&&S.projectId?{kind:'project',id:S.projectId}:null}
const docRO=d=>d&&(d.kind==='product'?PR.ro:S.readonly);
function roUI(){const who=docRO(curDoc());$('#roBar').hidden=!who;if(who)$('#roWho').textContent='Em edição no '+who;document.body.classList.toggle('readonly',!!S.readonly)}
/* who vem do servidor e vai só por textContent; lost: esta aba editava e outro aparelho assumiu */
function roSet(k,who,lost){const was=k==='product'?PR.ro:S.readonly;
  if(k==='product'){PR.ro=who||null;if(who)PR.edit=false;if(PR.doc)renderProduct()}else S.readonly=who||false;
  if(who&&!was&&lost)toast(who+' assumiu a edição: o que não foi gravado fica só neste aparelho; aqui agora é só leitura.','bad');roUI()}
/* 409 Em edição numa gravação: só leitura; "assumiu" só se esta aba tinha a trava (no primeiro carregamento nunca) */
function roLost(key,msg){const k=key.split(':')[0],who=msg.replace(/^Em edição:\s*/,'')||'outro aparelho',lost=LK.had===key;
  roSet(k,who,lost);if(!lost)toast('Em edição no '+who+': o que não foi gravado fica só neste aparelho.','bad');LK.had='';LK.last=''}
const dirty=d=>d.kind==='product'?JSON.stringify(prodPayload())!==PR.sent:!!pending()||NEST.busy;
const reloadDoc=d=>(d.kind==='product'?openProduct(d.id):openProject(d.id)).catch(e=>toast(e.message,'bad'));
function redrawStore(){renderCore();renderPresets();const v=mainEl.dataset.view;if(v==='produtos')renderProducts();else if(v==='planejamento')renderPlan()}
const LK={off:false,take:false,last:'',had:'',chk:false,seen:{}};   // had: doc cuja trava esta aba tinha; chk: conferir o doc no próximo pedido
let hbP=null,hbAgain=false;
/* um pedido por vez; quem chama durante um pedido ganha outro logo depois (trava nova não espera 5 s) */
function beat(){if(hbP){hbAgain=true;return hbP}hbP=beat0().catch(()=>{}).finally(()=>{hbP=null;if(hbAgain){hbAgain=false;beat()}});return hbP}
async function beat0(){if(!S.ready&&!OPER)return;
  const lv=NestLocal.views[mainEl.dataset.view],d=lv?null:curDoc(),key=d?d.kind+':'+d.id:'',ro=docRO(d),take=LK.take&&!!ro;LK.take=false;
  const hold=OPER?null:lv?(lv.hold?lv.hold():null):d;   // operador não segura edição   // em só leitura também: o servidor decide e, livre, a aba assume sozinha
  if(LK.last&&LK.last!==key)await(LK.last.startsWith('product:')?prodFlush():flush()).catch(()=>{});   // grava antes de soltar a trava
  let r;try{const q=await fetch('/api/presence',{method:'POST',headers:{'X-Tab':TAB},body:JSON.stringify({tab:TAB,hold,take,watch:d})});if(!q.ok)throw Error(q.status);r=await q.json()}
  catch(e){if(take)LK.take=true;LK.off=true;LK.chk=true;setSaved('reconectando…','bad');return}
  LK.last=d&&hold?key:'';
  if(LK.off){LK.off=false;setSaved('reconectado','ok');if(pending())autosave()}
  for(const[n,rv]of Object.entries(r.local||{})){const w=NestLocal.views[n];if(w&&rv!=null&&rv!==w.rev())Promise.resolve(w.refresh()).catch(()=>{})}
  if(lv&&lv.held)lv.held(r.hold);
  if(!OPER&&Number.isInteger(r.rev)&&r.rev!==S.store.rev&&!pending()){const s=await api('/api/store').catch(()=>null);if(s&&!pending()&&absorb(s))redrawStore()}
  const now=lv?null:curDoc();if(!d||!now||now.kind!==d.kind||now.id!==d.id){roUI();return}   // a tela mudou no meio: o próximo pedido resolve
  const h=r.hold||{},fresh=LK.had!==key||LK.chk;LK.chk=false;
  if(hold){if(h.ok===false){roSet(d.kind,String(h.who||'outro aparelho'),LK.had===key);LK.had='';LK.last=''}
    else{LK.had=key;if(ro){await reloadDoc(d);roSet(d.kind,null)}}}   // assumiu: recarrega ainda em só leitura, depois libera
  /* doc mudou no servidor: em só leitura sempre recarrega; editando, só ao pegar a trava de novo (enquanto ela vale ninguém mais grava) */
  const w=r.watchRev,rev=d.kind==='product'?PR.rev:S.projRev;
  if(Number.isInteger(w)&&w!==rev&&w!==LK.seen[key]&&(docRO(d)||fresh&&!dirty(d))){LK.seen[key]=w;await reloadDoc(d)}
  roUI()}
setInterval(()=>{if(document.visibilityState==='visible')beat()},5000);
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')beat();else LK.chk=true});   // escondida a trava pode vencer: ao voltar confere o doc
$('#roTake').onclick=()=>{LK.take=true;beat()};
addEventListener('pagehide',()=>keep('/api/presence',JSON.stringify({tab:TAB,hold:null,take:false,watch:null})));   // depois das gravações de saída
