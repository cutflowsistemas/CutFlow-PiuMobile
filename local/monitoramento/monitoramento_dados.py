"""O que o Monitoramento grava: registros em linhas JSON dentro de data/monitoramento/ (com teto, fora do backup) e
as regras de aviso em data/monitoramento.json.

Os registros têm trava própria, não a store.LOCK: a cópia do banco no backup pode segurá-la por 30 s, e o batimento
atrasado viraria uma queda falsa. As regras seguem o padrão dos módulos (store.LOCK, gravação atômica, rev e _rv).
"""

from __future__ import annotations

import io
import json
import math
import os
import threading

import store

import monitoramento_calc as calc

MIB = 1024 * 1024
# somados à maior cópia temporária (70% do maior) não passam de 20 MB; os 70% que sobram de uma poda guardam 24 h de
# minutos movimentados, 30 dias de horas e 30 dias de batimentos de um computador ligado o dia todo
TETOS = {"minutos": 6 * MIB, "horas": 4 * MIB + MIB // 4, "batimentos": 5 * MIB, "alertas": MIB // 2}
CORTA_EM, FICA = 0.9, 0.7
ARQUIVO_REGRAS = "monitoramento.json"
REGRA = {r["id"]: r for r in calc.REGRAS}


class ErroRegra(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


class Registro:
    """Um arquivo de linhas JSON: só acrescenta; ao passar de 90% do teto, reescreve com as mais novas."""

    def __init__(self, caminho, teto: int):
        self.caminho, self.teto = caminho, teto
        self.ruins = 0
        self._trava = threading.Lock()

    def acrescentar(self, *linhas: dict) -> None:
        texto = [json.dumps(x, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8") + b"\n"
                 for x in linhas]
        bloco = b"".join(t for t in texto if len(t) <= self.teto * FICA)
        if not bloco:
            return
        with self._trava:
            self.caminho.parent.mkdir(parents=True, exist_ok=True)
            with open(self.caminho, "a+b") as fh:
                fim = fh.seek(0, os.SEEK_END)
                if fim:   # linha cortada por uma queda: a nova começa em linha própria
                    fh.seek(fim - 1)
                    if fh.read(1) != b"\n":
                        bloco = b"\n" + bloco
                fh.write(bloco)
                fh.flush()
                os.fsync(fh.fileno())
                tamanho = fh.tell()
            if tamanho > self.teto * CORTA_EM:
                self._cortar()

    def _cortar(self) -> None:
        linhas = self.caminho.read_bytes().splitlines(keepends=True)
        total, inicio = 0, len(linhas)
        while inicio and total + len(linhas[inicio - 1]) <= self.teto * FICA:
            inicio -= 1
            total += len(linhas[inicio])
        store._write_file(self.caminho, b"".join(linhas[inicio:]))

    def iterar(self):
        """As linhas boas, uma de cada vez e na ordem: na memória ficam os bytes do arquivo, não milhares de objetos.
        A última sem fim de linha é uma gravação cortada; as outras ruins são contadas quando a leitura chega ao fim."""
        with self._trava:
            try:
                conteudo = self.caminho.read_bytes()
            except FileNotFoundError:
                conteudo = b""
        ruins = 0
        for linha in io.BytesIO(conteudo):
            if not linha.endswith(b"\n"):
                break
            if not linha.strip():
                continue
            try:
                item = json.loads(linha)
            except ValueError:
                item = None
            if isinstance(item, dict):
                yield item
            else:
                ruins += 1
        self.ruins = ruins

    def ler(self) -> list:
        return list(self.iterar())


class Dados:
    def __init__(self, tetos=None):
        self.tetos = tetos or TETOS
        self._registros: dict = {}
        self._trava = threading.Lock()

    def registro(self, nome: str) -> Registro:
        caminho = store.data_dir() / "monitoramento" / (nome + ".jsonl")
        with self._trava:
            r = self._registros.get(nome)
            if r is None or r.caminho != caminho:
                r = self._registros[nome] = Registro(caminho, self.tetos[nome])
            return r

    def linhas_ruins(self) -> int:
        with self._trava:
            return sum(r.ruins for r in self._registros.values())


# ---------- regras ----------

def _numero(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _limite_ok(regra, v) -> bool:
    if regra["limite"] is None:
        return v is None
    return _numero(v) and regra["min"] <= v <= regra["max"]


def _duracao_ok(regra, v) -> bool:
    if regra["limite"] is None:
        return v == regra["duracao_s"] and type(v) is int
    return type(v) is int and calc.DURACAO_MIN <= v <= calc.DURACAO_MAX


def _item_ok(regra, item) -> bool:
    return (isinstance(item, dict) and type(item.get("ligada")) is bool and type(item.get("_rv")) is int
            and _limite_ok(regra, item.get("limite")) and _duracao_ok(regra, item.get("duracao_s")))


def regras_padrao() -> dict:
    return {i: {"ligada": True, "limite": r["limite"], "duracao_s": r["duracao_s"], "_rv": 0} for i, r in REGRA.items()}


def _arquivo():
    return store.data_dir() / ARQUIVO_REGRAS


def ler_regras() -> tuple:
    """(rev, {id: {"ligada", "limite", "duracao_s", "_rv"}}). Arquivo ilegível = ErroRegra 503, nunca "vazio"."""
    ruim = ErroRegra(503, "O arquivo das regras de aviso está ilegível.")
    with store.LOCK:
        try:
            doc = store._read_safe(_arquivo())
        except ValueError:
            raise ruim from None
    if doc is None:
        doc = {"rev": 0, "regras": {}}
    if not (isinstance(doc, dict) and type(doc.get("rev")) is int and isinstance(doc.get("regras"), dict)):
        raise ruim
    out, padrao = {}, regras_padrao()
    for ident, regra in REGRA.items():
        item = doc["regras"].get(ident)
        if item is None:
            item = padrao[ident]
        elif not _item_ok(regra, item):
            raise ruim
        out[ident] = {k: item[k] for k in ("ligada", "limite", "duracao_s", "_rv")}
    return doc["rev"], out


def salvar_regra(corpo: dict) -> tuple:
    """Muda uma regra: {"rev", "id", "ligada", "limite"?, "duracao_s"?}. Devolve ler_regras()."""
    ident = corpo.get("id")
    regra = REGRA.get(ident) if isinstance(ident, str) else None
    if regra is None:
        raise ErroRegra(400, "Regra desconhecida.")
    if type(corpo.get("ligada")) is not bool:
        raise ErroRegra(400, "Diga se a regra fica ligada.")
    if "limite" in corpo and (regra["limite"] is None or not _limite_ok(regra, corpo["limite"])):
        raise ErroRegra(400, "Limite fora da faixa.")
    if "duracao_s" in corpo and (regra["limite"] is None or not _duracao_ok(regra, corpo["duracao_s"])):
        raise ErroRegra(400, "Duração fora da faixa (10 segundos a 1 hora).")
    with store.LOCK:
        rev, regras = ler_regras()
        item = regras[ident]
        if type(corpo.get("rev")) is not int or item["_rv"] > corpo["rev"]:
            raise ErroRegra(409, "Essa regra foi alterada em outro aparelho.")
        item.update({k: corpo[k] for k in ("ligada", "limite", "duracao_s") if k in corpo}, _rv=rev + 1)
        store.atomic_write(_arquivo(), json.dumps({"rev": rev + 1, "regras": regras}, ensure_ascii=False))
    return rev + 1, regras
