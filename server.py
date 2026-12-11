"""Servidor local. Converte DWG em DXF, calcula o encaixe e entrega a página."""

from __future__ import annotations

import base64
import hashlib
import html
import ipaddress
import json
import re
import logging
import os
import shutil
import socket
import subprocess
import sys
import secrets
import tempfile
import threading
import time
from logging.handlers import RotatingFileHandler
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import assinatura
import backup
import engine
import eps
import licenca
import modpack
import login_page
import store
import usuarios

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8080
MAX_BODY = 100 * 1024 * 1024  # maior corpo de POST aceito (DWG grande cabe folgado)
MAX_BODY_ANON = 64 * 1024     # da rede sem sessão (só o login entra): não lê 100 MB de quem não se identificou
CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)
WORKERS = max(1, int(os.environ.get("NEST_WORKERS", "0") or 0) or (os.cpu_count() or 1))

# Acesso pela rede (data/rede.json). Fora da máquina tudo exige login por usuário e senha (usuarios.py); a própria máquina entra direto.
NET_ON = False          # estado em uso: só muda ao religar o servidor (é ele que escolhe a interface)
SESSIONS: dict = {}     # sha256 do cookie -> {"exp", "usuario"}; cópia em data/sessoes.json (nunca o cookie)
FAILS: dict = {}        # IP -> [erros, bloqueado até]
NET_LOCK = threading.RLock()
SESSION_DAYS = 30
COOKIE = "nest_s"
LOGIN_FILES = {"/login.js": ("JS", "text/javascript; charset=utf-8", None),
               "/login-fonte.woff2": ("FONT", "font/woff2", "login-fonte.woff2"),
               "/piu-montserrat.woff": ("FONT", "font/woff", "piu-montserrat.woff")}   # saem sem sessão (a Montserrat é do tema Piu Core)


# Módulos locais (pasta local/<nome>/): ficam fora do instalador; do código-fonte só ligam com NEST_LOCAL=1.
# Contrato do local/<nome>/api.py (padrão para módulo novo: docs/MODULOS.md):
# handle(method, rest, body, ctx) atende /api/local/<nome>/<rest>;
# STATIC = arquivos que podem sair da pasta; PAGE = os que a página carrega; KINDS = tipos extras de trava;
# REV_FILE = JSON em data/ cujo "rev" o /api/presence repassa para as outras abas;
# INFO = {"nome", "descricao", "icone"} para as telas do núcleo mostrarem um módulo que elas não conhecem.
# Opcional: iniciar(nucleo) quando o servidor sobe (devolve um observador de pedidos ou None) e parar(final) quando o
# módulo sai ou o servidor encerra (ver _sincronizar_ganchos).
LOCAL_NAME_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
LOCAL_FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}\.(js|css|woff2)$")   # woff2: fonte própria (a CSP barra fonte de fora)
LOCAL_ICON_RE = re.compile(r"i-[a-z0-9-]{1,40}")   # id de um <symbol> que o JS do módulo põe na página
_LOCAL_MODS: dict = {}   # nome -> ((caminho, mtime), módulo)
MOD_RESERVED = modpack.RESERVADOS   # subpastas de local_dir() que não são módulo
_VERIF: dict = {}        # pasta -> (carimbo dos arquivos, manifest | None, erro)
_LIC: dict = {}          # "v" -> (carimbo do arquivo + dia, dados | None, erro)
_AVISOS: set = set()     # recusas já registradas: local_modules() roda a cada pedido
MODS_LOCK = threading.Lock()   # instalar/remover um de cada vez (modpack usa <nome>.tmp fixo)
OBSERVADORES: tuple = ()   # ((nome do módulo, função), ...) entregues pelo iniciar() de cada módulo
_LIGADOS: dict = {}        # nome -> módulo que recebeu iniciar()
_GANCHO = {"on": False}    # só main() liga: importar o servidor (testes) nunca inicia módulo
_GANCHO_LOCK = threading.RLock()
_FALHAS_OBS: set = set()   # (módulo, tipo do erro) já registrados: um observador quebrado não enche o disco


def local_dir() -> Path:
    """NEST_MODULES = programa instalado (Electron); NEST_LOCAL_DIR só existe para o teste não escrever na pasta real."""
    raw = os.environ.get("NEST_MODULES") or os.environ.get("NEST_LOCAL_DIR")
    return Path(raw) if raw else ROOT / "local"


def _aviso(msg: str) -> None:
    if msg not in _AVISOS:
        _AVISOS.add(msg)
        print("[aviso] " + msg, file=sys.stderr)
        _file_log().warning(msg)


def _sem_caminho(msg: str) -> str:
    """Tira caminhos absolutos citados (texto de OSError) de mensagens que vão para a página."""
    return re.sub(r"'(?:[A-Za-z]:\\\\|\\\\\\\\|/)[^']*'", "'…'", msg)


def licenca_path() -> Path:
    raw = os.environ.get("NEST_LICENSE")
    return Path(raw) if raw else store.data_dir() / "licenca.cflic"


def licenca_atual() -> tuple:
    """(dados, None) da licença válida ou (None, motivo). Relida quando o arquivo muda ou vira o dia."""
    p = licenca_path()
    try:
        st = p.stat()
    except OSError:
        return None, "Licença não encontrada."
    stamp = (str(p), st.st_mtime_ns, st.st_size, time.strftime("%Y-%m-%d"))
    hit = _LIC.get("v")
    if hit and hit[0] == stamp:
        return hit[1], hit[2]
    try:
        dados, erro = licenca.ler(p), None
    except ValueError as exc:
        dados, erro = None, str(exc)
    _LIC["v"] = (stamp, dados, erro)
    return dados, erro


def licenca_info() -> dict:
    dados, erro = licenca_atual()
    try:
        maquina = licenca.codigo_maquina()
    except OSError:
        maquina = None
    d = dados or {}
    out = {"ok": dados is not None, "cliente": d.get("cliente"), "validade": d.get("validade"),
           "modulos": list(d.get("modulos") or []), "maquina": maquina}
    if erro:
        out["erro"] = erro
    return out


def verificado(p: Path) -> tuple:
    """(manifest, None) ou (None, motivo) da pasta instalada; só confere de novo se algum arquivo mudou."""
    try:
        stamp = tuple(sorted((f.name, s.st_mtime_ns, s.st_size) for f in p.iterdir() for s in (f.stat(),)))
    except OSError:
        return None, "Módulo %s ilegível." % p.name
    hit = _VERIF.get(str(p))
    if hit and hit[0] == stamp:
        return hit[1], hit[2]
    try:
        m, erro = modpack.verificar_instalado(p), None
    except ValueError as exc:
        m, erro = None, _sem_caminho(str(exc))
    _VERIF[str(p)] = (stamp, m, erro)
    return m, erro


def _load_local(name: str, path: Path):
    import importlib.util
    key = (str(path.resolve()), path.stat().st_mtime_ns)
    hit = _LOCAL_MODS.get(name)
    if hit and hit[0] == key:
        return hit[1]
    folder = str(path.parent)
    if folder not in sys.path:   # shortcut: imports irmãos (calc.py) dividem sys.path; nomes iguais em 2 módulos colidem
        sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location("local_%s_api" % name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("api.py de local/%s não pôde ser carregado." % name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _LOCAL_MODS[name] = (key, mod)
    return mod


def _mod_dirs() -> list:
    try:
        return sorted(p for p in local_dir().iterdir()
                      if LOCAL_NAME_RE.fullmatch(p.name) and p.name not in MOD_RESERVED and (p / "api.py").is_file())
    except OSError:
        return []


_LM: dict = {"key": None, "t": 0.0, "mods": {}}
LM_TTL = 2.0   # a presença de cada aba pede a lista 3× a cada 5 s (revs e tipos de trava)


def _lm_zerar() -> None:
    _LM["key"] = None


def _mods_presenca() -> dict:
    """local_modules() guardado por LM_TTL s, só para a presença (rev e tipos de trava: nada executa nem serve
    arquivo do módulo). Rotas e arquivos usam local_modules(), que confere a pasta na hora (módulo adulterado
    sai já). Zerado ao instalar/remover módulo, trocar a licença ou restaurar backup."""
    key = (assinatura.compilado(), os.environ.get("NEST_LOCAL"), str(local_dir()))
    now = time.monotonic()
    if _LM["key"] == key and now - _LM["t"] < LM_TTL:
        return _LM["mods"]
    mods = local_modules()
    _LM.update(key=key, t=now, mods=mods)
    return mods


def local_modules() -> dict:
    """nome -> módulo. Do código-fonte: só com NEST_LOCAL=1, sem assinatura. Compilado: só pacote
    assinado e intacto (modpack) que a licença desta máquina libera."""
    mods = _carregar_modulos()
    if _GANCHO["on"]:
        _sincronizar_ganchos(mods)
    return mods


def _carregar_modulos() -> dict:
    compiled = assinatura.compilado()
    if compiled:
        sys.dont_write_bytecode = True   # um .pyc gravado na pasta tomaria o lugar do .py assinado
        lic = licenca_atual()[0]
        if lic is None:
            return {}
    elif os.environ.get("NEST_LOCAL") != "1":
        return {}
    out = {}
    for p in _mod_dirs():
        if compiled:
            if not licenca.modulo_liberado(lic, p.name):
                _aviso("módulo %s fora da licença: não carregado" % p.name)
                continue
            erro = verificado(p)[1]
            if erro:
                _aviso("módulo %s recusado: %s" % (p.name, erro))
                continue
            # shortcut: entre conferir e carregar o api.py pode ser trocado; quem escreve na pasta já manda na conta do usuário
        try:
            out[p.name] = _load_local(p.name, p / "api.py")
        except Exception:
            logging.getLogger("nest.server").exception("módulo local %s não carregou", p.name)
    return out


def _sincronizar_ganchos(mods: dict) -> None:
    """Para o módulo que saiu ou foi recarregado e inicia o novo. Uma lista atrasada (cópia que já não é a carregada)
    não volta a ligar nada: nunca há duas cópias do mesmo módulo ligadas."""
    with _GANCHO_LOCK:
        if not _GANCHO["on"]:
            return
        atual = {n: hit[1] for n, hit in list(_LOCAL_MODS.items())}
        for nome, mod in list(_LIGADOS.items()):
            novo = mods.get(nome)
            if novo is None or (novo is not mod and novo is atual.get(nome)):
                _desligar(nome, False)
        for nome, novo in mods.items():
            if nome not in _LIGADOS and novo is atual.get(nome) and callable(getattr(novo, "iniciar", None)):
                _ligar(nome, novo)


def _ligar(nome: str, mod) -> None:
    global OBSERVADORES
    _LIGADOS[nome] = mod   # antes de chamar: se falhar, não tenta de novo a cada pedido
    try:
        observador = mod.iniciar(_nucleo())
    except Exception:
        _file_log().exception("módulo local %s não iniciou", nome)
        return
    if callable(observador):
        OBSERVADORES = OBSERVADORES + ((nome, observador),)


def _desligar(nome: str, final: bool) -> None:
    global OBSERVADORES
    mod = _LIGADOS.pop(nome)
    OBSERVADORES = tuple(o for o in OBSERVADORES if o[0] != nome)
    try:
        parar = getattr(mod, "parar", None)
        if parar is not None:
            parar(final)
    except Exception:
        _file_log().exception("módulo local %s não parou direito", nome)


def _desligar_ganchos() -> None:
    """O servidor está saindo: todo módulo ligado recebe parar(True)."""
    with _GANCHO_LOCK:
        _GANCHO["on"] = False
        for nome in list(_LIGADOS):
            _desligar(nome, True)


def _nucleo() -> dict:
    """O que um módulo pode perguntar ao servidor: só leitura, sem segredo, caminho ou sessão."""
    return {"bloqueios": bloqueios_ativos, "rede": rede_resumo, "dwgconv": lambda: find_dwgconv() is not None,
            "backup": backup_resumo}


def bloqueios_ativos() -> list:
    agora = time.time()
    with NET_LOCK:
        return [{"ip": ip, "ate": ate} for ip, (_, ate) in FAILS.items() if ate > agora]


def rede_resumo() -> dict:
    return {"on": NET_ON, "porta": PORT, "enderecos": lan_addresses(), "dominio": bool(hosts_pub())}


def _espaco_local(pasta: str) -> dict | None:
    """Espaço do disco do backup. Pasta de rede ou ausente = None: consultar um compartilhamento fora do ar trava."""
    if not pasta or pasta.startswith(("\\\\", "//")):
        return None
    p = Path(pasta)
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(p.anchor) == 4:   # unidade de rede mapeada
            return None
    try:
        uso = shutil.disk_usage(p)
    except OSError:
        return None
    return {"unidade": p.drive or "/", "total": uso.total, "livre": uso.free}


def backup_resumo() -> dict:
    """Estado do backup para um módulo: sem a pasta de destino, caminhos, texto de erro ou senha."""
    cfg = backup.config_publica()
    destino = cfg["destino"]
    copias = backup.listar(Path(destino)) if destino else []
    ultimo = BACKUP_LAST
    return {"auto": cfg["auto"], "intervalo_h": cfg["intervalo_h"], "manter": cfg["manter"], "tem_destino": bool(destino),
            "copias": len(copias),
            "recente": {k: copias[0][k] for k in ("data", "bytes", "sem_fiscal")} if copias else None,
            "ultimo": {"quando": ultimo["quando"], "ok": ultimo["ok"]} if ultimo else None,
            "espaco": _espaco_local(destino)}


def _local_files(mod, attr: str) -> list:
    return [f for f in getattr(mod, attr, ()) if isinstance(f, str) and LOCAL_FILE_RE.match(f)]


def local_info(mod) -> dict:
    """Os campos válidos do INFO do módulo; o inválido fica de fora, sem derrubar o módulo."""
    info = getattr(mod, "INFO", None)
    if not isinstance(info, dict):
        return {}
    out = {}
    for campo, maximo in (("nome", 40), ("descricao", 80)):
        v = info.get(campo)
        v = v.strip() if isinstance(v, str) else ""
        if v and len(v) <= maximo and v.isprintable():
            out[campo] = v
    icone = info.get("icone")
    if isinstance(icone, str) and LOCAL_ICON_RE.fullmatch(icone):
        out["icone"] = icone
    return out


def local_kinds() -> dict:
    """Tipo de trava -> módulo dono. Tipos do store não podem ser tomados."""
    return {k: n for n, m in _mods_presenca().items() for k in getattr(m, "KINDS", ())
            if isinstance(k, str) and LOCAL_NAME_RE.match(k) and k not in store.KINDS}


def local_revs() -> dict:
    out = {}
    for n, m in _mods_presenca().items():
        f = getattr(m, "REV_FILE", None)
        if isinstance(f, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.json", f):
            out[n] = cached_rev(store.data_dir() / f)
    return out


# Editor de Peças (pasta editor/): opcional, fica fora do instalador. Só estes arquivos saem da pasta.
EDITOR_FILES = ("/editor/editor.js", "/editor/editor.css", "/editor/sketch.js", "/editor/esboco.js", "/editor/esboco_bg.wasm")
# tipo fixo: o registro do Windows às vezes diz text/plain para .js, e módulo ES com nosniff exige tipo de script
STATIC_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".wasm": "application/wasm",
                ".woff2": "font/woff2", ".woff": "font/woff"}


def editor_available() -> bool:
    return (ROOT / "editor" / "editor.js").is_file()


def _net_path() -> Path:
    return store.data_dir() / "rede.json"


def net_config() -> dict:
    """{"on": bool}. O acesso remoto é por usuário e senha (usuarios.py); rede.json de antes, com PIN, só vale pelo "on"."""
    with NET_LOCK:
        try:
            cfg = json.loads(_net_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"on": False}
        return {"on": isinstance(cfg, dict) and cfg.get("on") is True}


def net_save(on=None) -> dict:
    with NET_LOCK:
        cfg = net_config()
        if on is not None:
            cfg["on"] = bool(on)
        _net_path().parent.mkdir(parents=True, exist_ok=True)
        store.atomic_write(_net_path(), json.dumps(cfg))
    return cfg


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sessions_write() -> None:
    """Chamar dentro de NET_LOCK. Só o hash: quem lê o arquivo não consegue entrar com ele."""
    store.atomic_write(store.data_dir() / "sessoes.json", json.dumps(SESSIONS))


def sessions_load() -> None:
    """Sessões sobrevivem ao reinício do servidor; arquivo ruim, ou de antes do login por usuário (PIN) = ninguém logado."""
    with NET_LOCK:
        try:
            raw = json.loads((store.data_dir() / "sessoes.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        for h, val in raw.items():
            if not isinstance(val, dict):
                continue
            exp, login = val.get("exp"), val.get("usuario")
            if isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h) and isinstance(login, str) and usuarios.LOGIN_RE.match(login) \
                    and isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > time.time():
                SESSIONS[h] = {"exp": float(exp), "usuario": login}


def sessoes_revogar(login: str | None = None) -> None:
    """Derruba as sessões de um usuário (senha nova, exclusão) ou todas (login None)."""
    with NET_LOCK:
        for h in [h for h, s in SESSIONS.items() if login is None or s.get("usuario") == login]:
            del SESSIONS[h]
        _sessions_write()


def lan_addresses() -> list:
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return sorted({i[4][0] for i in infos if not i[4][0].startswith(("127.", "169.254."))})


def login_usuario(ip: str, login, senha, now: float | None = None) -> tuple:
    """(token, "ok"), (None, "errado") ou (None, "bloqueado"). 5 erros do mesmo IP = 5 minutos parado.
    A conferência da senha (scrypt, lenta de propósito) roda fora do trava: um login não segura os outros pedidos."""
    now = time.time() if now is None else now
    with NET_LOCK:
        if FAILS.get(ip, [0, 0.0])[1] > now:
            return None, "bloqueado"
    u = usuarios.entrar(login, senha)
    with NET_LOCK:
        if u is None:
            count = FAILS.get(ip, [0, 0.0])[0] + 1
            FAILS[ip] = [0, now + 300] if count >= 5 else [count, 0.0]
            return None, "bloqueado" if count >= 5 else "errado"
        FAILS.pop(ip, None)
        for tok in [t for t, s in SESSIONS.items() if s["exp"] < now]:
            del SESSIONS[tok]
        if len(SESSIONS) >= 200:  # teto: descarta a sessão mais antiga
            del SESSIONS[min(SESSIONS, key=lambda t: SESSIONS[t]["exp"])]
        token = secrets.token_urlsafe(32)
        SESSIONS[_token_hash(token)] = {"exp": now + SESSION_DAYS * 86400, "usuario": u["login"]}
        _sessions_write()
        return token, "ok"


def _cookie_token(cookie_header: str | None) -> str | None:
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE and value:
            return value
    return None


def session_info(cookie_header: str | None) -> dict | None:
    """Quem é o dono da sessão do cookie, lido do cadastro a cada pedido: editar módulos, desativar ou excluir o
    usuário vale na hora. {"usuario", "nome", "admin", "papel", "modulos", "pessoa"}; papel "operador" = aparelho do chão de fábrica."""
    token = _cookie_token(cookie_header)
    if token is None:
        return None
    with NET_LOCK:
        s = SESSIONS.get(_token_hash(token))
    if s is None or s["exp"] <= time.time():
        return None
    u = usuarios.obter(s["usuario"])
    if u is None or u.get("ativo", True) is not True:
        return None
    adm = u.get("admin") is True   # administrador: todos os módulos e a tela Usuários; nunca aparelho do chão
    return {"usuario": u["login"], "nome": u.get("nome") or u["login"], "admin": adm,
            "papel": "operador" if u.get("chao") is True and not adm else "completo", "modulos": list(u["modulos"]),
            "pessoa": u.get("pessoa") if isinstance(u.get("pessoa"), str) and u.get("pessoa") else None}


def sessao_encerrar(cookie_header: str | None) -> None:
    token = _cookie_token(cookie_header)
    if token is not None:
        with NET_LOCK:
            if SESSIONS.pop(_token_hash(token), None) is not None:
                _sessions_write()


# Túnel da Cloudflare (cloudflared): chega de 127.0.0.1, mas é internet. O cabeçalho Cf-Connecting-Ip
# marca o pedido como remoto (login obrigatório); só domínios *.trycloudflare.com, que não apontam para cá.
DOC = re.compile(r"^/api/(project|product|plan|part)/([^/]+)(/delete)?$")   # arquivo de projeto ou de produto
TUNNEL_HOST = re.compile(r"^[a-z0-9-]+\.trycloudflare\.com$")


def hosts_pub() -> frozenset:
    """Domínios próprios do túnel (NEST_HOSTS, separados por vírgula ou espaço). Lida a cada pedido: o teste fixa a variável."""
    bruto = re.split(r"[\s,;]+", (os.environ.get("NEST_HOSTS") or "").lower())
    return frozenset(h for h in bruto if re.fullmatch(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?", h))

# Usuário de aparelho do chão de fábrica ("chao" no cadastro): lista fechada, todo o resto é 403 (HEAD conta como GET).
# Nada do editor de peças: o /api/modules do operador já diz editor=False.
# Duas telas: o apontamento da produção e a tela de operador das demandas. As rotas de ADM das demandas (setor/,
# pessoa/, prioridade, estender, crono, historico, GET anexo/<id>) ficam de fora; o api.py recusa de novo.
OPERADOR_MODULOS = ("producao", "demandas")
OPERADOR_ROTAS = frozenset({
    ("GET", "/"), ("GET", "/index.html"), ("GET", "/app.js"), ("GET", "/tema.js"), ("GET", "/piu-montserrat.woff"),
    ("GET", "/api/eu"), ("GET", "/api/modules"), ("POST", "/api/presence"),
    ("GET", "/api/local/producao"), ("POST", "/api/local/producao/entrar"), ("POST", "/api/local/producao/apontar"),
    ("GET", "/api/local/demandas"),
})
OPERADOR_RE = re.compile(r"GET /api/local/producao/(fila|chapa)/[A-Za-z0-9_-]{1,40}"
                         r"|GET /local/(producao|demandas)/[A-Za-z0-9_-][A-Za-z0-9_.-]{0,59}"
                         r"|POST /api/local/demandas/(entrar|entrar_vinculado|sair|vista|demanda/(criar|aceitar|pausar|retomar|concluir"
                         r"|cancelar|reatribuir|cobrar|comentar)|anexo/(enviar|ler|apagar)|nota/(lida|todas)|aviso/prefs)")
OPERADOR_MSG = "Aparelho do chão de fábrica: só apontamento e demandas."
ROTAS_BASE = frozenset({"/", "/index.html", "/app.js", "/tema.js", "/piu-montserrat.woff", "/geomopt.js", "/geomopt.worker.js", "/api/eu", "/api/modules", "/api/presence", "/api/logout"})
MODULO_SEM_ACESSO = "Este usuário não tem acesso a esse módulo."


# Presença e trava de edição (vários aparelhos): um edita o projeto/produto, os outros só veem.
# Só na memória: reiniciar o servidor solta tudo, e aí vale a rev de sempre.
LEASE_TTL = 20.0        # segundos sem heartbeat até a trava cair
LEASES: dict = {}       # (kind, id) -> {"tab", "who", "until"}
LEASE_LOCK = threading.Lock()   # nunca segurado junto com store.LOCK (sem deadlock)
DOC_REVS: dict = {}     # (kind, id) -> rev, para o watchRev sem abrir o arquivo a cada poll
TAB_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
LOCAL_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
DEVICES = (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "celular Android"), ("Windows", "computador Windows"),
           ("Macintosh", "Mac"), ("Linux", "computador Linux"))


def doc_key(obj) -> tuple | None:
    """{kind, id} do cliente conferido; None = nenhum. Levanta ValueError se inválido."""
    if obj is None:
        return None
    if not isinstance(obj, dict):
        raise ValueError("Documento inválido.")
    kind, pid = obj.get("kind"), obj.get("id")
    if isinstance(kind, str) and kind not in store.KINDS and kind in local_kinds():
        if not isinstance(pid, str) or not LOCAL_ID_RE.match(pid):
            raise ValueError("Documento inválido.")
        return kind, pid
    if kind not in store.KINDS:
        raise ValueError("Tipo de documento inválido.")
    return kind, store.check_id(pid)


def lease(tab: str, hold, take: bool, who: str, now: float | None = None) -> dict:
    """Pede ou renova a trava de `hold` para a aba. Cada aba tem uma trava só: as outras dela são soltas."""
    now = time.time() if now is None else now
    with LEASE_LOCK:
        for k in [k for k, v in LEASES.items() if v["until"] <= now or (v["tab"] == tab and k != hold)]:
            del LEASES[k]
        if hold is None:
            return {"ok": True}
        cur = LEASES.get(hold)
        if cur and cur["tab"] != tab and not take:
            return {"ok": False, "who": cur["who"]}
        if cur is None and len(LEASES) >= 1000:   # teto: aba inventada em massa não enche a memória
            return {"ok": False, "who": "limite de aparelhos"}
        LEASES[hold] = {"tab": tab, "who": who, "until": now + LEASE_TTL}
        return {"ok": True}


def lease_owner(key: tuple, tab: str | None, now: float | None = None) -> str | None:
    """Quem trava o documento contra esta aba. Sem X-Tab (aba de antes da trava) segue só a rev."""
    if not tab:
        return None
    now = time.time() if now is None else now
    with LEASE_LOCK:
        cur = LEASES.get(key)
        return cur["who"] if cur and cur["until"] > now and cur["tab"] != tab else None


def doc_rev(key: tuple):
    rev = DOC_REVS.get(key)
    if rev is None:
        try:
            rev = store.load_project(key[1], key[0]).get("rev", 0)   # lido uma vez; depois vem da gravação
        except ValueError:
            return None
        if rev:   # documento que não existe não entra: id inventado não enche o dicionário
            rev = DOC_REVS.setdefault(key, rev)
    return rev


def set_doc_rev(key: tuple, rev) -> None:
    with LEASE_LOCK:
        if rev is None:
            DOC_REVS.pop(key, None)
        elif isinstance(rev, int):
            DOC_REVS[key] = max(rev, DOC_REVS.get(key) or 0)   # duas gravações seguidas podem chegar fora de ordem


_REV_CACHE: dict = {}


def cached_rev(path: Path):
    """Campo "rev" de um JSON, relido só quando o arquivo muda: o poll de presença vem a cada 5 s de cada aba."""
    try:
        st = path.stat()
    except OSError:
        return None
    stamp = (st.st_mtime_ns, st.st_size)
    hit = _REV_CACHE.get(path)
    if hit and hit[0] == stamp:
        return hit[1]
    try:
        rev = json.loads(path.read_text(encoding="utf-8")).get("rev")
    except (OSError, ValueError, AttributeError):
        return hit[1] if hit else None   # gravação no meio (Windows) ou arquivo ruim: o próximo poll lê de novo
    rev = rev if isinstance(rev, int) and not isinstance(rev, bool) else None
    _REV_CACHE[path] = (stamp, rev)
    return rev


def ip_host(host: str, port: int) -> bool:
    """Host "IPv4:porta": um IP literal não sofre DNS rebinding, por isso pode vir da rede."""
    name, _, p = host.rpartition(":")
    try:
        return p == str(port) and ipaddress.ip_address(name).version == 4
    except ValueError:
        return False


def find_oda() -> str | None:
    env = os.environ.get("ODA_FILE_CONVERTER", "").strip()
    candidates = [
        env,
        r"C:\Program Files\ODA\ODAFileConverter\ODAFileConverter.exe",
        r"C:\Program Files\ODA\ODAFileConverter 26.7.0\ODAFileConverter.exe",
        r"C:\Program Files\ODA\ODAFileConverter 25.12.0\ODAFileConverter.exe",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    root = Path(r"C:\Program Files\ODA")
    if root.is_dir():
        found = sorted(root.glob("*/ODAFileConverter.exe"))
        if found:
            return str(found[-1])
    return shutil.which("ODAFileConverter.exe") or shutil.which("dwg2dxf")


def find_dwgconv() -> str | None:
    """Conversor DWG/DXF próprio (tools/dwgconv, ACadSharp): ao lado do programa ou na pasta de build."""
    env = os.environ.get("NEST_DWGCONV", "").strip()
    for c in (env, ROOT / "dwgconv.exe", ROOT / "tools" / "dwgconv" / "bin" / "Release" / "net10.0" / "dwgconv.exe"):
        if c and Path(c).is_file():
            return str(c)
    return None


def _dwgconv(cmd: str, src: Path, dst: Path, *extra: str, timeout: int = 120) -> None:
    tool = find_dwgconv()
    if not tool:
        raise RuntimeError("conversor DWG não encontrado")
    done = subprocess.run([tool, cmd, str(src), str(dst), *extra], capture_output=True, timeout=timeout)
    if done.returncode != 0 or not dst.is_file():
        raise RuntimeError((done.stderr or b"").decode("utf-8", errors="replace").strip() or "falha no conversor DWG")


def dxf_to_dwg(text: str) -> bytes:
    """Grava DWG: o ODA, se estiver instalado (grava qualquer versão sem pedir recuperação no AutoCAD);
    senão o conversor próprio, em DWG 2004."""
    tool = find_oda()
    if not tool or Path(tool).name.lower().startswith("dwg2dxf"):
        if not find_dwgconv():
            raise RuntimeError("Exportar DWG precisa do conversor DWG do programa (dwgconv) ou do ODA File Converter.")
        work = Path(tempfile.mkdtemp(prefix="nest-dxf-"))
        try:
            (work / "encaixe.dxf").write_bytes(text.replace("\r\n", "\n").encode("utf-8"))   # sem CR duplicado (DXF com CRLF)
            _dwgconv("to-dwg", work / "encaixe.dxf", work / "encaixe.dwg", "AC1018")
            return (work / "encaixe.dwg").read_bytes()
        finally:
            shutil.rmtree(work, ignore_errors=True)
    in_dir = Path(tempfile.mkdtemp(prefix="nest-dxf-in-"))
    out_dir = Path(tempfile.mkdtemp(prefix="nest-dxf-out-"))
    try:
        staged = in_dir / "encaixe.dxf"
        staged.write_text(text, encoding="utf-8")
        subprocess.run(
            [tool, str(in_dir), str(out_dir), "ACAD2013", "DWG", "0", "1", "encaixe.dxf"],
            check=True,
            capture_output=True,
            timeout=120,
        )
        found = list(out_dir.rglob("*.dwg"))
        if not found:
            raise RuntimeError("O conversor não gerou o DWG.")
        return found[0].read_bytes()
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(detail or "Falha ao gerar o DWG.") from exc
    finally:
        shutil.rmtree(in_dir, ignore_errors=True)
        shutil.rmtree(out_dir, ignore_errors=True)


def dwg_to_dxf(data: bytes, filename: str) -> str:
    """Lê DWG: primeiro o conversor próprio (ACadSharp, R14 a 2018+); se ele falhar e o ODA estiver
    instalado, o ODA (lê também DWG anterior ao R14)."""
    err = ""
    if find_dwgconv():
        work = Path(tempfile.mkdtemp(prefix="nest-dwg-"))
        try:
            (work / "peca.dwg").write_bytes(data)
            _dwgconv("to-dxf", work / "peca.dwg", work / "peca.dxf")
            return (work / "peca.dxf").read_text(encoding="utf-8", errors="replace")
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            err = str(exc)
        finally:
            shutil.rmtree(work, ignore_errors=True)
    tool = find_oda()
    if not tool:
        raise RuntimeError(
            ("Não foi possível ler este DWG (%s). " % err if err else "Leitura de DWG indisponível: falta o conversor DWG do programa. ")
            + "Salve como DXF no CAD, ou instale o ODA File Converter, que lê versões mais antigas."
        )
    safe = Path(filename).name or "peca.dwg"
    if not safe.lower().endswith(".dwg"):
        safe += ".dwg"
    in_dir = Path(tempfile.mkdtemp(prefix="nest-dwg-in-"))
    out_dir = Path(tempfile.mkdtemp(prefix="nest-dwg-out-"))
    try:
        staged = in_dir / safe
        staged.write_bytes(data)
        if Path(tool).name.lower().startswith("dwg2dxf"):
            dest = out_dir / (staged.stem + ".dxf")
            subprocess.run([tool, "-o", str(dest), str(staged)], check=True, capture_output=True, timeout=120)
        else:
            subprocess.run(
                [tool, str(in_dir), str(out_dir), "ACAD2010", "DXF", "0", "1", safe],
                check=True,
                capture_output=True,
                timeout=120,
            )
        found = list(out_dir.rglob("*.dxf"))
        if not found:
            raise RuntimeError("O conversor não gerou DXF para este DWG.")
        return found[0].read_text(encoding="utf-8", errors="replace")
    except subprocess.CalledProcessError as exc:
        detail = (exc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise RuntimeError(detail or "Falha ao converter o DWG.") from exc
    finally:
        shutil.rmtree(in_dir, ignore_errors=True)
        shutil.rmtree(out_dir, ignore_errors=True)


CDR_LOCK = threading.Lock()   # um arquivo por vez no CorelDRAW (a mesma instância atende todos)


def corel_installed() -> bool:
    """CorelDRAW registrado para automação (só informa no início; a conversão dá a mensagem certa se faltar)."""
    try:
        import winreg
        winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "CorelDRAW.Application"))
        return True
    except (ImportError, OSError):
        return False


def cdr_to_dxf(data: bytes) -> str:
    """Lê CDR pelo CorelDRAW instalado nesta máquina (dwgconv cdr-to-dxf, automação COM); devolve DXF em mm."""
    if not find_dwgconv():
        raise RuntimeError("Leitura de CDR indisponível: falta o conversor do programa (dwgconv). Salve como DXF no CorelDRAW.")
    work = Path(tempfile.mkdtemp(prefix="nest-cdr-"))
    try:
        (work / "peca.cdr").write_bytes(data)
        with CDR_LOCK:
            _dwgconv("cdr-to-dxf", work / "peca.cdr", work / "peca.dxf", timeout=180)   # o Corel demora a abrir
        return (work / "peca.dxf").read_text(encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("O CorelDRAW não respondeu a tempo. Veja se ele abriu alguma janela de aviso, ou salve como DXF.") from exc
    except RuntimeError as exc:
        raise RuntimeError("Não foi possível ler este CDR (%s). A leitura usa o CorelDRAW instalado neste computador; "
                           "sem ele, salve como DXF no CorelDRAW." % exc) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)


# Backup, módulos e licença: rotas só da própria máquina (Handler._maquina), nunca de aparelho de login remoto.
MAX_CFMOD = 25 * 1024 * 1024
BACKUP_EVERY = 300      # segundos entre as conferências do backup automático
BACKUP_LAST = None      # resultado do último backup automático: {quando, ok, erro}


class Recusa(ValueError):
    def __init__(self, msg: str, status: int = 400):
        super().__init__(msg)
        self.status = status


def _b64(raw, limite: int) -> bytes:
    if not isinstance(raw, str) or not raw:
        raise ValueError("Arquivo ausente.")
    if len(raw) > limite // 3 * 4 + 8:   # recusa antes de decodificar
        raise Recusa("Arquivo grande demais.", 413)
    try:
        data = base64.b64decode(raw, validate=True)
    except ValueError:
        raise ValueError("Arquivo inválido (base64).") from None
    if len(data) > limite:
        raise Recusa("Arquivo grande demais.", 413)
    return data


def _destino(raw: str) -> Path:
    if not raw:
        raise ValueError("Escolha a pasta de destino do backup.")
    p = Path(raw)
    if not p.is_dir():
        raise ValueError("Pasta de destino não encontrada: %s" % raw)
    return p


def backup_info() -> dict:
    cfg = backup.config_publica()
    return {"config": cfg, "arquivos": backup.listar(Path(cfg["destino"])) if cfg["destino"] else [], "ultimo": BACKUP_LAST}


def backup_config(body: dict) -> dict:
    cfg = backup.ler_config()
    destino = body.get("destino", cfg["destino"])
    if not isinstance(destino, str):
        raise ValueError("Pasta de destino inválida.")
    destino = destino.strip()
    if destino:
        if not Path(destino).is_absolute():
            raise ValueError("Escolha a pasta de destino do backup (caminho completo).")
        p = _destino(destino).resolve()
        for base in (ROOT.resolve(), store.data_dir().resolve()):   # apagar o programa levaria o backup junto
            if p == base or base in p.parents:
                raise ValueError("Escolha uma pasta fora da pasta do programa e dos dados.")
        destino = str(p)
    senha = body.get("senha")
    token = backup.guardar_senha(senha) if senha not in (None, "") else cfg["senha"]
    backup.gravar_config({**cfg, **{k: body[k] for k in ("auto", "intervalo_h", "manter") if k in body},
                          "destino": destino, "senha": token})
    return backup_info()


def backup_agora(body: dict) -> dict:
    cfg = backup.ler_config()
    destino = _destino(cfg["destino"])
    senha = body.get("senha") or (backup.ler_senha(cfg["senha"]) if cfg["senha"] else "")
    avisos: list = []
    out = backup.criar(destino, senha, avisos)
    backup.podar(destino, cfg["manter"])
    return {"arquivo": out.name, "aviso": avisos[0] if avisos else None}


def caches_limpar() -> None:
    """Depois de restaurar: nada em memória segue com a cópia dos dados antigos."""
    _REV_CACHE.clear()
    with LEASE_LOCK:
        DOC_REVS.clear()
    with NET_LOCK:   # sessoes.json voltou do backup: todo aparelho entra de novo com usuário e senha
        SESSIONS.clear()
        _sessions_write()
    _LOCAL_MODS.clear()   # módulo pode guardar dados de data/ em memória: recarrega
    _lm_zerar()


def backup_restaurar(body: dict) -> dict:
    destino = _destino(backup.ler_config()["destino"])
    arquivo = body.get("arquivo")
    # só um nome que listar() devolveu: nada de caminho vindo da página
    if not isinstance(arquivo, str) or arquivo not in {b["arquivo"] for b in backup.listar(destino)}:
        raise ValueError("Backup não encontrado na pasta de destino.")
    antes = backup.restaurar(destino / arquivo, body.get("senha"))   # store.LOCK por dentro: nenhuma gravação no meio
    # shortcut: gravação que terminou antes do restauro e chama set_doc_rev depois desta limpeza deixa a rev velha no watchRev até a próxima gravação
    caches_limpar()
    return {"ok": True, "antes": antes.name}


def backup_tick(now: float | None = None) -> bool:
    """Um passo do backup automático; True se gravou. Nunca levanta (roda na thread do agendador)."""
    global BACKUP_LAST
    now = time.time() if now is None else now
    try:
        cfg = backup.ler_config()
        if not cfg["auto"]:
            return False
        destino = _destino(cfg["destino"])
        feitos = backup.listar(destino)
        if feitos and now - time.mktime(time.strptime(feitos[0]["data"], "%Y-%m-%dT%H:%M:%S")) < cfg["intervalo_h"] * 3600:
            return False
        avisos: list = []
        backup.criar(destino, backup.ler_senha(cfg["senha"]), avisos)
        backup.podar(destino, cfg["manter"])
        aviso = avisos[0] if avisos else None
        if aviso and (not BACKUP_LAST or BACKUP_LAST.get("aviso") != aviso):
            _file_log().warning("backup automático sem o Fiscal: %s", aviso)
        BACKUP_LAST = {"quando": store.now(), "ok": True, "erro": None, "aviso": aviso}
        return True
    except Exception as exc:
        if isinstance(exc, ValueError):
            erro = str(exc)
        elif isinstance(exc, OSError):
            erro = "Não foi possível gravar o backup (%s)." % (exc.strerror or type(exc).__name__)
        else:
            erro = "Erro interno no backup (detalhe no registro)."
            _file_log().error("backup automático: %r", exc)
        if not BACKUP_LAST or BACKUP_LAST["erro"] != erro:   # pen drive fora: não repete a cada 5 min
            _file_log().warning("backup automático falhou: %s", erro)
        BACKUP_LAST = {"quando": store.now(), "ok": False, "erro": erro}
        return False


def backup_loop() -> None:
    while True:
        try:
            store.snapshot()   # cópia do dia também com o servidor ligado há dias (antes só no start)
        except Exception as exc:  # backup nunca derruba o agendador
            _aviso("backup diário dos dados falhou: %s" % exc)
        backup_tick()
        time.sleep(BACKUP_EVERY)


def modulos_info() -> dict:
    if not assinatura.compilado():
        mods = [{"nome": n, "versao": None, "ok": True} for n in local_modules()]
    else:
        lic = licenca_atual()[0]
        mods = []
        for p in _mod_dirs():
            m, erro = verificado(p)
            if not erro and not (lic and licenca.modulo_liberado(lic, p.name)):
                erro = "Módulo fora da licença desta máquina."
            item = {"nome": p.name, "versao": m["version"] if m else None, "ok": not erro}
            if erro:
                item["erro"] = erro
            mods.append(item)
    return {"compilado": assinatura.compilado(), "modulos": mods, "licenca": licenca_info()}


def modulo_instalar(body: dict) -> dict:
    nome_arq = body.get("nome_arquivo")
    if not isinstance(nome_arq, str) or not nome_arq.lower().endswith(".cfmod"):
        raise ValueError("Escolha um arquivo .cfmod.")
    data = _b64(body.get("dados"), MAX_CFMOD)
    pend = local_dir() / "pendentes"
    pend.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", dir=pend)   # sem .cfmod no nome: a partida não o pega como pendente
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        with MODS_LOCK:
            m = modpack.verificar_pacote(tmp)   # versão antiga e nome reservado: modpack.instalar recusa
            # min_app: server.py não tem número de versão do app, então não é conferido
            nome = modpack.instalar(tmp, local_dir())
            _LOCAL_MODS.pop(nome, None)
            _lm_zerar()
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    return {"nome": nome, "versao": m["version"]}


def modulo_remover(body: dict) -> dict:
    nome = body.get("nome")
    if not isinstance(nome, str) or not LOCAL_NAME_RE.fullmatch(nome) or nome in MOD_RESERVED:
        raise ValueError("Nome de módulo inválido.")
    pasta = local_dir() / nome
    with MODS_LOCK:
        if not pasta.is_dir():
            raise Recusa("Módulo não instalado.", 404)
        base = local_dir() / "removidos" / ("%s-%s" % (nome, time.strftime("%Y-%m-%d-%H%M%S")))
        alvo, n = base, 1
        while alvo.exists():
            n += 1
            alvo = base.with_name("%s-%d" % (base.name, n))
        alvo.parent.mkdir(parents=True, exist_ok=True)
        os.replace(pasta, alvo)   # nunca apaga: dá para mover de volta
        _LOCAL_MODS.pop(nome, None)
        _VERIF.pop(str(pasta), None)
        _lm_zerar()
    return {"ok": True}


def licenca_gravar(body: dict) -> dict:
    data = _b64(body.get("dados"), licenca.MAX_LICENCA)
    alvo = licenca_path()
    alvo.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".cflic", dir=alvo.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        licenca.ler(tmp)   # confere antes de trocar: arquivo ruim não derruba a licença boa
        store._replace(Path(tmp), alvo, temporario=True)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass
    _LIC.clear()
    _lm_zerar()
    return licenca_info()


ADMIN = {("GET", "/api/backup"): lambda b: backup_info(), ("POST", "/api/backup/config"): backup_config,
         ("POST", "/api/backup/agora"): backup_agora, ("POST", "/api/backup/restaurar"): backup_restaurar,
         ("GET", "/api/modulos"): lambda b: modulos_info(), ("POST", "/api/modulos/instalar"): modulo_instalar,
         ("POST", "/api/modulos/remover"): modulo_remover, ("GET", "/api/licenca"): lambda b: licenca_info(),
         ("POST", "/api/licenca"): licenca_gravar}

ATIVAR_PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Encaixe Chapa</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0f14;color:#f1f5f9;font:16px system-ui,sans-serif}
main{background:#151d27;border:1px solid #283444;border-radius:14px;padding:28px;width:min(420px,calc(100vw - 32px));box-sizing:border-box;display:grid;gap:14px}
h1{font-size:20px;margin:0}p{margin:0;color:#9aa9ba;font-size:14px}code{font-size:20px;letter-spacing:.08em;text-align:center;padding:10px;border-radius:10px;border:1px solid #3a4a60;background:#0d131b;user-select:all}
.e{color:#f87171}</style></head>
<body><main><h1>Ativar o Encaixe Chapa</h1><p>Mande o código desta máquina para o suporte e carregue o arquivo de licença (.cflic) que receber.</p>
<code>%s</code>%s<input type="file" id="lic" accept=".cflic" aria-label="Arquivo de licença"><p id="msg" class="e" role="status"></p></main>
<script src="/ativar.js"></script></body></html>"""
# fora da página porque a CSP não deixa script inline
ATIVAR_JS = """document.getElementById("lic").addEventListener("change", function () {
  var f = this.files[0], msg = document.getElementById("msg"), r = new FileReader();
  if (!f) return;
  r.onload = function () {
    fetch("/api/licenca", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({dados: String(r.result).split(",")[1] || ""})})
      .then(function (res) { return res.ok ? location.reload() : res.text().then(function (t) { msg.textContent = t; }); })
      .catch(function () { msg.textContent = "Falha ao enviar a licença."; });
  };
  r.readAsDataURL(f);
});
"""


def _falha_observador(nome: str, exc: Exception) -> None:
    chave = (nome, type(exc).__name__)
    if chave not in _FALHAS_OBS:
        _FALHAS_OBS.add(chave)
        _file_log().exception("observador de pedidos (%s) falhou", nome)


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    _cacheavel = False   # arquivo estático do app: o navegador guarda e revalida (304); API e páginas geradas, nunca
    timeout = 60   # segundos sem receber nada: cliente lento ou parado não prende a thread para sempre
    _t0 = None       # início do pedido em andamento, só quando há observador (ver _observar)
    _status = 0
    _bytes = 0
    papel = None

    def parse_request(self):
        # a primeira linha já chegou: a espera de uma conexão parada não entra no tempo do pedido
        self._t0 = None
        if OBSERVADORES:
            self._t0 = time.perf_counter()
            self._status, self._bytes, self.papel, self.path, self.headers = 0, 0, None, "", None   # nada do pedido anterior
        return super().parse_request()

    def send_response(self, code, message=None):
        self._status = int(code)
        super().send_response(code, message)

    def send_header(self, keyword, value):
        if keyword.lower() == "content-length":
            self._bytes = int(value)
        super().send_header(keyword, value)

    def handle_one_request(self):
        self._t0 = None
        try:
            super().handle_one_request()
        except ConnectionError:
            self._status = 0   # a conexão caiu no meio: o cliente não recebeu a resposta
            raise
        finally:
            if self._t0 is not None:
                self._observar()

    def _observar(self) -> None:
        """Entrega o pedido terminado a cada observador. Nunca afeta o pedido; corpo, cookie e login ficam de fora."""
        nome = "servidor"
        try:
            cab = self.headers
            try:
                ip = str(ipaddress.ip_address(self._client_ip() if cab is not None else self.client_address[0]))
            except ValueError:
                ip = ""
            aba = None if cab is None else cab.get("X-Tab")
            metodo = self.command or ""
            dados = (metodo, (self.path or "").split("?", 1)[0][:300], self._status,
                     (time.perf_counter() - self._t0) * 1000, 0 if metodo == "HEAD" else self._bytes, ip, self.papel,
                     "" if cab is None else (cab.get("User-Agent") or "")[:300],
                     aba if aba and TAB_RE.match(aba) else None)
            for nome, observador in OBSERVADORES:
                try:
                    observador(*dados)
                except Exception as exc:
                    _falha_observador(nome, exc)
        except Exception as exc:
            _falha_observador(nome, exc)

    def end_headers(self):
        # A página muda entre versões: estático sempre revalida pelo Last-Modified; o resto não fica guardado.
        self.send_header("Cache-Control", "private, no-cache" if self._cacheavel else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")  # no-referrer faz o login mandar Origin: null
        self.send_header("Content-Security-Policy", CSP)
        super().end_headers()

    def _local(self) -> set:
        port = self.server.server_address[1]
        return {"127.0.0.1:%d" % port, "localhost:%d" % port}

    def _host_ok(self) -> bool:
        # Host estranho = outro site apontando um domínio para 127.0.0.1 (DNS rebinding)
        host = self.headers.get("Host")
        if host is None or host in self._local() or (NET_ON and ip_host(host, self.server.server_address[1])):
            return True
        if NET_ON and self._tunnel() and TUNNEL_HOST.match(host):
            return True
        if self._pub_ok():   # domínio próprio (NEST_HOSTS): vale mesmo com o acesso pela rede desligado, sem abrir a LAN
            return True
        self._fail(421, "Host não aceito.")
        return False

    def _tunnel(self) -> bool:
        return bool(self.headers.get("Cf-Connecting-Ip"))

    def _peer_loopback(self) -> bool:
        try:
            return ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            return False

    def _pub_ok(self) -> bool:
        """Pedido do domínio próprio: veio do cloudflared (loopback + Cf-Connecting-Ip) e o Host está em NEST_HOSTS.
        Nunca vira "maquina": _remote() é True por causa do cabeçalho, então o login é sempre exigido."""
        host = (self.headers.get("Host") or "").lower().partition(":")[0]
        return self._tunnel() and self._peer_loopback() and host in hosts_pub()

    def _client_ip(self) -> str:
        # o IP real só vale vindo do cloudflared (loopback): da LAN, o cabeçalho seria forjável
        if self._tunnel() and self._peer_loopback():
            return (self.headers.get("Cf-Connecting-Ip") or "").strip()[:64]
        return self.client_address[0]

    def _remote(self) -> bool:
        if self._tunnel():
            return True
        try:
            return not ipaddress.ip_address(self.client_address[0]).is_loopback
        except ValueError:
            return True

    def _who(self) -> str:
        """Nome do aparelho na faixa "Em edição": montado aqui, nunca vindo do cliente."""
        if not self._remote():
            return "computador principal"
        ua = self.headers.get("User-Agent") or ""
        name = next((n for key, n in DEVICES if key in ua), "aparelho")
        try:
            ip = str(ipaddress.ip_address(self._client_ip()))   # Cf-Connecting-Ip é cabeçalho: só IP de verdade aparece
        except ValueError:
            return name
        return "%s (%s)" % (name, ip)

    def _auth_ok(self) -> bool:
        """Quem vem da rede precisa da sessão aberta com usuário e senha; sem ela, a página de entrada.
        Guarda o perfil do pedido em self.papel ("maquina", "completo" ou "operador"), os módulos liberados em
        self.modulos (None = todos, só da máquina) e a sessão em self.sessao."""
        self.papel = None
        self.modulos = None
        self.sessao = None
        self.admin = False
        if not self._remote():
            self.papel = "maquina"
            self.admin = True
            return True
        if not (NET_ON or self._pub_ok()):
            self._fail(403, "Acesso pela rede desligado.")
            return False
        info = session_info(self.headers.get("Cookie"))
        if info:
            self.papel, self.sessao, self.admin = info["papel"], info, info["admin"]
            self.modulos = None if self.admin else frozenset(info["modulos"])   # None = todos os módulos
            return True
        path = self.path.split("?", 1)[0]
        if self.command in ("GET", "HEAD") and path in LOGIN_FILES:
            attr, mime, arquivo = LOGIN_FILES[path]
            if attr == "JS":
                self._page(login_page.JS, mime)
            else:
                try:
                    raw = (ROOT / arquivo).read_bytes()
                except OSError:
                    self.send_error(404)
                    return False
                self._cacheavel = True   # o end_headers manda o Cache-Control (um só): a fonte fica no navegador e revalida
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(raw)
            return False
        if self.command in ("GET", "HEAD") and path in ("/", "/index.html"):
            self._login_page("")
        else:
            self._fail(401, "Entre com seu usuário e senha.")
        return False

    @staticmethod
    def _modulo_da_rota(path: str) -> str | None:
        """Módulo de local/<nome>/ a que a rota pertence (API ou arquivo); None = núcleo ou rota comum."""
        for pre in ("/api/local/", "/local/"):
            if path.startswith(pre):
                return path[len(pre):].partition("/")[0]
        return None

    def _operador_ok(self, method: str, path: str) -> bool:
        """Logo depois de _auth_ok em todo verbo. A máquina passa. Quem entrou por usuário só alcança os módulos
        liberados no cadastro (núcleo: qualquer tela do núcleo libera as rotas do núcleo) e, se for aparelho do chão,
        ainda só as OPERADOR_ROTAS. False = já respondeu 403."""
        if self.papel == "maquina":
            return True
        m = "GET" if method == "HEAD" else method
        if self.papel == "operador" and not ((m, path) in OPERADOR_ROTAS or OPERADOR_RE.fullmatch(m + " " + path)):
            self._fail(403, OPERADOR_MSG)
            return False
        if self.papel == "completo" and self.admin:
            return True
        if self.papel in ("completo", "operador") and self.modulos is not None:
            mod = self._modulo_da_rota(path)
            if mod is not None:
                ok = mod in self.modulos
            else:
                ok = path in ROTAS_BASE or bool(self.modulos & set(usuarios.CORE))
            if not ok:
                self._fail(403, MODULO_SEM_ACESSO)
                return False
            return True
        self._fail(403, OPERADOR_MSG)   # perfil desconhecido também cai aqui: fecha em vez de abrir
        return False

    def _login_page(self, error: str = "") -> None:
        self._page(login_page.PAGE)

    def _page(self, text: str, mime: str = "text/html; charset=utf-8") -> None:
        raw = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)

    def _maquina(self) -> bool:
        """Pedido da própria máquina: loopback, sem túnel e com Host local (IP da rede não conta)."""
        return not self._remote() and self.headers.get("Host") in self._local()

    def _sem_licenca(self, path: str) -> bool:
        """Compilado sem licença válida: só a ativação funciona. True = já respondeu."""
        if not assinatura.compilado() or licenca_atual()[0] is not None or path == "/api/licenca":
            return False
        if path == "/ativar.js" and self.command != "POST":
            self._page(ATIVAR_JS, STATIC_TYPES[".js"])
        elif path.startswith("/api/") or self.command == "POST" or not self._maquina():
            self._fail(403, "Licença ausente ou inválida.")
        else:
            info = licenca_info()
            erro = '<p class="e">%s</p>' % html.escape(info["erro"]) if info.get("erro") else ""
            self._page(ATIVAR_PAGE % (html.escape(info["maquina"] or "indisponível"), erro))
        return True

    def _admin(self, path: str, data: bytes) -> None:
        """Backup, módulos e licença: só da própria máquina, nunca de aparelho de login remoto."""
        if not self._maquina():
            return self._fail(403, "Só no computador principal.")
        try:
            body = json.loads(data.decode("utf-8")) if data else {}
        except (UnicodeError, ValueError):
            return self._fail(400, "JSON inválido.")
        if not isinstance(body, dict):
            return self._fail(400, "Pedido inválido.")
        try:
            out = ADMIN[(self.command, path)](body)
        except ValueError as exc:   # validação: mensagem pronta, sem senha nem caminho
            return self._fail(getattr(exc, "status", 400), _sem_caminho(str(exc)))
        except Exception as exc:
            return self._fail(500, "Falha: %s" % self._why(exc))
        self._json(out)

    def _static(self) -> bool:
        # só a página é servida; dados, código e .git ficam de fora
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.path = "/index.html"
            self._cacheavel = True
            return True
        if path in ("/app.js", "/tema.js", "/geomopt.js", "/geomopt.worker.js", "/piu-montserrat.woff"):  # o script da página, o tema antes do 1º desenho, o otimizador de geometria (Worker) e a Montserrat do tema Piu Core; nada mais sai da pasta
            self._cacheavel = True
            return True
        if path in EDITOR_FILES and editor_available():
            self._cacheavel = True
            return True
        if path.startswith("/local/") and self._local_static(path):
            return False   # já respondeu
        self.send_error(404)
        return False

    def _local_static(self, path: str) -> bool:
        """Só nomes do STATIC do módulo ligado, sem subpasta: api.py, dados e testes não saem."""
        name, _, fname = path[len("/local/"):].partition("/")
        mod = local_modules().get(name)
        if mod is None or fname not in _local_files(mod, "STATIC"):
            return False
        try:
            src = local_dir() / name / fname
            modified = self.date_time_string(int(src.stat().st_mtime))
            raw = src.read_bytes()
        except OSError:
            return False
        self._cacheavel = True
        if self.headers.get("If-Modified-Since") == modified:   # o navegador já tem esta versão
            self.send_response(304)
            self.end_headers()
            return True
        self.send_response(200)
        self.send_header("Content-Type", STATIC_TYPES[Path(fname).suffix.lower()])
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Last-Modified", modified)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        return True

    def guess_type(self, path):
        return STATIC_TYPES.get(Path(path).suffix.lower()) or super().guess_type(path)

    def do_HEAD(self):
        path = self.path.split("?", 1)[0]
        if self._host_ok() and self._auth_ok() and self._operador_ok("HEAD", path) and not self._sem_licenca(path) and self._static():
            super().do_HEAD()

    def _json(self, obj, status: int = 200) -> None:
        try:
            raw = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError):
            return self._fail(500, "resposta inválida (número não finito ou tipo não serializável)")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if not self._host_ok() or not self._auth_ok():
            return
        path = self.path.split("?", 1)[0]
        if not self._operador_ok("GET", path) or self._sem_licenca(path):
            return
        if path == "/api/eu":
            return self._json({"papel": self.papel, "usuario": self.sessao["usuario"] if self.sessao else None,
                               "nome": self.sessao["nome"] if self.sessao else None, "admin": self.admin,
                               "pessoa": self.sessao["pessoa"] if self.sessao else None,   # pessoa das Demandas a que o login está ligado
                               "modulos": sorted(self.modulos) if self.modulos is not None else None})
        if ("GET", path) in ADMIN:
            return self._admin(path, b"")
        if path == "/api/modules":
            local = [{"name": n, "page": ["/local/%s/%s" % (n, f) for f in _local_files(m, "PAGE") if f in _local_files(m, "STATIC")],
                      **({"info": info} if info else {})}
                     for n, m in local_modules().items() for info in (local_info(m),)
                     if (self.papel != "operador" or n in OPERADOR_MODULOS) and (self.modulos is None or n in self.modulos)]
            nucleo = self.modulos is None or bool(self.modulos & set(usuarios.CORE))
            return self._json({"editor": editor_available() and self.papel != "operador" and nucleo, "local": local})
        if path.startswith("/api/local/"):
            return self._local_api("GET", path, b"")
        if path == "/api/usuarios":
            if not self.admin:
                return self._fail(403, "Só o administrador.")
            return self._json(self._usuarios_vista())
        if path == "/api/rede":
            if self._remote():
                return self._fail(403, "Só no computador principal.")
            cfg = net_config()
            return self._json({"on": cfg["on"], "active": NET_ON,
                               "urls": ["http://%s:%d" % (a, self.server.server_address[1]) for a in lan_addresses()]})
        if path == "/api/store":
            try:
                return self._json(store.load())
            except ValueError as exc:  # dados corrompidos sem cópia: avisa em vez de mostrar vazio
                return self._fail(500, str(exc))
        elif DOC.match(path) and not DOC.match(path).group(3):
            kind, pid = DOC.match(path).group(1, 2)
            try:
                return self._json(store.load_project(pid, kind))
            except store.BadId as exc:
                return self._fail(400, str(exc))
            except ValueError as exc:
                return self._fail(500, str(exc))
        elif path == "/api/history":
            query = self.path.partition("?")[2]
            args = {}
            for part in query.split("&"):
                if not part:
                    continue
                key, _, val = part.partition("=")
                args[key] = val
            try:
                offset = int(args["offset"]) if args.get("offset") else 0
                limit = int(args["limit"]) if args.get("limit") else 50
                return self._json(store.read_history(offset, limit, args.get("bucket") or "history"))
            except (ValueError, KeyError) as exc:
                return self._fail(400, str(exc) or "consulta inválida")
        elif path.startswith("/api/nest/poll/"):
            job = engine.get(path.rsplit("/", 1)[1])
            if job is None:
                return self._fail(404, "Encaixe não encontrado (o servidor foi reiniciado?).")
            query = self.path.partition("?")[2]
            rev = next((v for k, _, v in (p.partition("=") for p in query.split("&")) if k == "rev"), "")
            return self._json(job.status(int(rev) if rev.lstrip("-").isdigit() else -1))
        if self._static():
            super().do_GET()

    def _usuarios_vista(self) -> dict:
        """Cadastro para a tela Usuários (só a máquina): sem hash, com os módulos que existem e contadores."""
        agora = time.time()
        with NET_LOCK:
            abertas: dict = {}
            for s in SESSIONS.values():
                if s["exp"] > agora:
                    abertas[s["usuario"]] = abertas.get(s["usuario"], 0) + 1
            bloqueados = sum(1 for v in FAILS.values() if v[1] > agora)
        lista = usuarios.listar()
        for u in lista:
            u["sessoes"] = abertas.get(u["login"], 0)
        locais = [n for n in usuarios.LOCAIS if n in local_modules()] + sorted(n for n in local_modules() if n not in usuarios.LOCAIS)
        ligadas = {u["pessoa"]: u["login"] for u in lista if u.get("pessoa")}
        pessoas = [dict(p, usuario=ligadas.get(p["id"])) for p in self._pessoas_demandas() or []]
        return {"usuarios": lista, "modulos": list(usuarios.CORE) + locais, "bloqueados": bloqueados, "pessoas": pessoas}

    @staticmethod
    def _pessoas_demandas():
        """Pessoas ativas do módulo Demandas (a mesma lista pública da tela "Quem é você?"), com o nome do setor;
        None se o módulo não está ligado nesta pasta."""
        mod = local_modules().get("demandas")
        if mod is None or not hasattr(mod, "handle"):
            return None
        try:
            d = mod.handle("GET", "", {}, {"papel": "operador"})
        except Exception:
            return None
        setores = {x.get("id"): x.get("nome") for x in d.get("setores", [])}
        return [{"id": p["id"], "nome": p.get("nome") or p["id"], "setor": p.get("setor"), "setor_nome": setores.get(p.get("setor"))}
                for p in d.get("pessoas", []) if isinstance(p, dict) and isinstance(p.get("id"), str)]

    def _local_api(self, method: str, path: str, raw: bytes) -> None:
        """/api/local/<nome>/<resto> -> handle() do módulo; a trava fica com ele via ctx["lease_owner"]."""
        name, _, rest = path[len("/api/local/"):].partition("/")
        mod = local_modules().get(name)
        if mod is None or not hasattr(mod, "handle"):
            return self._fail(404, "Módulo não instalado.")
        try:
            body = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeError, json.JSONDecodeError):
            return self._fail(400, "JSON inválido.")
        if not isinstance(body, dict):
            return self._fail(400, "Pedido inválido.")
        # quem está logado vem do cadastro do usuário da sessão, nunca do pedido: o módulo age como ele, sem tela de
        # identificação. Sem sessão (computador principal): usuario e nome None, admin False; quem diz é o "papel"
        sessao = self.sessao or {}
        ctx = {"tab": self.headers.get("X-Tab"), "lease_owner": lease_owner, "papel": self.papel,
               "pessoa": sessao.get("pessoa"), "usuario": sessao.get("usuario"), "nome": sessao.get("nome"),
               "admin": sessao.get("admin") is True}
        try:
            out = mod.handle(method, rest, body, ctx)
        except Exception as exc:
            status = getattr(exc, "status", None)
            if isinstance(status, int) and 400 <= status < 600:
                return self._fail(status, str(exc))
            return self._fail(400, "Falha no módulo: %s" % self._why(exc))
        if not isinstance(out, dict):
            return self._fail(500, "Resposta do módulo inválida.")
        self._json(out)

    def _why(self, exc: Exception, motor: bool = False) -> str:
        """Texto da exceção só quando é de validação; o resto pode trazer caminhos e mensagens do sistema."""
        if isinstance(exc, (ValueError, KeyError, TypeError)) or isinstance(getattr(exc, "status", None), int):
            return str(exc)
        if motor and isinstance(exc, RuntimeError) and not isinstance(exc, RecursionError):
            # o motor explica por que o encaixe falhou; só a 1ª linha, para não despejar o stderr inteiro
            print("[erro] %s %s: %r" % (self.command, self.path.split("?", 1)[0], exc), file=sys.stderr)
            return (str(exc).strip().splitlines() or [""])[0][:200]
        print("[erro] %s %s: %r" % (self.command, self.path.split("?", 1)[0], exc), file=sys.stderr)
        _file_log().error("%s %s: %r", self.command, self.path.split("?", 1)[0], exc)
        return "erro interno do servidor (detalhe no registro)"

    def _fail(self, status: int, message: str) -> None:
        body = message.encode("utf-8")
        if status >= 400:
            self.close_connection = True  # o corpo do pedido pode ter ficado sem ler
        self.send_response(status)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length"))
        except (TypeError, ValueError):
            length = -1
        if length < 0:
            return self._fail(400, "Content-Length ausente ou inválido.")
        if length > MAX_BODY:
            return self._fail(413, "Arquivo grande demais.")
        if length > MAX_BODY_ANON and self._remote() and not ((NET_ON or self._pub_ok()) and session_info(self.headers.get("Cookie"))):
            return self._fail(413, "Entre antes de enviar arquivos.")   # sem ler: o RST só atinge quem não entrou
        # o corpo é lido antes de qualquer recusa: fechar a conexão com dados por ler vira RST no Windows
        # e o cliente vê "conexão abortada" em vez da resposta
        data = self.rfile.read(length) if length else b""
        if not self._host_ok():
            return
        origin = self.headers.get("Origin")
        allowed = {"http://" + h for h in self._local()} | {"http://" + (self.headers.get("Host") or "")}
        if self._tunnel() and self._peer_loopback() and origin and origin.startswith("https://"):
            oh = origin[len("https://"):]
            if (NET_ON and TUNNEL_HOST.match(oh)) or oh in hosts_pub():
                allowed.add(origin)
        if origin is not None and origin not in allowed:
            return self._fail(403, "Origem não aceita.")  # outro site postando no servidor
        path = self.path.split("?", 1)[0]
        if path == "/api/login":
            if not (self._remote() and (NET_ON or self._pub_ok())):
                return self._fail(403, "Acesso pela rede desligado.")
            try:
                body = json.loads(data.decode("utf-8") or "{}")
                usuario, senha = body.get("usuario"), body.get("senha")
                if not isinstance(usuario, str) or not isinstance(senha, str) or len(usuario) > 64 or len(senha) > usuarios.SENHA_MAX:
                    raise ValueError
            except (ValueError, AttributeError, UnicodeError):
                return self._json({"ok": False, "motivo": "Preencha usuário e senha."}, 400)
            token, st = login_usuario(self._client_ip(), usuario, senha)
            if token is None:
                if st == "bloqueado":
                    return self._json({"ok": False, "motivo": "Muitas tentativas erradas. Espere 5 minutos para tentar de novo."}, 429)
                return self._json({"ok": False, "motivo": "Usuário ou senha não conferem. Confira e tente de novo."}, 401)
            nome = (usuarios.obter(usuario.strip().lower()) or {}).get("nome") or usuario
            raw = json.dumps({"ok": True, "nome": nome}, ensure_ascii=False).encode("utf-8")
            secure = "; Secure" if self._tunnel() else ""   # o túnel é https
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Set-Cookie", "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d%s" % (COOKIE, token, SESSION_DAYS * 86400, secure))
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            return
        if not self._auth_ok() or not self._operador_ok("POST", path) or self._sem_licenca(path):
            return
        if ("POST", path) in ADMIN:
            return self._admin(path, data)
        if path == "/api/rede":
            if self._remote():
                return self._fail(403, "Só no computador principal.")
            try:
                body = json.loads(data.decode("utf-8") or "{}")
                cfg = net_save(body["on"] if isinstance(body.get("on"), bool) else None)
            except (ValueError, AttributeError, OSError) as exc:
                return self._fail(400, "Falha ao gravar: %s" % self._why(exc))
            return self._json({"on": cfg["on"], "active": NET_ON})
        if path == "/api/logout":
            if self.sessao:
                sessao_encerrar(self.headers.get("Cookie"))
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Set-Cookie", "%s=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0%s" % (COOKIE, "; Secure" if self._tunnel() else ""))
            self.send_header("Content-Length", "11")
            self.end_headers()
            self.wfile.write(b'{"ok":true}\n')
            return
        if path in ("/api/usuarios/criar", "/api/usuarios/editar", "/api/usuarios/excluir"):
            if not self.admin:
                return self._fail(403, "Só o administrador.")
            try:
                body = json.loads(data.decode("utf-8") or "{}")
                if not isinstance(body, dict):
                    raise ValueError("Pedido inválido.")
                conhecidos = usuarios.modulos_conhecidos(local_modules().keys())
                ids = self._pessoas_demandas()
                pessoas = None if ids is None else {p["id"] for p in ids}
                if path.endswith("/criar"):
                    usuarios.criar(body, conhecidos, pessoas)
                elif path.endswith("/editar"):
                    login = body.get("login")
                    usuarios.editar(login, body, conhecidos, pessoas)
                    if body.get("senha") not in (None, "") or body.get("ativo") is False:
                        sessoes_revogar(login)   # senha nova ou desativado: quem estava logado sai
                else:
                    login = body.get("login")
                    if not usuarios.excluir(login):
                        raise usuarios.UsuarioErro("Usuário não encontrado.")
                    sessoes_revogar(login)
            except usuarios.UsuarioErro as exc:
                return self._fail(400, str(exc))
            except (ValueError, AttributeError, UnicodeError):
                return self._fail(400, "Pedido inválido.")
            except OSError as exc:
                return self._fail(500, "Falha ao gravar: %s" % self._why(exc))
            return self._json(self._usuarios_vista())
        if path == "/api/dwg":
            name = self.headers.get("X-Filename", "peca.dwg")
            try:
                raw = dwg_to_dxf(data, name).encode("utf-8")
                mime = "text/plain; charset=utf-8"
            except Exception as exc:
                self._fail(400, str(exc))
                return
        elif path == "/api/cdr":
            try:
                raw = cdr_to_dxf(data).encode("utf-8")
                mime = "text/plain; charset=utf-8"
            except Exception as exc:
                self._fail(400, str(exc))
                return
        elif path == "/api/nest/start":
            # encaixe como tarefa: a página acompanha a prévia por /api/nest/poll/<id>
            try:
                self._json({"id": engine.start(json.loads(data.decode("utf-8")), WORKERS).id})
            except engine.Busy as exc:
                self._fail(429, str(exc))
            except Exception as exc:
                self._fail(400, "Falha no encaixe: %s" % self._why(exc, motor=True))
            return
        elif path.startswith("/api/nest/stop/"):
            job = engine.get(path.rsplit("/", 1)[1])
            if job is None:
                self._fail(404, "Encaixe não encontrado.")
            else:
                job.stop()
                self._json({"ok": True})
            return
        elif path == "/api/presence":
            # heartbeat da trava + aviso de mudança; POST porque renova a trava (Origin e login conferidos acima)
            try:
                body = json.loads(data.decode("utf-8"))
                tab = body.get("tab")
                if not isinstance(tab, str) or not TAB_RE.match(tab):
                    raise ValueError("Aba inválida.")
                so_local = self.papel == "operador" or (self.modulos is not None and not self.modulos & set(usuarios.CORE))
                if so_local:   # tablet do chão ou usuário só de módulos: não segura edição nem vê travas, só as revs das telas dele
                    return self._json({"local": {n: r for n, r in local_revs().items()
                                                 if (self.papel != "operador" or n in OPERADOR_MODULOS) and (self.modulos is None or n in self.modulos)}})
                hold, watch = doc_key(body.get("hold")), doc_key(body.get("watch"))
            except (ValueError, AttributeError, UnicodeError) as exc:
                return self._fail(400, str(exc) or "Pedido inválido.")
            rev = cached_rev(store.data_dir() / "store.json")
            return self._json({"rev": rev or 0, "local": {n: r for n, r in local_revs().items() if self.modulos is None or n in self.modulos},
                               "hold": lease(tab, hold, body.get("take") is True, self._who()),
                               "watchRev": doc_rev(watch) if watch and watch[0] in store.KINDS else None})
        elif path == "/api/store":
            try:
                body = json.loads(data.decode("utf-8"))
                if "ops" in body:   # formato novo, por item; {rev, patch} segue para abas antigas
                    return self._json(store.save_ops(body["ops"]))
                self._json(store.save(body.get("patch", {}), body.get("rev", -1)))
            except store.Conflict as exc:
                self._fail(409, str(exc))
            except Exception as exc:
                self._fail(400, "Falha ao gravar: %s" % self._why(exc))
            return
        elif DOC.match(path):
            key = DOC.match(path).group(1, 2)
            who = lease_owner(key, self.headers.get("X-Tab"))
            if who:
                return self._fail(409, "Em edição: %s. Peça para assumir a edição." % who)
            if DOC.match(path).group(3):
                try:
                    self._json({"ok": True, "file": store.delete_project(key[1], key[0])})
                    set_doc_rev(key, None)
                except Exception as exc:
                    self._fail(400, "Falha ao excluir o projeto: %s" % self._why(exc))
                return
            try:
                rev = store.save_project(key[1], json.loads(data.decode("utf-8")), key[0])
                set_doc_rev(key, rev)
                self._json(dict(ok=True, rev=rev) if isinstance(rev, int) else {"ok": True})
            except store.Conflict as exc:
                self._fail(409, str(exc))
            except RecursionError:
                self._fail(400, "Falha ao gravar o projeto: dados aninhados demais.")
            except Exception as exc:
                self._fail(400, "Falha ao gravar o projeto: %s" % self._why(exc))
            return
        elif path == "/api/history":
            try:
                body = json.loads(data.decode("utf-8"))
                self._json(store.log(body.get("kind", ""), body.get("detail"), body.get("project", "")))
            except Exception as exc:
                self._fail(400, self._why(exc))
            return
        elif path == "/api/eps":
            try:
                body = json.loads(data.decode("utf-8"))
                opts = body.get("opts", {})
                files = []
                for item in body["sheets"]:
                    sheet = item["sheet"]
                    text = eps.build_eps(sheet, item.get("title", "Encaixe"), bool(opts.get("colors")), bool(opts.get("frame")))
                    files.append({"name": item["name"], "eps": text, "check": eps.validate(text, sheet)})
                self._json({"files": files})
            except Exception as exc:
                self._fail(400, "Falha ao gerar o EPS: %s" % self._why(exc))
            return
        elif path == "/api/dxf-dwg":
            try:
                raw = dxf_to_dwg(data.decode("utf-8", errors="replace"))
                mime = "application/acad"
            except Exception as exc:
                self._fail(400, str(exc))
                return
        elif path.startswith("/api/local/"):
            return self._local_api("POST", path, data)
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, fmt, *args):
        if ("/api/nest/poll/" in self.path or self.path == "/api/presence"
                or self.path.startswith("/api/local/monitoramento/ao-vivo/")):
            return  # consultas repetidas (meio segundo / 1 s / 5 s por aba): não poluem o registro
        line = fmt % args  # a mesma linha do console: caminho do pedido, sem corpo
        print("[%s] %s" % (self.log_date_time_string(), line))
        _file_log().info(line)


def _file_log() -> logging.Logger:
    lg = logging.getLogger("nest.server")
    folder = store.data_dir() / "logs"
    target = str(folder / "server.log")
    if lg.handlers and getattr(lg, "_nest_path", None) == target:
        return lg
    for old in list(lg.handlers):
        lg.removeHandler(old)
        old.close()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(target, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    lg.setLevel(logging.INFO)
    lg.addHandler(handler)
    lg.propagate = False
    lg._nest_path = target
    return lg


class Server(ThreadingHTTPServer):
    # Sem reaproveitar a porta: no Windows um segundo servidor ligaria na mesma porta sem erro.
    allow_reuse_address = False
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main() -> None:
    global NET_ON
    if assinatura.compilado():
        sys.dont_write_bytecode = True   # antes de qualquer módulo carregar: .pyc na pasta sombrearia o .py assinado
    os.chdir(ROOT)
    NET_ON = net_config()["on"]
    sessions_load()
    try:
        server = Server(("0.0.0.0" if NET_ON else HOST, PORT), Handler)
    except OSError:
        print(f"Já existe um servidor na porta {PORT}: use a janela aberta ou feche-a")
        sys.exit(1)
    try:
        store.snapshot()
    except Exception as exc:  # backup nunca impede o servidor de subir
        print("Aviso: backup diário dos dados falhou: %s" % exc)
    if os.environ.get("NEST_MODULES"):   # pacotes que o instalador deixou em pendentes/
        for r in modpack.processar_pendentes(local_dir()):
            if r["ok"]:
                print("Módulo instalado: %s" % r["nome"])
            else:
                _aviso("pacote %s recusado: %s" % (r["arquivo"], r["erro"]))
    threading.Thread(target=backup_loop, name="backup-auto", daemon=True).start()
    print(f"Encaixe: {WORKERS} núcleos do processador em uso.")
    print(f"Aberto em http://{HOST}:{PORT}")
    if NET_ON:
        print("Acesso pela rede ligado (com usuário e senha): " + ", ".join("http://%s:%d" % (a, PORT) for a in lan_addresses()))
    if hosts_pub():
        print("Modo hospedado ligado para: " + ", ".join(sorted(hosts_pub())) + " (login sempre; a rede local segue " +
              ("aberta." if NET_ON else "fechada."))
    print("Motor de encaixe: compilado (Rust)." if engine.find_motor()
          else 'Motor de encaixe NÃO encontrado: o encaixe vai falhar. Rode "cargo build --release" na pasta motor/.')
    print("DWG: conversor próprio" + (" + ODA como reserva." if find_oda() else ".") if find_dwgconv()
          else ("DWG: ODA File Converter." if find_oda() else "DWG: nenhum conversor encontrado. DXF e SVG seguem normais."))
    print("CDR: pelo CorelDRAW instalado." if find_dwgconv() and corel_installed() else "CDR: precisa do CorelDRAW instalado (salve como DXF).")
    _GANCHO["on"] = True
    local_modules()   # módulo com iniciar() começa já, sem esperar o primeiro pedido
    try:
        server.serve_forever()
    finally:
        _desligar_ganchos()


if __name__ == "__main__":
    main()
