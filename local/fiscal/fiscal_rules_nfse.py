"""Regras da NFS-e nacional (engine/evaluator-nfse.ts): ISS (LC 116/2003), retenções e grupo IBS/CBS."""
from __future__ import annotations

import math
import re

import fiscal_catalog
import fiscal_iss
import fiscal_num


def _reais(v: float) -> str:
    return "R$ " + fiscal_num.fmt_number(v, 2, 2)


def _centesimos(x: float) -> float:
    """Math.round(x) / 100, mantendo o "-0" do JavaScript (aparece como "R$ -0,00")."""
    r = fiscal_num.js_round(x)
    return -0.0 if r == 0 and math.copysign(1.0, x) < 0 else r / 100


def audit_nfse(doc: dict, push, cancelled: bool = False) -> str:
    """Confere a NFS-e (ParsedDocument com "nfse") e chama push(code, severity, observed, expected, item_n) para cada
    verificação. Devolve o status, que conta todas as verificações, mesmo as de regra desligada."""
    s = doc["nfse"]
    severidades = set()

    def p(code, severity, observed, expected, item_n=None):
        severidades.add(severity)
        push(code, severity, observed, expected, item_n)

    cstat = doc["cStat"]
    cancelada = bool(cancelled) or cstat in ("101", "102")
    if cancelada:
        p("situacao-sefaz", "atencao", "cancelada", "autorizada")
    elif not cstat or cstat == "100":
        p("situacao-sefaz", "ok", "autorizada", "autorizada")
    else:
        p("situacao-sefaz", "atencao", "cStat " + cstat, "autorizada")

    codigo = s["serviceCode"]
    p("nfse-codigo-servico", "ok" if re.fullmatch(r"[0-9]{6}", codigo) else "erro", codigo or "ausente",
      "6 dígitos (item da LC 116)", 1)

    tributavel = s["issTributacao"] in ("1", "")
    mei = s["simplesOption"] == "2"
    iss = s["issValue"]
    if tributavel and not mei and iss > 0:
        faixa = fiscal_iss.faixa_iss(s["incidenceCityCode"] or doc["emitter"]["cityCode"], codigo, s["simplesOption"])
        origem = "faixa do município" if faixa["origem"] == "municipio" else "LC 116"
        p("nfse-aliquota-iss", fiscal_iss.julgar_aliquota(s["issRate"], faixa), fiscal_num.fmt_pct(s["issRate"]),
          "entre %s e %s (%s)" % (fiscal_num.fmt_pct(faixa["min"]), fiscal_num.fmt_pct(faixa["max"]), origem), 1)
        esperado = _centesimos(s["issBase"] * s["issRate"])
        confere = abs(esperado - iss) <= 0.02
        p("nfse-calculo-iss", "ok" if confere else "erro", _reais(iss), _reais(esperado), 1)
    visto = _reais(iss) if iss > 0 else "sem ISS"
    if not tributavel:
        p("nfse-iss-sem-tributacao", "erro" if iss > 0 else "ok", visto, "sem ISS", 1)
    if mei:
        p("nfse-mei-iss", "atencao" if iss > 0 else "ok", visto, "sem ISS destacado", 1)
    if s["issRetention"] == "2":
        pessoa_fisica = len(doc["recipient"]["cnpj"]) == 11
        p("nfse-retencao-tomador", "atencao" if pessoa_fisica else "ok",
          "tomador pessoa física" if pessoa_fisica else "tomador empresa", "tomador com CNPJ", 1)
    liquido = _centesimos((s["serviceValue"] - s["discounts"] - s["retentionsTotal"]) * 100)
    if s["netValue"] > 0:
        confere = abs(liquido - s["netValue"]) <= 0.05
        p("nfse-valor-liquido", "ok" if confere else "atencao", _reais(s["netValue"]), _reais(liquido))
    if doc["issuedAt"] >= fiscal_catalog.INICIO_REFORMA:
        tem = s["hasIbsCbs"]
        p("nfse-ibscbs", "ok" if tem else "atencao", "presente" if tem else "ausente", "grupo IBSCBS")

    if cancelada:
        return "cancelada"
    if "erro" in severidades:
        return "erro"
    return "atencao" if "atencao" in severidades else "ok"
