"""Diagnóstico sem IA (services/diagnostic.ts e controllers/ai.ts): respostas montadas a partir da auditoria."""
from __future__ import annotations

import re

import fiscal_catalog
import fiscal_db
import fiscal_perm
import fiscal_rules

REMESSA = "cfop-cclasstrib-remessa"


def answer_question(db, cliente: dict, pergunta: str) -> dict:
    """{"answer", "mode": "regras"}; cliente é a linha de Client."""
    regras = fiscal_rules.rule_map(db)
    # achados com erro ou atenção das notas não canceladas, os mais frequentes primeiro; o empate sai pela chave do
    # grupo, como no SQLite do original (crescente aqui; decrescente nos agrupamentos de uma coluna só)
    por_regra = fiscal_db.rows(db, (
        "SELECT f.ruleCode, f.severity, COUNT(*) AS n FROM Finding f JOIN Document d ON d.id = f.documentId"
        " WHERE d.clientId = ? AND d.status != 'cancelada' AND f.severity IN ('erro', 'atencao')"
        " GROUP BY f.ruleCode, f.severity ORDER BY n DESC, f.ruleCode, f.severity"), (cliente["id"],))
    p = pergunta.lower()
    if re.search("cclass|remessa|corrig", p):
        r = regras.get(REMESSA)
        if r is None:
            resposta = "A regra de cClassTrib em remessa está desativada neste escritório."
        else:
            itens = next((x["n"] for x in por_regra if x["ruleCode"] == REMESSA), 0)
            como = r["how"]
            for marca, valor in (("{cfop}", "de remessa"), ("{cst}", "410"),
                                 ("{esperado}", fiscal_catalog.CCLASS_REMESSA)):
                como = como.replace(marca, valor, 1)   # só a primeira ocorrência, como no original
            resposta = "%d itens têm cClassTrib errado em remessa. %s Como corrigir: %s Base: %s." % (
                itens, r["description"], como, r["legalBasis"])
    elif re.search("h[ií]brido|simples|vale", p):
        resposta = ("Depende de quanto do seu faturamento vai para empresas do regime regular e de quanto você compra "
                    "com crédito. Abra o Simulador do Simples: em 7 etapas ele compara o imposto mensal e o crédito "
                    "que seus clientes ganham no Híbrido (LC 214/2025, art. 41).")
    elif "fornecedor" in p:
        piores = fiscal_db.rows(db, (
            "SELECT emitterName, COUNT(*) AS n FROM Document WHERE clientId = ? AND status = 'erro'"
            " AND direction = 'entrada' GROUP BY emitterName ORDER BY n DESC, emitterName DESC LIMIT 3"), (cliente["id"],))
        if piores:
            nomes = ", ".join("%s (%d)" % (x["emitterName"], x["n"]) for x in piores)
            resposta = ("Os fornecedores com mais notas com erro são %s. Na Auditoria, a visão por fornecedor mostra "
                        "a distribuição completa." % nomes)
        else:
            resposta = "Nenhum fornecedor com notas com erro nesta carteira."
    else:
        situacoes = dict(db.execute("SELECT status, COUNT(*) FROM Document WHERE clientId = ? GROUP BY status",
                                    (cliente["id"],)).fetchall())
        resposta = "Analisei as %d notas da %s: %d com erro, %d com atenção e %d canceladas." % (
            sum(situacoes.values()), cliente["name"], situacoes.get("erro", 0), situacoes.get("atencao", 0),
            situacoes.get("cancelada", 0))
        erros = [x for x in por_regra if x["severity"] == "erro"][:2]
        if erros:
            # regra fora da tabela sai como "undefined", como no original
            frases = " e ".join("“%s” (%d itens)" % (
                regras[x["ruleCode"]]["title"] if x["ruleCode"] in regras else "undefined", x["n"]) for x in erros)
            resposta += " Os erros mais frequentes são %s. Quer que eu detalhe alguma delas?" % frases
        else:
            resposta += " Nenhum erro encontrado."
    return {"answer": resposta, "mode": "regras"}


def ask(req) -> dict:
    b = req.b
    if not (isinstance(b, dict) and isinstance(b.get("clientId"), str) and isinstance(b.get("question"), str)
            and 1 <= len(b["question"]) <= 500):
        raise fiscal_db.invalid()
    return answer_question(req.db, fiscal_perm.own_client(req.db, b["clientId"]), b["question"])
