"""Monitoramento: painel sobre esta máquina e o Piu Core, em tempo real. Só grava o próprio histórico e as regras.

GET  /api/local/monitoramento/ao-vivo/<seq>       as amostras depois de <seq> e o estado atual, direto da memória
GET  /api/local/monitoramento/historico/<periodo> 15min, 1h, 24h ou 7d, a partir dos registros gravados
POST /api/local/monitoramento/regra               {rev, id, ligada, limite?, duracao_s?}
POST /api/local/monitoramento/alerta/reconhecer   {rev, id}
Só o computador principal e administradores. A coleta nasce com o servidor (iniciar), que também passa a observar os
pedidos. Contrato completo: CONTRATO.md.
"""

from __future__ import annotations

import re

import monitoramento_calc as calc
from monitoramento_coleta import leitor
from monitoramento_coletor import Coletor
from monitoramento_dados import Dados
from monitoramento_gancho import Medidor

INFO = {"nome": "Monitoramento", "descricao": "Saúde da máquina e do Piu Core em tempo real", "icone": "i-monitoramento"}
STATIC = ("monitoramento.js", "monitoramento.css", "monitoramento-bricolage.woff2")
PAGE = ("monitoramento.css", "monitoramento.js")
# Sem REV_FILE: a tela busca sozinha a cada segundo.

SEQ_RE = re.compile(r"[0-9]{1,12}")
_COLETOR = None


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        self.status = status
        super().__init__(message)


def iniciar(nucleo: dict):
    """Chamado pelo servidor quando sobe. Devolve o observador de pedidos."""
    global _COLETOR
    parar()
    medidor = Medidor()
    coletor = Coletor(leitor(), nucleo, medidor=medidor, dados=Dados())
    coletor.iniciar()
    _COLETOR = coletor
    return medidor.observar


def parar(final: bool = False) -> None:
    global _COLETOR
    coletor, _COLETOR = _COLETOR, None
    if coletor is not None:
        coletor.parar(final)


def _coletor():
    if _COLETOR is None:
        raise ApiError(503, "O monitoramento ainda não começou a coletar.")
    return _COLETOR


def handle(method: str, rest: str, body: dict, ctx: dict) -> dict:
    # no computador principal não há sessão (admin False): vale o papel. Ter o módulo liberado não basta
    if not (ctx.get("papel") == "maquina" or (ctx.get("papel") == "completo" and ctx.get("admin") is True)):
        raise ApiError(403, "Só o administrador vê o monitoramento.")
    partes = rest.split("/")
    if method == "GET" and len(partes) == 2 and partes[0] == "ao-vivo":
        if not SEQ_RE.fullmatch(partes[1]):
            raise ApiError(400, "Número de amostra inválido.")
        return _coletor().ao_vivo(int(partes[1]))
    if method == "GET" and len(partes) == 2 and partes[0] == "historico":
        if partes[1] not in calc.PERIODOS:
            raise ApiError(400, "Período desconhecido.")
        return _coletor().historico(partes[1])
    if method == "POST" and rest == "regra":
        return _coletor().regra(body)
    if method == "POST" and rest == "alerta/reconhecer":
        return _coletor().reconhecer(body)
    raise ApiError(404, "Caminho do monitoramento desconhecido.")
