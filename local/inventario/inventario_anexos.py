"""Arquivos do Inventário (fotos e documentos) em data/inventario-anexos/<id>.<ext>. Entram no backup (backup.py).

O nome é sempre sorteado aqui; o nome que a pessoa deu fica só no cadastro. Quem chama segura o store.LOCK.
"""

from __future__ import annotations

import base64
import binascii
import re
import secrets
from pathlib import Path

import store
from inventario_calc import ApiError

PASTA = "inventario-anexos"
FOTO_MAX = 5 * 1024 * 1024
DOC_MAX = 10 * 1024 * 1024
COTA = 150 * 1024 * 1024   # soma de tudo: o backup aceita no máximo 512 MB e as Demandas usam até 300 MB
POR_ITEM = 5               # de cada lista (fotos e documentos)
AID_RE = re.compile(r"a[0-9a-f]{16}")
MAGICO = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n", "pdf": b"%PDF-"}


def pasta() -> Path:
    return store.data_dir() / PASTA


def decodificar(v, classe: str) -> tuple:
    """(bytes, extensão) de um base64 vindo da tela; o tamanho é conferido pelo texto antes de decodificar."""
    maximo = FOTO_MAX if classe == "foto" else DOC_MAX
    grande = ApiError(413, "Arquivo maior que %d MB." % (maximo // 2**20))
    if not isinstance(v, str) or not v:
        raise ApiError(400, "Arquivo inválido.")
    if len(v) > (maximo + 2) // 3 * 4:
        raise grande
    try:
        dados = base64.b64decode(v, validate=True)
    except (binascii.Error, ValueError):
        raise ApiError(400, "Arquivo inválido.") from None
    if len(dados) > maximo:
        raise grande
    tipo = next((ext for ext, ini in MAGICO.items() if dados.startswith(ini)), None)
    if tipo is None or (classe == "foto" and tipo == "pdf"):
        raise ApiError(400, "Envie uma foto JPG ou PNG." if classe == "foto" else "Envie PDF, JPG ou PNG.")
    return dados, tipo


def salvar(dados: bytes, tipo: str) -> str:
    destino = pasta()
    destino.mkdir(parents=True, exist_ok=True)
    if sum(p.stat().st_size for p in destino.iterdir() if p.is_file()) + len(dados) > COTA:
        raise ApiError(413, "O espaço para fotos e documentos acabou (%d MB)." % (COTA // 2**20))
    aid = "a" + secrets.token_hex(8)
    store._write_file(destino / ("%s.%s" % (aid, tipo)), dados)
    return aid


def ler(aid: str, tipo: str) -> bytes:
    try:
        return (pasta() / _nome(aid, tipo)).read_bytes()
    except FileNotFoundError:
        raise ApiError(404, "Arquivo não encontrado.") from None


def apagar(aid: str, tipo: str) -> None:
    (pasta() / _nome(aid, tipo)).unlink(missing_ok=True)


def _nome(aid, tipo) -> str:
    # o cadastro pode ter sido editado à mão ou restaurado: nunca montar caminho com texto sem conferir
    if not (isinstance(aid, str) and AID_RE.fullmatch(aid) and tipo in MAGICO):
        raise ApiError(404, "Arquivo não encontrado.")
    return "%s.%s" % (aid, tipo)
