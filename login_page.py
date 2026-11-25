"""Página de entrada do acesso remoto (usuário e senha). Gerada de docs/mockup/usuarios-login.html: o visual e as
animações são os do mockup aprovado; só a chamada de login (autenticar) fala com o servidor.
O CSP não deixa script inline: o JS sai em /login.js."""

CSS = r''':root{
  --bg:#0b0f14; --surface:#101720; --sheet:#1b2633; --tx:#f1f5f9; --mu:#9aa9ba; --rule:#283444;
  --ac:#38bdf8; --alt:#6366f1; --ok:#34d399; --warn:#fbbf24; --bad:#fb7185;
  --f-disp:"Bricolage Grotesque","Segoe UI",system-ui,sans-serif;
  --f-body:"Inter","Segoe UI Variable Text","Segoe UI",system-ui,sans-serif;
  --f-mono:"IBM Plex Mono",ui-monospace,Consolas,monospace;
  --ease:cubic-bezier(.22,1,.36,1); --spring:cubic-bezier(.34,1.56,.64,1);
}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--tx);font:15px/1.5 var(--f-body);overflow:hidden;-webkit-font-smoothing:antialiased}
button,input{font:inherit;color:inherit}

@font-face{font-family:"Bricolage Grotesque";src:url("/login-fonte.woff2") format("woff2");font-weight:200 800;font-display:swap}
/* ---------- fundo vivo ---------- */
.bg{position:fixed;inset:0;z-index:0;overflow:hidden;pointer-events:none}
.bg .quilt{position:absolute;inset:-200px;opacity:.5;
  background-image:
    repeating-linear-gradient(45deg,transparent 0 47px,rgba(241,245,249,.035) 47px 48px),
    repeating-linear-gradient(-45deg,transparent 0 47px,rgba(241,245,249,.035) 47px 48px);
  animation:drift 40s linear infinite}
@keyframes drift{to{transform:translate(68px,68px)}}
.bg .glow{position:absolute;width:720px;height:720px;border-radius:50%;left:var(--mx,50%);top:var(--my,45%);
  transform:translate(-50%,-50%);background:radial-gradient(circle,rgba(56,189,248,.16),rgba(99,102,241,.07) 40%,transparent 68%);
  transition:left .9s var(--ease),top .9s var(--ease)}
.bg .orb{position:absolute;border-radius:50%;filter:blur(60px);opacity:.35}
.bg .orb.o1{width:420px;height:420px;background:#0369a1;left:-120px;bottom:-140px;animation:float 14s ease-in-out infinite}
.bg .orb.o2{width:360px;height:360px;background:#4f46e5;right:-100px;top:-120px;animation:float 17s ease-in-out infinite reverse}
@keyframes float{50%{transform:translate(40px,-30px) scale(1.08)}}
.dia{position:absolute;width:10px;height:10px;border:1.5px solid var(--ac);transform:rotate(45deg);opacity:0;animation:rise linear infinite}
@keyframes rise{0%{opacity:0;transform:translateY(0) rotate(45deg)}12%{opacity:.5}100%{opacity:0;transform:translateY(-110vh) rotate(405deg)}}

/* ---------- layout ---------- */
.app{position:relative;z-index:1;min-height:100%;display:grid;place-items:center}
.panel{width:100%}

/* ---------- painel de login ---------- */
.panel{display:flex;align-items:center;justify-content:center;padding:32px 24px;overflow-y:auto}
.card{position:relative;width:100%;max-width:420px;margin:0 auto;padding:44px 38px 32px;border-radius:24px;
  background:linear-gradient(180deg,rgba(16,23,32,.88),rgba(13,19,27,.92));border:1px solid var(--rule);
  box-shadow:0 40px 100px -40px rgba(0,0,0,.8),inset 0 1px 0 rgba(255,255,255,.04);
  backdrop-filter:blur(14px);opacity:0;transform:translateY(24px) scale(.98);animation:cardIn .9s var(--ease) .1s forwards}
@keyframes cardIn{to{opacity:1;transform:none}}
.card::before{content:"";position:absolute;inset:-1px;border-radius:inherit;padding:1px;pointer-events:none;
  background:conic-gradient(from var(--ang,0deg),transparent 0 70%,rgba(56,189,248,.8) 80%,rgba(99,102,241,.6) 88%,transparent 95%);
  -webkit-mask:linear-gradient(#000 0 0) content-box,linear-gradient(#000 0 0);-webkit-mask-composite:xor;mask-composite:exclude;
  animation:spin 6s linear infinite}
@property --ang{syntax:"<angle>";inherits:false;initial-value:0deg}
@keyframes spin{to{--ang:360deg}}
.card.ready{opacity:1;transform:none;animation:none}
.card.ready.shake{animation:shake .5s cubic-bezier(.36,.07,.19,.97)}
@keyframes shake{10%,90%{transform:translateX(-2px)}20%,80%{transform:translateX(4px)}30%,50%,70%{transform:translateX(-8px)}40%,60%{transform:translateX(8px)}}

.brand{display:flex;align-items:center;gap:14px;margin-bottom:30px}
.logo{width:58px;height:58px;flex:none;overflow:visible}
.logo .t{fill:var(--sheet);transform-origin:24px 24px;transform:scale(0) rotate(-45deg);animation:pop .8s var(--spring) .3s forwards}
.logo .l{fill:none;stroke:var(--tx);stroke-width:2.5;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:120;stroke-dashoffset:120;animation:draw 1.1s var(--ease) .75s forwards}
.logo .d{fill:var(--tx);transform-box:fill-box;transform-origin:center;transform:scale(0);animation:pop .45s var(--spring) forwards}
.logo .a{fill:var(--ac);transform:translate(14px,-14px);opacity:0;animation:land .8s var(--spring) 1.9s forwards}
.logo.pulse .a{animation:land .8s var(--spring) forwards,glowA 1.2s ease-in-out infinite}
@keyframes pop{to{transform:none}}
@keyframes draw{to{stroke-dashoffset:0}}
@keyframes land{to{transform:none;opacity:1}}
@keyframes glowA{50%{filter:drop-shadow(0 0 6px #38bdf8)}}
.wm{font:800 34px/1 var(--f-disp);letter-spacing:-.045em;display:flex}
.wm span{display:inline-block;opacity:0;transform:translateY(14px);animation:up .6s var(--spring) forwards}
.wm span.f{color:var(--ac)}
@keyframes up{to{opacity:1;transform:none}}
.brand small{display:block;font:500 11px/1 var(--f-mono);letter-spacing:.12em;text-transform:uppercase;color:var(--mu);margin-top:7px;opacity:0;animation:up .6s var(--ease) 1.4s forwards}

.card h1{font:700 24px/1.15 var(--f-disp);letter-spacing:-.02em;margin:0 0 6px}
.card .sub{color:var(--mu);margin:0 0 26px;font-size:14.5px}
.rv{opacity:0;transform:translateY(12px);animation:up .7s var(--ease) forwards}

.field{position:relative;margin-bottom:16px}
.field input{width:100%;height:56px;padding:22px 46px 6px 46px;border-radius:14px;border:1px solid var(--rule);background:rgba(11,15,20,.7);outline:none;font-size:15px;
  transition:border-color .25s,box-shadow .25s,background .25s}
.field input:hover{border-color:#36465a}
.field input:focus{border-color:var(--ac);box-shadow:0 0 0 4px rgba(56,189,248,.14);background:rgba(11,15,20,.95)}
.field label{position:absolute;left:46px;top:18px;color:var(--mu);pointer-events:none;transition:all .25s var(--ease);font-size:15px}
.field input:focus + label,.field input:not(:placeholder-shown) + label{top:9px;font-size:11px;letter-spacing:.06em;text-transform:uppercase;font-family:var(--f-mono);color:var(--ac)}
.field .ic{position:absolute;left:15px;top:17px;width:22px;height:22px;stroke:var(--mu);fill:none;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;transition:stroke .25s,transform .35s var(--spring)}
.field input:focus ~ .ic{stroke:var(--ac);transform:scale(1.12)}
.field .line{position:absolute;left:14px;right:14px;bottom:0;height:2px;border-radius:2px;background:linear-gradient(90deg,var(--alt),var(--ac));transform:scaleX(0);transition:transform .45s var(--ease)}
.field input:focus ~ .line{transform:scaleX(1)}
.field.err input{border-color:var(--bad);box-shadow:0 0 0 4px rgba(251,113,133,.12)}
.field.err .ic{stroke:var(--bad)}
.eye{position:absolute;right:8px;top:8px;width:40px;height:40px;border:0;background:transparent;border-radius:10px;cursor:pointer;display:grid;place-items:center;color:var(--mu);transition:background .2s,color .2s}
.eye:hover{background:rgba(241,245,249,.06);color:var(--tx)}
.eye svg{width:20px;height:20px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round}
.eye .slash{stroke-dasharray:24;stroke-dashoffset:0;transition:stroke-dashoffset .35s var(--ease)}
.eye.on .slash{stroke-dashoffset:24}
.caps{display:flex;align-items:center;gap:6px;font:500 12px var(--f-mono);color:var(--warn);height:0;opacity:0;overflow:hidden;transition:all .3s var(--ease);margin-top:-8px}
.caps.show{height:22px;opacity:1;margin:-6px 0 10px}

.row{display:flex;align-items:center;justify-content:space-between;margin:6px 0 24px;font-size:14px}
.check{display:flex;align-items:center;gap:10px;cursor:pointer;color:var(--mu);user-select:none}
.check input{position:absolute;opacity:0;pointer-events:none}
.check .sm{display:none}
.check .box{width:20px;height:20px;border-radius:6px;border:1.5px solid #3a4a5e;display:grid;place-items:center;transition:all .25s var(--ease)}
.check .box svg{width:12px;height:12px;fill:none;stroke:#04121c;stroke-width:3;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:20;stroke-dashoffset:20;transition:stroke-dashoffset .3s var(--ease) .05s}
.check input:checked + .box{background:var(--ac);border-color:var(--ac);transform:rotate(-8deg) scale(1.05)}
.check input:checked + .box svg{stroke-dashoffset:0}
.check input:focus-visible + .box{box-shadow:0 0 0 4px rgba(56,189,248,.25)}
.link{color:var(--ac);text-decoration:none;background:none;border:0;padding:0;cursor:pointer;position:relative}
.link::after{content:"";position:absolute;left:0;right:0;bottom:-2px;height:1px;background:currentColor;transform:scaleX(0);transform-origin:right;transition:transform .3s var(--ease)}
.link:hover::after{transform:scaleX(1);transform-origin:left}

.btn{position:relative;width:100%;height:54px;border:0;border-radius:14px;cursor:pointer;overflow:hidden;
  background:var(--ac);color:#04121c;font:700 16px var(--f-disp);letter-spacing:-.01em;
  box-shadow:0 12px 30px -10px rgba(56,189,248,.6);transition:transform .2s var(--ease),box-shadow .3s,filter .2s}
.btn:hover{transform:translateY(-2px);box-shadow:0 18px 38px -12px rgba(56,189,248,.75)}
.btn:active{transform:translateY(0) scale(.985)}
.btn:focus-visible{outline:2px solid var(--tx);outline-offset:3px}
.btn::before{content:"";position:absolute;top:0;left:-60%;width:40%;height:100%;background:linear-gradient(100deg,transparent,rgba(255,255,255,.5),transparent);transform:skewX(-20deg);animation:sheen 3.6s ease-in-out 2.4s infinite}
@keyframes sheen{0%{left:-60%}35%,100%{left:130%}}
.btn .lbl{position:relative;display:inline-flex;align-items:center;gap:10px;transition:transform .35s var(--ease),opacity .25s}
.btn .lbl svg{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2.4;stroke-linecap:round;stroke-linejoin:round;transition:transform .3s var(--ease)}
.btn:hover .lbl svg{transform:translateX(4px)}
.btn .load{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;gap:10px;opacity:0;transform:translateY(20px);transition:all .35s var(--ease);font:500 13px var(--f-mono);letter-spacing:.04em}
.btn .load .saw{width:22px;height:22px;animation:rot .9s linear infinite}
@keyframes rot{to{transform:rotate(360deg)}}
.btn .prog{position:absolute;left:0;bottom:0;height:3px;width:0;background:#04121c;opacity:.35}
.btn.loading{pointer-events:none}
.btn.loading .lbl{opacity:0;transform:translateY(-20px)}
.btn.loading .load{opacity:1;transform:none}
.btn.loading .prog{animation:prog 1.6s var(--ease) forwards}
@keyframes prog{to{width:100%}}
.ripple{position:absolute;border-radius:50%;background:rgba(255,255,255,.45);transform:scale(0);animation:rip .7s ease-out forwards;pointer-events:none}
@keyframes rip{to{transform:scale(4);opacity:0}}

.msg{display:flex;gap:10px;align-items:flex-start;padding:0 14px;border-radius:12px;font-size:13.5px;max-height:0;opacity:0;overflow:hidden;transition:all .4s var(--ease)}
.msg.show{max-height:90px;opacity:1;padding:12px 14px;margin-bottom:16px}
.msg.bad{background:rgba(251,113,133,.1);border:1px solid rgba(251,113,133,.3);color:#fecdd3}
.msg svg{flex:none;width:18px;height:18px;margin-top:1px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}

.foot{display:flex;justify-content:space-between;align-items:center;margin-top:24px;padding-top:18px;border-top:1px solid var(--rule);font:12px var(--f-mono);color:var(--mu)}
.status{display:flex;align-items:center;gap:8px}
.status i{width:8px;height:8px;border-radius:50%;background:var(--ok);position:relative}
.status i::after{content:"";position:absolute;inset:0;border-radius:50%;background:var(--ok);animation:ping 1.8s cubic-bezier(0,0,.2,1) infinite}
@keyframes ping{75%,100%{transform:scale(2.6);opacity:0}}
.demo{margin-top:14px;text-align:center;font:12px var(--f-mono);color:#6b7c90}
.demo b{color:var(--mu);font-weight:500}

/* sucesso */
.okview{position:absolute;inset:0;border-radius:inherit;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:16px;padding:34px;text-align:center;
  background:linear-gradient(180deg,#101720,#0d131b);opacity:0;pointer-events:none;transition:opacity .5s var(--ease)}
.card.done .okview{opacity:1;pointer-events:auto}
.okview svg{width:96px;height:96px}
.okview .ring{fill:none;stroke:var(--ok);stroke-width:3;stroke-dasharray:290;stroke-dashoffset:290}
.okview .tick{fill:none;stroke:var(--ok);stroke-width:4;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:60;stroke-dashoffset:60}
.card.done .ring{animation:draw .8s var(--ease) .15s forwards}
.card.done .tick{animation:draw .5s var(--ease) .8s forwards}
.okview h3{font:700 24px/1.1 var(--f-disp);margin:0;letter-spacing:-.02em}
.okview p{margin:0;color:var(--mu)}
.okview .bar{width:220px}
.card.done .okview .bar span{transition:width 2s var(--ease) .9s;width:100%}

.toast{position:fixed;left:50%;bottom:28px;z-index:9;transform:translate(-50%,30px);opacity:0;background:var(--surface);border:1px solid var(--rule);border-radius:12px;padding:12px 16px;font-size:14px;display:flex;gap:10px;align-items:center;box-shadow:0 20px 50px -20px rgba(0,0,0,.8);transition:all .45s var(--spring);max-width:calc(100vw - 32px)}
.toast.show{opacity:1;transform:translate(-50%,0)}
.toast i{width:8px;height:8px;border-radius:2px;background:var(--ac);transform:rotate(45deg);flex:none}

/* ---------- responsivo ---------- */
/* tablet e celular: rola a página, chapa vira cabeçalho acima do card */
@media (max-width:900px){
  html,body{height:auto}
  body{overflow-x:hidden;overflow-y:auto}
  .bg{position:fixed}
  .app{grid-template-columns:1fr;height:auto;min-height:100vh;min-height:100dvh;
    padding:max(20px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) max(24px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left));
    align-content:center;gap:20px}
  .panel{padding:0;overflow:visible}
  .card{max-width:440px}
  .bg .glow{display:none}
}
/* celular */
@media (max-width:600px){
  .app{align-content:center}
  .check .lg{display:none}
  .check .sm{display:inline}
  .card{padding:26px 20px 20px;border-radius:20px}
  .brand{margin-bottom:22px;gap:12px}
  .logo{width:48px;height:48px}
  .wm{font-size:28px}
  .brand small{font-size:10px;letter-spacing:.08em}
  .card h1{font-size:21px}
  .card .sub{margin-bottom:20px;font-size:14px}
  .field input{height:54px;font-size:16px} /* 16px evita zoom no iOS */
  .row{gap:8px;margin:2px 0 18px}
  .check{min-height:44px}
  .link{min-height:44px;display:inline-flex;align-items:center}
  .eye{width:44px;height:44px;top:5px;right:5px}
  .btn{height:56px}
  .foot{flex-wrap:wrap;gap:8px}
  .okview{padding:24px}
  .okview .bar{width:min(220px,70%)}
  .toast{bottom:max(20px,env(safe-area-inset-bottom));font-size:13.5px}
  .bg .orb{opacity:.25}
}
/* celular muito estreito */
@media (max-width:360px){
  .card{padding:22px 16px 18px}
  .wm{font-size:25px}
  .brand small{display:none}
}
/* celular deitado / tela baixa: só o formulário */
@media (max-width:900px) and (max-height:520px){
  .app{align-content:start}
}
/* toque: sem hover que "gruda" */
@media (hover:none){
  .btn:hover{transform:none}
  .btn:hover .lbl svg{transform:none}
}

@media (prefers-reduced-motion:reduce){*,*::before,*::after{animation-duration:.01ms!important;animation-iteration-count:1!important;transition-duration:.01ms!important}}
'''

BODY = r'''
<div class="bg" aria-hidden="true">
  <div class="quilt"></div>
  <div class="orb o1"></div><div class="orb o2"></div>
  <div class="glow"></div>
  <div id="dias"></div>
</div>

<div class="app">

  <!-- Login -->
  <main class="panel">
    <div class="card" id="card">
      <div class="brand">
        <svg class="logo" id="logo" viewBox="0 0 48 48" role="img" aria-label="CutFlow">
          <rect class="t" width="48" height="48" rx="12"/>
          <path class="a" d="M32 16 40 24 32 32 24 24Z"/>
          <path class="l" d="M24 8 40 24 24 40 8 24ZM16 16 32 32M32 16 16 32"/>
          <g>
            <circle class="d" cx="24" cy="24" r="2.4" style="animation-delay:1.35s"/>
            <circle class="d" cx="16" cy="16" r="2.4" style="animation-delay:1.45s"/>
            <circle class="d" cx="32" cy="16" r="2.4" style="animation-delay:1.55s"/>
            <circle class="d" cx="32" cy="32" r="2.4" style="animation-delay:1.65s"/>
            <circle class="d" cx="16" cy="32" r="2.4" style="animation-delay:1.75s"/>
          </g>
        </svg>
        <div>
          <div class="wm" id="wm" aria-label="CutFlow"></div>
          <small>Encaixe e corte para estofados</small>
        </div>
      </div>

      <h1 class="rv" style="animation-delay:.55s">Bom ver você de volta</h1>
      <p class="sub rv" style="animation-delay:.65s">Entre para abrir seus lotes e chapas.</p>

      <div class="msg bad" id="msg" role="alert">
        <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 8v5M12 16.5v.01"/></svg>
        <span id="msgTx"></span>
      </div>

      <form id="form" novalidate autocomplete="on">
        <div class="field rv" id="fUser" style="animation-delay:.75s">
          <input id="user" name="usuario" type="text" placeholder=" " autocomplete="username" autocapitalize="none" spellcheck="false" required>
          <label for="user">Usuário</label>
          <svg class="ic" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 20c1.5-4 4.5-6 8-6s6.5 2 8 6"/></svg>
          <span class="line"></span>
        </div>

        <div class="field rv" id="fPass" style="animation-delay:.85s">
          <input id="pass" name="senha" type="password" placeholder=" " autocomplete="current-password" required>
          <label for="pass">Senha</label>
          <svg class="ic" viewBox="0 0 24 24"><rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/><circle cx="12" cy="15.5" r="1.2"/></svg>
          <button type="button" class="eye" id="eye" aria-label="Mostrar senha" aria-pressed="false">
            <svg viewBox="0 0 24 24"><path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/><path class="slash" d="M4 4l16 16"/></svg>
          </button>
          <span class="line"></span>
        </div>
        <div class="caps" id="caps">▲ Caps Lock ligado</div>

        <div class="row rv" style="animation-delay:.95s">
          <label class="check"><input type="checkbox" id="remember" checked><span class="box"><svg viewBox="0 0 12 12"><path d="M2 6.5 5 9l5-6"/></svg></span><span class="lg">Lembrar neste computador</span><span class="sm">Lembrar de mim</span></label>
          <button type="button" class="link" id="forgot">Esqueci a senha</button>
        </div>

        <button class="btn rv" id="btn" type="submit" style="animation-delay:1.05s">
          <span class="lbl">Entrar <svg viewBox="0 0 24 24"><path d="M5 12h14M13 6l6 6-6 6"/></svg></span>
          <span class="load">
            <svg class="saw" viewBox="0 0 24 24"><path fill="#04121c" d="M12 2l1.6 3.2 3.5-.9.4 3.6 3.4 1.3-1.6 3.2 2.1 2.9-3.2 1.7.2 3.6-3.6-.3-1.4 3.4L12 20.6l-2.9 2.1-1.4-3.4-3.6.3.2-3.6-3.2-1.7 2.1-2.9L1.6 8.2 5 6.9l.4-3.6 3.5.9z"/><circle cx="12" cy="12" r="3" fill="#38bdf8"/></svg>
            <span id="loadTx">Conferindo acesso…</span>
          </span>
          <span class="prog"></span>
        </button>
      </form>

      <div class="foot rv" style="animation-delay:1.2s">
        <span class="status"><i></i>Servidor local conectado</span>
        <span>v2.0</span>
      </div>

      <div class="okview" aria-live="polite">
        <svg viewBox="0 0 100 100"><circle class="ring" cx="50" cy="50" r="45"/><path class="tick" d="M30 52l13 13 27-29"/></svg>
        <h3 id="okTitle">Acesso conferido</h3>
        <p id="okSub">Abrindo seus lotes…</p>
        <div class="bar"><span></span></div>
      </div>
    </div>
  </main>
</div>

<div class="toast" id="toast" role="status"><i></i><span id="toastTx"></span></div>'''

JS = r'''async function autenticar(usuario, senha){
  const r = await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({usuario,senha}),credentials:'same-origin'});
  let j = {}; try{ j = await r.json() }catch(_){}
  if(r.ok && j.ok) return {ok:true, nome:j.nome};
  return {ok:false, motivo:j.motivo || 'Usuário ou senha não conferem. Confira e tente de novo.'};
}
function aoEntrar(){ setTimeout(()=>location.replace('/'), 2400); }

const $ = s => document.querySelector(s);
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

/* ---------- wordmark letra a letra ---------- */
'CutFlow'.split('').forEach((ch,i)=>{
  const s=document.createElement('span'); s.textContent=ch;
  if(i>=3) s.className='f';
  s.style.animationDelay=(1.0+i*.06)+'s';
  $('#wm').appendChild(s);
});

/* ---------- losangos subindo ---------- */
for(let i=0;i<18;i++){
  const d=document.createElement('span'); d.className='dia';
  const sz=6+Math.random()*10;
  Object.assign(d.style,{left:Math.random()*100+'vw',top:'100vh',width:sz+'px',height:sz+'px',
    animationDuration:(14+Math.random()*16)+'s',animationDelay:(-Math.random()*25)+'s',
    borderColor:Math.random()<.3?'#6366f1':'#38bdf8'});
  $('#dias').appendChild(d);
}

/* ---------- brilho segue o mouse ---------- */
addEventListener('pointermove',e=>{
  const g=$('.glow'); g.style.setProperty('--mx',e.clientX+'px'); g.style.setProperty('--my',e.clientY+'px');
});

function wait(ms){return new Promise(r=>setTimeout(r,ms))}

/* ---------- formulário ---------- */
const form=$('#form'), user=$('#user'), pass=$('#pass'), btn=$('#btn'), card=$('#card');
card.addEventListener('animationend',e=>{if(e.animationName==='cardIn'&&e.target===card)card.classList.add('ready')});
setTimeout(()=>card.classList.add('ready'),1200);

$('#eye').addEventListener('click',e=>{
  const on=pass.type==='password'; pass.type=on?'text':'password';
  e.currentTarget.classList.toggle('on',on); e.currentTarget.setAttribute('aria-pressed',on);
  e.currentTarget.setAttribute('aria-label',on?'Ocultar senha':'Mostrar senha'); pass.focus();
});
['keydown','keyup'].forEach(ev=>pass.addEventListener(ev,e=>{
  if(e.getModifierState) $('#caps').classList.toggle('show',e.getModifierState('CapsLock'));
}));
pass.addEventListener('blur',()=>$('#caps').classList.remove('show'));
[user,pass].forEach(i=>i.addEventListener('input',()=>{i.closest('.field').classList.remove('err');hideMsg()}));

$('#forgot').addEventListener('click',()=>toast('Fale com o administrador da fábrica para redefinir sua senha.'));

btn.addEventListener('pointerdown',e=>{
  const r=btn.getBoundingClientRect(), s=Math.max(r.width,r.height), rp=document.createElement('span');
  rp.className='ripple'; Object.assign(rp.style,{width:s+'px',height:s+'px',left:(e.clientX-r.left-s/2)+'px',top:(e.clientY-r.top-s/2)+'px'});
  btn.appendChild(rp); setTimeout(()=>rp.remove(),700);
});

function showMsg(t){$('#msgTx').textContent=t;$('#msg').classList.add('show')}
function hideMsg(){$('#msg').classList.remove('show')}
function shake(){card.classList.remove('shake');void card.offsetWidth;card.classList.add('shake')}
let tt; function toast(t){$('#toastTx').textContent=t;$('#toast').classList.add('show');clearTimeout(tt);tt=setTimeout(()=>$('#toast').classList.remove('show'),3400)}

form.addEventListener('submit',async e=>{
  e.preventDefault(); hideMsg();
  const u=user.value.trim(), p=pass.value;
  let falta=[];
  if(!u){$('#fUser').classList.add('err');falta.push('usuário')}
  if(!p){$('#fPass').classList.add('err');falta.push('senha')}
  if(falta.length){showMsg('Preencha '+falta.join(' e ')+' para entrar.');shake();(u?pass:user).focus();return}

  btn.classList.add('loading');
  const fases=['Conferindo acesso…','Carregando presets…','Abrindo lotes…'];
  let fi=0; const ft=setInterval(()=>{$('#loadTx').textContent=fases[++fi%fases.length]},550);
  let res;
  try{res=await autenticar(u,p)}catch(err){res={ok:false,motivo:'Sem resposta do servidor. Confira a rede e tente de novo.'}}
  clearInterval(ft); btn.classList.remove('loading'); $('#loadTx').textContent=fases[0];

  if(res.ok){
    if($('#remember').checked){try{localStorage.setItem('cutflow.usuario',u)}catch(_){}}
    else {try{localStorage.removeItem('cutflow.usuario')}catch(_){}}
    $('#okTitle').textContent='Acesso conferido'+(res.nome?', '+res.nome:'');
    card.classList.add('done'); $('#logo').classList.add('pulse');
    aoEntrar(res);
  }else{
    $('#fPass').classList.add('err'); showMsg(res.motivo); shake(); pass.select();
  }
});

/* usuário lembrado; foco automático só com mouse (no celular abriria o teclado) */
const podeFocar=matchMedia('(pointer:fine)').matches;
let lembrado=null; try{lembrado=localStorage.getItem('cutflow.usuario')}catch(_){}
if(lembrado) user.value=lembrado;
if(podeFocar) setTimeout(()=>(lembrado?pass:user).focus(),1300);
/* no celular, mantém o campo visível quando o teclado sobe */
[user,pass].forEach(i=>i.addEventListener('focus',()=>{if(!podeFocar)setTimeout(()=>i.scrollIntoView({block:'center',behavior:'smooth'}),300)}));
'''


PAGE = ('<!DOCTYPE html>\n<html lang="pt-BR"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">'
        '<meta name="theme-color" content="#0b0f14"><title>CutFlow \u00b7 Entrar</title><style>' + CSS + '</style></head><body>\n'
        + BODY + '\n<script src="/login.js"></script></body></html>\n')
