"""Se os arquivos estão inteiros: só olha, nunca grava. A leitura é direta (store._read_safe poderia gravar)."""

from __future__ import annotations

import json
import os
from pathlib import Path

MAX_LOGS = 4   # server.log e três voltas (RotatingFileHandler do servidor)


def store_info(pasta, validar: bool):
    """Tamanho, data e cópia do store.json; com `validar`, se ele é um JSON inteiro. None se ainda não existe."""
    arquivo = Path(pasta) / "store.json"
    try:
        st = arquivo.stat()
        valido = None
        if validar:
            try:
                valido = isinstance(json.loads(arquivo.read_bytes()), dict)
            except ValueError:
                valido = False
    except OSError:
        return None
    return {"bytes": st.st_size, "gravado": int(st.st_mtime * 1000), "valido": valido,
            "bak": arquivo.with_name("store.json.bak").is_file()}


def contar(pasta, pular=None) -> tuple:
    """(arquivos, bytes) da pasta e das subpastas, menos a de nome `pular`."""
    arquivos = total = 0
    try:
        with os.scandir(pasta) as itens:
            for item in itens:
                if item.is_dir(follow_symlinks=False):
                    if item.name != pular:
                        a, b = contar(item.path)
                        arquivos, total = arquivos + a, total + b
                elif item.is_file(follow_symlinks=False):
                    arquivos += 1
                    total += item.stat(follow_symlinks=False).st_size
    except OSError:   # arquivo trocado no meio da conta
        pass
    return arquivos, total


def logs(pasta) -> dict:
    try:
        tamanhos = [f.stat().st_size for f in (Path(pasta) / "logs").glob("server.log*") if f.is_file()]
    except OSError:
        tamanhos = []
    return {"arquivos": len(tamanhos), "bytes": sum(tamanhos), "limite": MAX_LOGS}
