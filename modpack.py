"""Pacote de módulo personalizado (.cfmod) e a pasta instalada dele.

.cfmod = zip com os arquivos do módulo (sem subpastas) + manifest.json + manifest.sig.
manifest.json: {"name", "version", "min_app", "files": {nome: sha256 hex}}; manifest.sig é a
assinatura Ed25519 dos bytes exatos do manifest.json (assinatura.py).
Instalado: <modulos>/<nome>/ com os mesmos arquivos e o manifest + sig ao lado, conferidos de novo
a cada carga (verificar_instalado) para um arquivo trocado depois da instalação ser recusado.
Ordem da conferência: assinatura -> nomes -> conjunto de arquivos -> hashes. Qualquer falha recusa tudo.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import zipfile
from pathlib import Path

import assinatura

MANIFEST = "manifest.json"
SIG = "manifest.sig"
NAME_RE = re.compile(r"^[a-z0-9_-]{1,40}$")   # igual ao LOCAL_NAME_RE do server.py
FILE_RE = re.compile(r"^[A-Za-z0-9_-]{1,60}\.(py|js|css|json|woff2)$")   # sem "/", "\\", ".." nem ":" (zip slip)
HASH_RE = re.compile(r"^[0-9a-f]{64}$")
RESERVADOS = {"pendentes", "removidos"}   # subpastas de <modulos>, não podem virar nome de módulo
WIN_DEV = {"CON", "PRN", "AUX", "NUL", *("COM%d" % i for i in range(10)), *("LPT%d" % i for i in range(10))}
MAX_ARQUIVO = 5 * 1024 * 1024    # o maior arquivo do orçamento tem ~60 KB; folga sem abrir zip bomb
MAX_TOTAL = 20 * 1024 * 1024
MAX_ARQUIVOS = 200
MAX_MANIFEST = 64 * 1024


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _nome_ok(nome) -> bool:
    return (isinstance(nome, str) and bool(FILE_RE.match(nome)) and nome != MANIFEST
            and nome.split(".")[0].upper() not in WIN_DEV)


def _manifest(raw: bytes, sig: bytes) -> dict:
    """Confere a assinatura antes de interpretar qualquer coisa do manifest."""
    if len(raw) > MAX_MANIFEST or not assinatura.verificar(raw, sig):
        raise ValueError("Assinatura do pacote inválida.")
    try:
        m = json.loads(raw.decode("utf-8"))
    except ValueError:
        raise ValueError("manifest.json ilegível.") from None
    if not isinstance(m, dict) or not isinstance(m.get("files"), dict):
        raise ValueError("manifest.json sem a lista de arquivos.")
    nome = m.get("name")
    if not isinstance(nome, str) or not NAME_RE.match(nome) or nome in RESERVADOS or nome.upper() in WIN_DEV:
        raise ValueError("Nome de módulo inválido no pacote.")
    if not isinstance(m.get("version"), str) or not isinstance(m.get("min_app"), str):
        raise ValueError("Versão inválida no manifest.json.")
    files = m["files"]
    if not 0 < len(files) <= MAX_ARQUIVOS or "api.py" not in files:
        raise ValueError("Pacote sem api.py ou com arquivos demais.")
    for f, h in files.items():
        if not _nome_ok(f) or not isinstance(h, str) or not HASH_RE.match(h):
            raise ValueError("Arquivo não permitido no pacote: %r" % f)
    if len({f.lower() for f in files}) != len(files):   # Windows não diferencia maiúsculas
        raise ValueError("Nomes de arquivo repetidos no pacote.")
    return m


def _conferir(files: dict, conteudo: dict) -> None:
    if set(conteudo) != set(files):
        extra = sorted(set(conteudo) - set(files))
        raise ValueError("Arquivo fora do manifest: %s" % extra[0] if extra else "Arquivo do manifest faltando no pacote.")
    for f, h in files.items():
        if _sha(conteudo[f]) != h:
            raise ValueError("Arquivo adulterado: %s" % f)


def _ler_pacote(caminho: Path) -> tuple:
    """(manifest, bytes do manifest, sig, {nome: bytes}) já conferidos."""
    try:
        with zipfile.ZipFile(caminho) as z:
            infos = z.infolist()
            nomes = [i.filename for i in infos]
            if len(nomes) != len(set(nomes)) or len(infos) > MAX_ARQUIVOS + 2:
                raise ValueError("Pacote com entradas repetidas ou demais.")
            if MANIFEST not in nomes or SIG not in nomes:
                raise ValueError("Pacote sem manifest.json/manifest.sig.")
            # tamanho declarado antes de descompactar; o zipfile não lê além dele (e confere o CRC)
            if any(i.file_size > MAX_ARQUIVO for i in infos) or sum(i.file_size for i in infos) > MAX_TOTAL:
                raise ValueError("Pacote grande demais.")
            raw, sig = z.read(MANIFEST), z.read(SIG)
            m = _manifest(raw, sig)
            outros = [n for n in nomes if n not in (MANIFEST, SIG)]
            bad = [n for n in outros if n not in m["files"]]
            if bad:
                raise ValueError("Arquivo fora do manifest: %r" % bad[0])
            conteudo = {n: z.read(n) for n in outros}
    except (zipfile.BadZipFile, zipfile.LargeZipFile, RuntimeError, NotImplementedError, EOFError, OSError) as e:
        raise ValueError("Pacote ilegível: %s" % e) from None
    _conferir(m["files"], conteudo)
    return m, raw, sig, conteudo


def verificar_pacote(caminho) -> dict:
    """Devolve o manifest de um .cfmod válido; ValueError com o motivo se não for."""
    return _ler_pacote(Path(caminho))[0]


def _conferir_pasta(pasta: Path, nome: str) -> dict:
    try:
        m = _manifest((pasta / MANIFEST).read_bytes(), (pasta / SIG).read_bytes())
        if m["name"] != nome:
            raise ValueError("Pasta %s tem o manifest de outro módulo." % nome)
        conteudo = {}
        for p in pasta.iterdir():
            if p.name in (MANIFEST, SIG):
                continue
            # __pycache__ também recusa: um .pyc trocado rodaria no lugar do .py conferido
            if not p.is_file() or p.name not in m["files"]:
                raise ValueError("Arquivo fora do manifest: %s" % p.name)
            if p.stat().st_size > MAX_ARQUIVO:
                raise ValueError("Arquivo grande demais: %s" % p.name)
            conteudo[p.name] = p.read_bytes()
    except OSError as e:
        raise ValueError("Módulo %s ilegível: %s" % (nome, e)) from None
    _conferir(m["files"], conteudo)
    return m


def verificar_instalado(pasta) -> dict:
    """Confere a pasta instalada contra o manifest assinado dela. ValueError se algo mudou."""
    pasta = Path(pasta)
    return _conferir_pasta(pasta, pasta.name)


def versao(v):
    """Versão "1.2.10" -> (1, 2, 10); None se não for só números com ponto."""
    return tuple(int(x) for x in v.split(".")) if isinstance(v, str) and re.fullmatch(r"\d{1,9}(\.\d{1,9})*", v) else None


def instalar(caminho, destino_modulos) -> str:
    """Confere o pacote, extrai em <nome>.tmp e troca pela pasta atual. Devolve o nome do módulo."""
    m, raw, sig, conteudo = _ler_pacote(Path(caminho))
    nome = m["name"]
    destino = Path(destino_modulos)
    final, tmp, velho = destino / nome, destino / (nome + ".tmp"), destino / (nome + ".old")
    nova = versao(m["version"])
    if nova is None:
        raise ValueError("Versão inválida no pacote: %s" % m["version"][:20])
    try:
        atual = verificar_instalado(final) if (final / MANIFEST).is_file() else None
    except ValueError:   # pasta adulterada não conta: reinstalar conserta
        atual = None
    if atual and (versao(atual["version"]) or ()) > nova:   # pacote assinado antigo não volta por cima do novo
        raise ValueError("O pacote traz a versão %s, mais antiga que a instalada (%s)." % (m["version"], atual["version"]))
    destino.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir()
    try:
        for f, b in {**conteudo, MANIFEST: raw, SIG: sig}.items():
            (tmp / f).write_bytes(b)
        _conferir_pasta(tmp, nome)
        shutil.rmtree(velho, ignore_errors=True)
        if final.exists():
            os.replace(final, velho)
        try:
            os.replace(tmp, final)
        except OSError:
            if velho.exists() and not final.exists():   # devolve a versão anterior
                os.replace(velho, final)
            raise
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    shutil.rmtree(velho, ignore_errors=True)
    return nome


def processar_pendentes(destino_modulos) -> list:
    """Instala <modulos>/pendentes/*.cfmod. Os recusados vão para pendentes/recusados/; nunca levanta."""
    pend = Path(destino_modulos) / "pendentes"
    out = []
    try:
        arquivos = sorted(p for p in pend.iterdir() if p.is_file() and p.suffix.lower() == ".cfmod")
    except OSError:
        return out
    for p in arquivos:
        try:
            out.append({"arquivo": p.name, "ok": True, "nome": instalar(p, destino_modulos)})
            p.unlink()
        except Exception as e:   # um pacote ruim não pode impedir os outros nem a partida
            out.append({"arquivo": p.name, "ok": False, "erro": str(e)})
            try:
                (pend / "recusados").mkdir(exist_ok=True)
                os.replace(p, pend / "recusados" / p.name)
            except OSError:
                pass
    return out


def empacotar(pasta, chave_privada: bytes, versao: str, saida, min_app: str = "0") -> dict:
    """Monta e assina o .cfmod de uma pasta de módulo. Fica de fora: testes, o contrato.json (documento que só os
    testes leem), .bak, subpastas e tudo que não for .py/.js/.css/.json/.woff2 (usado só pela ferramenta do emissor
    e pelos testes)."""
    pasta = Path(pasta)
    files = {}
    conteudo = {}
    for p in sorted(pasta.iterdir()):
        teste = (p.name.startswith("test_") and p.suffix == ".py") or p.name == "contrato.json"
        if p.is_file() and _nome_ok(p.name) and not teste:
            conteudo[p.name] = p.read_bytes()
            files[p.name] = _sha(conteudo[p.name])
    if not NAME_RE.match(pasta.name) or pasta.name in RESERVADOS or "api.py" not in files:
        raise ValueError("Pasta %s não é um módulo válido (nome ou api.py)." % pasta.name)
    m = {"name": pasta.name, "version": versao, "min_app": min_app, "files": files}
    raw = json.dumps(m, indent=1, sort_keys=True).encode("utf-8")
    sig = assinatura.assinar(raw, chave_privada)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(MANIFEST, raw)
        z.writestr(SIG, sig)
        for f, b in conteudo.items():
            z.writestr(f, b)
    Path(saida).write_bytes(buf.getvalue())
    return m
