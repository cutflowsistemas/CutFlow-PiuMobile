"""CNPJ: conferência pelos dígitos e consulta pública na BrasilAPI (services/cnpj-lookup.ts). Só o CNPJ sai daqui."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request

from fiscal_db import ApiError

URL = "https://brasilapi.com.br/api/cnpj/v1/%s"
AGENTE = "cnpj-lookup"   # genérico: nada sobre quem consulta ou sobre o programa vai no cabeçalho
PRAZO = 10   # segundos
INVALIDO = "CNPJ inválido. Confira os números."
NAO_ACHADO = "CNPJ não encontrado na Receita. Preencha os dados à mão."
FORA_DO_AR = "A consulta de CNPJ está fora do ar. Preencha os dados à mão."
_PESOS = (6, 5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2)   # o 1º dígito usa os 12 últimos


def only_digits(s: str) -> str:
    return re.sub(r"[^0-9]", "", s)


def cnpj_valido(raw: str) -> bool:
    """Valida o CNPJ pelos dígitos verificadores (com ou sem pontuação)."""
    c = only_digits(raw)
    if len(c) != 14 or c == c[0] * 14:
        return False
    for n in (12, 13):
        resto = sum(int(d) * w for d, w in zip(c[:n], _PESOS[13 - n:])) % 11
        if int(c[n]) != (0 if resto < 2 else 11 - resto):
            return False
    return True


def lookup_cnpj(cnpj: str, abrir=urllib.request.urlopen):
    """Cadastro público do CNPJ (14 dígitos já conferidos), ou None se a Receita não o conhece. Resposta de erro:
    ApiError 502. Falha de rede ou resposta ilegível sobe como exceção (500), como no original."""
    pedido = urllib.request.Request(URL % cnpj, headers={"User-Agent": AGENTE})
    try:
        with abrir(pedido, timeout=PRAZO) as resposta:
            d = json.load(resposta)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 404:
            return None
        raise ApiError(502, FORA_DO_AR) from None
    simples = d.get("opcao_pelo_simples")
    if not isinstance(simples, bool):
        simples = None
    codigo, cnae = d.get("codigo_municipio_ibge"), d.get("cnae_fiscal")
    return {
        "cnpj": cnpj,
        "name": str(d.get("razao_social") or ""),
        "tradeName": d.get("nome_fantasia") or None,
        "city": d.get("municipio") or None,
        "cityCode": str(codigo) if codigo else None,
        "uf": d.get("uf") or None,
        "cnae": re.sub(r"^([0-9]{4})([0-9])([0-9]{2})\Z", r"\1-\2/\3", str(cnae)) if cnae else None,
        "simplesOptante": simples,
        "regime": "MEI" if d.get("opcao_pelo_mei") is True else "SIMPLES_NACIONAL" if simples else "A_DEFINIR",
        "situacao": d.get("descricao_situacao_cadastral") or None,
    }


def lookup_route(req) -> dict:
    cnpj = only_digits(req.params["cnpj"])
    if not cnpj_valido(cnpj):
        raise ApiError(400, INVALIDO)
    dados = lookup_cnpj(cnpj, urllib.request.urlopen)   # lido na hora do pedido: o teste troca por um falso
    if dados is None:
        raise ApiError(404, NAO_ACHADO)
    return dados
