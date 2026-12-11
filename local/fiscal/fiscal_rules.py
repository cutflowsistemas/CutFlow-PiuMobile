"""Motor de auditoria (engine/evaluator.ts), veredito da nota e a tabela Rule (models/rule.ts).

Sem cache: a tabela Rule é lida a cada chamada, e uma edição no banco aparece na hora.
"""
from __future__ import annotations

import re

import fiscal_acoes
import fiscal_catalog
import fiscal_db
import fiscal_nfe
import fiscal_num
import fiscal_rules_nfse

# colunas da tabela Rule que vêm do catálogo, na ordem do RuleSeed
_CAMPOS = ("code", "field", "title", "kind", "mode", "state", "severity", "definition", "description", "what", "why",
           "how", "fixTag", "legalBasis", "action")


def _presente(v) -> bool:
    """Verdadeiro como no JavaScript para um valor de JSON: lista e objeto vazios contam como presentes."""
    return isinstance(v, (list, dict)) or bool(v)


def _regex_js(padrao: str):
    """new RegExp(padrao): \\d e \\w só ASCII e "$" só no fim do texto (no Python casa também antes do "\\n" final)."""
    saida = []
    classe = False
    for escape, simbolo in re.findall(r"(\\.)|(.)", padrao, re.DOTALL):
        if escape:
            saida.append(escape)
            continue
        if simbolo == "[":
            classe = True
        elif simbolo == "]":
            classe = False
        saida.append(r"\Z" if simbolo == "$" and not classe else simbolo)
    return re.compile("".join(saida), re.ASCII)


def _contexto_do_item(doc: dict, it: dict) -> dict:
    informado = any(it[c] > 0 for c in ("pIbs", "vIbs", "pCbs", "vCbs"))
    return {
        "cfop": it["cfop"] or None,
        "cclass_trib": it["cClassTrib"],
        "valores_ibs_cbs": "informado" if informado else "ausente",
        "cst_ibs_cbs": it["cstIbsCbs"],
        "tabela_icms": it["icmsTable"],
        "cst_pis": it["cstPis"],
        "cst_cofins": it["cstCofins"],
        "ncm": it["ncm"] or None,
        "crt_emitente": doc["emitter"]["crt"],
    }


def _avaliar_item(rule: dict, ctx: dict):
    """Avalia uma regra tributária sobre um item: (severity, observed, expected), ou None quando não se aplica."""
    definicao = rule["definition"]
    valor = ctx.get(rule["field"])

    def resultado(observed, expected, diverge):
        return rule["severity"] if diverge else "ok", observed, expected

    visto = "ausente" if valor is None else valor
    modo = rule["mode"]
    if modo == "mapa_por_cfop":
        cfop = ctx["cfop"]
        if not cfop or cfop not in definicao["mapa"]:
            return None
        if definicao.get("exigir") == "ausencia":
            return resultado(visto, "ausente", valor == "informado")
        esperado = definicao["mapa"][cfop]
        return resultado(visto, esperado, valor != esperado)
    if modo == "cobertura":
        cfop = ctx["cfop"]
        if not cfop or cfop in definicao["conhecidos"]:
            return None
        return "a_verificar", cfop, "regra definida"   # não é divergência: lacuna para o especialista
    if modo == "formato":
        if not valor:
            return None
        padrao = definicao["regex"]
        return resultado(valor, "formato " + padrao, not _regex_js(padrao).search(valor))
    if modo == "prefixo_igual_a_campo":
        referencia = ctx.get(definicao.get("campoPrefixo"))
        if not valor or not referencia:
            return None
        return resultado(valor, referencia, valor[:definicao.get("tamanho")] != referencia)
    if modo == "dominio_condicionado":
        condicao = ctx.get(definicao["condicao"]["campo"])
        if not condicao or condicao not in definicao["condicao"]["em"] or not valor:
            return None
        proibido = definicao["proibido"]
        return resultado(valor, "nenhum de: " + ", ".join(proibido), valor in proibido)
    if modo == "mapa_por_ncm":
        ncm = ctx["ncm"]
        aceitos = (definicao.get("mapa") or {}).get(ncm) if ncm else None
        if not _presente(aceitos):
            return None
        return resultado(visto, " ou ".join(aceitos), not valor or valor not in aceitos)
    return None


def verdict_for(direction: str, status: str, findings: list, rules: list) -> str:
    """Veredito da nota para quem pergunta. Entrada: posso tomar crédito de IBS/CBS? Saída: estou emitindo certo?
    `status` é o da auditoria; cStat ausente ou fora de 100/150 conta como não autorizada."""
    nao_autorizada = any(f["ruleCode"] == "situacao-sefaz" and f["severity"] != "ok" for f in findings)
    erros = [f for f in findings if f["severity"] == "erro"]
    if direction == "entrada":
        if status == "cancelada" or nao_autorizada:
            return "nao_creditar"
        return "credito_em_risco" if erros else "pode_creditar"
    if status == "cancelada":
        return "cancelada"
    if not erros:
        return "correta"
    acoes = {r["code"]: fiscal_acoes.action_for(r["code"]) if r.get("action") is None else r["action"] for r in rules}
    return "cancelar_reemitir" if any(acoes.get(f["ruleCode"]) == "cancelar_reemitir" for f in erros) else "corrigir"


def audit_document(doc: dict, rules: list, ctx: dict, cancelled: bool = False) -> dict:
    """Audita um ParsedDocument com as regras dadas (na ordem delas). ctx é o ClientContext.
    Devolve {"findings": [EngineFinding], "status": "ok"|"erro"|"atencao"|"cancelada"}."""
    findings = []
    por_codigo = {r["code"]: r for r in rules}

    def push(code, severity, observed, expected, item_n=None):
        r = por_codigo.get(code)
        if r is None:
            return
        findings.append({"ruleCode": code, "field": r["field"], "kind": r["kind"], "severity": severity,
                         "observed": observed, "expected": expected, "itemN": item_n})

    if doc["model"] == "NFSE" and doc.get("nfse") is not None:
        status = fiscal_rules_nfse.audit_nfse(doc, push, cancelled)
        return {"findings": findings, "status": status}

    # ---- técnicas ----
    chave = doc["key"]
    if re.fullmatch(r"[0-9]{44}", chave):
        dv = fiscal_nfe.access_key_dv(chave[:43])
        real = int(chave[43])
        push("chave-dv", "ok" if dv == real else "erro", str(real), str(dv))
    else:
        push("chave-dv", "erro", chave or "ausente", "44 dígitos")

    cstat = doc["cStat"]
    cancelada = bool(cancelled) or cstat in ("101", "151")
    if cancelada:
        push("situacao-sefaz", "atencao", "cancelada", "autorizada")
    elif cstat in ("100", "150"):
        push("situacao-sefaz", "ok", "autorizada", "autorizada")
    else:
        push("situacao-sefaz", "atencao", "cStat " + cstat if cstat else "sem protocolo", "autorizada")

    obrigatorio = por_codigo.get("ibscbs-obrigatorio")
    if obrigatorio and doc["model"] in ("55", "65"):
        desde = fiscal_num.day_start(str(obrigatorio["definition"].get("desde")))   # ilegível: não exige
        if desde is not None and doc["issuedAt"] >= desde:
            faltam = [i for i in doc["items"] if not i["hasIbsCbs"]]
            for i in faltam:
                push("ibscbs-obrigatorio", "erro", "ausente", "grupo IBSCBS", i["n"])
            if not faltam:
                push("ibscbs-obrigatorio", "ok", "presente", "grupo IBSCBS")

    # destino: nota recebida pelo cliente com município de destino diferente do cadastro
    dest = doc["recipient"]
    raiz = ctx["cnpjRoot"]
    recebida = dest["cnpj"][:8] == raiz and doc["emitter"]["cnpj"][:8] != raiz
    if recebida and ctx["cityCode"] and dest["cityCode"]:
        igual = dest["cityCode"] == ctx["cityCode"]
        push("destino-cadastro", "ok" if igual else "atencao", dest["city"] or dest["cityCode"],
             ctx["cityCode"] if ctx["city"] is None else ctx["city"])

    # ---- tributárias por item (a partir da Reforma) ----
    if doc["issuedAt"] >= fiscal_catalog.INICIO_REFORMA:
        por_item = [r for r in rules if r["kind"] == "tributaria" and r["mode"] != "nfse"]
        for it in doc["items"]:
            contexto = _contexto_do_item(doc, it)
            remessa_divergente = False
            for r in por_item:
                # se a regra de remessa já apontou o cClassTrib, a coerência CST x cClassTrib contaria o erro duas vezes
                if r["code"] == "cst-cclasstrib-coerencia" and remessa_divergente:
                    continue
                res = _avaliar_item(r, contexto)
                if res is None:
                    continue
                if r["code"] == "cfop-cclasstrib-remessa" and res[0] == "erro":
                    remessa_divergente = True
                push(r["code"], *res, it["n"])

    severidades = {f["severity"] for f in findings}
    status = ("cancelada" if cancelada else "erro" if "erro" in severidades
              else "atencao" if "atencao" in severidades else "ok")
    return {"findings": findings, "status": status}


# ---------- tabela Rule ----------

def sync(db) -> int:
    """Mantém a tabela Rule igual ao catálogo (cria regras novas e atualiza os textos), sem mexer em "active", que o
    escritório pode ter desligado. Roda na primeira abertura do banco. Devolve quantas regras o catálogo tem."""
    with fiscal_db.tx(db):
        for r in fiscal_catalog.RULES:
            dados = {**r, "definition": fiscal_num.json_dumps(r["definition"])}
            existe = fiscal_db.one(db, "SELECT id FROM Rule WHERE code = ?", (r["code"],))
            if existe:
                fiscal_db.update(db, "Rule", existe["id"], dados)
            else:
                fiscal_db.insert(db, "Rule", dados)
    return len(fiscal_catalog.RULES)


def to_rule_seed(linha: dict) -> dict:
    """Linha da tabela Rule como RuleSeed; definição ilegível vira {}."""
    semente = {campo: linha[campo] for campo in _CAMPOS}
    semente["definition"] = fiscal_db.safe_json(linha["definition"], {})
    return semente


def rule_map(db) -> dict:
    """Todas as regras (ativas ou não), indexadas pelo código."""
    return {r["code"]: r for r in fiscal_db.rows(db, "SELECT * FROM Rule ORDER BY rowid")}


def active_rules(db) -> list:
    """RuleSeed das regras ativas, na ordem em que foram gravadas."""
    return [to_rule_seed(r) for r in fiscal_db.rows(db, "SELECT * FROM Rule WHERE active = 1 ORDER BY rowid")]
