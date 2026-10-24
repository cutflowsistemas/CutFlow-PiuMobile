"""Servidor local. Converte DWG em DXF, calcula o encaixe e entrega a página."""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import re
import logging
import multiprocessing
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
from concurrent.futures import ProcessPoolExecutor
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

import engine
import eps
import store

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = 8080
MAX_BODY = 100 * 1024 * 1024  # maior corpo de POST aceito (DWG grande cabe folgado)
CSP = (
    "default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
)
WORKERS = max(1, int(os.environ.get("NEST_WORKERS", "0") or 0) or (os.cpu_count() or 1))
POOL = None

# Acesso pela rede (data/rede.json). Fora da máquina tudo exige o PIN; a própria máquina entra direto.
NET_ON = False          # estado em uso: só muda ao religar o servidor (é ele que escolhe a interface)
SESSIONS: dict = {}     # sha256 do cookie -> validade; cópia em data/sessoes.json (nunca o cookie)
FAILS: dict = {}        # IP -> [erros, bloqueado até]
NET_LOCK = threading.RLock()
SESSION_DAYS = 30
COOKIE = "nest_s"
LOGIN_PAGE = """<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Encaixe Chapa</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0b0f14;color:#f1f5f9;font:16px system-ui,sans-serif}
form{background:#151d27;border:1px solid #283444;border-radius:14px;padding:28px;width:min(320px,calc(100vw - 32px));box-sizing:border-box;display:grid;gap:14px}
h1{font-size:20px;margin:0}p{margin:0;color:#9aa9ba;font-size:14px}input{font:inherit;font-size:22px;letter-spacing:.3em;text-align:center;padding:10px;border-radius:10px;border:1px solid #3a4a60;background:#0d131b;color:inherit}
button{font:inherit;font-weight:600;padding:11px;border:0;border-radius:10px;background:#38bdf8;color:#04121c;cursor:pointer}.e{color:#f87171}</style></head>
<body><form method="post" action="/api/login"><h1>Encaixe Chapa</h1><p>Digite o PIN mostrado no computador principal, em Presets &rsaquo; Acesso pela rede.</p>
%s<input name="pin" inputmode="numeric" autocomplete="one-time-code" maxlength="12" required autofocus aria-label="PIN"><button>Entrar</button></form></body></html>"""


def labels_available() -> bool:
    """Etiquetas com QR: em desenvolvimento, ocultas até NEST_ETIQUETAS=1 (e fora do instalador)."""
    return os.environ.get("NEST_ETIQUETAS") == "1" and (ROOT / "etiquetas.js").is_file()


# Módulos locais (pasta local/<nome>/): ficam fora do Git e do instalador, e só ligam com NEST_LOCAL=1.
# Contrato do local/<nome>/api.py: handle(method, rest, body, ctx) atende /api/local/<nome>/<rest>;
# STATIC = arquivos que podem sair da pasta; PAGE = os que a página carrega; KINDS = tipos extras de trava;
# REV_FILE = JSON em data/ cujo "rev" o /api/presence repassa para as outras abas.
LOCAL_NAME_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
LOCAL_FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}\.(js|css)$")
_LOCAL_MODS: dict = {}   # nome -> ((caminho, mtime), módulo)


def local_dir() -> Path:
    """NEST_LOCAL_DIR só existe para o teste não escrever na pasta real."""
    raw = os.environ.get("NEST_LOCAL_DIR")
    return Path(raw) if raw else ROOT / "local"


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


def local_modules() -> dict:
    """nome -> módulo. Sem NEST_LOCAL=1 ou sem api.py, nada muda na página."""
    if os.environ.get("NEST_LOCAL") != "1":
        return {}
    try:
        found = sorted(p for p in local_dir().iterdir() if LOCAL_NAME_RE.match(p.name) and (p / "api.py").is_file())
    except OSError:
        return {}
    out = {}
    for p in found:
        try:
            out[p.name] = _load_local(p.name, p / "api.py")
        except Exception:
            logging.getLogger("nest.server").exception("módulo local %s não carregou", p.name)
    return out


def _local_files(mod, attr: str) -> list:
    return [f for f in getattr(mod, attr, ()) if isinstance(f, str) and LOCAL_FILE_RE.match(f)]


def local_kinds() -> dict:
    """Tipo de trava -> módulo dono. Tipos do store não podem ser tomados."""
    return {k: n for n, m in local_modules().items() for k in getattr(m, "KINDS", ())
            if isinstance(k, str) and LOCAL_NAME_RE.match(k) and k not in store.KINDS}


def local_revs() -> dict:
    out = {}
    for n, m in local_modules().items():
        f = getattr(m, "REV_FILE", None)
        if isinstance(f, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}\.json", f):
            out[n] = cached_rev(store.data_dir() / f)
    return out


# Editor de Peças (pasta editor/): opcional, fica fora do instalador. Só estes arquivos saem da pasta.
EDITOR_FILES = ("/editor/editor.js", "/editor/editor.css", "/editor/sketch.js", "/editor/esboco.js", "/editor/esboco_bg.wasm")
# tipo fixo: o registro do Windows às vezes diz text/plain para .js, e módulo ES com nosniff exige tipo de script
STATIC_TYPES = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".wasm": "application/wasm"}


def editor_available() -> bool:
    return (ROOT / "editor" / "editor.js").is_file()


def _net_path() -> Path:
    return store.data_dir() / "rede.json"


def net_config() -> dict:
    """{"on": bool, "pin": "6 dígitos"}; cria com PIN aleatório na primeira leitura."""
    with NET_LOCK:
        try:
            cfg = json.loads(_net_path().read_text(encoding="utf-8"))
            if isinstance(cfg, dict) and isinstance(cfg.get("pin"), str) and cfg["pin"].isdigit() and len(cfg["pin"]) >= 6:
                return {"on": cfg.get("on") is True, "pin": cfg["pin"]}
        except (OSError, ValueError):
            pass
        cfg = {"on": False, "pin": "%06d" % secrets.randbelow(10**6)}
        _net_path().parent.mkdir(parents=True, exist_ok=True)
        store.atomic_write(_net_path(), json.dumps(cfg))
        return cfg


def net_save(on=None, new_pin: bool = False) -> dict:
    with NET_LOCK:
        cfg = net_config()
        if on is not None:
            cfg["on"] = bool(on)
        if new_pin:
            cfg["pin"] = "%06d" % secrets.randbelow(10**6)
            SESSIONS.clear()  # PIN novo derruba quem entrou com o antigo
            _sessions_write()
        store.atomic_write(_net_path(), json.dumps(cfg))
    return cfg


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _sessions_write() -> None:
    """Chamar dentro de NET_LOCK. Só o hash: quem lê o arquivo não consegue entrar com ele."""
    store.atomic_write(store.data_dir() / "sessoes.json", json.dumps(SESSIONS))


def sessions_load() -> None:
    """Sessões do PIN sobrevivem ao reinício do servidor; arquivo ruim = ninguém logado."""
    with NET_LOCK:
        try:
            raw = json.loads((store.data_dir() / "sessoes.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            SESSIONS.update({h: float(exp) for h, exp in raw.items() if isinstance(h, str) and re.fullmatch(r"[0-9a-f]{64}", h)
                             and isinstance(exp, (int, float)) and not isinstance(exp, bool) and exp > time.time()})


def lan_addresses() -> list:
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
    except OSError:
        return []
    return sorted({i[4][0] for i in infos if not i[4][0].startswith(("127.", "169.254."))})


def check_pin(ip: str, pin: str, now: float | None = None) -> str | None:
    """Token de sessão se o PIN confere; None se errado ou IP bloqueado (5 erros = 5 minutos parado)."""
    now = time.time() if now is None else now
    with NET_LOCK:
        real = net_config()["pin"]
        count, until = FAILS.get(ip, [0, 0.0])
        if until > now:
            return None
        if not hmac.compare_digest(pin.encode("utf-8"), real.encode("utf-8")):
            count += 1
            FAILS[ip] = [0, now + 300] if count >= 5 else [count, 0.0]
            return None
        FAILS.pop(ip, None)
        for tok in [t for t, exp in SESSIONS.items() if exp < now]:
            del SESSIONS[tok]
        if len(SESSIONS) >= 200:  # teto: descarta a sessão mais antiga
            del SESSIONS[min(SESSIONS, key=SESSIONS.get)]
        token = secrets.token_urlsafe(32)
        SESSIONS[_token_hash(token)] = now + SESSION_DAYS * 86400
        _sessions_write()
        return token


def session_ok(cookie_header: str | None) -> bool:
    for part in (cookie_header or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE and value:
            with NET_LOCK:
                exp = SESSIONS.get(_token_hash(value))
            return exp is not None and exp > time.time()
    return False


# Túnel da Cloudflare (cloudflared): chega de 127.0.0.1, mas é internet. O cabeçalho Cf-Connecting-Ip
# marca o pedido como remoto (PIN obrigatório); só domínios *.trycloudflare.com, que não apontam para cá.
DOC = re.compile(r"^/api/(project|product|plan|part)/([^/]+)(/delete)?$")   # arquivo de projeto ou de produto
TUNNEL_HOST = re.compile(r"^[a-z0-9-]+\.trycloudflare\.com$")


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


def _dwgconv(cmd: str, src: Path, dst: Path, *extra: str) -> None:
    tool = find_dwgconv()
    if not tool:
        raise RuntimeError("conversor DWG não encontrado")
    done = subprocess.run([tool, cmd, str(src), str(dst), *extra], capture_output=True, timeout=120)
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


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def end_headers(self):
        # A página muda entre versões: o navegador não deve reaproveitar uma cópia antiga.
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "same-origin")  # no-referrer faz o form de PIN mandar Origin: null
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
        self._fail(421, "Host não aceito.")
        return False

    def _tunnel(self) -> bool:
        return bool(self.headers.get("Cf-Connecting-Ip"))

    def _client_ip(self) -> str:
        return (self.headers.get("Cf-Connecting-Ip") or "").strip()[:64] if self._tunnel() else self.client_address[0]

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
        """Quem vem da rede precisa da sessão aberta com o PIN; sem ela, a página de entrada."""
        if not self._remote():
            return True
        if not NET_ON:
            self._fail(403, "Acesso pela rede desligado.")
            return False
        if session_ok(self.headers.get("Cookie")):
            return True
        if self.command == "GET" and self.path.split("?", 1)[0] in ("/", "/index.html"):
            self._login_page("")
        else:
            self._fail(401, "Entre com o PIN.")
        return False

    def _login_page(self, error: str) -> None:
        raw = (LOGIN_PAGE % ('<p class="e">%s</p>' % error if error else "")).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _static(self) -> bool:
        # só a página é servida; dados, código e .git ficam de fora
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self.path = "/index.html"
            return True
        if path in ("/app.js", "/etiquetas.js"):  # os scripts da página; nada mais sai da pasta
            return True
        if path in EDITOR_FILES and editor_available():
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
            raw = (local_dir() / name / fname).read_bytes()
        except OSError:
            return False
        self.send_response(200)
        self.send_header("Content-Type", STATIC_TYPES[Path(fname).suffix.lower()])
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(raw)
        return True

    def guess_type(self, path):
        return STATIC_TYPES.get(Path(path).suffix.lower()) or super().guess_type(path)

    def do_HEAD(self):
        if self._host_ok() and self._auth_ok() and self._static():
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
        if path == "/api/modules":
            local = [{"name": n, "page": ["/local/%s/%s" % (n, f) for f in _local_files(m, "PAGE") if f in _local_files(m, "STATIC")]}
                     for n, m in local_modules().items()]
            return self._json({"etiquetas": labels_available(), "editor": editor_available(), "local": local})
        if path.startswith("/api/local/"):
            return self._local_api("GET", path, b"")
        if path == "/api/rede":
            if self._remote():
                return self._fail(403, "Só no computador principal.")
            cfg = net_config()
            return self._json({"on": cfg["on"], "pin": cfg["pin"], "active": NET_ON,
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
        ctx = {"tab": self.headers.get("X-Tab"), "lease_owner": lease_owner}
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
        # o corpo é lido antes de qualquer recusa: fechar a conexão com dados por ler vira RST no Windows
        # e o cliente vê "conexão abortada" em vez da resposta
        data = self.rfile.read(length) if length else b""
        if not self._host_ok():
            return
        origin = self.headers.get("Origin")
        allowed = {"http://" + h for h in self._local()} | {"http://" + (self.headers.get("Host") or "")}
        if NET_ON and self._tunnel() and origin and TUNNEL_HOST.match(origin.partition("https://")[2]):
            allowed.add(origin)
        if origin is not None and origin not in allowed:
            return self._fail(403, "Origem não aceita.")  # outro site postando no servidor
        path = self.path.split("?", 1)[0]
        if path == "/api/login":
            if not (self._remote() and NET_ON):
                return self._fail(403, "Acesso pela rede desligado.")
            pin = (parse_qs(data.decode("utf-8", "replace")).get("pin") or [""])[0].strip()
            token = check_pin(self._client_ip(), pin)
            if token is None:
                return self._login_page("PIN errado. Depois de 5 erros, espere 5 minutos.")
            self.send_response(303)
            self.send_header("Location", "/")
            secure = "; Secure" if self._tunnel() else ""   # o túnel é https
            self.send_header("Set-Cookie", "%s=%s; Path=/; HttpOnly; SameSite=Strict; Max-Age=%d%s" % (COOKIE, token, SESSION_DAYS * 86400, secure))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if not self._auth_ok():
            return
        if path == "/api/rede":
            if self._remote():
                return self._fail(403, "Só no computador principal.")
            try:
                body = json.loads(data.decode("utf-8") or "{}")
                cfg = net_save(body["on"] if isinstance(body.get("on"), bool) else None, body.get("newpin") is True)
            except (ValueError, AttributeError, OSError) as exc:
                return self._fail(400, "Falha ao gravar: %s" % self._why(exc))
            return self._json({"on": cfg["on"], "pin": cfg["pin"], "active": NET_ON})
        if path == "/api/dwg":
            name = self.headers.get("X-Filename", "peca.dwg")
            try:
                raw = dwg_to_dxf(data, name).encode("utf-8")
                mime = "text/plain; charset=utf-8"
            except Exception as exc:
                self._fail(400, str(exc))
                return
        elif path == "/api/nest":
            try:
                raw = json.dumps(engine.nest_all(json.loads(data.decode("utf-8")), POOL, WORKERS)).encode("utf-8")
                mime = "application/json; charset=utf-8"
            except Exception as exc:
                self._fail(400, "Falha no encaixe: %s" % self._why(exc, motor=True))
                return
        elif path == "/api/nest/start":
            # encaixe como tarefa: a página acompanha a prévia por /api/nest/poll/<id>
            try:
                self._json({"id": engine.start(json.loads(data.decode("utf-8")), POOL, WORKERS).id})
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
            # heartbeat da trava + aviso de mudança; POST porque renova a trava (Origin e PIN conferidos acima)
            try:
                body = json.loads(data.decode("utf-8"))
                tab = body.get("tab")
                if not isinstance(tab, str) or not TAB_RE.match(tab):
                    raise ValueError("Aba inválida.")
                hold, watch = doc_key(body.get("hold")), doc_key(body.get("watch"))
            except (ValueError, AttributeError, UnicodeError) as exc:
                return self._fail(400, str(exc) or "Pedido inválido.")
            rev = cached_rev(store.data_dir() / "store.json")
            return self._json({"rev": rev or 0, "local": local_revs(), "hold": lease(tab, hold, body.get("take") is True, self._who()),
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
        if "/api/nest/poll/" in self.path:
            return  # consulta repetida a cada meio segundo: não polui o registro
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
    global POOL, NET_ON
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
    POOL =ProcessPoolExecutor(max_workers=WORKERS)
    print(f"Encaixe: {WORKERS} núcleos do processador em uso.")
    print(f"Aberto em http://{HOST}:{PORT}")
    if NET_ON:
        print("Acesso pela rede ligado (com PIN): " + ", ".join("http://%s:%d" % (a, PORT) for a in lan_addresses()))
    print("Motor de encaixe: compilado (Rust)." if engine.find_motor() else "Motor de encaixe: Python (o compilado não foi encontrado).")
    print("DWG: conversor próprio" + (" + ODA como reserva." if find_oda() else ".") if find_dwgconv()
          else ("DWG: ODA File Converter." if find_oda() else "DWG: nenhum conversor encontrado. DXF e SVG seguem normais."))
    server.serve_forever()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
