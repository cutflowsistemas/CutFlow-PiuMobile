"""Extrai os .xml de um ZIP em memória (services/ingest/zip.ts), com limites contra "zip bomb": número de entradas,
tamanho por XML, taxa de compressão e total descompactado. Os bytes são contados na descompactação de verdade, não só no
cabeçalho (que pode mentir): por isso a descompactação é feita aqui, em blocos, e não pelo ZipFile.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib

from fiscal_db import ApiError

MAX_XML_BYTES = 5 * 1024 * 1024
MAX_ZIP_ENTRIES = 5000                      # entradas no índice do ZIP (inclusive pastas e outros tipos)
MAX_ZIP_XMLS = 3000
MAX_ZIP_TOTAL_BYTES = 150 * 1024 * 1024     # descompactado
MAX_ZIP_RATIO = 200                         # tamanho descompactado / compactado por entrada
MAX_INDEX_BYTES = 4 * 1024 * 1024           # índice maior que isto nem é lido (5000 entradas ocupam bem menos)
_BLOCO = 64 * 1024

INVALIDO = "ZIP inválido ou corrompido."
MUITAS_ENTRADAS = "O ZIP tem %d arquivos; o limite é %d. Divida em partes menores."
MUITOS_XMLS = "O ZIP tem mais de %d XMLs. Divida em partes menores."
XML_GRANDE = "%s é grande demais para um XML fiscal."
SUSPEITO = "%s tem compressão suspeita (possível zip bomb)."
PASSA_DO_LIMITE = "O conteúdo do ZIP passa do limite de tamanho."
CIFRA_FORTE = "strong encryption is not supported"   # texto do yauzl

_ABSOLUTO = re.compile(r"/|[A-Za-z]:")


def _erro(mensagem: str = INVALIDO) -> ApiError:
    return ApiError(400, mensagem)


def _muitas(total: int) -> ApiError:
    return _erro(MUITAS_ENTRADAS % (total, MAX_ZIP_ENTRIES))


def _sobram_bytes(data: bytes, fim: list) -> bool:
    """Bytes antes do ZIP ou depois do comentário: o zipfile tolera, o leitor do original (yauzl) recusa."""
    pos = data.rfind(b"PK\x05\x06", 0, len(data) - 18)
    if pos < 0 or struct.unpack_from("<H", data, pos + 20)[0] != len(data) - pos - 22:
        return True
    # o índice tem de estar exatamente na posição declarada
    return fim[zipfile._ECD_ENTRIES_TOTAL] > 0 and not data.startswith(b"PK\x01\x02", fim[zipfile._ECD_OFFSET])


def _indice(data: bytes) -> list:
    """As entradas do ZIP. O número declarado e o tamanho do índice são conferidos antes de montar a lista."""
    try:
        fim = zipfile._EndRecData(io.BytesIO(data))   # o registro final, inclusive no formato ZIP64
        if fim is None:
            raise _erro()
        if fim[zipfile._ECD_ENTRIES_TOTAL] > MAX_ZIP_ENTRIES:
            raise _muitas(fim[zipfile._ECD_ENTRIES_TOTAL])
        if fim[zipfile._ECD_SIZE] > MAX_INDEX_BYTES or _sobram_bytes(data, fim):
            raise _erro()
        with zipfile.ZipFile(io.BytesIO(data)) as arquivo:
            entradas = arquivo.infolist()
    except ApiError:
        raise
    except Exception:   # ZIP forjado derruba o zipfile de vários jeitos: todos são o mesmo erro para quem enviou
        raise _erro() from None
    if len(entradas) > MAX_ZIP_ENTRIES:   # o registro final mentiu o número
        raise _muitas(len(entradas))
    return entradas


def _comprimido(data: bytes, info) -> memoryview:
    """Os bytes da entrada como estão no arquivo (depois do cabeçalho local)."""
    inicio = info.header_offset
    cabecalho = data[inicio:inicio + 30] if inicio >= 0 else b""
    if len(cabecalho) != 30 or cabecalho[:4] != b"PK\x03\x04":
        raise _erro()
    nome, extra = struct.unpack("<HH", cabecalho[26:30])
    inicio += 30 + nome + extra
    bruto = memoryview(data)[inicio:inicio + info.compress_size]
    if len(bruto) != info.compress_size:
        raise _erro()
    return bruto


def _ler(data: bytes, info, nome: str, antes: int) -> bytes:
    """O conteúdo de uma entrada; `antes` é o que as anteriores já somaram descompactado."""
    if info.flag_bits & 1 or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        raise _erro()   # cifrada ou compactada de um jeito que não se lê
    bruto = _comprimido(data, info)
    pedacos, tamanho = [], 0

    def juntar(pedaco):
        nonlocal tamanho
        tamanho += len(pedaco)
        if tamanho > info.file_size:   # o cabeçalho mentiu o tamanho
            raise _erro()
        if tamanho > MAX_XML_BYTES or antes + tamanho > MAX_ZIP_TOTAL_BYTES:
            raise _erro(PASSA_DO_LIMITE)
        pedacos.append(pedaco)

    if info.compress_type == zipfile.ZIP_STORED:
        juntar(bytes(bruto))
    else:
        fluxo = zlib.decompressobj(-zlib.MAX_WBITS)
        pos, resto = 0, b""
        try:
            while not fluxo.eof:
                entrada = resto
                if not entrada:
                    entrada = bytes(bruto[pos:pos + _BLOCO])
                    pos += len(entrada)
                pedaco = fluxo.decompress(entrada, _BLOCO)   # nunca mais que um bloco de saída por vez
                resto = fluxo.unconsumed_tail
                if not pedaco and not entrada:
                    break   # acabaram os bytes e o fluxo não terminou
                juntar(pedaco)
        except zlib.error:
            raise _erro() from None
        if not fluxo.eof:
            raise _erro()
        usados = pos - len(fluxo.unused_data)
        if tamanho > usados * MAX_ZIP_RATIO:   # a taxa de verdade: o tamanho compactado também pode mentir
            raise _erro(SUSPEITO % nome)
    if tamanho != info.file_size:
        raise _erro()
    return b"".join(pedacos)


def xmls_from_zip(data: bytes) -> list:
    """[{"name", "xml"}] das entradas .xml, na ordem do índice. Qualquer limite passado recusa o ZIP inteiro."""
    saida, total = [], 0
    for info in _indice(data):
        if info.flag_bits & 0x40:   # cifragem forte: o leitor do original recusa o ZIP em qualquer entrada
            raise _erro(CIFRA_FORTE)
        nome = info.filename.replace("\\", "/")
        if _ABSOLUTO.match(nome) or ".." in nome.split("/"):
            raise _erro()
        if nome.endswith("/") or not nome.lower().endswith(".xml"):
            continue
        if len(saida) >= MAX_ZIP_XMLS:
            raise _erro(MUITOS_XMLS % MAX_ZIP_XMLS)
        if info.file_size > MAX_XML_BYTES:
            raise _erro(XML_GRANDE % nome)
        if info.compress_size > 0 and info.file_size > info.compress_size * MAX_ZIP_RATIO:
            raise _erro(SUSPEITO % nome)
        conteudo = _ler(data, info, nome, total)
        total += len(conteudo)
        saida.append({"name": nome, "xml": conteudo.decode("utf-8", "replace")})
    return saida
