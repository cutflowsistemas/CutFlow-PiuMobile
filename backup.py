"""Backup criptografado dos dados em pasta escolhida (pen drive, rede) e restauração.

Arquivo `.cfbak` = b"CFBK1" + sal(16) + nonce(12) + AES-GCM(zip), chave = scrypt(senha, sal).
O cabeçalho inteiro entra como dado associado do GCM: trocar qualquer byte invalida o arquivo.
O zip leva os `*.json` e `*.jsonl` do topo de `data/` (o mesmo conjunto de `store.snapshot()`),
menos `backup.json`: a senha guardada ali só abre nesta máquina e restaurar não deve mudar o destino.
Leva também os anexos das Demandas (`data/demandas-anexos/<id>.jpg|png|pdf`) sob `demandas-anexos/`;
backup antigo, sem eles, restaura igual (e deixa a pasta de anexos vazia, como faz com os .json que não tem).
As fotos e documentos do Inventário (`data/inventario-anexos/`) vão do mesmo jeito, sob `inventario-anexos/`.
O banco do módulo Fiscal (`data/fiscal.db`, SQLite em WAL) vai como `fiscal.db`: uma cópia consistente feita pela API
de backup do SQLite (o arquivo vivo nunca é copiado), conferida (cabeçalho e integrity_check) ao gravar e ao
restaurar. Ele tem teto de tamanho próprio (MAX_BANCO_BYTES), separado do dos demais arquivos (MAX_BYTES).
Banco danificado, ilegível ou acima do teto não impede o backup do resto: o arquivo sai como
`cutflow-...-sem-fiscal.cfbak`, leva a marca MARCA com o motivo, e `criar` devolve o aviso em `avisos`. Restaurar um
desses não toca no banco atual, e `podar` nunca apaga o último backup completo enquanto os mais novos saem sem o
Fiscal. Banco só ocupado (outro programa segurando) falha o backup inteiro: a próxima tentativa o leva.
Os demais arquivos acima do teto continuam recusando o backup. Backup antigo, sem o banco e sem a marca, restaura
levando o banco atual para a pasta `antes-restaurar-*`.
"""

from __future__ import annotations

import base64
import io
import json
import math
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import time
import zipfile
from contextlib import closing, suppress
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
MAX_BYTES = 512 * 1024 * 1024  # teto da soma descompactada dos arquivos do Piu Core, sem o banco (zip-bomb)
# Teto do fiscal.db. Backup e restauração são feitos inteiros na memória, com mais algumas cópias do zip comprimido
# (zip, cifra). Medido num banco de 164 MB que comprime muito bem: criar ~1,3x o banco, restaurar ~2,1x; um banco de
# 1 GB pede de 1,5 a mais de 2 GB livres. Somado a MAX_BYTES (1,5 GB) fica abaixo do máximo que o AES-GCM cifra de uma
# vez (2 GB), mesmo sem compressão. O .cfbak aceita a soma dos dois tetos.
MAX_BANCO_BYTES = 1024 * 1024 * 1024
MAX_ENTRIES = 10000
CONFIG = "backup.json"
NAME_RE = re.compile(r"^(?!(?:CON|PRN|AUX|NUL|COM\d|LPT\d)\.)[A-Za-z0-9_-][A-Za-z0-9_.-]{0,119}\.(json|jsonl)$", re.I)  # CON.json etc. são dispositivos no Windows
PASTAS_ANEXOS = ("demandas-anexos", "inventario-anexos")   # Demandas e Inventário
ANEXO_RE = re.compile(r"^a[0-9a-f]{16}\.(jpg|png|pdf)$")   # o mesmo nome fechado dos dois módulos
MAGICO = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n", "pdf": b"%PDF-"}
BANCO = "fiscal.db"
BANCO_ARQUIVOS = tuple(BANCO + sufixo for sufixo in ("", "-wal", "-shm", "-journal"))   # andam sempre juntos
SQLITE_MAGICO = b"SQLite format 3\x00"
ESPERA_BANCO = 1    # segundos que cada tentativa de cópia espera uma trava do banco
PRAZO_BANCO = 30    # segundos de banco ocupado até desistir da cópia (o store.LOCK fica preso nesse tempo)
SEM_FISCAL = "-sem-fiscal"              # no nome do .cfbak que saiu sem o banco: listar e podar sabem sem a senha
MARCA = "backup-sem-fiscal.json"        # dentro dele (vale mesmo renomeado); nunca vai para data/
FILE_RE = re.compile(r"^cutflow-(\d{4})-(\d{2})-(\d{2})-(\d{2})(\d{2})(\d{2})(%s)?\.cfbak$" % SEM_FISCAL)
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
        raise ValueError("Não é um arquivo de backup do Piu Core.")
    header = blob[:HEADER_LEN]
    salt, nonce = header[len(MAGIC):len(MAGIC) + SALT_LEN], header[len(MAGIC) + SALT_LEN:]
    try:
        return AESGCM(_key(senha, salt)).decrypt(nonce, blob[HEADER_LEN:], header)
    except InvalidTag:
        raise ValueError(BAD) from None


def _data_files() -> list:
    return sorted(p for pattern in ("*.json", "*.jsonl") for p in store.data_dir().glob(pattern)
                  if p.is_file() and p.name not in (CONFIG, MARCA) and NAME_RE.match(p.name))


def _anexo_files() -> list:
    pastas = (store.data_dir() / nome for nome in PASTAS_ANEXOS)
    return sorted(p for pasta in pastas if pasta.is_dir() for p in pasta.iterdir()
                  if p.is_file() and ANEXO_RE.fullmatch(p.name))


def _anexo_ok(name: str, data: bytes) -> bool:
    """Nome `<pasta de anexos>/<id>.<ext>` (sem subpasta nem ..) e bytes iniciais do tipo da extensão."""
    pasta, _, arq = name.partition("/")
    m = ANEXO_RE.fullmatch(arq) if pasta in PASTAS_ANEXOS else None
    return m is not None and data.startswith(MAGICO[m.group(1)])


def _banco_integro(arquivo: Path) -> bool:
    """Cabeçalho do SQLite e PRAGMA integrity_check. Só para cópias em pasta temporária, nunca o banco vivo."""
    with open(arquivo, "rb") as fh:
        if fh.read(len(SQLITE_MAGICO)) != SQLITE_MAGICO:
            return False
    try:
        with closing(sqlite3.connect(arquivo)) as con:
            return con.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    except sqlite3.Error:
        return False


def _banco_ok(data: bytes) -> bool:
    with tempfile.TemporaryDirectory(prefix="cutflow-banco-", ignore_cleanup_errors=True) as tmp:
        arquivo = Path(tmp) / BANCO
        arquivo.write_bytes(data)
        return _banco_integro(arquivo)


class BancoDeFora(ValueError):
    """O fiscal.db não pode entrar no backup (danificado, ilegível ou grande demais); o resto vai assim mesmo."""


def _banco_copia() -> bytes | None:
    """Bytes de uma cópia consistente do fiscal.db (inclui o que ainda está no -wal); None se não há banco."""
    origem = store.data_dir() / BANCO
    if not origem.is_file():
        return None
    limite = time.monotonic() + PRAZO_BANCO

    def prazo(status, _restantes, _total):
        if status in (5, 6) and time.monotonic() > limite:   # SQLITE_BUSY/LOCKED: sem isto tentaria para sempre
            raise TimeoutError

    with tempfile.TemporaryDirectory(prefix="cutflow-banco-", ignore_cleanup_errors=True) as tmp:
        copia = Path(tmp) / BANCO
        try:
            with closing(sqlite3.connect(origem, timeout=ESPERA_BANCO)) as vivo, closing(sqlite3.connect(copia)) as nova:
                vivo.backup(nova, progress=prazo)
        except TimeoutError:
            raise ValueError("O banco do módulo Fiscal está ocupado; tente o backup de novo.") from None
        except sqlite3.Error as exc:
            raise BancoDeFora("Não foi possível copiar o banco do módulo Fiscal (fiscal.db): %s. Ele ficou de fora"
                              " deste backup." % exc) from None
        if copia.stat().st_size > MAX_BANCO_BYTES:   # antes de conferir e de ler para a memória
            raise BancoDeFora("O banco do módulo Fiscal (fiscal.db) passa de %d MB e ficou de fora deste backup."
                              % (MAX_BANCO_BYTES // 2**20))
        if not _banco_integro(copia):   # restaurar recusaria o backup inteiro
            raise BancoDeFora("O banco do módulo Fiscal (fiscal.db) está danificado e ficou de fora deste backup.")
        return copia.read_bytes()


def criar(destino: Path, senha: str, avisos: list | None = None) -> Path:
    """Grava `cutflow-AAAA-MM-DD-HHMMSS.cfbak` em `destino` e devolve o caminho. Se o banco do Fiscal não puder ir, o
    nome leva SEM_FISCAL e o motivo entra em `avisos`."""
    _check_senha(senha)  # recusa senha vazia antes de ler qualquer coisa
    banco = motivo = None
    with store.LOCK:  # cópia consistente: nenhuma gravação no meio da leitura
        files = {p.name: p.read_bytes() for p in _data_files()}
        # anexo nunca é reescrito (nome inédito a cada envio): ler sem o LOCK das Demandas não pega meio arquivo
        files.update({"%s/%s" % (p.parent.name, p.name): p.read_bytes() for p in _anexo_files()})
        try:
            banco = _banco_copia()
        except BancoDeFora as exc:
            motivo = str(exc)
    if sum(len(b) for b in files.values()) > MAX_BYTES:   # restaurar recusaria: melhor falhar já, com aviso
        raise ValueError("Dados grandes demais para um backup (mais de %d MB)." % (MAX_BYTES // 2**20))
    if banco is not None:   # o tamanho dele já foi conferido na cópia
        files[BANCO] = banco
    if motivo is not None:
        files[MARCA] = json.dumps({"motivo": motivo}, ensure_ascii=False).encode("utf-8")
        if avisos is not None:
            avisos.append(motivo)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    out = destino / (time.strftime("cutflow-%Y-%m-%d-%H%M%S") + (SEM_FISCAL if motivo else "") + ".cfbak")
    store._write_file(out, _encrypt(buf.getvalue(), senha))  # .tmp + os.replace
    return out


def listar(destino: Path) -> list:
    """[{arquivo, data, bytes, sem_fiscal}] dos backups em `destino`, o mais novo primeiro."""
    destino = Path(destino)
    if not destino.is_dir():
        return []
    out = []
    for p in destino.iterdir():
        m = FILE_RE.match(p.name)
        if m and p.is_file():
            y, mo, d, h, mi, s, sem = m.groups()
            out.append({"arquivo": p.name, "data": "%s-%s-%sT%s:%s:%s" % (y, mo, d, h, mi, s),
                        "bytes": p.stat().st_size, "sem_fiscal": sem is not None})
    return sorted(out, key=lambda b: b["arquivo"], reverse=True)


def podar(destino: Path, manter: int) -> list:
    """Apaga os backups além dos `manter` mais novos; só toca em nomes do padrão. O completo mais novo nunca sai:
    enquanto o Fiscal estiver de fora dos seguintes, é a única cópia dele. Devolve os apagados."""
    if manter < 1:
        raise ValueError("Manter pelo menos 1 backup.")
    todos = listar(destino)
    completo = next((b["arquivo"] for b in todos if not b["sem_fiscal"]), None)
    gone = []
    for b in todos[manter:]:
        if b["arquivo"] == completo:
            continue
        (Path(destino) / b["arquivo"]).unlink()
        gone.append(b["arquivo"])
    return gone


def _read_backup(arquivo: Path, senha: str) -> dict:
    """Descriptografa e valida tudo; devolve {nome: texto}; anexo ("<pasta>/<arq>") e "fiscal.db" em bytes.
    Nada em data/ é tocado aqui."""
    arquivo = Path(arquivo)
    if arquivo.stat().st_size > MAX_BYTES + MAX_BANCO_BYTES + HEADER_LEN + 16:
        raise ValueError("Arquivo de backup grande demais.")
    raw = _decrypt(arquivo.read_bytes(), senha)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            infos = zf.infolist()
            if not infos:
                raise ValueError("Backup vazio.")
            banco = sum(i.file_size for i in infos if i.filename == BANCO)
            if len(infos) > MAX_ENTRIES or sum(i.file_size for i in infos) - banco > MAX_BYTES:
                raise ValueError("Backup grande demais.")
            if banco > MAX_BANCO_BYTES:
                raise ValueError("O banco do módulo Fiscal (fiscal.db) no backup passa de %d MB."
                                 % (MAX_BANCO_BYTES // 2**20))
            out = {}
            for info in infos:
                name = info.filename
                if name.startswith(tuple(p + "/" for p in PASTAS_ANEXOS)) and name not in out:
                    data = zf.read(info)   # o tamanho lido é limitado por file_size
                    if not _anexo_ok(name, data):
                        raise ValueError("Backup com anexo inválido: %r" % name[:80])
                    out[name] = data
                    continue
                if name == BANCO and name not in out:
                    data = zf.read(info)
                    if not _banco_ok(data):
                        raise ValueError("Backup com o banco do módulo Fiscal inválido.")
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


def _devolver(antes: Path, root: Path) -> None:
    """Volta para data/ o que foi guardado em `antes`. O banco vem primeiro e em ordem: se um arquivo dele estiver
    preso, os seguintes ficam em `antes` junto dele (um -wal ao lado de outro banco o estragaria); o resto volta."""
    for nome in BANCO_ARQUIVOS:
        if (antes / nome).exists():
            try:
                store._replace(antes / nome, root / nome)
            except OSError:
                break
    for f in list(antes.iterdir()):
        if f.name not in BANCO_ARQUIVOS:
            store._replace(f, root / f.name)


def restaurar(arquivo: Path, senha: str) -> Path:
    """Troca os dados pelos do backup; os atuais vão para backups/antes-restaurar-<hora>/ (devolvida)."""
    files = _read_backup(arquivo, senha)
    # backup que saiu sem o Fiscal não fala dele: o banco atual (bom ou não) fica onde está
    sem_fiscal = files.pop(MARCA, None) is not None and BANCO not in files
    do_banco = () if sem_fiscal else BANCO_ARQUIVOS
    with store.LOCK:
        root = store.data_dir()
        stamp = time.strftime("antes-restaurar-%Y-%m-%d-%H%M%S")
        antes, n = root / "backups" / stamp, 1
        while antes.exists():  # dois restauros no mesmo segundo
            n += 1
            antes = root / "backups" / ("%s-%d" % (stamp, n))
        antes.mkdir(parents=True)
        try:
            # o banco, as pastas de anexos inteiras e os .json, nesta ordem: se o Windows segurar algo, tudo volta
            for nome in do_banco:
                if (root / nome).exists():
                    store._replace(root / nome, antes / nome)
            for nome in PASTAS_ANEXOS:
                if (root / nome).exists():
                    store._replace(root / nome, antes / nome)
            for p in _data_files():
                for f in (p, p.with_name(p.name + ".bak")):
                    if f.exists():
                        store._replace(f, antes / f.name)
        except BaseException:
            _devolver(antes, root)
            raise
        try:
            for name, text in files.items():
                if name == BANCO:
                    store._write_file(root / name, text)
                elif isinstance(text, bytes):   # anexo
                    (root / name).parent.mkdir(exist_ok=True)
                    store._write_file(root / name, text)
                else:
                    store.atomic_write(root / name, text)
        except BaseException:   # falhou no meio: tira o que entrou e devolve o que estava em `antes`
            for nome in PASTAS_ANEXOS:
                shutil.rmtree(root / nome, ignore_errors=True)
            for nome in do_banco:   # o que não saiu do lugar não pode ser apagado
                with suppress(OSError):   # banco preso não pode impedir a volta dos .json
                    (root / nome).unlink(missing_ok=True)
            for p in _data_files():
                for f in (p, p.with_name(p.name + ".bak")):
                    if f.exists():
                        f.unlink()
            _devolver(antes, root)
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
