"""Backup criptografado dos dados em pasta escolhida (pen drive, rede) e restauração.

Arquivo `.cfbak` = b"CFBK1" + sal(16) + nonce(12) + AES-GCM(zip), chave = scrypt(senha, sal).
O cabeçalho inteiro entra como dado associado do GCM: trocar qualquer byte invalida o arquivo.
O zip leva os `*.json` e `*.jsonl` do topo de `data/` (o mesmo conjunto de `store.snapshot()`),
menos `backup.json`: a senha guardada ali só abre nesta máquina e restaurar não deve mudar o destino.
Leva também os anexos das Demandas (`data/demandas-anexos/<id>.jpg|png|pdf`) sob `demandas-anexos/`;
backup antigo, sem eles, restaura igual (e deixa a pasta de anexos vazia, como faz com os .json que não tem).
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import shutil
import sys
import time
import zipfile
from hashlib import scrypt
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import store

MAGIC = b"CFBK1"
SALT_LEN = 16
NONCE_LEN = 12
HEADER_LEN = len(MAGIC) + SALT_LEN + NONCE_LEN
# scrypt: 128 * r * n = 32 MB de memória, ~0,1-0,3 s por tentativa num PC comum
SCRYPT_N = 2 ** 15
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_MAXMEM = 64 * 1024 * 1024
MAX_BYTES = 512 * 1024 * 1024  # teto do .cfbak e da soma descompactada (zip-bomb)
MAX_ENTRIES = 10000
CONFIG = "backup.json"
NAME_RE = re.compile(r"^(?!(?:CON|PRN|AUX|NUL|COM\d|LPT\d)\.)[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}\.(json|jsonl)$", re.I)  # CON.json etc. são dispositivos no Windows
ANEXOS = "demandas-anexos"
ANEXO_RE = re.compile(r"^a[0-9a-f]{16}\.(jpg|png|pdf)$")   # o mesmo nome fechado de local/demandas/demandas_store.py
MAGICO = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n", "pdf": b"%PDF-"}
FILE_RE = re.compile(r"^cutflow-(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})(\d{2})\.cfbak$")
DEFAULTS = {"auto": False, "intervalo_h": 24, "manter": 14, "destino": "", "senha": ""}
BAD = "Senha errada ou arquivo danificado."


def _check_senha(senha) -> None:
    if not isinstance(senha, str) or not senha:
        raise ValueError("Informe a senha do backup.")


def _key(senha: str, salt: bytes) -> bytes:
    _check_senha(senha)
    return scrypt(senha.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                  maxmem=SCRYPT_MAXMEM, dklen=32)


def _encrypt(data: bytes, senha: str) -> bytes:
    salt, nonce = os.urandom(SALT_LEN), os.urandom(NONCE_LEN)
    header = MAGIC + salt + nonce
    return header + AESGCM(_key(senha, salt)).encrypt(nonce, data, header)


def _decrypt(blob: bytes, senha: str) -> bytes:
    _check_senha(senha)
    if len(blob) <= HEADER_LEN or blob[:len(MAGIC)] != MAGIC:
        raise ValueError("Não é um arquivo de backup do CutFlow.")
    header = blob[:HEADER_LEN]
    salt, nonce = header[len(MAGIC):len(MAGIC) + SALT_LEN], header[len(MAGIC) + SALT_LEN:]
    try:
        return AESGCM(_key(senha, salt)).decrypt(nonce, blob[HEADER_LEN:], header)
    except InvalidTag:
        raise ValueError(BAD) from None


def _data_files() -> list:
    return sorted(p for pattern in ("*.json", "*.jsonl") for p in store.data_dir().glob(pattern)
                  if p.is_file() and p.name != CONFIG and NAME_RE.match(p.name))


def _anexo_files() -> list:
    pasta = store.data_dir() / ANEXOS
    if not pasta.is_dir():
        return []
    return sorted(p for p in pasta.iterdir() if p.is_file() and ANEXO_RE.fullmatch(p.name))


def _anexo_ok(name: str, data: bytes) -> bool:
    """Nome `demandas-anexos/<id>.<ext>` (sem subpasta nem ..) e bytes iniciais do tipo da extensão."""
    pasta, _, arq = name.partition("/")
    m = ANEXO_RE.fullmatch(arq) if pasta == ANEXOS else None
    return m is not None and data.startswith(MAGICO[m.group(1)])


def criar(destino: Path, senha: str) -> Path:
    """Grava `cutflow-AAAA-MM-DD-HHMMSS.cfbak` em `destino` e devolve o caminho."""
    _check_senha(senha)  # recusa senha vazia antes de ler qualquer coisa
    with store.LOCK:  # cópia consistente: nenhuma gravação no meio da leitura
        files = {p.name: p.read_bytes() for p in _data_files()}
        # anexo nunca é reescrito (nome inédito a cada envio): ler sem o LOCK das Demandas não pega meio arquivo
        files.update({"%s/%s" % (ANEXOS, p.name): p.read_bytes() for p in _anexo_files()})
    if sum(len(b) for b in files.values()) > MAX_BYTES:   # restaurar recusaria: melhor falhar já, com aviso
        raise ValueError("Dados grandes demais para um backup (mais de %d MB)." % (MAX_BYTES // 2**20))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    out = destino / time.strftime("cutflow-%Y-%m-%d-%H%M%S.cfbak")
    store._write_file(out, _encrypt(buf.getvalue(), senha))  # .tmp + os.replace
    return out


def listar(destino: Path) -> list:
    """[{arquivo, data, bytes}] dos backups em `destino`, o mais novo primeiro."""
    destino = Path(destino)
    if not destino.is_dir():
        return []
    out = []
    for p in destino.iterdir():
        m = FILE_RE.match(p.name)
        if m and p.is_file():
            y, mo, d, h, mi, s = m.groups()
            out.append({"arquivo": p.name, "data": "%s-%s-%sT%s:%s:%s" % (y, mo, d, h, mi, s),
                        "bytes": p.stat().st_size})
    return sorted(out, key=lambda b: b["arquivo"], reverse=True)


def podar(destino: Path, manter: int) -> list:
    """Apaga os backups além dos `manter` mais novos; só toca em nomes do padrão. Devolve os apagados."""
    if manter < 1:
        raise ValueError("Manter pelo menos 1 backup.")
    gone = []
    for b in listar(destino)[manter:]:
        (Path(destino) / b["arquivo"]).unlink()
        gone.append(b["arquivo"])
    return gone


def _read_backup(arquivo: Path, senha: str) -> dict:
    """Descriptografa e valida tudo; devolve {nome: texto}, anexo como {"demandas-anexos/<arq>": bytes}.
    Nada em data/ é tocado aqui."""
    arquivo = Path(arquivo)
    if arquivo.stat().st_size > MAX_BYTES + HEADER_LEN + 16:
        raise ValueError("Arquivo de backup grande demais.")
    raw = _decrypt(arquivo.read_bytes(), senha)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            infos = zf.infolist()
            if not infos:
                raise ValueError("Backup vazio.")
            if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) > MAX_BYTES:
                raise ValueError("Backup grande demais.")
            out = {}
            for info in infos:
                name = info.filename
                if name.startswith(ANEXOS + "/") and name not in out:
                    data = zf.read(info)   # o tamanho lido é limitado por file_size
                    if not _anexo_ok(name, data):
                        raise ValueError("Backup com anexo inválido: %r" % name[:80])
                    out[name] = data
                    continue
                if not NAME_RE.match(name) or name in out:
                    raise ValueError("Backup com nome de arquivo inválido: %r" % name[:80])
                text = zf.read(info).decode("utf-8")  # o tamanho lido é limitado por file_size
                if name.endswith(".json"):
                    json.loads(text)
                out[name] = text
    except (zipfile.BadZipFile, UnicodeDecodeError, json.JSONDecodeError, EOFError) as exc:
        raise ValueError("Backup com conteúdo inválido: %s" % type(exc).__name__) from None
    out.pop(CONFIG, None)  # a configuração da máquina atual fica
    return out


def restaurar(arquivo: Path, senha: str) -> Path:
    """Troca os dados pelos do backup; os atuais vão para backups/antes-restaurar-<hora>/ (devolvida)."""
    files = _read_backup(arquivo, senha)
    with store.LOCK:
        root = store.data_dir()
        stamp = time.strftime("antes-restaurar-%Y-%m-%d-%H%M%S")
        antes, n = root / "backups" / stamp, 1
        while antes.exists():  # dois restauros no mesmo segundo
            n += 1
            antes = root / "backups" / ("%s-%d" % (stamp, n))
        antes.mkdir(parents=True)
        anexos = root / ANEXOS
        if anexos.exists():   # a pasta inteira e antes dos .json: se o Windows segurar um anexo, nada mudou ainda
            store._replace(anexos, antes / ANEXOS)
        for p in _data_files():
            for f in (p, p.with_name(p.name + ".bak")):
                if f.exists():
                    store._replace(f, antes / f.name)
        try:
            for name, text in files.items():
                if isinstance(text, bytes):   # anexo
                    anexos.mkdir(exist_ok=True)
                    store._write_file(root / name, text)
                else:
                    store.atomic_write(root / name, text)
        except BaseException:   # falhou no meio: tira o que entrou e devolve o que estava em `antes`
            shutil.rmtree(anexos, ignore_errors=True)
            for p in _data_files():
                for f in (p, p.with_name(p.name + ".bak")):
                    if f.exists():
                        f.unlink()
            for f in antes.iterdir():
                store._replace(f, root / f.name)
            raise
    return antes


# --- senha do backup automático -------------------------------------------------------------

if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _UI_FORBIDDEN = 0x1

    def _dpapi(data: bytes, protect: bool) -> bytes:
        src = ctypes.create_string_buffer(data, len(data))
        blob_in = _Blob(len(data), ctypes.cast(src, ctypes.POINTER(ctypes.c_char)))
        blob_out = _Blob()
        fn = _crypt32.CryptProtectData if protect else _crypt32.CryptUnprotectData
        if not fn(ctypes.byref(blob_in), None, None, None, None, _UI_FORBIDDEN, ctypes.byref(blob_out)):
            raise ValueError("Não foi possível ler a senha guardada do backup; informe-a de novo.")
        try:
            return ctypes.string_at(blob_out.pbData, blob_out.cbData)
        finally:
            _kernel32.LocalFree(ctypes.cast(blob_out.pbData, ctypes.c_void_p))


def guardar_senha(senha: str) -> str:
    """Token para `backup.json`: DPAPI do usuário do Windows (só abre nesta conta/máquina)."""
    _check_senha(senha)
    data = senha.encode("utf-8")
    if sys.platform == "win32":
        return "dpapi:" + base64.b64encode(_dpapi(data, True)).decode("ascii")
    # shortcut: fora do Windows só codifica em base64, NÃO protege; existe para a CI (ubuntu) testar. Usar keyring/libsecret se o app rodar fora do Windows.
    return "b64:" + base64.b64encode(data).decode("ascii")


def ler_senha(token: str) -> str:
    try:
        kind, b64 = token.split(":", 1)
        blob = base64.b64decode(b64, validate=True)
        if kind == "dpapi" and sys.platform == "win32":
            return _dpapi(blob, False).decode("utf-8")
        if kind == "b64" and sys.platform != "win32":
            return blob.decode("utf-8")
    except (AttributeError, ValueError, UnicodeDecodeError):
        pass
    raise ValueError("Não foi possível ler a senha guardada do backup; informe-a de novo.")


# --- configuração (data/backup.json) --------------------------------------------------------

def _config_path() -> Path:
    return store.data_dir() / CONFIG


def ler_config() -> dict:
    with store.LOCK:
        raw = store._read_safe(_config_path()) or {}
    try:
        return _clean(raw)
    except ValueError:  # arquivo editado à mão com valor ruim: volta ao padrão (automático desligado)
        return dict(DEFAULTS)


def _clean(cfg: dict) -> dict:
    if not isinstance(cfg, dict):
        raise ValueError("Configuração de backup inválida.")
    c = {**DEFAULTS, **{k: cfg[k] for k in DEFAULTS if k in cfg}}  # só as chaves conhecidas
    if not isinstance(c["auto"], bool):
        raise ValueError("Backup automático: use verdadeiro ou falso.")
    h = c["intervalo_h"]
    if isinstance(h, bool) or not isinstance(h, (int, float)) or not math.isfinite(h) or not 1 <= h <= 720:
        raise ValueError("Intervalo do backup: de 1 a 720 horas.")
    m = c["manter"]
    if isinstance(m, bool) or not isinstance(m, int) or not 1 <= m <= 365:
        raise ValueError("Backups a manter: de 1 a 365.")
    if not isinstance(c["destino"], str) or not isinstance(c["senha"], str):
        raise ValueError("Configuração de backup inválida.")
    if c["auto"]:
        if not c["destino"].strip() or not Path(c["destino"]).is_absolute():
            raise ValueError("Escolha a pasta de destino do backup (caminho completo).")
        if not c["senha"]:
            raise ValueError("Informe a senha do backup automático.")
    return c


def gravar_config(cfg: dict) -> dict:
    """Valida e grava; `senha` é o token de `guardar_senha` (ou ""). Devolve a visão pública."""
    c = _clean(cfg)
    with store.LOCK:
        store.atomic_write(_config_path(), json.dumps(c, ensure_ascii=False))
    return config_publica()


def config_publica() -> dict:
    """Configuração sem o token da senha: pode ir para a página."""
    c = ler_config()
    tem = bool(c.pop("senha"))
    return {**c, "tem_senha": tem}
